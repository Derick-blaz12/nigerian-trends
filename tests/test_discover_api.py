from datetime import timedelta

import pytest

from app.extensions import db
from app.models.mixins import utcnow
from app.services import (
    album_service,
    artist_service,
    genre_service,
    song_service,
)


def days_ago(n):
    return (utcnow().date() - timedelta(days=n)).isoformat()


def make_artist(name, **extra):
    return artist_service.create_artist({"name": name, **extra})


def make_song(title, artist, days):
    return song_service.create_song(
        {
            "title": title,
            "release_date": days_ago(days),
            "artists": [{"artist_id": artist.id, "role": "primary"}],
        }
    )


def add_album(artist, days, title="Debut EP"):
    return album_service.create_album(
        {"artist_id": artist.id, "title": title, "album_type": "ep", "release_date": days_ago(days)}
    )


def run(app, *args):
    return app.test_cli_runner().invoke(args=list(args))


def test_the_discover_genres_endpoint(app, client):
    genre_service.create_genre("Afrobeats")
    make_artist("Afro Act", genres=["afrobeats"])

    response = client.get("/api/v1/discover/genres")

    assert response.status_code == 200
    assert response.get_json()["data"] == [
        {"name": "Afrobeats", "slug": "afrobeats", "artists": 1, "songs": 0}
    ]
    assert response.headers["Cache-Control"] == "public, max-age=300"


def test_the_discover_releases_endpoint_shape(app, client):
    tems = make_artist("Tems")
    song = make_song("Free Mind", tems, days=10)
    album = add_album(tems, 5)

    response = client.get("/api/v1/discover/releases")
    body = response.get_json()

    assert response.status_code == 200
    assert response.headers["Cache-Control"] == "public, max-age=300"
    assert body["meta"] == {"page": 1, "per_page": 20, "total": 2}
    first, second = body["data"]
    assert (first["kind"], first["date"]) == ("album", days_ago(5))
    assert first["item"]["id"] == album.id
    assert first["item"]["artist"]["slug"] == "tems"
    assert (second["kind"], second["date"]) == ("song", days_ago(10))
    assert second["item"]["id"] == song.id
    assert second["item"]["artists"][0]["name"] == "Tems"


def test_the_discover_filters(app, client):
    genre_service.create_genre("Afrobeats")
    afro, plain = make_artist("Afro Act", genres=["afrobeats"]), make_artist("Plain Act")
    make_song("Afro Song", afro, days=3)
    make_song("Plain Song", plain, days=4)
    make_song("Soon", afro, days=-5)
    add_album(afro, 2, "Afro EP")

    def titles(query):
        body = client.get("/api/v1/discover/releases" + query).get_json()
        return [entry["item"]["title"] for entry in body["data"]]

    assert titles("") == ["Afro EP", "Afro Song", "Plain Song"]
    assert titles("?genre=afrobeats") == ["Afro EP", "Afro Song"]
    assert titles("?kind=songs") == ["Afro Song", "Plain Song"]
    assert titles("?kind=albums&genre=afrobeats") == ["Afro EP"]
    assert titles("?when=upcoming") == ["Soon"]
    assert titles("?genre=nope") == []


@pytest.mark.parametrize(
    "query", ["?kind=movies", "?when=tomorrow", "?per_page=0", "?page=abc"]
)
def test_discover_parameters_are_validated(client, query):
    response = client.get("/api/v1/discover/releases" + query)
    assert response.status_code == 422
    assert response.get_json()["error"]["code"] == "validation_error"


def test_the_discover_artists_endpoint(app, client):
    genre_service.create_genre("Afrobeats")
    make_artist("Asake", genres=["afrobeats"])
    make_artist("Burna Boy")

    response = client.get("/api/v1/discover/artists")
    body = response.get_json()

    assert response.headers["Cache-Control"] == "public, max-age=300"
    assert [a["slug"] for a in body["data"]] == ["burna-boy", "asake"]
    assert body["meta"]["total"] == 2
    assert body["data"][1]["genres"] == [{"name": "Afrobeats", "slug": "afrobeats"}]

    filtered = client.get("/api/v1/discover/artists?genre=afrobeats").get_json()
    assert [a["slug"] for a in filtered["data"]] == ["asake"]


def test_the_discover_page_and_its_link_in_the_header(app, client):
    response = client.get("/discover")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert response.mimetype == "text/html"
    assert 'data-page="discover"' in html
    assert "/static/js/discover.js" in html
    assert 'href="/discover"' in html
    assert ">Discover</a>" in html
    assert f'<link rel="canonical" href="{app.config["SITE_URL"]}/discover">' in html
    assert "noindex" not in html
    assert client.get("/static/js/discover.js").status_code == 200


def test_the_tag_command_sets_genres(app):
    genre_service.create_genre("Afrobeats")
    genre_service.create_genre("Highlife")
    make_artist("Tems")

    result = run(app, "tag-artist", "--slug", "tems", "--genres", "afrobeats, highlife")

    assert result.exit_code == 0, result.output
    assert "Tems now has: Afrobeats, Highlife." in result.output
    db.session.expire_all()
    artist = artist_service.get_artist_by_slug("tems")
    assert sorted(g.slug for g in artist.genres) == ["afrobeats", "highlife"]

    cleared = run(app, "tag-artist", "--slug", "tems", "--genres", "")
    assert cleared.exit_code == 0, cleared.output
    assert "no genres" in cleared.output


def test_the_tag_command_rejects_unknown_genres_and_artists(app):
    make_artist("Tems")

    bad_genre = run(app, "tag-artist", "--slug", "tems", "--genres", "no-such-genre")
    assert bad_genre.exit_code != 0
    assert "Unknown genres" in bad_genre.output

    bad_artist = run(app, "tag-artist", "--slug", "nobody", "--genres", "afrobeats")
    assert bad_artist.exit_code != 0
    assert "not found" in bad_artist.output