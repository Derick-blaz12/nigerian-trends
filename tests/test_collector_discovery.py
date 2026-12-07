import sqlalchemy as sa

from app.collectors import sync
from app.collectors.http import BudgetExceeded
from app.collectors.musicbrainz import MusicBrainzClient
from app.collectors.normalize import normalize_discovery_hit
from app.collectors.runs import Counters
from app.extensions import db
from app.models import Artist, ArtistExternalId
from app.services import artist_service, genre_service


def mbid(n):
    return f"00000000-0000-4000-8000-{n:012d}"


def raw_artist(name, n, **extra):
    raw = {
        "id": mbid(n), "name": name, "country": "NG", "score": 100,
        "type": "Person", "life-span": {"begin": "2019"},
    }
    raw.update(extra)
    return raw


def hit(name, n, begin=2019, kind="Person", city=None, tags=()):
    return {
        "mbid": mbid(n), "name": name, "country": "NG", "score": 100,
        "begin_year": begin, "type": kind, "city": city, "tags": list(tags),
    }


class FakeHttp:
    requests_made = 0

    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def get_json(self, url, params=None, accept_client_errors=False):
        self.calls.append((url, params))
        return self.payload


class FakeDiscovery:
    def __init__(self, pages, error=None):
        self.pages = pages
        self.error = error
        self.calls = []
        self.requests_made = 0

    def discover_nigerian_artists(self, offset=0, limit=100, since_year=None):
        if self.error:
            raise self.error
        index = len(self.calls)
        self.calls.append(offset)
        self.requests_made += 1
        hits = self.pages[index] if index < len(self.pages) else []
        return hits, len(hits), sum(len(page) for page in self.pages)


def discover(pages, wanted=10, since=2014, error=None):
    source = sync.ensure_source()
    counters = Counters()
    client = FakeDiscovery(pages, error)
    added = sync.discover_artists(client, source, counters, wanted, since)
    return added, counters, client


def names():
    return db.session.scalars(sa.select(Artist.name).order_by(Artist.name)).all()


# ---------- reading search results ----------

def test_discovery_hit_keeps_type_city_and_tags():
    raw = raw_artist(
        "Lagos Kid", 1, type="Group",
        tags=[{"name": "pop", "count": 2}, {"name": "Afrobeats", "count": 9}],
        **{"begin-area": {"name": "Lagos"}},
    )
    result = normalize_discovery_hit(raw)
    assert result["name"] == "Lagos Kid"
    assert result["type"] == "Group"
    assert result["city"] == "Lagos"
    assert result["tags"] == ["afrobeats", "pop"]
    assert result["begin_year"] == 2019


def test_discovery_hit_needs_a_valid_id():
    assert normalize_discovery_hit({"id": "nope", "name": "Bad"}) is None
    assert normalize_discovery_hit("not a dict") is None


def test_discovery_hit_survives_missing_fields():
    raw = raw_artist("Plain", 2)
    raw.pop("type")
    result = normalize_discovery_hit(raw)
    assert result["type"] is None
    assert result["city"] is None
    assert result["tags"] == []

    country_only = normalize_discovery_hit(raw_artist("Wide", 3, **{"begin-area": {"name": "Nigeria"}}))
    assert country_only["city"] is None


# ---------- the MusicBrainz client ----------

def test_client_asks_for_nigerian_artists_with_paging():
    http = FakeHttp({"count": 250, "artists": [raw_artist("Paged", 4)]})
    client = MusicBrainzClient(http, "https://mb.test/ws/2")
    hits, raw_count, total = client.discover_nigerian_artists(offset=100, limit=25, since_year=2014)

    url, params = http.calls[0]
    assert url == "https://mb.test/ws/2/artist"
    assert params == {
        "query": "country:NG AND begin:[2014 TO 2030]",
        "limit": 25, "offset": 100, "fmt": "json",
    }
    assert (raw_count, total) == (1, 250)
    assert hits[0]["name"] == "Paged"

    client.discover_nigerian_artists()
    assert http.calls[1][1]["query"] == "country:NG"


