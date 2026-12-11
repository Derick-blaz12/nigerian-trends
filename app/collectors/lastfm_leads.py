import logging

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError

from app.collectors import lastfm_sync
from app.collectors.http import BudgetExceeded, CollectorError
from app.collectors.runs import Counters, finish_run, start_run
from app.extensions import db
from app.models import Artist, ScoutLead
from app.utils.catalogue import title_key

logger = logging.getLogger(__name__)

JOB = "lastfm_leads"
MAX_CONSECUTIVE_FAILURES = 3


def _known_keys(session):
    keys = {title_key(name) for name in session.scalars(sa.select(Artist.name))}
    keys.update(session.scalars(sa.select(ScoutLead.name_key)))
    return keys


def _save(session, name, key, label, status, info, item):
    session.add(
        ScoutLead(
            name=name,
            name_key=key,
            source=label,
            status=status,
            listeners=info["listeners"],
            playcount=info["playcount"],
            mbid=info["mbid"] or item.get("mbid"),
            url=info["url"] or item.get("url"),
            tags=info["tags"],
        )
    )
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        return False
    return True


def run_leads(client, country=None, tag=None, start_page=1, pages=3, per_page=50,
              min_listeners=500, max_listeners=300_000, triggered_by="cli", session=None):
    """Find artists on a Last.fm chart that we don't list yet, and keep the emerging ones as leads."""
    session = session or db.session
    source = lastfm_sync.ensure_source(session)
    run = start_run(source, JOB, triggered_by, session)
    counters = Counters()
    status, note = "succeeded", None
    failures = 0
    label = f"Last.fm: tag {tag}" if tag else f"Last.fm: country {country}"
    try:
        known = _known_keys(session)
        for page in range(start_page, start_page + pages):
            items = client.top_artists(country=country, tag=tag, page=page, limit=per_page)
            if not items:
                break
            for item in items:
                counters.seen += 1
                name = item["name"]
                key = title_key(name)
                if key in known:
                    counters.skipped += 1
                    continue
                known.add(key)
                try:
                    info = client.get_artist_info(name)
                except BudgetExceeded:
                    raise
                except CollectorError as err:
                    counters.error(f"{name}: {err}")
                    failures += 1
                    if failures >= MAX_CONSECUTIVE_FAILURES:
                        raise CollectorError("Stopping: too many consecutive failures.") from err
                    continue
                failures = 0
                if info is None:
                    counters.skipped += 1
                    continue
                in_range = min_listeners <= info["listeners"] <= max_listeners
                saved = _save(session, name, key, label, "new" if in_range else "filtered", info, item)
                if saved and in_range:
                    counters.created += 1
                else:
                    counters.skipped += 1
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