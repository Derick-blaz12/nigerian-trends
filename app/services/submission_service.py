import secrets
from datetime import date

import sqlalchemy as sa
from flask import current_app

from app.errors import AppError, ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.extensions import db
from app.models import Artist, ArtistSubmission, User
from app.models.mixins import utcnow
from app.services import album_service, artist_service, link_service, song_service
from app.services.genre_service import load_genres
from app.storage import get_storage
from app.utils.catalogue import parse_release_date, title_key, validate_link
from app.utils.images import process_image
from app.utils.validation import clean_string

FIELDS = ("name", "origin_city", "debut_year", "bio", "genres", "links", "releases", "note")
KINDS = ("song", "ep", "album")
STATUSES = ("pending", "approved", "rejected", "withdrawn")
MAX_LINKS = 10
MAX_RELEASES = 10
MAX_BIO = 2000
MAX_NOTE = 1000
MAX_REVIEW_NOTE = 500


# ---------- validation ----------

def _optional_text(value, field, max_len):
    if value in (None, ""):
        return None
    return clean_string(value, field, min_len=0, max_len=max_len) or None


def _debut_year(value):
    if value is None:
        return None
    latest = date.today().year + 1
    if isinstance(value, bool) or not isinstance(value, int) or not 1950 <= value <= latest:
        raise ValidationError(
            "debut_year is invalid.",
            details={"debut_year": f"Must be a whole number between 1950 and {latest}."},
        )
    return value


def _links(raw):
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > MAX_LINKS:
        raise ValidationError(
            "links is invalid.", details={"links": f"Provide up to {MAX_LINKS} links."}
        )
    cleaned = []
    for item in raw:
        if not isinstance(item, dict) or set(item) - {"platform", "url"}:
            raise ValidationError(
                "links is invalid.", details={"links": "Each link needs a platform and a url."}
            )
        platform, url = validate_link(item.get("platform"), item.get("url"))
        pair = {"platform": platform, "url": url}
        if pair not in cleaned:
            cleaned.append(pair)
    return cleaned


def _releases(raw):
    if raw is None:
        return []
    if not isinstance(raw, list) or len(raw) > MAX_RELEASES:
        raise ValidationError(
            "releases is invalid.", details={"releases": f"Provide up to {MAX_RELEASES} releases."}
        )
    cleaned = []
    for item in raw:
        if not isinstance(item, dict) or set(item) - {"title", "kind", "release_date"}:
            raise ValidationError(
                "releases is invalid.",
                details={"releases": "Each release needs a title and a kind, and may have a release_date."},
            )
        title = clean_string(item.get("title"), "title", min_len=1, max_len=200)
        kind = item.get("kind")
        if kind not in KINDS:
            raise ValidationError(
                "releases is invalid.", details={"releases": "kind must be one of: song, ep, album."}
            )
        day = parse_release_date(item.get("release_date"), "release_date")
        cleaned.append({"title": title, "kind": kind, "release_date": day.isoformat() if day else None})
    return cleaned


# ---------- members ----------

def create_submission(user, data, session=None):
    session = session or db.session
    if user.is_muted:
        raise ForbiddenError("You can't send a submission while your account is muted.")
    if not isinstance(data, dict):
        raise ValidationError("Request body must be a JSON object.")
    unknown = [key for key in data if key not in FIELDS]
    if unknown:
        raise ValidationError("Unknown fields.", details={k: "Unknown field." for k in unknown})
    if data.get("name") in (None, ""):
        raise ValidationError("name is required.", details={"name": "This field is required."})

    name = clean_string(data["name"], "name", min_len=1, max_len=200)
    origin_city = _optional_text(data.get("origin_city"), "origin_city", 100)
    debut_year = _debut_year(data.get("debut_year"))
    bio = _optional_text(data.get("bio"), "bio", MAX_BIO)
    note = _optional_text(data.get("note"), "note", MAX_NOTE)
    links = _links(data.get("links"))
    releases = _releases(data.get("releases"))
    genres = load_genres(data["genres"], session) if "genres" in data else []

    waiting = session.scalar(
        sa.select(sa.func.count())
        .select_from(ArtistSubmission)
        .where(ArtistSubmission.user_id == user.id, ArtistSubmission.status == "pending")
    )
    if waiting:
        raise ConflictError("You already have a submission waiting for review.")

    key = title_key(name)
    if any(title_key(existing) == key for existing in session.scalars(sa.select(Artist.name))):
        raise ConflictError(
            "This artist is already listed.",
            details={"name": "An artist with this name is already on the site."},
        )

    submission = ArtistSubmission(
        user_id=user.id,
        name=name,
        origin_city=origin_city,
        debut_year=debut_year,
        bio=bio,
        note=note,
        genres=[genre.slug for genre in genres],
        links=links,
        releases=releases,
    )
    session.add(submission)
    session.commit()
    return submission


def _own(user, submission_id, session):
    submission = session.get(ArtistSubmission, submission_id)
    if submission is None or submission.user_id != user.id:
        raise NotFoundError("Submission not found.")
    return submission


def _ensure_pending(submission):
    if submission.status != "pending":
        raise ConflictError(f"This submission is already {submission.status}.")


def list_for_user(user, session=None):
    session = session or db.session
    return session.scalars(
        sa.select(ArtistSubmission)
        .where(ArtistSubmission.user_id == user.id)
        .order_by(ArtistSubmission.id.desc())
    ).all()


