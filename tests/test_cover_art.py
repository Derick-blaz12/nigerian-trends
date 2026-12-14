from datetime import timedelta
from pathlib import Path

import pytest
import requests
import sqlalchemy as sa

from app.collectors import covers, sync
from app.collectors.http import BudgetExceeded, CollectorError, PoliteClient
from app.collectors.runs import Counters
from app.extensions import db
from app.models import Album, ArtistExternalId, CollectionRun, DataSource
from app.models.mixins import utcnow
from app.services import artist_service
from app.storage import get_storage

JS = Path(__file__).resolve().parent.parent / "app" / "static" / "js"
ARTIST_MBID = "78a19169-ac75-4b8d-a1d2-3f2d2f1d3b00"
MBIDS = [f"5b11f4ce-a62d-471e-81fc-a69a8278c7{n:02d}" for n in range(10)]


class FakeResponse:
    def __init__(self, status, body=b"", headers=None):
        self.status_code = status
        self.content = body
        self.headers = headers or {}


class FakeSession:
    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def get(self, url, **kwargs):
        self.calls.append((url, kwargs))
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def polite(replies, **kwargs):
    session = FakeSession(replies)
    client = PoliteClient(
        "test", min_interval=0, session=session, sleep=lambda seconds: None,
        clock=lambda: 0, jitter=lambda: 0, **kwargs,
    )
    return client, session


class FakeHttp:
    requests_made = 0

    def __init__(self):
        self.urls = []

    def get_bytes(self, url, max_bytes=0):
        self.urls.append(url)
        return b"image"


class FakeCovers:
    def __init__(self, found=None):
        self.found = found or {}
        self.requests_made = 0
        self.asked = []

    def get_front_cover(self, mbid):
        self.requests_made += 1
        self.asked.append(mbid)
        return self.found.get(mbid)


class FakeMusicBrainz:
    requests_made = 0

    def __init__(self, groups):
        self.groups = groups

    def get_artist(self, mbid):
        return {"links": []}

    def browse_release_groups(self, mbid):
        return self.groups

    def browse_singles(self, mbid):
        return []


def make_album(title="Debut", mbid=MBIDS[0], artist=None, **extra):
    artist = artist or artist_service.create_artist({"name": f"Artist of {title}"})
    album = Album(artist_id=artist.id, title=title, album_type="album", musicbrainz_id=mbid, **extra)
    db.session.add(album)
    db.session.commit()
    return album


def link_artist(artist):
    source = sync.ensure_source()
    link = ArtistExternalId(artist_id=artist.id, data_source_id=source.id, external_id=ARTIST_MBID)
    db.session.add(link)
    db.session.commit()
    return link


def stored_file(app, url):
    return Path(app.config["UPLOAD_DIR"]) / url[len(app.config["MEDIA_URL"].rstrip("/")) + 1:]


# ---------- fetching a file ----------

def test_get_bytes_returns_the_body_and_asks_for_images():
    client, session = polite([FakeResponse(200, b"abc")])

    assert client.get_bytes("https://example.org/cover") == b"abc"
    assert "image" in session.calls[0][1]["headers"]["Accept"]


def test_get_bytes_returns_none_for_a_missing_file():
    client, _ = polite([FakeResponse(404)])

    assert client.get_bytes("https://example.org/cover") is None


def test_get_bytes_retries_a_busy_server_and_a_dropped_connection():
    client, _ = polite([FakeResponse(503), requests.ConnectionError(), FakeResponse(200, b"ok")])

    assert client.get_bytes("https://example.org/cover") == b"ok"
    assert client.requests_made == 3


def test_get_bytes_refuses_oversized_files_and_respects_the_budget():
    client, _ = polite([FakeResponse(200, b"x" * 11)])
    with pytest.raises(CollectorError):
        client.get_bytes("https://example.org/cover", max_bytes=10)

    limited, _ = polite([FakeResponse(200, b"a")], max_requests=0)
    with pytest.raises(BudgetExceeded):
        limited.get_bytes("https://example.org/cover")


def test_the_cover_client_asks_for_the_front_cover_and_checks_the_id():
    http = FakeHttp()
    client = covers.CoverArtClient(http)

    assert client.get_front_cover(MBIDS[0]) == b"image"
    assert http.urls == [f"https://coverartarchive.org/release-group/{MBIDS[0]}/front-500"]
    with pytest.raises(CollectorError):
        client.get_front_cover("not-an-id")


# ---------- keeping the release-group id when importing ----------

def test_imported_albums_keep_their_release_group_id(app):
    artist = artist_service.create_artist({"name": "Import Act"})
    link = link_artist(artist)
    group = {"mbid": MBIDS[1], "title": "Debut", "album_type": "album", "year": 2020, "release_date": None}

    sync._enrich_one(FakeMusicBrainz([group]), link.id, artist.id, ARTIST_MBID, Counters(), db.session)

    album = db.session.scalar(sa.select(Album).where(Album.artist_id == artist.id))
    assert album.musicbrainz_id == MBIDS[1]


def test_existing_albums_get_their_id_on_the_next_import(app):
    artist = artist_service.create_artist({"name": "Import Act"})
    link = link_artist(artist)
    album = make_album("Debut", mbid=None, artist=artist)
    group = {"mbid": MBIDS[1], "title": "Debut", "album_type": "album", "year": 2020, "release_date": None}

    sync._enrich_one(FakeMusicBrainz([group]), link.id, artist.id, ARTIST_MBID, Counters(), db.session)

    db.session.refresh(album)
    assert album.musicbrainz_id == MBIDS[1]
    assert db.session.scalar(sa.select(sa.func.count()).select_from(Album)) == 1


