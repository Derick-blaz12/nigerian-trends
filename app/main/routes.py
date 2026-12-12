import sqlalchemy as sa
from flask import (
    abort,
    current_app,
    jsonify,
    make_response,
    render_template,
    request,
    send_from_directory,
)
from sqlalchemy.exc import SQLAlchemyError

from app.errors import AppError, NotFoundError
from app.extensions import db
from app.main import bp
from app.seo import SITE_NAME, credit_line, page_meta
from app.services import (
    account_service,
    album_service,
    artist_service,
    song_service,
    update_service,
)


def _page(template, **meta_args):
    return render_template(template, meta=page_meta(**meta_args))


@bp.after_request
def page_security_headers(response):
    """HTML pages may only load scripts, styles and images from this site."""
    if response.mimetype == "text/html":
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; "
            "frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
        )
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


@bp.route("/")
def index():
    """The homepage for browsers (and link-preview bots). Tools that send no Accept header,
    or ask for JSON, still get the plain status answer."""
    best = request.accept_mimetypes.best
    if best is None or best == "application/json":
        response = jsonify(message="Nigerian Trends & Discovery Platform", status="running")
    else:
        response = make_response(_page("home.html", path="/"))
    response.vary.add("Accept")
    return response


@bp.route("/health")
def health():
    return jsonify(status="ok")


@bp.route("/health/db")
def health_db():
    try:
        db.session.execute(sa.text("SELECT 1"))
    except SQLAlchemyError:
        current_app.logger.exception("Database health check failed")
        raise AppError(
            "Database unavailable.", status_code=503, code="database_unavailable"
        ) from None
    return jsonify(status="ok", database="up")


@bp.get("/media/<path:filename>")
def media(filename):
    """Serves uploaded images in development. Phase 14 replaces this with object storage."""
    response = send_from_directory(
        current_app.config["UPLOAD_DIR"], filename, max_age=60 * 60 * 24 * 30
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


# ---------- pages about one thing: real 404s and link-preview tags ----------

@bp.get("/artists/<slug>")
def artist_page(slug):
    try:
        artist = artist_service.get_artist_by_slug(slug)
    except NotFoundError:
        abort(404)
    return _page(
        "artist.html",
        title=artist.name,
        description=artist.bio or f"Songs, albums and news from {artist.name}.",
        path=f"/artists/{artist.slug}",
        image=artist.image_url,
        kind="profile",
    )


@bp.get("/songs/<int:song_id>")
def song_page(song_id):
    try:
        song = song_service.get_song(song_id)
    except NotFoundError:
        abort(404)
    line = credit_line(song)
    primary = next(
        (c.artist for c in song.credits if c.role == "primary" and c.artist.archived_at is None),
        None,
    )
    return _page(
        "song.html",
        title=f"{song.title} - {line}",
        description=f"Discover {song.title} by {line}, and join the conversation.",
        path=f"/songs/{song.id}",
        image=primary.image_url if primary else None,
        kind="music.song",
    )


@bp.get("/albums/<int:album_id>")
def album_page(album_id):
    try:
        album = album_service.get_album(album_id)
    except NotFoundError:
        abort(404)
    label = "EP" if album.album_type == "ep" else album.album_type.capitalize()
    return _page(
        "album.html",
        title=f"{album.title} - {album.artist.name}",
        description=f"{label} by {album.artist.name}. See the tracklist and where to listen.",
        path=f"/albums/{album.id}",
        image=album.cover_url or album.artist.image_url,
        kind="music.album",
    )


@bp.get("/news/<int:update_id>")
def news_item_page(update_id):
    try:
        update = update_service.get_update(update_id)
    except NotFoundError:
        abort(404)
    return _page(
        "news_item.html",
        title=update.title,
        description=update.summary or update.body,
        path=f"/news/{update.id}",
        image=update.artist.image_url,
        kind="article",
    )


@bp.get("/u/<username>")
def profile_page(username):
    try:
        user = account_service.find_active_user(username)
    except NotFoundError:
        abort(404)
    return _page(
        "profile.html",
        title=f"@{user.username}",
        description=f"@{user.username} on {SITE_NAME}.",
        path=f"/u/{user.username}",
        noindex=True,
    )


# ---------- general pages ----------

@bp.get("/news")
def news_page():
    return _page(
        "news.html", title="News", path="/news",
        description="The latest news from Nigerian artists.",
    )


@bp.get("/discover")
def discover_page():
    return _page(
        "discover.html", title="Discover", path="/discover",
        description="Browse new Nigerian songs, albums and artists by genre.",
    )


@bp.get("/radar")
def radar_page():
    return _page(
        "radar.html", title="Next Up Radar", path="/radar",
        description="Emerging Nigerian artists, picked by open rules, with the reasons shown.",
    )


@bp.get("/charts")
def charts_page():
    return _page(
        "charts.html", title="Community charts", path="/charts",
        description="The songs our listeners are recommending right now.",
    )


@bp.get("/discussions")
def discussions_page():
    return _page(
        "discussions.html", title="Discussions", path="/discussions",
        description="What listeners are saying about Nigerian music.",
    )


@bp.get("/search")
def search_page():
    return _page("search.html", title="Search", path="/search", noindex=True)


@bp.get("/login")
def login_page():
    return _page("login.html", title="Log in", path="/login", noindex=True)


@bp.get("/register")
def register_page():
    return _page("register.html", title="Sign up", path="/register", noindex=True)


@bp.get("/following")
def following_page():
    return _page("following.html", title="Following", path="/following", noindex=True)


@bp.get("/notifications")
def notifications_page():
    return _page("notifications.html", title="Notifications", path="/notifications", noindex=True)


@bp.get("/settings")
def settings_page():
    return _page("settings.html", title="Settings", path="/settings", noindex=True)


@bp.get("/account")
def account_page():
    return _page("account.html", title="Your account", path="/account", noindex=True)


@bp.get("/admin/editorial")
def editorial_dashboard():
    """The page itself holds no data. Everything it shows comes from admin-only API calls."""
    response = make_response(
        _page("admin_editorial.html", title="Editorial dashboard", path="/admin/editorial", noindex=True)
    )
    response.headers["Cache-Control"] = "no-store"
    return response

@bp.get("/admin")
@bp.get("/admin/artists")
@bp.get("/admin/artists/<int:item_id>")
@bp.get("/admin/albums")
@bp.get("/admin/albums/<int:item_id>")
@bp.get("/admin/songs")
@bp.get("/admin/songs/<int:item_id>")
@bp.get("/admin/moderation")
@bp.get("/admin/radar")
@bp.get("/admin/radar/<int:item_id>")
@bp.get("/admin/matches")
@bp.get("/admin/runs")
@bp.get("/admin/submissions")
@bp.get("/admin/leads")
def admin_hub(item_id=None):
    """The admin area is one shell. Everything it shows comes from admin-only API calls."""
    response = make_response(_page("admin.html", title="Admin", path="/admin", noindex=True))
    response.headers["Cache-Control"] = "no-store"
    return response

@bp.get("/submit")
def submit_page():
    """Members tell us about an artist. Everything on the page comes from member API calls."""
    return _page("submit.html", title="List your music", path="/submit", noindex=True)

@bp.get("/artists")
def artists_page():
    return _page(
        "artists.html", title="Artists", path="/artists",
        description="Browse artists by name or genre, from emerging African acts to new names worldwide.",
    )