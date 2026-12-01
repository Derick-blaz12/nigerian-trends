import pytest
from flask import g

from app import create_app
from app.extensions import db
from app.services import album_service, artist_service, auth_service, comment_service, song_service

PASSWORD = "correct-horse-battery"
NEW_PASSWORD = "another-long-passphrase-9"
HTML = {"Accept": "text/html"}


def make_user(number):
    return auth_service.register_user(f"fan{number}@example.com", f"fan_{number}", PASSWORD)


def login(client, identifier, password):
    return client.post(
        "/api/v1/auth/login", json={"identifier": identifier, "password": password}
    )


def login_as(app, number):
    user = make_user(number)
    client = app.test_client()
    assert login(client, f"fan_{number}", PASSWORD).status_code == 200
    return client, user


def make_song(title="Free Mind"):
    artist = artist_service.create_artist({"name": f"Artist for {title}"})
    return song_service.create_song(
        {"title": title, "artists": [{"artist_id": artist.id, "role": "primary"}]}
    )


@pytest.fixture
def limited_app(tmp_path):
    app = create_app(
        "testing", {"RATELIMIT_ENABLED": True, "UPLOAD_DIR": str(tmp_path / "uploads")}
    )
    uri = app.config["SQLALCHEMY_DATABASE_URI"] or ""
    assert uri.endswith("_test"), "Refusing to run tests against a non-test database"

    @app.before_request
    def reset_login_cache():
        g.pop("_login_user", None)

    with app.app_context():
        db.create_all()
        yield app
        db.session.remove()
        db.drop_all()


def test_account_routes_require_login(client):
    assert client.post("/api/v1/me/password", json={}).status_code == 401
    assert client.post("/api/v1/me/delete-account", json={}).status_code == 401


def test_changing_the_password_signs_other_devices_out(app):
    phone, _ = login_as(app, 1)
    laptop = app.test_client()
    assert login(laptop, "fan_1", PASSWORD).status_code == 200
    assert laptop.get("/api/v1/auth/me").status_code == 200

    response = phone.post(
        "/api/v1/me/password",
        json={"current_password": PASSWORD, "new_password": NEW_PASSWORD},
    )

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "no-store"
    assert phone.get("/api/v1/auth/me").status_code == 200   # this device stays signed in
    assert laptop.get("/api/v1/auth/me").status_code == 401  # every other device is signed out
    assert login(app.test_client(), "fan_1", PASSWORD).status_code == 401
    assert login(app.test_client(), "fan_1", NEW_PASSWORD).status_code == 200


@pytest.mark.parametrize(
    "payload, field",
    [
        ({}, "current_password"),
        ({"current_password": PASSWORD}, "new_password"),
        ({"current_password": "wrong-password-1", "new_password": NEW_PASSWORD}, "current_password"),
        ({"current_password": PASSWORD, "new_password": "short"}, "new_password"),
        ({"current_password": PASSWORD, "new_password": PASSWORD}, "new_password"),
        ({"current_password": PASSWORD, "new_password": NEW_PASSWORD, "extra": 1}, "extra"),
    ],
)
def test_password_change_validation(app, payload, field):
    fan, _ = login_as(app, 1)

    response = fan.post("/api/v1/me/password", json=payload)

    assert response.status_code == 422
    assert field in response.get_json()["error"]["details"]
    assert login(app.test_client(), "fan_1", PASSWORD).status_code == 200  # nothing changed


def test_password_attempts_are_rate_limited(limited_app):
    fan, _ = login_as(limited_app, 1)
    payload = {"current_password": "wrong-password-1", "new_password": NEW_PASSWORD}

    statuses = [fan.post("/api/v1/me/password", json=payload).status_code for _ in range(6)]

    assert statuses == [422] * 5 + [429]


def test_deleting_an_account_through_the_api(app, client):
    fan, _ = login_as(app, 1)
    song = make_song()
    fan.post(f"/api/v1/songs/{song.id}/comments", json={"body": "Remember me"})
    url = "/api/v1/me/delete-account"

    assert fan.post(url, json={"password": "wrong-password-1"}).status_code == 422
    assert fan.post(url, json={}).status_code == 422
    assert fan.post(url, json={"password": PASSWORD, "extra": 1}).status_code == 422
    assert fan.get("/api/v1/auth/me").status_code == 200  # still here after the failed attempts

    deleted = fan.post(url, json={"password": PASSWORD})

    assert deleted.status_code == 200
    assert fan.get("/api/v1/auth/session").get_json() == {"data": None}
    assert login(app.test_client(), "fan_1", PASSWORD).status_code == 401
    assert client.get("/api/v1/users/fan_1").status_code == 404
    assert client.get(f"/api/v1/songs/{song.id}/comments").get_json()["data"] == []


