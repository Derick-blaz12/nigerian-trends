from pathlib import Path

import pytest
import sqlalchemy as sa

from app.collectors import sync, wikidata_leads
from app.collectors.http import CollectorError
from app.collectors.wikidata import ENDPOINT, WikidataClient
from app.extensions import db
from app.models import ArtistExternalId, CollectionRun, DataSource, ScoutLead
from app.services import artist_service, lead_service
from app.utils.catalogue import title_key

JS = Path(__file__).resolve().parent.parent / "app" / "static" / "js"
MBID = "5b11f4ce-a62d-471e-81fc-a69a8278c7da"


class FakeHttp:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []
        self.requests_made = 0

    def get_json(self, url, params=None, accept_client_errors=False):
        self.calls.append((url, params))
        self.requests_made += 1
        return self.payload


class FakeWikidata:
    def __init__(self, people=(), error=None):
        self.people = list(people)
        self.error = error
        self.requests_made = 0
        self.asked = []

    def nigerian_musicians(self, born_from=1985, born_to=2007, limit=1000):
        self.requests_made += 1
        self.asked.append((born_from, born_to, limit))
        if self.error:
            raise self.error
        return self.people


def row(qid, name, mbid=None, wiki=None, genres=None):
    data = {"p": {"value": f"http://www.wikidata.org/entity/{qid}"}, "pLabel": {"value": name}}
    if mbid is not None:
        data["mb"] = {"value": mbid}
    if wiki is not None:
        data["wiki"] = {"value": wiki}
    if genres is not None:
        data["genres"] = {"value": genres}
    return data


def person(name="Fresh Act", mbid=None, tags=(), qid="Q1"):
    return {
        "qid": qid, "name": name, "mbid": mbid,
        "url": f"https://www.wikidata.org/wiki/{qid}", "tags": list(tags),
    }


# ---------- the Wikidata client ----------

def test_the_query_asks_for_nigerian_musicians_in_the_given_years():
    http = FakeHttp({"results": {"bindings": []}})
    WikidataClient(http).nigerian_musicians(born_from=1985, born_to=2007, limit=500)

    url, params = http.calls[0]
    assert url == ENDPOINT
    assert params["format"] == "json"
    assert "wd:Q1033" in params["query"]
    assert "YEAR(?born) >= 1985" in params["query"]
    assert "YEAR(?born) <= 2007" in params["query"]
    assert "LIMIT 500" in params["query"]


def test_rows_become_people_with_links_and_genres():
    payload = {"results": {"bindings": [
        row("Q1", "Fresh Act", MBID.upper(), "https://en.wikipedia.org/wiki/Fresh_Act", "Afrobeats|Pop|afrobeats"),
        row("Q2", "Second Act", genres=""),
    ]}}

    people = WikidataClient(FakeHttp(payload)).nigerian_musicians()

    assert people == [
        {"qid": "Q1", "name": "Fresh Act", "mbid": MBID,
         "url": "https://en.wikipedia.org/wiki/Fresh_Act", "tags": ["afrobeats", "pop"]},
        {"qid": "Q2", "name": "Second Act", "mbid": None,
         "url": "https://www.wikidata.org/wiki/Q2", "tags": []},
    ]


def test_junk_rows_and_bad_ids_are_dropped():
    payload = {"results": {"bindings": [
        row("Q3", "Q3"),
        row("Q1", "Fresh Act"),
        row("Q1", "Fresh Act"),
        row("Q4", "Odd Act", "not-an-id"),
        "junk",
        {"pLabel": {"value": "No Entity"}},
    ]}}

    people = WikidataClient(FakeHttp(payload)).nigerian_musicians()

    assert [(p["qid"], p["mbid"]) for p in people] == [("Q1", None), ("Q4", None)]


def test_an_empty_or_odd_answer_is_handled():
    assert WikidataClient(FakeHttp(None)).nigerian_musicians() == []
    with pytest.raises(CollectorError):
        WikidataClient(FakeHttp({"unexpected": True})).nigerian_musicians()


# ---------- saving leads ----------

