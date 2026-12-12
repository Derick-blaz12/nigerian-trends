from pathlib import Path

from app.services import artist_service

JS = Path(__file__).resolve().parent.parent / "app" / "static" / "js"


def test_the_artists_page_is_public_and_loads_its_script(client):
    response = client.get("/artists")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert 'data-page="artists"' in html
    assert "js/artists.js" in html
    assert "noindex" not in html


def test_an_artist_page_still_opens_next_to_the_directory(app, client):
    artist = artist_service.create_artist({"name": "Directory Test Act"})

    assert client.get(f"/artists/{artist.slug}").status_code == 200


def test_the_directory_script_uses_the_public_endpoints():
    source = (JS / "artists.js").read_text(encoding="utf-8")

    assert '"/artists?per_page="' in source
    assert "/discover/genres" in source
    assert "q=" in source and "genre=" in source


def test_the_directory_search_does_not_reuse_the_header_search_style():
    source = (JS / "artists.js").read_text(encoding="utf-8")

    assert 'className: "filter-form"' in source
    assert 'className: "search"' not in source


def test_the_directory_script_never_writes_html_directly():
    source = (JS / "artists.js").read_text(encoding="utf-8")

    assert "innerHTML" not in source
    assert "document.write" not in source