def test_the_only_administrator_cannot_delete_their_account_through_the_api(admin_client):
    response = admin_client.post("/api/v1/me/delete-account", json={"password": PASSWORD})

    assert response.status_code == 409
    assert response.get_json()["error"]["code"] == "last_admin"


def test_old_style_and_tampered_sign_in_cookies_are_rejected(app):
    user = make_user(1)
    client = app.test_client()

    with client.session_transaction() as sess:
        sess["_user_id"] = str(user.id)
    assert client.get("/api/v1/auth/me").status_code == 401

    with client.session_transaction() as sess:
        sess["_user_id"] = f"{user.id}:{'0' * 20}"
    assert client.get("/api/v1/auth/me").status_code == 401

    with client.session_transaction() as sess:
        sess["_user_id"] = user.get_id()
    assert client.get("/api/v1/auth/me").status_code == 200


def test_public_profile_endpoints(app, client):
    fan, song = make_user(1), make_song("Free Mind")
    comment_service.create_comment(fan, song.id, {"body": "Love this"})

    profile = client.get("/api/v1/users/FAN_1")
    data = profile.get_json()["data"]

    assert profile.status_code == 200
    assert set(data) == {"username", "joined_at", "comments"}
    assert data["username"] == "fan_1" and data["comments"] == 1
    assert "email" not in profile.get_data(as_text=True)

    body = client.get("/api/v1/users/fan_1/comments").get_json()
    assert body["meta"] == {"page": 1, "per_page": 20, "total": 1}
    (item,) = body["data"]
    assert set(item) == {"id", "body", "created_at", "edited_at", "song"}
    assert item["body"] == "Love this"
    assert item["song"] == {"id": song.id, "title": "Free Mind"}
    assert client.get("/api/v1/users/nobody").status_code == 404
    assert client.get("/api/v1/users/nobody/comments").status_code == 404


def test_profile_and_account_pages(app, client):
    make_user(1)

    profile = client.get("/u/fan_1")
    html = profile.get_data(as_text=True)
    assert profile.status_code == 200
    assert 'data-page="profile"' in html and "/static/js/account.js" in html
    assert '<meta name="robots" content="noindex, nofollow">' in html
    assert "<title>@fan_1 | Nigerian Trends</title>" in html
    assert client.get("/u/nobody", headers=HTML).status_code == 404

    account = client.get("/account")
    assert account.status_code == 200
    assert b'data-page="account"' in account.data and b"noindex" in account.data
    assert client.get("/static/js/account.js").status_code == 200


def test_the_album_page(app, client):
    site = app.config["SITE_URL"]
    tems = artist_service.create_artist({"name": "Tems"})
    tems.image_url = "/media/artists/1-abc.jpg"
    db.session.commit()
    album = album_service.create_album(
        {"artist_id": tems.id, "title": "Born in the Wild", "album_type": "album"}
    )
    ep = album_service.create_album(
        {"artist_id": tems.id, "title": "Short One", "album_type": "ep"}
    )

    html = client.get(f"/albums/{album.id}").get_data(as_text=True)

    assert "<title>Born in the Wild - Tems | Nigerian Trends</title>" in html
    assert 'data-page="album"' in html and "/static/js/album.js" in html
    assert '<meta property="og:type" content="music.album">' in html
    assert "Album by Tems." in html
    assert f'<meta property="og:image" content="{site}/media/artists/1-abc.jpg">' in html
    assert "EP by Tems." in client.get(f"/albums/{ep.id}").get_data(as_text=True)
    assert client.get("/static/js/album.js").status_code == 200


def test_hidden_and_unknown_albums_are_404(app, client):
    tems = artist_service.create_artist({"name": "Tems"})
    archived = album_service.create_album({"artist_id": tems.id, "title": "Old Tape"})
    album_service.archive_album(archived)
    gone = artist_service.create_artist({"name": "Gone Act"})
    orphan = album_service.create_album({"artist_id": gone.id, "title": "Lost EP"})
    artist_service.archive_artist(gone)

    for album_id in (archived.id, orphan.id, 999999):
        assert client.get(f"/albums/{album_id}", headers=HTML).status_code == 404