import sqlalchemy as sa

from app.extensions import db
from app.models import Album, Artist, CommentReport, Genre, MatchCandidate, Song, User
from app.models.mixins import utcnow
from app.services import update_service


def _split(model, session):
    total = session.scalar(sa.select(sa.func.count()).select_from(model))
    archived = session.scalar(
        sa.select(sa.func.count()).select_from(model).where(model.archived_at.is_not(None))
    )
    return {"active": total - archived, "archived": archived}


def overview(session=None):
    """Counts for the admin dashboard. Everything here is a number, nothing personal."""
    session = session or db.session
    now = utcnow()
    updates = update_service.count_by_status(session)

    active_users = session.scalar(
        sa.select(sa.func.count()).select_from(User).where(User.is_active.is_(True))
    )
    muted_users = session.scalar(
        sa.select(sa.func.count())
        .select_from(User)
        .where(User.is_active.is_(True), User.muted_until.is_not(None), User.muted_until > now)
    )
    reported_comments = session.scalar(
        sa.select(sa.func.count(sa.distinct(CommentReport.comment_id))).where(
            CommentReport.status == "open"
        )
    )
    pending_matches = session.scalar(
        sa.select(sa.func.count())
        .select_from(MatchCandidate)
        .where(MatchCandidate.status == "pending")
    )

    return {
        "artists": _split(Artist, session),
        "albums": _split(Album, session),
        "songs": _split(Song, session),
        "genres": session.scalar(sa.select(sa.func.count()).select_from(Genre)),
        "updates": {
            "draft": updates["draft"],
            "published": updates["published"],
            "archived": updates["archived"],
        },
        "users": {"active": active_users, "muted": muted_users},
        "needs_attention": {
            "reported_comments": reported_comments,
            "pending_matches": pending_matches,
            "draft_updates": updates["draft"],
        },
    }