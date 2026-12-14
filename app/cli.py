from datetime import timedelta

import click
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError

from app.collectors import lastfm_sync, sync
from app.collectors.http import PoliteClient
from app.collectors.lastfm import LastFmClient
from app.collectors.musicbrainz import MusicBrainzClient
from app.collectors.normalize import is_mbid
from app.collectors.runs import RunAlreadyActive
from app.errors import AppError, ConflictError
from app.extensions import db
from app.models import ArtistExternalId, CollectionRun, User
from app.models.mixins import utcnow
from app.radar.rules import DEFAULT_RULES
from app.services import (
    artist_service,
    auth_service,
    collection_service,
    digest_service,
    genre_service,
    notification_service, 
    radar_service,
)

STARTER_GENRES = [
    # African and diaspora
    "Afrobeats", "Afropop", "Afro-fusion", "Amapiano", "Alté", "Highlife",
    "Fuji", "Juju", "Apala", "Afro-soul", "Street-pop", "Afro-house",
    "Afroswing", "Gqom", "Bongo Flava", "Gospel",
    # Worldwide
    "Hip-hop", "R&B", "Pop", "Rock", "Dancehall", "Reggae", "Jazz", "Soul",
    "Electronic", "House", "Drill", "Trap", "Latin", "Reggaeton", "Country",
    "Indie", "Folk", "Blues", "Classical", "K-pop",
]


def _fail(err):
    details = "; ".join(f"{k}: {v}" for k, v in (getattr(err, "details", None) or {}).items())
    return click.ClickException(f"{err.message} {details}".strip())


def _report(run):
    click.echo(
        f"Run {run.id}: {run.status}. Requests: {run.requests_made}. "
        f"Seen {run.items_seen}, created {run.items_created}, updated {run.items_updated}, "
        f"skipped {run.items_skipped}, failed {run.items_failed}."
    )
    if run.error_summary:
        click.echo(run.error_summary)
    if run.status == "failed":
        raise click.ClickException("The run failed.")  # non-zero exit so schedulers notice


