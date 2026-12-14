import logging
import secrets
from datetime import timedelta

import sqlalchemy as sa

from app.collectors.http import BudgetExceeded, CollectorError
from app.collectors.normalize import is_mbid
from app.collectors.runs import Counters, finish_run, start_run
from app.errors import ValidationError
from app.extensions import db
from app.models import Album, Artist, DataSource
from app.models.mixins import utcnow
from app.storage import get_storage
from app.utils.images import process_image

logger = logging.getLogger(__name__)

SOURCE_NAME = "Cover Art Archive"
SOURCE_TAG = "coverartarchive"  # stored on the album, so the page can credit the source
JOB = "cover_art"
MAX_CONSECUTIVE_FAILURES = 3


class CoverArtClient:
    def __init__(self, http, base_url="https://coverartarchive.org"):
        self.http = http
        self.base_url = base_url.rstrip("/")

    @property
    def requests_made(self):
        return self.http.requests_made

    def get_front_cover(self, release_group_mbid):
        """The front cover (500 px) for a release group, as image bytes, or None if there isn't one."""
        if not is_mbid(release_group_mbid):
            raise CollectorError("Invalid MusicBrainz id.")
        return self.http.get_bytes(f"{self.base_url}/release-group/{release_group_mbid}/front-500")


def ensure_source(session=None):
    session = session or db.session
    source = session.scalar(sa.select(DataSource).where(DataSource.name == SOURCE_NAME))
    if source is None:
        source = DataSource(
            name=SOURCE_NAME,
            base_url="https://coverartarchive.org",
            terms_url="https://musicbrainz.org/doc/Cover_Art_Archive/API",
            allows_commercial_use=False,
            notes=(
                "Cover images are the property of their artists and labels and are used 'at your own "
                "risk' per the Cover Art Archive. We keep a re-encoded copy, credit the source, and "
                "remove any cover on request. Review before the site makes money."
            ),
        )
        session.add(source)
        session.commit()
    return source


def _candidates(limit, retry_days, session):
    cutoff = utcnow() - timedelta(days=retry_days)
    return session.scalars(
        sa.select(Album)
        .join(Artist, Artist.id == Album.artist_id)
        .where(
            Album.archived_at.is_(None),
            Artist.archived_at.is_(None),
            Album.musicbrainz_id.is_not(None),
            Album.cover_url.is_(None),
            Album.cover_source.is_(None),
            sa.or_(Album.cover_checked_at.is_(None), Album.cover_checked_at < cutoff),
        )
        .order_by(Album.cover_checked_at.asc().nulls_first(), Album.id)
        .limit(limit)
    ).all()


def run_covers(client, limit=50, retry_days=30, triggered_by="cli", session=None):
    """Fetch front covers for albums that have a MusicBrainz id and no cover yet."""
    session = session or db.session
    source = ensure_source(session)
    run = start_run(source, JOB, triggered_by, session)
    counters = Counters()
    status, note = "succeeded", None
    failures = 0
    storage = get_storage()
    try:
        for album in _candidates(limit, retry_days, session):
            counters.seen += 1
            album_id, mbid, title = album.id, album.musicbrainz_id, album.title
            try:
                data = client.get_front_cover(mbid)
            except BudgetExceeded:
                raise
            except CollectorError as err:
                session.rollback()
                counters.error(f"'{title}': {err}")
                failures += 1
                if failures >= MAX_CONSECUTIVE_FAILURES:
                    raise CollectorError("Stopping: too many consecutive failures.") from err
                continue
            failures = 0

            album = session.get(Album, album_id)
            album.cover_checked_at = utcnow()  # so a missing cover isn't asked for again every run
            if data is None:
                session.commit()
                counters.skipped += 1
                continue
            try:
                jpeg = process_image(data)
            except ValidationError:
                session.commit()
                counters.skipped += 1
                continue
            url = storage.save(f"covers/{album_id}-{secrets.token_hex(8)}.jpg", jpeg)
            album.cover_url = url
            album.cover_source = SOURCE_TAG
            try:
                session.commit()
            except Exception:
                session.rollback()
                storage.delete_url(url)
                raise
            counters.created += 1
        if counters.failed:
            status = "partial"
    except BudgetExceeded:
        status, note = "partial", "Stopped early: the request budget for this run was used up."
    except CollectorError as err:
        status = "partial" if counters.created else "failed"
        note = str(err)
    except Exception as err:
        session.rollback()
        logger.exception("Unexpected error in the %s job", JOB)
        status, note = "failed", f"Unexpected error: {err.__class__.__name__}"
    finish_run(run, status, counters, client.requests_made, note, session)
    return run