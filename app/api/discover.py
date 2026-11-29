from flask import jsonify, request

from app.api import bp
from app.api.serializers import (
    serialize_album_summary,
    serialize_artist_summary,
    serialize_song_summary,
)
from app.services import discover_service
from app.utils.pagination import get_pagination


def _public(response):
    response.headers["Cache-Control"] = "public, max-age=300"
    return response


@bp.get("/discover/genres")
def discover_genres():
    return _public(jsonify(data=discover_service.genre_counts()))


@bp.get("/discover/releases")
def discover_releases():
    page, per_page = get_pagination(request.args)
    items, total = discover_service.new_releases(
        request.args.get("genre"),
        request.args.get("kind", "all"),
        request.args.get("when", "new"),
        page,
        per_page,
    )
    data = [
        {
            "kind": item["kind"],
            "date": item["date"].isoformat(),
            "item": (
                serialize_song_summary(item["obj"])
                if item["kind"] == "song"
                else serialize_album_summary(item["obj"])
            ),
        }
        for item in items
    ]
    return _public(jsonify(data=data, meta={"page": page, "per_page": per_page, "total": total}))


@bp.get("/discover/artists")
def discover_artists():
    page, per_page = get_pagination(request.args)
    artists, total = discover_service.recent_artists(request.args.get("genre"), page, per_page)
    return _public(
        jsonify(
            data=[serialize_artist_summary(artist) for artist in artists],
            meta={"page": page, "per_page": per_page, "total": total},
        )
    )