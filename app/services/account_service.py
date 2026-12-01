import sqlalchemy as sa

from app.errors import ConflictError, NotFoundError, ValidationError
from app.extensions import db
from app.models import (
    ArtistFollow,
    Comment,
    CommentReport,
    Notification,
    NotificationPreference,
    Reaction,
    Song,
    User,
)
from app.models.mixins import utcnow
from app.services import auth_service, song_service


def _is_password(user, value):
    return (
        isinstance(value, str)
        and len(value) <= auth_service.MAX_PASSWORD_LENGTH
        and user.check_password(value)
    )


# ---------- password ----------

def change_password(user, current_password, new_password, session=None):
    session = session or db.session
    if not _is_password(user, current_password):
        raise ValidationError(
            "current_password is incorrect.",
            details={"current_password": "That is not your current password."},
        )
    try:
        auth_service.validate_password(new_password, user.email, user.username)
    except ValidationError as err:
        message = " ".join(str(v) for v in (err.details or {}).values()) or "Choose a stronger password."
        raise ValidationError(
            "new_password is invalid.", details={"new_password": message}
        ) from None
    if new_password == current_password:
        raise ValidationError(
            "new_password is invalid.", details={"new_password": "Choose a different password."}
        )
    user.set_password(new_password)
    session.commit()
    return user


# ---------- deleting an account ----------

def delete_account(user, password, session=None):
    """Erase everything personal, and keep an empty shell so other people's replies survive."""
    session = session or db.session
    if not _is_password(user, password):
        raise ValidationError(
            "password is incorrect.", details={"password": "That is not your password."}
        )
    if user.is_admin:
        other_admins = session.scalar(
            sa.select(sa.func.count())
            .select_from(User)
            .where(User.role == "admin", User.is_active.is_(True), User.id != user.id)
        )
        if not other_admins:
            raise ConflictError(
                "You are the only administrator. Make someone else an administrator first.",
                code="last_admin",
            )

    user_id = user.id
    now = utcnow()

    # What they wrote is erased. Other people's replies stay under a "deleted" placeholder.
    comment_ids = list(
        session.scalars(
            sa.select(Comment.id).where(Comment.user_id == user_id, Comment.deleted_at.is_(None))
        )
    )
    if comment_ids:
        session.execute(
            sa.update(Comment).where(Comment.id.in_(comment_ids)).values(body="", deleted_at=now)
        )
        session.execute(
            sa.update(CommentReport)
            .where(CommentReport.comment_id.in_(comment_ids), CommentReport.status == "open")
            .values(status="reviewed", resolved_at=now)
        )

    # Their activity and settings go.
    for model in (Reaction, ArtistFollow, Notification, NotificationPreference):
        session.execute(sa.delete(model).where(model.user_id == user_id))

    # The row stays as an empty shell. The name and address become free to use again.
    user.email = f"deleted-{user_id}"
    user.username = f"deleted-{user_id}"
    user.password_hash = "!"
    user.role = "user"
    user.is_active = False
    user.muted_until = None
    user.last_login_at = None
    user.deleted_at = now
    session.commit()


# ---------- public profiles ----------

def find_active_user(username, session=None):
    session = session or db.session
    name = username.strip().lower() if isinstance(username, str) else ""
    user = None
    if name:
        user = session.scalar(
            sa.select(User).where(User.username == name, User.is_active.is_(True))
        )
    if user is None:
        raise NotFoundError("User not found.")
    return user


def _public_comments(user_id):
    return (
        sa.select(Comment)
        .join(Song, Song.id == Comment.song_id)
        .where(
            Comment.user_id == user_id,
            Comment.status == "visible",
            Comment.deleted_at.is_(None),
            song_service.public_clause(),
        )
    )


def get_profile(username, session=None):
    session = session or db.session
    user = find_active_user(username, session)
    count = session.scalar(
        sa.select(sa.func.count()).select_from(_public_comments(user.id).subquery())
    )
    return {"username": user.username, "joined_at": user.created_at, "comments": count}


def profile_comments(username, page, per_page, session=None):
    """Returns ([(comment, song)], total): visible comments on public songs, newest first."""
    session = session or db.session
    user = find_active_user(username, session)
    base = _public_comments(user.id)
    total = session.scalar(sa.select(sa.func.count()).select_from(base.subquery()))
    comments = session.scalars(
        base.order_by(Comment.created_at.desc(), Comment.id.desc())
        .limit(per_page)
        .offset((page - 1) * per_page)
    ).all()
    songs = song_service.load_public_songs({c.song_id for c in comments}, session=session)
    return [(c, songs[c.song_id]) for c in comments if c.song_id in songs], total