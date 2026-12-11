from pathlib import Path

import pytest
import sqlalchemy as sa

from app.collectors import lastfm_leads
from app.collectors.http import BudgetExceeded, CollectorError
from app.collectors.lastfm import LastFmClient
from app.errors import ConflictError, ValidationError
from app.extensions import db
from app.models import ArtistExternalId, CollectionRun, ScoutLead
from app.services import artist_service, genre_service, lead_service
from app.utils.catalogue import title_key

JS = Path(__file__).resolve().parent.parent / "app" / "static" / "js"
MBID = "5b11f4ce-a62d-471e-81fc-a69a8278c7da"


class FakeHttp:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []
        self.requests_made = 0

    def get_json(self, url, params=None, accept_client_errors=False):
        self.calls.append((url, params, accept_client_errors))
        self.requests_made += 1
        return self.payload


class FakeLastFm:
    def __init__(self, pages, info):
        self.pages = pages
        self.info = info
        self.requests_made = 0
        self.top_calls = []
        self.info_calls = []

    def top_artists(self, country=None, tag=None, page=1, limit=50):
        self.requests_made += 1
        self.top_calls.append(page)
        return self.pages.get(page, [])

    def get_artist_info(self, name):
        self.requests_made += 1
        self.info_calls.append(name)
        return self.info.get(name)


def item(name, mbid=None):
    return {"name": name, "mbid": mbid, "url": f"https://www.last.fm/music/{name.replace(' ', '+')}"}


def info(listeners, tags=(), mbid=None):
    return {
        "listeners": listeners,
        "playcount": listeners * 10,
        "mbid": mbid,
        "url": None,
        "tags": list(tags),
    }


def make_lead(name="Fresh Act", **extra):
    data = {
        "name": name, "name_key": title_key(name), "source": "Last.fm: country nigeria",
        "status": "new", "listeners": 5000, "playcount": 50000, "tags": [],
    }
    data.update(extra)
    lead = ScoutLead(**data)
    db.session.add(lead)
    db.session.commit()
    return lead


def lead_names(status):
    return db.session.scalars(
        sa.select(ScoutLead.name).where(ScoutLead.status == status).order_by(ScoutLead.name)
    ).all()


# ---------- the Last.fm client ----------

def test_top_artists_by_country_asks_for_the_right_chart():
    http = FakeHttp({"topartists": {"artist": [{"name": "A"}]}})
    LastFmClient(http, "key").top_artists(country="nigeria", page=3, limit=50)

    params = http.calls[0][1]
    assert params["method"] == "geo.getTopArtists"
    assert params["country"] == "nigeria"
    assert params["page"] == 3
    assert params["limit"] == 50
    assert params["api_key"] == "key"
    assert params["format"] == "json"


def test_top_artists_by_tag_asks_for_the_tag_chart():
    http = FakeHttp({"topartists": {"artist": []}})
    LastFmClient(http, "key").top_artists(tag="afrobeats")

    params = http.calls[0][1]
    assert params["method"] == "tag.getTopArtists"
    assert params["tag"] == "afrobeats"


def test_top_artists_keeps_names_and_drops_junk():
    payload = {"topartists": {"artist": [
        {"name": "A", "mbid": "", "url": "https://www.last.fm/music/A"},
        {"name": "  "},
        {"mbid": MBID},
        "junk",
        {"name": "B", "mbid": MBID, "url": "javascript:alert(1)"},
    ]}}
    result = LastFmClient(FakeHttp(payload), "key").top_artists(country="nigeria")

    assert result == [
        {"name": "A", "mbid": None, "url": "https://www.last.fm/music/A"},
        {"name": "B", "mbid": MBID, "url": None},
    ]


def test_top_artists_handles_errors_and_bad_choices():
    client = LastFmClient(FakeHttp({"error": 6, "message": "no such country"}), "key")
    assert client.top_artists(country="nowhere") == []

    with pytest.raises(CollectorError):
        LastFmClient(FakeHttp({"error": 10, "message": "Invalid API key"}), "key").top_artists(country="nigeria")
    with pytest.raises(CollectorError):
        client.top_artists()
    with pytest.raises(CollectorError):
        client.top_artists(country="nigeria", tag="afrobeats")


