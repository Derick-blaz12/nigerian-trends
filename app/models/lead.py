import sqlalchemy as sa
from sqlalchemy.orm import Mapped, mapped_column

from app.extensions import db
from app.models.mixins import TimestampMixin


class ScoutLead(TimestampMixin, db.Model):
    """An artist we spotted on another site who isn't listed here yet. A person decides what to do."""

    __tablename__ = "scout_leads"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(sa.String(200))
    name_key: Mapped[str] = mapped_column(sa.String(200), unique=True)
    source: Mapped[str] = mapped_column(sa.String(100))
    status: Mapped[str] = mapped_column(
        sa.String(20), default="new", server_default="new", index=True
    )
    listeners: Mapped[int | None] = mapped_column(sa.BigInteger)
    playcount: Mapped[int | None] = mapped_column(sa.BigInteger)
    mbid: Mapped[str | None] = mapped_column(sa.String(36))
    url: Mapped[str | None] = mapped_column(sa.String(500))
    tags: Mapped[list] = mapped_column(sa.JSON)
    artist_id: Mapped[int | None] = mapped_column(
        sa.ForeignKey("artists.id", ondelete="SET NULL")
    )

    __table_args__ = (
        sa.CheckConstraint(
            "status IN ('new', 'added', 'dismissed', 'filtered')",
            name="ck_scout_leads_status",
        ),
    )