from datetime import timedelta

import sqlalchemy as sa
from sqlalchemy.orm import selectinload

from app.errors import ValidationError
from app.extensions import db
from app.models import Album, Artist, Genre, Song, SongArtist, artist_genres, song_genres
from app.models.mixins import utcnow
from app.services import song_service

KINDS = ("all", "songs", "albums")
WHENS = ("new", "month", "year", "upcoming")


def _check(value, allowed, field):
    if value not in allowed:
        raise ValidationError(
            f"{field} is invalid.",
            details={field: "Must be one of: " + ", ".join(allowed) + "."},
        )


def _song_genre_clause(slug):
    """A song has a genre if it is tagged with it, or its primary artist is."""
    own = Song.genres.any(Genre.slug == slug)
    via_artist = Song.credits.any(
        sa.and_(
            SongArtist.role == "primary",
            SongArtist.artist.has(Artist.genres.any(Genre.slug == slug)),
        )
    )
    return sa.or_(own, via_artist)


def _album_genre_clause(slug):
    return Album.artist.has(Artist.genres.any(Genre.slug == slug))


def _public_album_clause():
    return sa.and_(Album.archived_at.is_(None), Album.artist.has(Artist.archived_at.is_(None)))


def genre_counts(session=None):
    """Genres that have something in them, with how many public artists and songs each has."""
    session = session or db.session
    artists = dict(
        session.execute(
            sa.select(artist_genres.c.genre_id, sa.func.count())
            .select_from(artist_genres)
            .join(Artist, Artist.id == artist_genres.c.artist_id)
            .where(Artist.archived_at.is_(None))
            .group_by(artist_genres.c.genre_id)
        ).all()
    )

    own = sa.select(
        song_genres.c.genre_id.label("genre_id"), song_genres.c.song_id.label("song_id")
    )
    inherited = (
        sa.select(artist_genres.c.genre_id.label("genre_id"), SongArtist.song_id.label("song_id"))
        .select_from(artist_genres)
        .join(SongArtist, SongArtist.artist_id == artist_genres.c.artist_id)
        .where(SongArtist.role == "primary")
    )
    pairs = sa.union(own, inherited).subquery()  # one row per genre and song, duplicates merged
    songs = dict(
        session.execute(
            sa.select(pairs.c.genre_id, sa.func.count())
            .select_from(pairs)
            .join(Song, Song.id == pairs.c.song_id)
            .where(song_service.public_clause())
            .group_by(pairs.c.genre_id)
        ).all()
    )

    items = []
    for genre in session.scalars(sa.select(Genre)):
        number_of_artists = artists.get(genre.id, 0)
        number_of_songs = songs.get(genre.id, 0)
        if number_of_artists or number_of_songs:
            items.append(
                {
                    "name": genre.name,
                    "slug": genre.slug,
                    "artists": number_of_artists,
                    "songs": number_of_songs,
                }
            )
    items.sort(key=lambda item: (-(item["artists"] + item["songs"]), item["name"].lower()))
    return items


def new_releases(genre, kind, when, page, per_page, session=None):
    """Songs and albums in one list. 'new' is everything already out, newest first;
    'upcoming' is announced releases, soonest first. Returns ([items], total)."""
    session = session or db.session
    _check(kind, KINDS, "kind")
    _check(when, WHENS, "when")
    genre = (genre or "").strip().lower()
    today = utcnow().date()

    def window(column):
        if when == "upcoming":
            return [column > today]
        conditions = [column <= today]
        if when == "month":
            conditions.append(column >= today - timedelta(days=30))
        elif when == "year":
            conditions.append(column >= today - timedelta(days=365))
        return conditions

    selects = []
    if kind in ("all", "songs"):
        song_select = sa.select(
            sa.literal_column("'song'").label("kind"),
            Song.id.label("item_id"),
            Song.release_date.label("released"),
        ).where(
            song_service.public_clause(),
            Song.release_date.is_not(None),
            *window(Song.release_date),
        )
        if genre:
            song_select = song_select.where(_song_genre_clause(genre))
        selects.append(song_select)
    if kind in ("all", "albums"):
        album_select = sa.select(
            sa.literal_column("'album'").label("kind"),
            Album.id.label("item_id"),
            Album.release_date.label("released"),
        ).where(
            _public_album_clause(),
            Album.release_date.is_not(None),
            *window(Album.release_date),
        )
        if genre:
            album_select = album_select.where(_album_genre_clause(genre))
        selects.append(album_select)

    combined = (selects[0] if len(selects) == 1 else sa.union_all(*selects)).subquery()
    order = combined.c.released.asc() if when == "upcoming" else combined.c.released.desc()
    total = session.scalar(sa.select(sa.func.count()).select_from(combined))
    rows = session.execute(
        sa.select(combined.c.kind, combined.c.item_id, combined.c.released)
        .order_by(order, combined.c.kind, combined.c.item_id.desc())
        .limit(per_page)
        .offset((page - 1) * per_page)
    ).all()

    song_ids = [item_id for kind_, item_id, _ in rows if kind_ == "song"]
    album_ids = [item_id for kind_, item_id, _ in rows if kind_ == "album"]
    songs_by_id = song_service.load_public_songs(song_ids, session=session)
    albums_by_id = {}
    if album_ids:
        albums_by_id = {
            album.id: album
            for album in session.scalars(
                sa.select(Album).where(Album.id.in_(album_ids)).options(selectinload(Album.artist))
            )
        }

    items = []
    for kind_, item_id, released in rows:
        obj = songs_by_id.get(item_id) if kind_ == "song" else albums_by_id.get(item_id)
        if obj is not None:
            items.append({"kind": kind_, "date": released, "obj": obj})
    return items, total


def recent_artists(genre, page, per_page, session=None):
    """Public artists, most recently added first. Returns ([artists], total)."""
    session = session or db.session
    genre = (genre or "").strip().lower()
    stmt = sa.select(Artist).where(Artist.archived_at.is_(None))
    if genre:
        stmt = stmt.where(Artist.genres.any(Genre.slug == genre))
    total = session.scalar(sa.select(sa.func.count()).select_from(stmt.subquery()))
    artists = session.scalars(
        stmt.options(selectinload(Artist.genres))
        .order_by(Artist.created_at.desc(), Artist.id.desc())
        .limit(per_page)
        .offset((page - 1) * per_page)
    ).all()
    return artists, total