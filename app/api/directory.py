from flask import jsonify, request

from app.api import bp
from app.api.serializers import serialize_artist_summary
from app.services import directory_service
from app.utils.pagination import get_pagination


def _public(response):
    response.headers["Cache-Control"] = "public, max-age=60"
    return response


@bp.get("/directory/artists")
def directory_artists():
    page, per_page = get_pagination(request.args)
    items, total = directory_service.list_artists(
        q=request.args.get("q"),
        genre=request.args.get("genre"),
        sort=request.args.get("sort", "name"),
        page=page,
        per_page=per_page,
    )
    return _public(
        jsonify(
            data=[serialize_artist_summary(artist) for artist in items],
            meta={"page": page, "per_page": per_page, "total": total},
        )
    )


@bp.get("/directory/genres")
def directory_genres():
    return _public(jsonify(data=directory_service.genre_counts()))