def test_artist_info_reads_listeners_tags_and_ids():
    payload = {"artist": {
        "mbid": MBID,
        "url": "https://www.last.fm/music/A",
        "stats": {"listeners": "1234", "playcount": "99999"},
        "tags": {"tag": [{"name": "Afrobeats"}, {"name": "POP"}]},
    }}
    result = LastFmClient(FakeHttp(payload), "key").get_artist_info("A")

    assert result == {
        "listeners": 1234, "playcount": 99999, "mbid": MBID,
        "url": "https://www.last.fm/music/A", "tags": ["afrobeats", "pop"],
    }
    assert LastFmClient(FakeHttp({"error": 6}), "key").get_artist_info("Nobody") is None


# ---------- finding leads ----------

def test_artists_in_range_are_saved_as_new_leads(app):
    fake = FakeLastFm({1: [item("Fresh Act")]}, {"Fresh Act": info(12000, ["afrobeats", "pop"], MBID)})

    run = lastfm_leads.run_leads(fake, country="nigeria", pages=1)

    lead = db.session.scalar(sa.select(ScoutLead))
    assert run.status == "succeeded"
    assert run.items_created == 1
    assert (lead.name, lead.status, lead.listeners) == ("Fresh Act", "new", 12000)
    assert lead.tags == ["afrobeats", "pop"]
    assert lead.mbid == MBID
    assert lead.source == "Last.fm: country nigeria"


def test_artists_already_listed_are_skipped_without_a_lookup(app):
    artist_service.create_artist({"name": "Rema"})
    fake = FakeLastFm({1: [item("REMA")]}, {"REMA": info(5000)})

    run = lastfm_leads.run_leads(fake, country="nigeria", pages=1)

    assert fake.info_calls == []
    assert run.items_skipped == 1
    assert lead_names("new") == []


def test_a_second_run_does_not_look_up_known_leads_again(app):
    fake = FakeLastFm({1: [item("Fresh Act")]}, {"Fresh Act": info(5000)})

    lastfm_leads.run_leads(fake, country="nigeria", pages=1)
    lastfm_leads.run_leads(fake, country="nigeria", pages=1)

    assert fake.info_calls == ["Fresh Act"]
    assert db.session.scalar(sa.select(sa.func.count()).select_from(ScoutLead)) == 1


def test_stars_and_tiny_acts_are_filtered_out_and_not_rechecked(app):
    fake = FakeLastFm(
        {1: [item("Big Star"), item("Fresh Act"), item("Tiny Act")]},
        {"Big Star": info(900000), "Fresh Act": info(5000), "Tiny Act": info(100)},
    )

    lastfm_leads.run_leads(fake, country="nigeria", pages=1)
    lastfm_leads.run_leads(fake, country="nigeria", pages=1)

    assert lead_names("new") == ["Fresh Act"]
    assert lead_names("filtered") == ["Big Star", "Tiny Act"]
    assert len(fake.info_calls) == 3


def test_the_run_stops_at_an_empty_page(app):
    fake = FakeLastFm({1: [item("Fresh Act")]}, {"Fresh Act": info(5000)})

    lastfm_leads.run_leads(fake, country="nigeria", pages=5)

    assert fake.top_calls == [1, 2]


def test_the_run_can_start_deeper_in_the_chart(app):
    fake = FakeLastFm({3: [item("Fresh Act")]}, {"Fresh Act": info(5000)})

    lastfm_leads.run_leads(fake, country="nigeria", start_page=3, pages=1)

    assert fake.top_calls == [3]
    assert lead_names("new") == ["Fresh Act"]


def test_the_run_is_recorded(app):
    fake = FakeLastFm({1: [item("Fresh Act")]}, {"Fresh Act": info(5000)})

    lastfm_leads.run_leads(fake, tag="afrobeats", pages=1)

    run = db.session.scalar(sa.select(CollectionRun))
    assert run.job == "lastfm_leads"
    assert run.status == "succeeded"
    assert run.requests_made == 2
    assert db.session.scalar(sa.select(ScoutLead.source)) == "Last.fm: tag afrobeats"


def test_running_out_of_budget_ends_the_run_as_partial(app):
    class Limited(FakeLastFm):
        def get_artist_info(self, name):
            if self.info_calls:
                raise BudgetExceeded("used up")
            return super().get_artist_info(name)

    fake = Limited({1: [item("First Act"), item("Second Act")]}, {"First Act": info(5000), "Second Act": info(5000)})

    run = lastfm_leads.run_leads(fake, country="nigeria", pages=1)

    assert run.status == "partial"
    assert run.items_created == 1
    assert "budget" in run.error_summary.lower()


def test_unknown_artists_are_skipped(app):
    fake = FakeLastFm({1: [item("Ghost Act")]}, {})

    run = lastfm_leads.run_leads(fake, country="nigeria", pages=1)

    assert run.items_skipped == 1
    assert lead_names("new") == []