def register_cli(app):
    @app.cli.command("seed-genres")
    def seed_genres():
        """Insert starter genres (safe to run more than once)."""
        created = 0
        for name in STARTER_GENRES:
            try:
                genre_service.create_genre(name)
                created += 1
            except ConflictError:
                pass
        click.echo(f"Seeded {created} new genres ({len(STARTER_GENRES) - created} already existed).")

    @app.cli.command("create-admin")
    @click.option("--email", prompt=True)
    @click.option("--username", prompt=True)
    @click.password_option()
    def create_admin(email, username, password):
        """Create an administrator account."""
        try:
            user = auth_service.register_user(email, username, password)
        except AppError as err:
            raise _fail(err) from err
        user.role = "admin"
        db.session.commit()
        click.echo(f"Administrator '{user.username}' created.")

    @app.cli.command("add-artist")
    @click.option("--name", prompt=True)
    def add_artist(name):
        """Add an artist by name (no admin login needed)."""
        try:
            artist = artist_service.create_artist({"name": name})
        except AppError as err:
            raise _fail(err) from err
        click.echo(f"Added '{artist.name}' (id {artist.id}, slug {artist.slug}).")

    @app.cli.command("collect-musicbrainz")
    @click.option("--limit", default=25, show_default=True, help="Max artists per stage.")
    @click.option("--max-requests", default=150, show_default=True, help="Request budget.")
    @click.option("--link/--no-link", default=True, help="Match artists to MusicBrainz.")
    @click.option("--enrich/--no-enrich", default=True, help="Import links and releases.")
    @click.option("--stale-days", type=int, default=None,
                  help="Re-sync artists last synced more than this many days ago (0 = all).")
    @click.option("--discover", type=click.IntRange(0, 500), default=0, show_default=True,
                  help="First add up to this many new Nigerian artists from MusicBrainz.")
    @click.option("--discover-since", type=click.IntRange(1950, 2100), default=2014,
                  show_default=True, help="Only discover artists who started in or after this year.")
    @click.option("--scheduled", is_flag=True, help="Mark the run as started by a scheduler.")
    def collect_musicbrainz(limit, max_requests, link, enrich, stale_days, discover,
                            discover_since, scheduled):
        """Run the MusicBrainz collection job."""
        contact = (app.config.get("COLLECTOR_CONTACT") or "").strip()
        if not contact:
            raise click.ClickException(
                "Set COLLECTOR_CONTACT in .env (an email or website MusicBrainz can reach)."
            )
        http = PoliteClient(
            user_agent=f"NigerianTrends/0.1 ( {contact} )",
            min_interval=app.config["COLLECTOR_MIN_INTERVAL"],
            timeout=app.config["COLLECTOR_TIMEOUT"],
            max_attempts=app.config["COLLECTOR_MAX_ATTEMPTS"],
            max_requests=max_requests,
        )
        client = MusicBrainzClient(http, app.config["MUSICBRAINZ_BASE_URL"])
        try:
            run = sync.run_musicbrainz(
                client,
                link=link,
                enrich=enrich,
                limit=limit,
                stale_days=app.config["COLLECTOR_STALE_DAYS"] if stale_days is None else stale_days,
                triggered_by="schedule" if scheduled else "cli",
                discover=discover,
                discover_since=discover_since,
            )
        except RunAlreadyActive as err:
            raise click.ClickException(str(err)) from err
        _report(run)

    @app.cli.command("collect-lastfm")
    @click.option("--limit", default=200, show_default=True, help="Max artists per run.")
    @click.option("--max-requests", default=300, show_default=True, help="Request budget.")
    @click.option("--scheduled", is_flag=True, help="Mark the run as started by a scheduler.")
    def collect_lastfm(limit, max_requests, scheduled):
        """Record today's Last.fm listener counts for artists linked to MusicBrainz."""
        api_key = (app.config.get("LASTFM_API_KEY") or "").strip()
        contact = (app.config.get("COLLECTOR_CONTACT") or "").strip()
        if not api_key:
            raise click.ClickException(
                "Set LASTFM_API_KEY in .env (free key: https://www.last.fm/api/account/create)."
            )
        if not contact:
            raise click.ClickException("Set COLLECTOR_CONTACT in .env.")
        http = PoliteClient(
            user_agent=f"NigerianTrends/0.1 ( {contact} )",
            min_interval=app.config["LASTFM_MIN_INTERVAL"],
            timeout=app.config["COLLECTOR_TIMEOUT"],
            max_attempts=app.config["COLLECTOR_MAX_ATTEMPTS"],
            max_requests=max_requests,
        )
        client = LastFmClient(http, api_key, app.config["LASTFM_BASE_URL"])
        try:
            run = lastfm_sync.run_lastfm(
                client, limit=limit, triggered_by="schedule" if scheduled else "cli"
            )
        except RunAlreadyActive as err:
            raise click.ClickException(str(err)) from err
        _report(run)

    @app.cli.command("scout-lastfm")
    @click.option("--country", default=None, help="Last.fm country name, e.g. nigeria (the default).")
    @click.option("--tag", default=None, help="Use a Last.fm tag instead of a country, e.g. afrobeats.")
    @click.option("--from-page", default=1, show_default=True, type=click.IntRange(1, 200))
    @click.option("--pages", default=3, show_default=True, type=click.IntRange(1, 40))
    @click.option("--per-page", default=50, show_default=True, type=click.IntRange(10, 100))
    @click.option("--min-listeners", default=500, show_default=True, type=click.IntRange(0))
    @click.option("--max-listeners", default=300000, show_default=True, type=click.IntRange(1))
    @click.option("--max-requests", default=200, show_default=True, help="Request budget.")
    def scout_lastfm(country, tag, from_page, pages, per_page, min_listeners, max_listeners, max_requests):
        """Find emerging artists on Last.fm charts that we don't list yet, and save them as leads."""
        from app.collectors import lastfm_leads

        if country and tag:
            raise click.ClickException("Use either --country or --tag, not both.")
        api_key = (app.config.get("LASTFM_API_KEY") or "").strip()
        contact = (app.config.get("COLLECTOR_CONTACT") or "").strip()
        if not api_key:
            raise click.ClickException(
                "Set LASTFM_API_KEY in .env (free key: https://www.last.fm/api/account/create)."
            )
        if not contact:
            raise click.ClickException("Set COLLECTOR_CONTACT in .env.")
        http = PoliteClient(
            user_agent=f"NigerianTrends/0.1 ( {contact} )",
            min_interval=app.config["LASTFM_MIN_INTERVAL"],
            timeout=app.config["COLLECTOR_TIMEOUT"],
            max_attempts=app.config["COLLECTOR_MAX_ATTEMPTS"],
            max_requests=max_requests,
        )
        client = LastFmClient(http, api_key, app.config["LASTFM_BASE_URL"])
        try:
            run = lastfm_leads.run_leads(
                client,
                country=None if tag else (country or "nigeria"),
                tag=tag,
                start_page=from_page,
                pages=pages,
                per_page=per_page,
                min_listeners=min_listeners,
                max_listeners=max_listeners,
            )
        except RunAlreadyActive as err:
            raise click.ClickException(str(err)) from err
        _report(run)

    @app.cli.command("scout-wikidata")
    @click.option("--born-from", default=1985, show_default=True, type=click.IntRange(1900, 2100))
    @click.option("--born-to", default=2007, show_default=True, type=click.IntRange(1900, 2100),
                  help="Latest birth year to include. The default keeps out anyone under 18.")
    @click.option("--limit", default=1000, show_default=True, type=click.IntRange(1, 5000))
    @click.option("--max-requests", default=6, show_default=True, help="Request budget.")
    def scout_wikidata(born_from, born_to, limit, max_requests):
        """Find Nigerian musicians on Wikidata that we don't list yet, and save them as leads."""
        from app.collectors import wikidata_leads
        from app.collectors.wikidata import WikidataClient

        if born_from > born_to:
            raise click.ClickException("--born-from can't be later than --born-to.")
        contact = (app.config.get("COLLECTOR_CONTACT") or "").strip()
        if not contact:
            raise click.ClickException("Set COLLECTOR_CONTACT in .env.")
        http = PoliteClient(
            user_agent=f"NigerianTrends/0.1 ( {contact} )",
            min_interval=1.0,
            timeout=90,
            max_attempts=3,
            max_requests=max_requests,
        )
        try:
            run = wikidata_leads.run_wikidata_leads(
                WikidataClient(http), born_from=born_from, born_to=born_to, limit=limit
            )
        except RunAlreadyActive as err:
            raise click.ClickException(str(err)) from err
        _report(run)

    @app.cli.command("collect-covers")
    @click.option("--limit", default=50, show_default=True, type=click.IntRange(1, 500), help="Max albums per run.")
    @click.option("--max-requests", default=120, show_default=True, help="Request budget.")
    @click.option("--retry-days", default=30, show_default=True, help="Ask again for covers that were missing after this many days.")
    def collect_covers(limit, max_requests, retry_days):
        """Fetch album covers from the Cover Art Archive for albums imported from MusicBrainz."""
        from app.collectors import covers

        contact = (app.config.get("COLLECTOR_CONTACT") or "").strip()
        if not contact:
            raise click.ClickException("Set COLLECTOR_CONTACT in .env.")
        http = PoliteClient(
            user_agent=f"NigerianTrends/0.1 ( {contact} )",
            min_interval=app.config["COLLECTOR_MIN_INTERVAL"],
            timeout=30,
            max_attempts=3,
            max_requests=max_requests,
        )
        try:
            run = covers.run_covers(covers.CoverArtClient(http), limit=limit, retry_days=retry_days)
        except RunAlreadyActive as err:
            raise click.ClickException(str(err)) from err
        _report(run)

    @app.cli.command("refresh-musicbrainz")
    def refresh_musicbrainz():
        """Make the next MusicBrainz run re-check every linked artist (fills in newly added fields)."""
        source = sync.ensure_source()
        result = db.session.execute(
            sa.update(ArtistExternalId)
            .where(ArtistExternalId.data_source_id == source.id)
            .values(last_synced_at=None)
        )
        db.session.commit()
        click.echo(f"{result.rowcount} linked artist(s) will be re-checked on the next run.")

    @app.cli.command("remove-cover")
    @click.option("--album-id", type=int, prompt=True)
    def remove_cover(album_id):
        """Take a cover down (for example on a rights request). It will not be fetched again."""
        from app.models import Album
        from app.storage import get_storage

        album = db.session.get(Album, album_id)
        if album is None:
            raise click.ClickException("No album with that id.")
        old = album.cover_url
        album.cover_url = None
        album.cover_source = "removed"
        db.session.commit()
        if old:
            get_storage().delete_url(old)
        click.echo(f"Removed the cover of '{album.title}'. It won't be fetched again.")
    
    @app.cli.command("collection-runs")
    def collection_runs():
        """Show the 10 most recent collection runs."""
        runs = db.session.scalars(
            sa.select(CollectionRun).order_by(CollectionRun.started_at.desc()).limit(10)
        ).all()
        if not runs:
            click.echo("No runs yet.")
        for run in runs:
            click.echo(
                f"#{run.id} {run.job} {run.status} ({run.triggered_by}) "
                f"started {run.started_at:%Y-%m-%d %H:%M} UTC | requests {run.requests_made} | "
                f"created {run.items_created}, updated {run.items_updated}, "
                f"skipped {run.items_skipped}, failed {run.items_failed}"
            )

    @app.cli.command("link-musicbrainz")
    @click.option("--slug", prompt=True)
    @click.option("--mbid", prompt="MusicBrainz id")
    def link_musicbrainz(slug, mbid):
        """Link an artist to a MusicBrainz id that you have checked yourself."""
        mbid = mbid.strip().lower()
        if not is_mbid(mbid):
            raise click.ClickException("That is not a valid MusicBrainz id (like 78a19169-ac75-...).")
        try:
            artist = artist_service.get_artist_by_slug(slug)
        except AppError as err:
            raise _fail(err) from err
        source = sync.ensure_source()
        already = db.session.scalar(
            sa.select(ArtistExternalId.id).where(
                ArtistExternalId.artist_id == artist.id,
                ArtistExternalId.data_source_id == source.id,
            )
        )
        if already is not None:
            raise click.ClickException("This artist is already linked to MusicBrainz.")
        name = artist.name
        db.session.add(
            ArtistExternalId(artist_id=artist.id, data_source_id=source.id, external_id=mbid)
        )
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            raise click.ClickException("That MusicBrainz id is already linked to another artist.") from None
        click.echo(f"Linked '{name}'. Check it: https://musicbrainz.org/artist/{mbid}")

    @app.cli.command("radar-set")
    @click.option("--slug", prompt=True)
    @click.option("--status", type=click.Choice(["pick", "excluded", "clear"]), prompt=True)
    @click.option("--note", default="", help="Shown publicly for picks (max 200 characters).")
    @click.option("--days", type=int, default=None, help="Picks only: stop after this many days.")
    def radar_set(slug, status, note, days):
        """Pick an artist for the Radar, exclude one, or clear the choice."""
        try:
            artist = artist_service.get_artist_by_slug(slug)
            if status == "clear":
                removed = radar_service.clear_entry(artist)
                click.echo("Cleared." if removed else "There was nothing to clear.")
                return
            expires_on = None
            if days is not None:
                expires_on = (utcnow().date() + timedelta(days=days)).isoformat()
            radar_service.set_entry(artist, status, note or None, expires_on)
        except AppError as err:
            raise _fail(err) from err
        click.echo(f"Saved: {slug} is now '{status}'.")

    @app.cli.command("radar-show")
    @click.option("--limit", default=20, show_default=True)
    def radar_show(limit):
        """Print the current Radar with the reasons behind each artist."""
        items, total = radar_service.build_radar(limit)
        if not items:
            click.echo("The Radar is empty. Add artists, run the collectors, or make an editor's pick.")
            return
        click.echo(f"{total} artist(s) on the Radar.")
        for rank, (artist, _facts, evaluation) in enumerate(items, start=1):
            pick = "  [editor's pick]" if evaluation.editors_pick else ""
            click.echo(f"{rank}. {artist.name}  score {evaluation.score}{pick}")
            for component in evaluation.components:
                click.echo(f"     +{component.points} {component.detail}")

    @app.cli.command("radar-explain")
    @click.option("--slug", prompt=True)
    def radar_explain(slug):
        """Show why an artist is, or is not, on the Radar."""
        try:
            artist = artist_service.get_artist_by_slug(slug, include_archived=True)
            _, _facts, evaluation = radar_service.explain(artist.id)
        except AppError as err:
            raise _fail(err) from err
        verdict = "ON the Radar" if evaluation.appears else "NOT on the Radar"
        click.echo(
            f"{artist.name}: {verdict} (score {evaluation.score}, "
            f"needs {DEFAULT_RULES.min_score_to_appear} unless picked)"
        )
        for check in evaluation.checks:
            click.echo(f"  [{'ok' if check.passed else 'FAIL'}] {check.name}: {check.detail}")
        for component in evaluation.components:
            click.echo(f"  +{component.points} {component.name}: {component.detail}")

    @app.cli.command("review-matches")
    def review_matches():
        """Walk through pending MusicBrainz matches and confirm or reject each one."""
        rows, total = collection_service.list_candidates("pending", 1, 50)
        if not rows:
            click.echo("Nothing to review.")
            return
        click.echo(f"{total} candidate(s) waiting. Open each link and check it is the same artist.")
        linked = set()
        for candidate, artist in rows:
            if artist.id in linked:
                continue
            click.echo("")
            click.echo(f"Our artist:  {artist.name}")
            click.echo(
                f"MusicBrainz:  {candidate.external_name} | country {candidate.country or '?'} | "
                f"started {candidate.begin_year or '?'} | {candidate.disambiguation or 'no note'}"
            )
            click.echo(f"Check it:    https://musicbrainz.org/artist/{candidate.external_id}")
            choice = click.prompt(
                "Same artist? (y = link, n = reject, skip = decide later)",
                type=click.Choice(["y", "n", "skip"]),
                default="skip",
            )
            try:
                if choice == "y":
                    collection_service.confirm_candidate(candidate.id)
                    linked.add(artist.id)
                    click.echo("Linked.")
                elif choice == "n":
                    collection_service.reject_candidate(candidate.id)
                    click.echo("Rejected.")
            except AppError as err:
                click.echo(f"Could not save: {err.message}")

    @app.cli.command("generate-notifications")
    def generate_notifications():
        """Create notifications for recent releases and news (safe to run as often as you like)."""
        created = notification_service.generate_notifications()
        click.echo(
            f"Created {sum(created.values())} notification(s): "
            f"{created['song']} songs, {created['album']} albums, {created['news']} news."
        )

    @app.cli.command("cleanup-notifications")
    def cleanup_notifications():
        """Delete notifications that were read a long time ago."""
        removed = notification_service.cleanup_notifications()
        click.echo(f"Removed {removed} old read notification(s).")

    @app.cli.command("digest-preview")
    @click.option("--username", prompt=True)
    def digest_preview(username):
        """Show the email digest someone would get (nothing is sent)."""
        user = db.session.scalar(sa.select(User).where(User.username == username.strip().lower()))
        if user is None:
            raise click.ClickException("No such user.")
        digest = digest_service.build_digest(user)
        if digest is None:
            click.echo("Nothing new for this person.")
            return
        click.echo(digest["subject"])
        click.echo("")
        click.echo(digest["body"])

    @app.cli.command("tag-artist")
    @click.option("--slug", prompt=True)
    @click.option(
        "--genres",
        prompt="Genre slugs, separated by commas (leave empty to clear)",
        default="",
        show_default=False,
    )
    def tag_artist(slug, genres):
        """Set an artist's genres, replacing the current ones."""
        try:
            artist = artist_service.get_artist_by_slug(slug)
            slugs = [part.strip().lower() for part in genres.split(",") if part.strip()]
            updated = artist_service.update_artist(artist, {"genres": slugs})
        except AppError as err:
            raise _fail(err) from err
        names = ", ".join(g.name for g in sorted(updated.genres, key=lambda g: g.name)) or "no genres"
        click.echo(f"{updated.name} now has: {names}.")