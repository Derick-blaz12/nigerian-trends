from app.services import artist_service, song_service, update_service

BODY = "A long enough announcement body for publishing."


def test_pages_render_the_html_shell(app, client):
    tems = artist_service.create_artist({"name": "Tems"})
    song = song_service.create_song(
        {"title": "Free Mind", "artists": [{"artist_id": tems.id, "role": "primary"}]}
    )
    for path in ["/artists/tems", f"/songs/{song.id}", "/search"]:
        response = client.get(path)
        assert response.status_code == 200, path
        assert response.mimetype == "text/html"
        assert "default-src 'self'" in response.headers["Content-Security-Policy"]


def test_static_assets_are_served(client):
    assert client.get("/static/js/site.js").status_code == 200
    assert client.get("/static/css/site.css").status_code == 200


def test_news_and_dashboard_pages_render_the_html_shell(app, client):
    tems = artist_service.create_artist({"name": "Tems"})
    update = update_service.create_update({"artist_id": tems.id, "title": "Big news", "body": BODY})
    update_service.publish_update(update)
    for path in ["/news", f"/news/{update.id}", "/admin/editorial"]:
        response = client.get(path)
        assert response.status_code == 200, path
        assert response.mimetype == "text/html"
        assert "default-src 'self'" in response.headers["Content-Security-Policy"]


def test_dashboard_page_is_not_cached_or_indexed(client):
    response = client.get("/admin/editorial")
    assert response.headers["Cache-Control"] == "no-store"
    assert b"noindex" in response.data