def get_for_user(user, submission_id, session=None):
    return _own(user, submission_id, session or db.session)


def set_photo(user, submission_id, data, rights_confirmed, session=None):
    session = session or db.session
    submission = _own(user, submission_id, session)
    _ensure_pending(submission)
    if rights_confirmed is not True:
        raise ValidationError(
            "Confirm you own the rights to this photo.",
            details={
                "rights_confirmed": "Tick the box to confirm the photo is yours or you have permission to use it."
            },
        )
    max_bytes = current_app.config["MAX_IMAGE_BYTES"]
    if len(data) > max_bytes:
        raise AppError(
            "Image is too large.",
            status_code=413,
            code="payload_too_large",
            details={"image": f"Maximum size is {max_bytes // 1024} KB."},
        )

    jpeg = process_image(data)
    storage = get_storage()
    old_url = submission.photo_url
    new_url = storage.save(f"submissions/{submission.id}-{secrets.token_hex(8)}.jpg", jpeg)
    submission.photo_url = new_url
    submission.photo_rights_confirmed = True
    try:
        session.commit()
    except Exception:
        session.rollback()
        storage.delete_url(new_url)
        raise
    storage.delete_url(old_url)
    return submission


def withdraw(user, submission_id, session=None):
    session = session or db.session
    submission = _own(user, submission_id, session)
    _ensure_pending(submission)
    _drop_photo(submission)
    submission.status = "withdrawn"
    session.commit()
    return submission


def _drop_photo(submission):
    if submission.photo_url:
        get_storage().delete_url(submission.photo_url)
        submission.photo_url = None


# ---------- editors ----------

def list_for_review(status, page, per_page, session=None):
    session = session or db.session
    if status not in STATUSES:
        raise ValidationError(
            "status is invalid.",
            details={"status": "Must be one of: " + ", ".join(STATUSES) + "."},
        )
    total = session.scalar(
        sa.select(sa.func.count())
        .select_from(ArtistSubmission)
        .where(ArtistSubmission.status == status)
    )
    rows = session.execute(
        sa.select(ArtistSubmission, User.username)
        .join(User, User.id == ArtistSubmission.user_id)
        .where(ArtistSubmission.status == status)
        .order_by(ArtistSubmission.id.asc() if status == "pending" else ArtistSubmission.id.desc())
        .limit(per_page)
        .offset((page - 1) * per_page)
    ).all()
    return rows, total


def get_for_review(submission_id, session=None):
    session = session or db.session
    row = session.execute(
        sa.select(ArtistSubmission, User.username)
        .join(User, User.id == ArtistSubmission.user_id)
        .where(ArtistSubmission.id == submission_id)
    ).first()
    if row is None:
        raise NotFoundError("Submission not found.")
    return row


def approve(admin, submission_id, session=None):
    """Create the artist, their links and releases, and use the photo. Returns (submission, artist, warnings)."""
    session = session or db.session
    submission = session.get(ArtistSubmission, submission_id)
    if submission is None:
        raise NotFoundError("Submission not found.")
    _ensure_pending(submission)

    fields = {"name": submission.name}
    if submission.bio:
        fields["bio"] = submission.bio
    if submission.origin_city:
        fields["origin_city"] = submission.origin_city
    if submission.debut_year:
        fields["debut_year"] = submission.debut_year
    if submission.genres:
        fields["genres"] = list(submission.genres)
    artist = artist_service.create_artist(fields, session)  # a taken name stops everything here

    warnings = []
    for link in submission.links:
        try:
            link_service.add_link("artist", artist.id, link, session=session)
        except AppError as err:
            session.rollback()
            warnings.append(f"Link {link['url']}: {err}")

    for release in submission.releases:
        day = {"release_date": release["release_date"]} if release.get("release_date") else {}
        try:
            if release["kind"] == "song":
                song_service.create_song(
                    {
                        "title": release["title"],
                        "artists": [{"artist_id": artist.id, "role": "primary"}],
                        **day,
                    },
                    session=session,
                )
            else:
                album_service.create_album(
                    {
                        "artist_id": artist.id,
                        "title": release["title"],
                        "album_type": release["kind"],
                        **day,
                    },
                    session=session,
                )
        except AppError as err:
            session.rollback()
            warnings.append(f"{release['kind'].upper()} '{release['title']}': {err}")

    artist = session.get(Artist, artist.id)
    if submission.photo_url:
        artist.image_url = submission.photo_url
    submission.status = "approved"
    submission.artist_id = artist.id
    submission.reviewed_by = admin.id
    submission.reviewed_at = utcnow()
    session.commit()
    return submission, artist, warnings


def reject(admin, submission_id, note, session=None):
    session = session or db.session
    submission = session.get(ArtistSubmission, submission_id)
    if submission is None:
        raise NotFoundError("Submission not found.")
    _ensure_pending(submission)
    note = clean_string(note, "note", min_len=1, max_len=MAX_REVIEW_NOTE) if note else None
    if not note:
        raise ValidationError(
            "A reason is required.", details={"note": "Tell the artist why, so they can try again."}
        )
    _drop_photo(submission)
    submission.status = "rejected"
    submission.review_note = note
    submission.reviewed_by = admin.id
    submission.reviewed_at = utcnow()
    session.commit()
    return submission