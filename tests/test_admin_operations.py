from datetime import date, timedelta

import pytest

PAGES = ["/admin/moderation", "/admin/radar", "/admin/radar/1", "/admin/matches", "/admin/runs"]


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


def test_non_numeric_radar_id_is_not_found(client):
    assert client.get("/admin/radar/abc").status_code == 404


def test_page_loads_the_new_scripts(client):
    body = client.get("/admin/runs").data
    for name in (b"admin_moderation.js", b"admin_radar.js", b"admin_collection.js"):
        assert name in body


# ---------- the API calls these screens make ----------

def test_moderation_queue_starts_empty(admin_client):
    response = admin_client.get("/api/v1/admin/moderation/queue")
    assert response.status_code == 200
    assert response.get_json()["data"] == []


def test_match_candidates_default_to_pending(admin_client):
    response = admin_client.get("/api/v1/admin/match-candidates")
    assert response.status_code == 200
    assert response.get_json()["meta"]["total"] == 0


def test_match_status_must_be_known(admin_client):
    assert admin_client.get("/api/v1/admin/match-candidates?status=nope").status_code == 422


def test_collection_runs_start_empty(admin_client):
    response = admin_client.get("/api/v1/admin/collection-runs")
    assert response.status_code == 200
    assert response.get_json()["data"] == []


def test_radar_entry_can_be_set_listed_and_cleared(admin_client):
    created = admin_client.post("/api/v1/admin/artists", json={"name": "Pick Act"})
    artist_id = created.get_json()["data"]["id"]

    saved = admin_client.put(
        f"/api/v1/admin/radar/entries/{artist_id}",
        json={"status": "pick", "note": "One to watch"},
    )
    assert saved.status_code == 200

    listed = admin_client.get("/api/v1/admin/radar/entries?status=pick").get_json()
    assert [e["artist"]["id"] for e in listed["data"]] == [artist_id]

    assert admin_client.delete(f"/api/v1/admin/radar/entries/{artist_id}").status_code == 200
    assert admin_client.delete(f"/api/v1/admin/radar/entries/{artist_id}").status_code == 404


def test_only_picks_can_have_an_end_date(admin_client):
    artist_id = admin_client.post("/api/v1/admin/artists", json={"name": "Excluded Act"}).get_json()["data"]["id"]
    later = (date.today() + timedelta(days=30)).isoformat()
    response = admin_client.put(
        f"/api/v1/admin/radar/entries/{artist_id}",
        json={"status": "excluded", "expires_on": later},
    )
    assert response.status_code == 422


def test_members_cannot_read_the_moderation_queue(user_client):
    assert user_client.get("/api/v1/admin/moderation/queue").status_code == 403