# ---------- deciding about a lead ----------

def test_adding_a_lead_creates_the_artist_with_matching_genres(app):
    genre_service.create_genre("Afrobeats")
    lead = make_lead(tags=["afrobeats", "some odd tag"])

    lead, artist = lead_service.add_lead(lead.id)

    assert lead.status == "added"
    assert lead.artist_id == artist.id
    assert artist.name == "Fresh Act"
    assert [genre.slug for genre in artist.genres] == ["afrobeats"]


def test_adding_a_lead_links_its_musicbrainz_id(app):
    lead = make_lead(mbid=MBID)

    _, artist = lead_service.add_lead(lead.id)

    link = db.session.scalar(sa.select(ArtistExternalId).where(ArtistExternalId.artist_id == artist.id))
    assert link.external_id == MBID


def test_adding_a_lead_fails_if_the_name_is_taken(app):
    lead = make_lead()
    artist_service.create_artist({"name": "Fresh Act"})

    with pytest.raises(ConflictError):
        lead_service.add_lead(lead.id)

    db.session.refresh(lead)
    assert lead.status == "new"


def test_a_lead_can_only_be_decided_once(app):
    lead = make_lead()
    lead_service.dismiss_lead(lead.id)

    with pytest.raises(ConflictError):
        lead_service.add_lead(lead.id)
    with pytest.raises(ConflictError):
        lead_service.dismiss_lead(lead.id)


def test_the_list_filters_by_status_and_puts_the_biggest_first(app):
    make_lead("Small Act", listeners=1000)
    make_lead("Bigger Act", listeners=9000)
    done = make_lead("Done Act")
    lead_service.dismiss_lead(done.id)

    rows, total = lead_service.list_leads("new", 1, 20)
    assert [lead.name for lead in rows] == ["Bigger Act", "Small Act"]
    assert total == 2
    rows, _ = lead_service.list_leads("dismissed", 1, 20)
    assert [lead.name for lead in rows] == ["Done Act"]


def test_the_list_refuses_unknown_statuses(app):
    with pytest.raises(ValidationError):
        lead_service.list_leads("filtered", 1, 20)


# ---------- through the API ----------

def test_members_cannot_open_the_leads(user_client):
    assert user_client.get("/api/v1/admin/leads").status_code == 403


def test_an_admin_sees_the_leads_biggest_first(app, admin_client):
    make_lead("Small Act", listeners=1000)
    make_lead("Bigger Act", listeners=9000)

    body = admin_client.get("/api/v1/admin/leads").get_json()

    assert [lead["name"] for lead in body["data"]] == ["Bigger Act", "Small Act"]
    assert body["meta"]["total"] == 2


def test_an_admin_can_add_a_lead_through_the_api(app, admin_client):
    lead = make_lead()

    response = admin_client.post(f"/api/v1/admin/leads/{lead.id}/add")

    assert response.status_code == 200
    data = response.get_json()["data"]
    assert data["status"] == "added"
    assert admin_client.get(f"/api/v1/artists/{data['artist_slug']}").status_code == 200


def test_an_admin_can_dismiss_a_lead_through_the_api(app, admin_client):
    lead = make_lead()
    url = f"/api/v1/admin/leads/{lead.id}/dismiss"

    assert admin_client.post(url).get_json()["data"]["status"] == "dismissed"
    assert admin_client.post(url).status_code == 409


# ---------- the page and the command ----------

def test_the_admin_shell_serves_the_leads_section(client):
    response = client.get("/admin/leads")

    assert response.status_code == 200
    assert "js/admin_leads.js" in response.get_data(as_text=True)


def test_the_leads_script_is_wired_up_and_safe():
    source = (JS / "admin_leads.js").read_text(encoding="utf-8")

    assert 'A.register("leads"' in source
    assert "/add" in source and "/dismiss" in source
    assert "innerHTML" not in source


def test_the_scouting_command_needs_an_api_key(app):
    app.config["LASTFM_API_KEY"] = ""

    result = app.test_cli_runner().invoke(args=["scout-lastfm"])

    assert result.exit_code != 0
    assert "LASTFM_API_KEY" in result.output


def test_the_scouting_command_refuses_a_country_and_a_tag_together(app):
    result = app.test_cli_runner().invoke(args=["scout-lastfm", "--country", "nigeria", "--tag", "afrobeats"])

    assert result.exit_code != 0
    assert "either" in result.output.lower()