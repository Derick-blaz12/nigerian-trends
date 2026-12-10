from datetime import datetime

import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db
from app.models.mixins import TimestampMixin


class ArtistSubmission(TimestampMixin, db.Model):
    """An artist (or their team) asking to be listed. An editor reviews it before anything is public."""

    __tablename__ = "artist_submissions"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(sa.ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(
        sa.String(20), default="pending", server_default="pending", index=True
    )

    name: Mapped[str] = mapped_column(sa.String(200))
    origin_city: Mapped[str | None] = mapped_column(sa.String(100))
    debut_year: Mapped[int | None]
    bio: Mapped[str | None] = mapped_column(sa.Text)
    genres: Mapped[list] = mapped_column(sa.JSON)
    links: Mapped[list] = mapped_column(sa.JSON)
    releases: Mapped[list] = mapped_column(sa.JSON)
    note: Mapped[str | None] = mapped_column(sa.Text)

    photo_url: Mapped[str | None] = mapped_column(sa.String(500))
    photo_rights_confirmed: Mapped[bool] = mapped_column(default=False, server_default=sa.false())

    review_note: Mapped[str | None] = mapped_column(sa.Text)
    reviewed_by: Mapped[int | None] = mapped_column(
        sa.ForeignKey("users.id", ondelete="SET NULL")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(sa.DateTime(timezone=True))
    artist_id: Mapped[int | None] = mapped_column(sa.ForeignKey("artists.id", ondelete="SET NULL"))

    __table_args__ = (
        sa.CheckConstraint(
            "status IN ('pending', 'approved', 'rejected', 'withdrawn')",
            name="ck_artist_submissions_status",
        ),
        sa.CheckConstraint(
            "photo_url IS NULL OR photo_rights_confirmed",
            name="ck_artist_submissions_photo_rights",
        ),
    )