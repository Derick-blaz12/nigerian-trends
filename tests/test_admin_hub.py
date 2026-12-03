import pytest
import sqlalchemy as sa

from app.collectors import sync
from app.extensions import db
from app.models import MatchCandidate, User
from app.services import (
    account_service,
    album_service,
    artist_service,
    auth_service,
    comment_service,
    genre_service,
    moderation_service,
    song_service,
    update_service,
)
from tests.collector_fakes import MBID_A, MBID_B

PASSWORD = "correct-horse-battery"
BODY = "A long enough announcement body for publishing."
HTML = {"Accept": "text/html"}
OVERVIEW = "/api/v1/admin/overview"
GENRES = "/api/v1/admin/genres"


def make_user(number):
    return auth_service.register_user(f"fan{number}@example.com", f"fan_{number}", PASSWORD)


def the_admin():
    return db.session.scalar(sa.select(User).where(User.username == "boss_user"))


def make_song(title, artist):
    return song_service.create_song(
        {"title": title, "artists": [{"artist_id": artist.id, "role": "primary"}]}
    )


def overview(admin_client):
    response = admin_client.get(OVERVIEW)
    assert response.status_code == 200
    return response.get_json()["data"]


def test_hub_api_routes_require_an_admin(app, client, user_client):
    for method, url in [("get", OVERVIEW), ("post", GENRES)]:
        assert getattr(client, method)(url, json={}).status_code == 401, (method, url)
        assert getattr(user_client, method)(url, json={}).status_code == 403, (method, url)


def test_the_overview_counts_the_catalogue_and_what_needs_attention(app, admin_client):
    tems = artist_service.create_artist({"name": "Tems"})
    gone = artist_service.create_artist({"name": "Gone Act"})
    artist_service.archive_artist(gone)
    album_service.create_album({"artist_id": tems.id, "title": "Live One"})
    old_album = album_service.create_album({"artist_id": tems.id, "title": "Old Tape"})
    album_service.archive_album(old_album)
    live_song = make_song("Free Mind", tems)
    song_service.archive_song(make_song("Old Song", tems))
    for name in ("Afrobeats", "Highlife", "Amapiano"):
        genre_service.create_genre(name)
    published = update_service.create_update(
        {"artist_id": tems.id, "title": "Big news", "body": BODY}
    )
    update_service.publish_update(published)
    update_service.create_update({"artist_id": tems.id, "title": "Still a draft"})
    author, reporter, muted = make_user(1), make_user(2), make_user(3)
    moderation_service.mute_user(the_admin(), muted.id, 5)
    comment = comment_service.create_comment(author, live_song.id, {"body": "Borderline"})
    moderation_service.report_comment(reporter, comment.id, "abuse")
    source = sync.ensure_source()
    db.session.add(
        MatchCandidate(
            artist_id=tems.id, data_source_id=source.id, external_id=MBID_A, status="pending"
        )
    )
    db.session.commit()

    response = admin_client.get(OVERVIEW)

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert response.get_json()["data"] == {
        "artists": {"active": 1, "archived": 1},
        "albums": {"active": 1, "archived": 1},
        "songs": {"active": 1, "archived": 1},
        "genres": 3,
        "updates": {"draft": 1, "published": 1, "archived": 0},
        "users": {"active": 4, "muted": 1},
        "needs_attention": {"reported_comments": 1, "pending_matches": 1, "draft_updates": 1},
    }


def test_the_overview_of_a_quiet_site(app, admin_client):
    assert overview(admin_client) == {
        "artists": {"active": 0, "archived": 0},
        "albums": {"active": 0, "archived": 0},
        "songs": {"active": 0, "archived": 0},
        "genres": 0,
        "updates": {"draft": 0, "published": 0, "archived": 0},
        "users": {"active": 1, "muted": 0},
        "needs_attention": {"reported_comments": 0, "pending_matches": 0, "draft_updates": 0},
    }


def test_resolved_reports_and_settled_matches_do_not_need_attention(app, admin_client):
    tems = artist_service.create_artist({"name": "Tems"})
    song = make_song("Free Mind", tems)
    author, reporter = make_user(1), make_user(2)
    comment = comment_service.create_comment(author, song.id, {"body": "Borderline"})
    moderation_service.report_comment(reporter, comment.id, "abuse")
    assert overview(admin_client)["needs_attention"]["reported_comments"] == 1

    moderation_service.dismiss_reports(the_admin(), comment.id)
    source = sync.ensure_source()
    for external_id, status in ((MBID_A, "confirmed"), (MBID_B, "rejected"), (None, "no_match")):
        db.session.add(
            MatchCandidate(
                artist_id=tems.id, data_source_id=source.id,
                external_id=external_id, status=status,
            )
        )
    db.session.commit()

    assert overview(admin_client)["needs_attention"] == {
        "reported_comments": 0, "pending_matches": 0, "draft_updates": 0,
    }


def test_deleted_accounts_are_not_counted_as_users(app, admin_client):
    fan = make_user(1)
    assert overview(admin_client)["users"] == {"active": 2, "muted": 0}

    account_service.delete_account(fan, PASSWORD)

    assert overview(admin_client)["users"] == {"active": 1, "muted": 0}


def test_an_admin_can_create_a_genre(app, admin_client, client):
    response = admin_client.post(GENRES, json={"name": "  Gqom "})

    assert response.status_code == 201
    data = response.get_json()["data"]
    assert (data["name"], data["slug"]) == ("Gqom", "gqom")
    listed = client.get("/api/v1/genres").get_json()["data"]
    assert [genre["slug"] for genre in listed] == ["gqom"]


@pytest.mark.parametrize(
    "payload, field",
    [
        ({}, "name"),
        ({"name": "a"}, "name"),
        ({"name": "***"}, "name"),
        ({"name": "Pop", "extra": 1}, "extra"),
    ],
)
def test_genre_validation(admin_client, payload, field):
    response = admin_client.post(GENRES, json=payload)
    assert response.status_code == 422
    assert field in response.get_json()["error"]["details"]


def test_a_duplicate_genre_is_a_conflict(app, admin_client):
    genre_service.create_genre("Afrobeats")

    response = admin_client.post(GENRES, json={"name": "afrobeats"})

    assert response.status_code == 409
    assert response.get_json()["error"]["code"] == "conflict"


@pytest.mark.parametrize("path", ["/admin", "/admin/artists", "/admin/artists/1"])
def test_the_hub_pages_render_the_private_shell(client, path):
    response = client.get(path)
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert response.mimetype == "text/html"
    assert response.headers["Cache-Control"] == "no-store"
    assert 'data-page="admin"' in html
    assert '<meta name="robots" content="noindex, nofollow">' in html
    assert "/static/js/admin_hub.js" in html and "/static/js/admin_artists.js" in html


def test_unknown_admin_paths_are_404(client):
    for path in ("/admin/nope", "/admin/artists/abc"):
        assert client.get(path, headers=HTML).status_code == 404, path


def test_the_hub_scripts_are_served(client):
    for name in ("admin_hub.js", "admin_artists.js"):
        assert client.get(f"/static/js/{name}").status_code == 200, name