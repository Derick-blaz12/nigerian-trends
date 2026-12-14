from pathlib import Path

import pytest

from app.errors import ValidationError
from app.extensions import db
from app.models.mixins import utcnow
from app.services import album_service, artist_service, directory_service, genre_service, song_service

JS = Path(__file__).resolve().parent.parent / "app" / "static" / "js"


def make_artist(name, photo=False, genres=None):
    fields = {"name": name}
    if genres:
        fields["genres"] = genres
    artist = artist_service.create_artist(fields)
    if photo:
        artist.image_url = f"/media/{artist.slug}.jpg"
        db.session.commit()
    return artist


def give_song(artist, title="A Song", role="primary"):
    return song_service.create_song(
        {"title": title, "artists": [{"artist_id": artist.id, "role": role}]}
    )


def give_album(artist, title="An EP"):
    return album_service.create_album({"artist_id": artist.id, "title": title, "album_type": "ep"})


def listed(**kwargs):
    items, _ = directory_service.list_artists(**kwargs)
    return [artist.name for artist in items]


# ---------- who counts as listed ----------

def test_an_artist_with_nothing_is_not_listed(app):
    make_artist("Empty Act")

    assert listed() == []


def test_a_photo_alone_is_enough(app):
    make_artist("Photo Act", photo=True)

    assert listed() == ["Photo Act"]


def test_a_live_song_as_primary_artist_is_enough(app):
    give_song(make_artist("Song Act"))

    assert listed() == ["Song Act"]


def test_a_featured_credit_alone_is_not_enough(app):
    lead = make_artist("Lead Act", photo=True)
    guest = make_artist("Guest Act")
    song_service.create_song(
        {
            "title": "Team Up",
            "artists": [
                {"artist_id": lead.id, "role": "primary"},
                {"artist_id": guest.id, "role": "featured"},
            ],
        }
    )

    assert listed() == ["Lead Act"]

def test_a_live_album_is_enough_but_an_archived_one_is_not(app):
    live = make_artist("Album Act")
    give_album(live)
    gone = make_artist("Archived Album Act")
    give_album(gone).archived_at = utcnow()
    db.session.commit()

    assert listed() == ["Album Act"]


def test_an_archived_song_does_not_count(app):
    artist = make_artist("Old Song Act")
    give_song(artist).archived_at = utcnow()
    db.session.commit()

    assert listed() == []


def test_archived_artists_are_never_listed(app):
    artist = make_artist("Hidden Act", photo=True)
    artist.archived_at = utcnow()
    db.session.commit()

    assert listed() == []


# ---------- searching, filtering and order ----------

def test_the_genre_filter_and_the_search_work_together(app):
    genre_service.create_genre("Afrobeats")
    make_artist("Alpha Beat", photo=True, genres=["afrobeats"])
    make_artist("Beta Beat", photo=True)
    make_artist("Alpha Pop", photo=True)

    assert listed(genre="afrobeats") == ["Alpha Beat"]
    assert listed(q="alpha") == ["Alpha Beat", "Alpha Pop"]
    assert listed(q="alpha", genre="afrobeats") == ["Alpha Beat"]


def test_names_that_start_with_the_search_come_first(app):
    make_artist("Big Ayo", photo=True)
    make_artist("Ayo Small", photo=True)

    assert listed(q="ayo") == ["Ayo Small", "Big Ayo"]


def test_artists_with_photos_come_first_then_a_to_z(app):
    make_artist("Zed Photo", photo=True)
    give_song(make_artist("Amy Song"))
    make_artist("Bo Photo", photo=True)

    assert listed() == ["Bo Photo", "Zed Photo", "Amy Song"]


def test_the_newest_sort_puts_the_last_added_first(app):
    make_artist("First Act", photo=True)
    make_artist("Second Act", photo=True)

    assert listed(sort="new") == ["Second Act", "First Act"]


def test_pages_and_totals_count_only_listed_artists(app):
    for number in range(3):
        make_artist(f"Act {number}", photo=True)
    make_artist("Empty Act")

    items, total = directory_service.list_artists(page=1, per_page=2)

    assert total == 3
    assert len(items) == 2


def test_bad_sorts_and_long_searches_are_refused(app):
    with pytest.raises(ValidationError):
        directory_service.list_artists(sort="random")
    with pytest.raises(ValidationError):
        directory_service.list_artists(q="x" * 300)


def test_genre_chips_only_show_genres_with_listed_artists(app):
    genre_service.create_genre("Afrobeats")
    genre_service.create_genre("Highlife")
    make_artist("Photo Act", photo=True, genres=["afrobeats"])
    make_artist("Empty Act", genres=["highlife"])

    assert directory_service.genre_counts() == [{"name": "Afrobeats", "slug": "afrobeats", "artists": 1}]


# ---------- through the API ----------

def test_the_directory_api_is_public_and_lists_only_listed_artists(app, client):
    make_artist("Photo Act", photo=True)
    make_artist("Empty Act")

    body = client.get("/api/v1/directory/artists").get_json()

    assert [artist["name"] for artist in body["data"]] == ["Photo Act"]
    assert body["meta"]["total"] == 1


def test_the_directory_api_refuses_a_bad_sort(client):
    assert client.get("/api/v1/directory/artists?sort=random").status_code == 422


def test_the_directory_genres_api_is_public(app, client):
    genre_service.create_genre("Afrobeats")
    make_artist("Photo Act", photo=True, genres=["afrobeats"])

    body = client.get("/api/v1/directory/genres").get_json()

    assert body["data"] == [{"name": "Afrobeats", "slug": "afrobeats", "artists": 1}]


# ---------- the pages use it ----------

def test_the_directory_page_script_uses_the_directory_endpoints():
    source = (JS / "artists.js").read_text(encoding="utf-8")

    assert '"/directory/artists?per_page="' in source
    assert "/directory/genres" in source
    assert "/discover/genres" not in source


def test_the_discover_page_script_uses_the_directory_for_artists():
    source = (JS / "discover.js").read_text(encoding="utf-8")

    assert "/directory/artists?sort=new&per_page=" in source
    assert "/discover/artists" not in source