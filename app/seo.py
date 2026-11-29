import re

from flask import current_app

SITE_NAME = "Nigerian Trends"
DEFAULT_DESCRIPTION = (
    "Discover emerging Nigerian artists, fresh songs and what the community is loving."
)
MAX_DESCRIPTION = 160


def absolute_url(path):
    """A full link for a site path. Full links (https://...) are returned as they are."""
    if not path:
        return None
    if path.startswith(("http://", "https://")):
        return path
    return current_app.config["SITE_URL"] + (path if path.startswith("/") else "/" + path)


def clean_description(text):
    """One tidy line, short enough for a link preview."""
    if not text:
        return DEFAULT_DESCRIPTION
    flat = re.sub(r"\s+", " ", str(text)).strip()
    if not flat:
        return DEFAULT_DESCRIPTION
    if len(flat) <= MAX_DESCRIPTION:
        return flat
    cut = flat[: MAX_DESCRIPTION - 1].rsplit(" ", 1)[0].rstrip(" ,.;:-")
    return cut + "…"


def page_meta(title=None, description=None, path="/", image=None, kind="website", noindex=False):
    """Everything the page head needs: title, link-preview tags and search-engine hints."""
    return {
        "title": f"{title} | {SITE_NAME}" if title else SITE_NAME,
        "og_title": title or SITE_NAME,
        "description": clean_description(description),
        "url": absolute_url(path),
        "image": absolute_url(image),
        "type": kind,
        "noindex": noindex,
        "site_name": SITE_NAME,
    }


def credit_line(song):
    """'Tems feat. Asake': the public credits of a song, as one line."""
    primary = [
        c.artist.name for c in song.credits
        if c.role == "primary" and c.artist.archived_at is None
    ]
    featured = [
        c.artist.name for c in song.credits
        if c.role == "featured" and c.artist.archived_at is None
    ]
    line = ", ".join(primary)
    if featured:
        line += " feat. " + ", ".join(featured)
    return line