def test_new_people_are_saved_as_leads(app):
    fake = FakeWikidata([person("Fresh Act", MBID, ["afrobeats"])])

    run = wikidata_leads.run_wikidata_leads(fake)

    lead = db.session.scalar(sa.select(ScoutLead))
    assert run.status == "succeeded"
    assert run.items_created == 1
    assert (lead.name, lead.status, lead.mbid) == ("Fresh Act", "new", MBID)
    assert lead.tags == ["afrobeats"]
    assert lead.url == "https://www.wikidata.org/wiki/Q1"
    assert lead.source == "Wikidata: Nigerian musicians"
    assert lead.listeners is None


def test_the_birth_year_range_is_passed_on(app):
    fake = FakeWikidata([])

    wikidata_leads.run_wikidata_leads(fake, born_from=1990, born_to=2000, limit=50)

    assert fake.asked == [(1990, 2000, 50)]


def test_people_already_listed_are_skipped(app):
    artist_service.create_artist({"name": "Rema"})
    fake = FakeWikidata([person("REMA")])

    run = wikidata_leads.run_wikidata_leads(fake)

    assert run.items_skipped == 1
    assert db.session.scalar(sa.select(sa.func.count()).select_from(ScoutLead)) == 0


def test_people_whose_musicbrainz_id_is_already_linked_are_skipped(app):
    artist = artist_service.create_artist({"name": "Known Under Another Name"})
    source = sync.ensure_source()
    db.session.add(ArtistExternalId(artist_id=artist.id, data_source_id=source.id, external_id=MBID))
    db.session.commit()
    fake = FakeWikidata([person("Stage Name", MBID)])

    run = wikidata_leads.run_wikidata_leads(fake)

    assert run.items_skipped == 1
    assert db.session.scalar(sa.select(sa.func.count()).select_from(ScoutLead)) == 0


def test_a_second_run_does_not_duplicate_leads(app):
    fake = FakeWikidata([person("Fresh Act")])

    wikidata_leads.run_wikidata_leads(fake)
    second = wikidata_leads.run_wikidata_leads(fake)

    assert second.items_created == 0
    assert db.session.scalar(sa.select(sa.func.count()).select_from(ScoutLead)) == 1


def test_the_run_and_its_source_are_recorded(app):
    wikidata_leads.run_wikidata_leads(FakeWikidata([person()]))

    run = db.session.scalar(sa.select(CollectionRun))
    source = db.session.scalar(sa.select(DataSource).where(DataSource.name == "Wikidata"))
    assert run.job == "wikidata_leads"
    assert run.status == "succeeded"
    assert run.requests_made == 1
    assert source.allows_commercial_use is True


def test_a_wikidata_error_fails_the_run_cleanly(app):
    fake = FakeWikidata(error=CollectorError("Wikidata is busy"))

    run = wikidata_leads.run_wikidata_leads(fake)

    assert run.status == "failed"
    assert "busy" in run.error_summary


# ---------- leads without audience numbers ----------

def test_leads_without_numbers_come_after_ones_with_numbers(app):
    for name, listeners in (("No Numbers", None), ("Has Numbers", 100)):
        db.session.add(
            ScoutLead(
                name=name, name_key=title_key(name), source="x", status="new",
                listeners=listeners, tags=[],
            )
        )
    db.session.commit()

    rows, _ = lead_service.list_leads("new", 1, 20)

    assert [lead.name for lead in rows] == ["Has Numbers", "No Numbers"]


def test_the_leads_screen_copes_with_missing_numbers():
    source = (JS / "admin_leads.js").read_text(encoding="utf-8")

    assert 'typeof item.listeners === "number"' in source


# ---------- the command ----------

def test_the_wikidata_command_needs_a_contact(app):
    app.config["COLLECTOR_CONTACT"] = ""

    result = app.test_cli_runner().invoke(args=["scout-wikidata"])

    assert result.exit_code != 0
    assert "COLLECTOR_CONTACT" in result.output


def test_the_wikidata_command_checks_the_year_range(app):
    result = app.test_cli_runner().invoke(args=["scout-wikidata", "--born-from", "2005", "--born-to", "1990"])

    assert result.exit_code != 0
    assert "born-from" in result.output