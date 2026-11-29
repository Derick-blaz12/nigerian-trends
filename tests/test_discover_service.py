from datetime import timedelta

import pytest

from app.errors import ValidationError
from app.models.mixins import utcnow
from app.services import (
    album_service,
    artist_service,
    discover_service,
    genre_service,
    song_service,
)


def days_ago(n):
    return (utcnow().date() - timedelta(days=n)).isoformat()


def make_artist(name, **extra):
    return artist_service.create_artist({"name": name, **extra})


def make_song(title, artist, days=None, genres=None):
    data = {"title": title, "artists": [{"artist_id": artist.id, "role": "primary"}]}
    if days is not None:
        data["release_date"] = days_ago(days)
    if genres:
        data["genres"] = genres
    return song_service.create_song(data)


def add_album(artist, days, title="Debut EP"):
    return album_service.create_album(
        {"artist_id": artist.id, "title": title, "album_type": "ep", "release_date": days_ago(days)}
    )


def listing(genre=None, kind="all", when="new", page=1, per_page=20):
    items, total = discover_service.new_releases(genre, kind, when, page, per_page)
    return [(item["kind"], item["obj"].title) for item in items], total


# ---------- genre counts ----------

def test_genres_with_nothing_in_them_are_hidden(app):
    genre_service.create_genre("Afrobeats")
    genre_service.create_genre("Highlife")
    make_artist("Afro Act", genres=["afrobeats"])

    assert discover_service.genre_counts() == [
        {"name": "Afrobeats", "slug": "afrobeats", "artists": 1, "songs": 0}
    ]


def test_genre_counts_include_songs_through_their_artists_and_their_own_tags(app):
    for name in ("Afrobeats", "Highlife", "Amapiano"):
        genre_service.create_genre(name)
    afro, plain = make_artist("Afro Act", genres=["afrobeats"]), make_artist("Plain Act")
    make_song("Inherited", afro)
    make_song("Own And Inherited", afro, genres=["afrobeats"])
    make_song("Own Tag", plain, genres=["highlife"])

    assert discover_service.genre_counts() == [
        {"name": "Afrobeats", "slug": "afrobeats", "artists": 1, "songs": 2},
        {"name": "Highlife", "slug": "highlife", "artists": 0, "songs": 1},
    ]


def test_hidden_content_and_featured_credits_are_not_counted_in_genres(app):
    genre_service.create_genre("Afrobeats")
    afro = make_artist("Afro Act", genres=["afrobeats"])
    gone = make_artist("Gone Act", genres=["afrobeats"])
    artist_service.archive_artist(gone)
    song_service.archive_song(make_song("Archived", afro))
    plain = make_artist("Plain Act")
    song_service.create_song(
        {
            "title": "Featured Only",
            "artists": [
                {"artist_id": plain.id, "role": "primary"},
                {"artist_id": afro.id, "role": "featured"},
            ],
        }
    )

    assert discover_service.genre_counts() == [
        {"name": "Afrobeats", "slug": "afrobeats", "artists": 1, "songs": 0}
    ]


# ---------- new releases ----------

def test_new_releases_mix_songs_and_albums_newest_first(app):
    tems = make_artist("Tems")
    make_song("Old Song", tems, days=20)
    add_album(tems, 5, "Fresh EP")
    make_song("Mid Song", tems, days=10)

    assert listing() == (
        [("album", "Fresh EP"), ("song", "Mid Song"), ("song", "Old Song")],
        3,
    )


def test_the_kind_filter(app):
    tems = make_artist("Tems")
    make_song("Free Mind", tems, days=3)
    add_album(tems, 2)

    assert listing(kind="songs") == ([("song", "Free Mind")], 1)
    assert listing(kind="albums") == ([("album", "Debut EP")], 1)


def test_future_and_undated_releases_are_not_new(app):
    tems = make_artist("Tems")
    make_song("Future", tems, days=-5)
    make_song("Undated", tems)
    add_album(tems, -5, "Future EP")

    assert listing() == ([], 0)


def test_upcoming_releases_are_soonest_first(app):
    tems = make_artist("Tems")
    make_song("Later", tems, days=-10)
    make_song("Sooner", tems, days=-3)
    make_song("Already Out", tems, days=4)

    assert listing(when="upcoming") == ([("song", "Sooner"), ("song", "Later")], 2)


@pytest.mark.parametrize(
    "when, expected",
    [
        ("month", ["Recent"]),
        ("year", ["Recent", "Mid"]),
        ("new", ["Recent", "Mid", "Old"]),
    ],
)
def test_time_windows(app, when, expected):
    tems = make_artist("Tems")
    make_song("Recent", tems, days=10)
    make_song("Mid", tems, days=100)
    make_song("Old", tems, days=400)

    titles, total = listing(when=when)

    assert [title for _, title in titles] == expected
    assert total == len(expected)


def test_the_genre_filter_follows_song_tags_and_the_primary_artists_genres(app):
    genre_service.create_genre("Afrobeats")
    afro, plain = make_artist("Afro Act", genres=["afrobeats"]), make_artist("Plain Act")
    make_song("Inherited", afro, days=3)
    make_song("Own Tag", plain, days=4, genres=["afrobeats"])
    make_song("No Tag", plain, days=5)
    song_service.create_song(
        {
            "title": "Featured Only",
            "release_date": days_ago(6),
            "artists": [
                {"artist_id": plain.id, "role": "primary"},
                {"artist_id": afro.id, "role": "featured"},
            ],
        }
    )
    add_album(afro, 2, "Afro EP")
    add_album(plain, 2, "Plain EP")

    assert listing(genre="afrobeats") == (
        [("album", "Afro EP"), ("song", "Inherited"), ("song", "Own Tag")],
        3,
    )
    assert listing(genre="nope") == ([], 0)


def test_hidden_releases_never_appear(app):
    x = make_artist("X Act")
    make_song("X Song", x, days=2)
    add_album(x, 2, "X EP")
    artist_service.archive_artist(x)
    y = make_artist("Y Act")
    song_service.archive_song(make_song("Y Song", y, days=2))
    album_service.archive_album(add_album(y, 2, "Y EP"))

    assert listing() == ([], 0)


def test_releases_are_paginated_with_a_total(app):
    tems = make_artist("Tems")
    for n in range(1, 6):
        make_song(f"Song {n}", tems, days=n)

    titles, total = listing(page=2, per_page=2)

    assert [title for _, title in titles] == ["Song 3", "Song 4"]
    assert total == 5


def test_invalid_kinds_and_windows_are_rejected(app):
    with pytest.raises(ValidationError):
        discover_service.new_releases(None, "movies", "new", 1, 10)
    with pytest.raises(ValidationError):
        discover_service.new_releases(None, "all", "tomorrow", 1, 10)


# ---------- recently added artists ----------

def test_recent_artists_are_newest_first_and_can_be_filtered(app):
    genre_service.create_genre("Afrobeats")
    make_artist("Asake", genres=["afrobeats"])
    make_artist("Burna Boy")
    make_artist("Cuppy", genres=["afrobeats"])
    artist_service.archive_artist(make_artist("Gone Act"))

    everyone, total = discover_service.recent_artists(None, 1, 10)
    assert [a.name for a in everyone] == ["Cuppy", "Burna Boy", "Asake"]
    assert total == 3

    tagged, tagged_total = discover_service.recent_artists("afrobeats", 1, 10)
    assert [a.name for a in tagged] == ["Cuppy", "Asake"]
    assert tagged_total == 2

    second, _ = discover_service.recent_artists(None, 2, 1)
    assert [a.name for a in second] == ["Burna Boy"]