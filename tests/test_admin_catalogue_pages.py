import pytest

PAGES = ["/admin/albums", "/admin/albums/1", "/admin/songs", "/admin/songs/1"]


@pytest.mark.parametrize("path", PAGES)
def test_page_serves_the_admin_shell(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert b"admin_hub.js" in response.data


@pytest.mark.parametrize("path", PAGES)
def test_page_is_not_cached(client, path):
    assert "no-store" in client.get(path).headers["Cache-Control"]


@pytest.mark.parametrize("path", PAGES)
def test_page_is_hidden_from_search_engines(client, path):
    assert b"noindex" in client.get(path).data


@pytest.mark.parametrize("path", ["/admin/albums/abc", "/admin/songs/abc"])
def test_non_numeric_ids_are_not_found(client, path):
    assert client.get(path).status_code == 404


def test_page_loads_the_new_scripts(client):
    body = client.get("/admin/songs").data
    for name in (b"admin_shared.js", b"admin_albums.js", b"admin_songs.js"):
        assert name in body


# ---------- the API calls the editors make ----------

def _artist(client, name):
    response = client.post("/api/v1/admin/artists", json={"name": name})
    assert response.status_code == 201, response.get_json()
    return response.get_json()["data"]["id"]


def _song(client, title, artists, **extra):
    return client.post("/api/v1/admin/songs", json={"title": title, "artists": artists, **extra})


def test_credits_keep_the_order_they_are_saved_in(admin_client):
    lead = _artist(admin_client, "Lead Act")
    guest = _artist(admin_client, "Guest Act")
    created = _song(
        admin_client, "Order Test",
        [{"artist_id": lead, "role": "primary"}, {"artist_id": guest, "role": "featured"}],
    )
    assert created.status_code == 201
    song = created.get_json()["data"]
    assert [a["name"] for a in song["artists"]] == ["Lead Act", "Guest Act"]

    patched = admin_client.patch(
        f"/api/v1/admin/songs/{song['id']}",
        json={"artists": [
            {"artist_id": guest, "role": "primary"},
            {"artist_id": lead, "role": "primary"},
        ]},
    )
    assert patched.status_code == 200
    names = [a["name"] for a in patched.get_json()["data"]["artists"]]
    assert names == ["Guest Act", "Lead Act"]


def test_a_song_needs_a_main_artist(admin_client):
    lead = _artist(admin_client, "Lead Act")
    guest = _artist(admin_client, "Guest Act")
    song = _song(admin_client, "Needs Main", [{"artist_id": lead, "role": "primary"}]).get_json()["data"]
    response = admin_client.patch(
        f"/api/v1/admin/songs/{song['id']}",
        json={"artists": [{"artist_id": guest, "role": "featured"}]},
    )
    assert response.status_code == 422


def test_two_songs_cannot_share_a_track_number(admin_client):
    artist = _artist(admin_client, "Track Act")
    album = admin_client.post(
        "/api/v1/admin/albums", json={"artist_id": artist, "title": "Debut"}
    ).get_json()["data"]
    credit = [{"artist_id": artist, "role": "primary"}]
    first = _song(admin_client, "One", credit, album_id=album["id"], track_number=1)
    assert first.status_code == 201
    second = _song(admin_client, "Two", credit, album_id=album["id"], track_number=1)
    assert second.status_code == 409


def test_taking_a_song_off_its_album_clears_the_track_number(admin_client):
    artist = _artist(admin_client, "Track Act")
    album = admin_client.post(
        "/api/v1/admin/albums", json={"artist_id": artist, "title": "Debut"}
    ).get_json()["data"]
    song = _song(
        admin_client, "One", [{"artist_id": artist, "role": "primary"}],
        album_id=album["id"], track_number=2,
    ).get_json()["data"]
    response = admin_client.patch(f"/api/v1/admin/songs/{song['id']}", json={"album_id": None})
    assert response.status_code == 200
    data = response.get_json()["data"]
    assert data["album"] is None
    assert data["track_number"] is None


def test_an_album_can_be_archived_and_restored(admin_client):
    artist = _artist(admin_client, "Archive Act")
    album = admin_client.post(
        "/api/v1/admin/albums", json={"artist_id": artist, "title": "Gone Soon"}
    ).get_json()["data"]
    archived = admin_client.post(f"/api/v1/admin/albums/{album['id']}/archive")
    assert archived.get_json()["data"]["archived_at"] is not None
    restored = admin_client.post(f"/api/v1/admin/albums/{album['id']}/restore")
    assert restored.get_json()["data"]["archived_at"] is None