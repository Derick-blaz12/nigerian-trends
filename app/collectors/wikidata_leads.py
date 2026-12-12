import logging

import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError

from app.collectors import sync as musicbrainz
from app.collectors.http import BudgetExceeded, CollectorError
from app.collectors.runs import Counters, finish_run, start_run
from app.extensions import db
from app.models import Artist, ArtistExternalId, DataSource, ScoutLead
from app.utils.catalogue import title_key

logger = logging.getLogger(__name__)

SOURCE_NAME = "Wikidata"
JOB = "wikidata_leads"
LABEL = "Wikidata: Nigerian musicians"


def ensure_source(session=None):
    session = session or db.session
    source = session.scalar(sa.select(DataSource).where(DataSource.name == SOURCE_NAME))
    if source is None:
        source = DataSource(
            name=SOURCE_NAME,
            base_url="https://query.wikidata.org/sparql",
            terms_url="https://www.wikidata.org/wiki/Wikidata:Licensing",
            allows_commercial_use=True,
            notes=(
                "Wikidata's structured data is CC0 (public domain). We use it only to find names "
                "of people to invite. We keep their name, MusicBrainz id, page link and genres; "
                "birth year is used only to filter and is never stored."
            ),
        )
        session.add(source)
        session.commit()
    return source


def _known(session):
    names = {title_key(name) for name in session.scalars(sa.select(Artist.name))}
    names.update(session.scalars(sa.select(ScoutLead.name_key)))
    mb_source = musicbrainz.ensure_source(session)
    mbids = set(
        session.scalars(
            sa.select(ArtistExternalId.external_id).where(ArtistExternalId.data_source_id == mb_source.id)
        )
    )
    return names, mbids


def run_wikidata_leads(client, born_from=1985, born_to=2007, limit=1000, triggered_by="cli", session=None):
    """Save Nigerian musicians from Wikidata who aren't listed here yet as leads."""
    session = session or db.session
    source = ensure_source(session)
    run = start_run(source, JOB, triggered_by, session)
    counters = Counters()
    status, note = "succeeded", None
    try:
        names, mbids = _known(session)
        for person in client.nigerian_musicians(born_from=born_from, born_to=born_to, limit=limit):
            counters.seen += 1
            key = title_key(person["name"])
            if key in names or (person["mbid"] and person["mbid"] in mbids):
                counters.skipped += 1
                continue
            names.add(key)
            session.add(
                ScoutLead(
                    name=person["name"],
                    name_key=key,
                    source=LABEL,
                    status="new",
                    mbid=person["mbid"],
                    url=person["url"],
                    tags=person["tags"],
                )
            )
            try:
                session.commit()
                counters.created += 1
            except IntegrityError:
                session.rollback()
                counters.skipped += 1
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