# ---------- the cover job ----------

def test_a_found_cover_is_stored_locally_and_credited(app, make_image):
    album = make_album()
    fake = FakeCovers({MBIDS[0]: make_image(size=(500, 500))})

    run = covers.run_covers(fake)

    db.session.refresh(album)
    assert run.status == "succeeded"
    assert run.items_created == 1
    assert album.cover_url.startswith(app.config["MEDIA_URL"])
    assert album.cover_source == "coverartarchive"
    assert album.cover_checked_at is not None
    assert stored_file(app, album.cover_url).read_bytes()[:2] == b"\xff\xd8"


def test_a_missing_cover_is_remembered_and_not_asked_for_again(app):
    album = make_album()
    fake = FakeCovers()

    covers.run_covers(fake)
    covers.run_covers(fake)

    db.session.refresh(album)
    assert album.cover_url is None
    assert album.cover_checked_at is not None
    assert fake.asked == [MBIDS[0]]


def test_missing_covers_are_asked_for_again_after_the_wait(app):
    make_album("Old Check", MBIDS[0], cover_checked_at=utcnow() - timedelta(days=40))
    make_album("Recent Check", MBIDS[1], cover_checked_at=utcnow() - timedelta(days=1))
    fake = FakeCovers()

    covers.run_covers(fake, retry_days=30)

    assert fake.asked == [MBIDS[0]]


def test_only_albums_that_need_a_cover_are_considered(app):
    make_album("Has Cover", MBIDS[0], cover_url="/media/x.jpg")
    make_album("Archived Album", MBIDS[1], archived_at=utcnow())
    hidden = artist_service.create_artist({"name": "Hidden Act"})
    hidden.archived_at = utcnow()
    db.session.commit()
    make_album("Hidden Artist Album", MBIDS[2], artist=hidden)
    make_album("No Id", None)
    make_album("Taken Down", MBIDS[3], cover_source="removed")
    make_album("Wanted", MBIDS[4])
    fake = FakeCovers({mbid: b"x" for mbid in MBIDS})

    covers.run_covers(fake)

    assert fake.asked == [MBIDS[4]]


def test_a_file_that_is_not_an_image_is_skipped_and_remembered(app):
    album = make_album()
    fake = FakeCovers({MBIDS[0]: b"definitely not an image"})

    run = covers.run_covers(fake)

    db.session.refresh(album)
    assert run.status == "succeeded"
    assert run.items_skipped == 1
    assert album.cover_url is None
    assert album.cover_checked_at is not None


def test_running_out_of_budget_ends_the_run_as_partial(app, make_image):
    make_album("First", MBIDS[0])
    make_album("Second", MBIDS[1])

    class Limited(FakeCovers):
        def get_front_cover(self, mbid):
            if self.asked:
                raise BudgetExceeded("used up")
            return super().get_front_cover(mbid)

    run = covers.run_covers(Limited({MBIDS[0]: make_image(size=(500, 500))}))

    assert run.status == "partial"
    assert run.items_created == 1
    assert "budget" in run.error_summary.lower()


def test_the_run_and_its_source_are_recorded(app):
    make_album()

    covers.run_covers(FakeCovers())

    run = db.session.scalar(sa.select(CollectionRun))
    source = db.session.scalar(sa.select(DataSource).where(DataSource.name == "Cover Art Archive"))
    assert run.job == "cover_art"
    assert run.status == "succeeded"
    assert source.allows_commercial_use is False


# ---------- showing the credit ----------

def test_the_album_api_says_where_the_cover_came_from(app, client):
    album = make_album(cover_url="/media/covers/x.jpg", cover_source="coverartarchive")

    body = client.get(f"/api/v1/albums/{album.id}").get_json()

    assert body["data"]["cover_source"] == "coverartarchive"


def test_the_album_page_credits_the_cover_source():
    source = (JS / "album.js").read_text(encoding="utf-8")

    assert "Cover Art Archive" in source


# ---------- the commands ----------

def test_the_cover_command_needs_a_contact(app):
    app.config["COLLECTOR_CONTACT"] = ""

    result = app.test_cli_runner().invoke(args=["collect-covers"])

    assert result.exit_code != 0
    assert "COLLECTOR_CONTACT" in result.output


def test_the_refresh_command_makes_every_link_due_again(app):
    link = link_artist(artist_service.create_artist({"name": "Linked Act"}))
    link.last_synced_at = utcnow()
    db.session.commit()

    result = app.test_cli_runner().invoke(args=["refresh-musicbrainz"])

    assert result.exit_code == 0
    assert "1 linked artist" in result.output
    db.session.refresh(link)
    assert link.last_synced_at is None


def test_removing_a_cover_deletes_it_and_it_is_never_fetched_again(app):
    url = get_storage().save("covers/test-removal.jpg", b"\xff\xd8 fake")
    album = make_album(cover_url=url, cover_source="coverartarchive")
    path = stored_file(app, url)
    assert path.exists()

    result = app.test_cli_runner().invoke(args=["remove-cover", "--album-id", str(album.id)])

    assert result.exit_code == 0
    db.session.refresh(album)
    assert album.cover_url is None
    assert album.cover_source == "removed"
    assert not path.exists()
    fake = FakeCovers({MBIDS[0]: b"x"})
    covers.run_covers(fake)
    assert fake.asked == []


def test_removing_a_cover_for_an_unknown_album_fails_clearly(app):
    result = app.test_cli_runner().invoke(args=["remove-cover", "--album-id", "99999"])

    assert result.exit_code != 0
    assert "No album" in result.output