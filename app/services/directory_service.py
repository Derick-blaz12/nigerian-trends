import sqlalchemy as sa
from sqlalchemy.orm import selectinload

from app.errors import ValidationError
from app.extensions import db
from app.models import Album, Artist, Genre, Song, SongArtist, artist_genres
from app.services.artist_service import MAX_SEARCH_LENGTH, _escape_like

SORTS = ("name", "new")


def listed_clause():
    """An artist is worth showing publicly when they have a photo, a live album or EP, or a live song."""
    has_album = (
        sa.select(Album.id)
        .where(Album.artist_id == Artist.id, Album.archived_at.is_(None))
        .exists()
    )
    has_song = (
        sa.select(SongArtist.artist_id)
        .join(Song, Song.id == SongArtist.song_id)
        .where(
            SongArtist.artist_id == Artist.id,
            SongArtist.role == "primary",
            Song.archived_at.is_(None),
        )
        .exists()
    )
    return sa.or_(Artist.image_url.is_not(None), has_album, has_song)


def list_artists(q=None, genre=None, sort="name", page=1, per_page=24, session=None):
    """Public artists that have something to show. Returns ([artists], total)."""
    session = session or db.session
    if sort not in SORTS:
        raise ValidationError(
            "sort is invalid.", details={"sort": "Must be one of: " + ", ".join(SORTS) + "."}
        )
    q = (q or "").strip()
    if len(q) > MAX_SEARCH_LENGTH:
        raise ValidationError(
            "q is invalid.", details={"q": f"Must be at most {MAX_SEARCH_LENGTH} characters."}
        )
    genre = (genre or "").strip().lower()

    stmt = sa.select(Artist).where(Artist.archived_at.is_(None), listed_clause())
    if genre:
        stmt = stmt.where(Artist.genres.any(Genre.slug == genre))

    if sort == "new":
        order = [Artist.created_at.desc(), Artist.id.desc()]
    else:  # artists with a photo come first, then A to Z
        order = [sa.case((Artist.image_url.is_(None), 1), else_=0), sa.func.lower(Artist.name), Artist.id]
    if q:
        escaped = _escape_like(q)
        stmt = stmt.where(Artist.name.ilike(f"%{escaped}%", escape="\\"))
        starts_with = sa.case((Artist.name.ilike(f"{escaped}%", escape="\\"), 0), else_=1)
        order = [starts_with, *order]

    total = session.scalar(sa.select(sa.func.count()).select_from(stmt.subquery()))
    items = session.scalars(
        stmt.options(selectinload(Artist.genres))
        .order_by(*order)
        .limit(per_page)
        .offset((page - 1) * per_page)
    ).all()
    return items, total


def genre_counts(session=None):
    """Genres that have at least one listed artist, with how many."""
    session = session or db.session
    rows = session.execute(
        sa.select(Genre.name, Genre.slug, sa.func.count(Artist.id))
        .join(artist_genres, artist_genres.c.genre_id == Genre.id)
        .join(Artist, Artist.id == artist_genres.c.artist_id)
        .where(Artist.archived_at.is_(None), listed_clause())
        .group_by(Genre.id, Genre.name, Genre.slug)
        .order_by(sa.func.lower(Genre.name))
    ).all()
    return [{"name": name, "slug": slug, "artists": count} for name, slug, count in rows]