import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError

from app.collectors.normalize import is_mbid
from app.errors import ConflictError, NotFoundError, ValidationError
from app.extensions import db
from app.models import ArtistExternalId, Genre, ScoutLead
from app.services import artist_service
from app.utils.validation import slugify

STATUSES = ("new", "added", "dismissed")
MAX_GENRES = 3


def list_leads(status, page, per_page, session=None):
    session = session or db.session
    if status not in STATUSES:
        raise ValidationError(
            "status is invalid.",
            details={"status": "Must be one of: " + ", ".join(STATUSES) + "."},
        )
    total = session.scalar(
        sa.select(sa.func.count()).select_from(ScoutLead).where(ScoutLead.status == status)
    )
    rows = session.scalars(
        sa.select(ScoutLead)
        .where(ScoutLead.status == status)
        .order_by(ScoutLead.listeners.desc().nulls_last(), ScoutLead.id)
        .limit(per_page)
        .offset((page - 1) * per_page)
    ).all()
    return rows, total


def _new_lead(lead_id, session):
    lead = session.get(ScoutLead, lead_id)
    if lead is None or lead.status == "filtered":
        raise NotFoundError("Lead not found.")
    if lead.status != "new":
        raise ConflictError(f"This lead is already {lead.status}.")
    return lead


def _genre_slugs(tags, session):
    wanted = []
    for tag in tags or []:
        slug = slugify(tag)
        if slug and slug not in wanted:
            wanted.append(slug)
    if not wanted:
        return []
    existing = set(session.scalars(sa.select(Genre.slug).where(Genre.slug.in_(wanted))))
    return [slug for slug in wanted if slug in existing][:MAX_GENRES]


def _link_musicbrainz(artist_id, mbid, session):
    from app.collectors import sync  # imported here to keep module loading simple

    source = sync.ensure_source(session)
    taken = session.scalar(
        sa.select(ArtistExternalId.id).where(
            ArtistExternalId.data_source_id == source.id,
            ArtistExternalId.external_id == mbid,
        )
    )
    if taken is not None:
        return
    session.add(ArtistExternalId(artist_id=artist_id, data_source_id=source.id, external_id=mbid))
    try:
        session.commit()
    except IntegrityError:
        session.rollback()


def add_lead(lead_id, session=None):
    """Create the artist for a lead. Returns (lead, artist)."""
    session = session or db.session
    lead = _new_lead(lead_id, session)
    fields = {"name": lead.name}
    genres = _genre_slugs(lead.tags, session)
    if genres:
        fields["genres"] = genres
    artist = artist_service.create_artist(fields, session)  # a taken name stops here
    if lead.mbid and is_mbid(lead.mbid):
        _link_musicbrainz(artist.id, lead.mbid, session)
    lead = session.get(ScoutLead, lead_id)
    lead.status = "added"
    lead.artist_id = artist.id
    session.commit()
    return lead, artist


def dismiss_lead(lead_id, session=None):
    session = session or db.session
    lead = _new_lead(lead_id, session)
    lead.status = "dismissed"
    session.commit()
    return lead