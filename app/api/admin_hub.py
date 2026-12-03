from flask import current_app, jsonify, request
from flask_login import current_user

from app.api import bp
from app.errors import ValidationError
from app.security import admin_required
from app.services import genre_service, overview_service
from app.utils.validation import require_fields


@bp.get("/admin/overview")
@admin_required
def admin_overview():
    return jsonify(data=overview_service.overview())


@bp.post("/admin/genres")
@admin_required
def admin_create_genre():
    data = request.get_json(silent=True)
    require_fields(data, ["name"])
    unknown = [key for key in data if key != "name"]
    if unknown:
        raise ValidationError("Unknown fields.", details={k: "Unknown field." for k in unknown})
    genre = genre_service.create_genre(data["name"])
    current_app.logger.info("admin=%s created genre=%s", current_user.id, genre.id)
    return jsonify(data={"id": genre.id, "name": genre.name, "slug": genre.slug}), 201