def test_client_returns_nothing_when_musicbrainz_has_nothing():
    client = MusicBrainzClient(FakeHttp(None), "https://mb.test/ws/2")
    assert client.discover_nigerian_artists() == ([], 0, 0)


# ---------- adding artists ----------

def test_discovery_creates_linked_artists(app):
    added, counters, _ = discover([[hit("Newcomer", 5, begin=2019, city="Ibadan")]])
    assert added == 1
    assert counters.created == 1

    artist = db.session.scalar(sa.select(Artist).where(Artist.name == "Newcomer"))
    assert artist.debut_year == 2019
    assert artist.origin_city == "Ibadan"
    link = db.session.scalar(
        sa.select(ArtistExternalId).where(ArtistExternalId.artist_id == artist.id)
    )
    assert link.external_id == mbid(5)
    assert link.last_synced_at is None


def test_discovery_skips_artists_who_started_before_the_cutoff(app):
    added, _, _ = discover([[hit("Veteran", 6, begin=1999), hit("Fresh", 7, begin=2020)]])
    assert added == 1
    assert names() == ["Fresh"]


def test_discovery_skips_things_that_are_not_people_or_groups(app):
    discover([[hit("Big Band", 8, kind="Orchestra"), hit("Mystery", 9, kind=None)]])
    assert names() == []


def test_discovery_skips_artists_without_a_start_year(app):
    discover([[hit("Undated", 10, begin=None)]])
    assert names() == []


def test_discovery_skips_musicbrainz_ids_we_already_have(app):
    source = sync.ensure_source()
    old = artist_service.create_artist({"name": "Old Name"})
    db.session.add(
        ArtistExternalId(artist_id=old.id, data_source_id=source.id, external_id=mbid(11))
    )
    db.session.commit()

    added, _, _ = discover([[hit("Different Name", 11)]])
    assert added == 0
    assert names() == ["Old Name"]


def test_discovery_skips_names_we_already_have(app):
    artist_service.create_artist({"name": "Rema"})
    added, _, _ = discover([[hit("REMA", 12)]])
    assert added == 0
    assert names() == ["Rema"]


def test_discovery_stops_at_the_number_wanted(app):
    added, counters, client = discover([[hit("A One", 13), hit("B Two", 14), hit("C Three", 15)]], wanted=2)
    assert added == 2
    assert counters.created == 2
    assert names() == ["A One", "B Two"]
    assert client.calls == [0]


def test_discovery_uses_tags_for_genres_we_already_have(app):
    genre_service.create_genre("Afrobeats")
    discover([[hit("Tagged", 16, tags=["afrobeats", "jazz"])]])
    artist = db.session.scalar(sa.select(Artist).where(Artist.name == "Tagged"))
    assert [g.slug for g in artist.genres] == ["afrobeats"]


def test_discovery_reads_more_pages_until_it_has_enough(app):
    added, _, client = discover([[hit("Page One", 17)], [hit("Page Two", 18)]], wanted=2)
    assert added == 2
    assert client.calls == [0, 1]


def test_discovery_stops_at_the_end_of_the_results(app):
    added, _, client = discover([[hit("Only One", 19)]], wanted=5)
    assert added == 1
    assert client.calls == [0]


# ---------- the job ----------

def test_the_job_records_how_many_artists_it_discovered(app):
    client = FakeDiscovery([[hit("Job Artist", 20)]])
    run = sync.run_musicbrainz(client, link=False, enrich=False, discover=1)
    assert run.status == "succeeded"
    assert run.items_created == 1
    assert names() == ["Job Artist"]


def test_the_job_does_not_discover_unless_asked(app):
    client = FakeDiscovery([[hit("Nobody", 21)]])
    run = sync.run_musicbrainz(client, link=False, enrich=False)
    assert run.status == "succeeded"
    assert client.calls == []
    assert names() == []


def test_the_job_is_partial_when_the_request_budget_runs_out(app):
    client = FakeDiscovery([], error=BudgetExceeded("budget"))
    run = sync.run_musicbrainz(client, link=False, enrich=False, discover=5)
    assert run.status == "partial"
    assert "budget" in run.error_summary