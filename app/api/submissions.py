from flask import current_app, jsonify, request
from flask_login import current_user, login_required

from app.api import bp
from app.errors import ValidationError
from app.extensions import db, limiter
from app.models import Artist
from app.security import admin_required, user_or_ip_key
from app.services import submission_service
from app.utils.pagination import get_pagination
from app.utils.validation import require_fields


def _me():
    return current_user._get_current_object()


def _iso(value):
    return value.isoformat() if value else None


def serialize_submission(submission, admin=False, username=None):
    artist_slug = None
    if submission.artist_id:
        artist = db.session.get(Artist, submission.artist_id)
        artist_slug = artist.slug if artist else None
    data = {
        "id": submission.id,
        "status": submission.status,
        "name": submission.name,
        "origin_city": submission.origin_city,
        "debut_year": submission.debut_year,
        "bio": submission.bio,
        "genres": submission.genres,
        "links": submission.links,
        "releases": submission.releases,
        "note": submission.note,
        "photo_url": submission.photo_url,
        "review_note": submission.review_note,
        "artist_slug": artist_slug,
        "created_at": _iso(submission.created_at),
        "reviewed_at": _iso(submission.reviewed_at),
    }
    if admin:
        data["user_id"] = submission.user_id
        data["username"] = username
        data["photo_rights_confirmed"] = submission.photo_rights_confirmed
    return data


# ---------- members ----------

@bp.get("/me/submissions")
@login_required
def my_submissions():
    items = submission_service.list_for_user(_me())
    return jsonify(data=[serialize_submission(s) for s in items])


@bp.post("/me/submissions")
@login_required
@limiter.limit("5 per hour", key_func=user_or_ip_key)
def create_submission():
    submission = submission_service.create_submission(_me(), request.get_json(silent=True))
    current_app.logger.info("user=%s sent submission=%s", current_user.id, submission.id)
    return jsonify(data=serialize_submission(submission)), 201


@bp.post("/me/submissions/<int:submission_id>/photo")
@login_required
@limiter.limit("10 per hour", key_func=user_or_ip_key)
def upload_submission_photo(submission_id):
    upload = request.files.get("image")
    if upload is None or not upload.filename:
        raise ValidationError(
            "An image file is required.",
            details={"image": "Attach a file in the 'image' form field."},
        )
    confirmed = (request.form.get("rights_confirmed") or "").strip().lower() in ("true", "1", "yes", "on")
    data = upload.read(current_app.config["MAX_IMAGE_BYTES"] + 1)
    submission = submission_service.set_photo(_me(), submission_id, data, confirmed)
    return jsonify(data=serialize_submission(submission))


@bp.post("/me/submissions/<int:submission_id>/withdraw")
@login_required
def withdraw_submission(submission_id):
    submission = submission_service.withdraw(_me(), submission_id)
    return jsonify(data=serialize_submission(submission))


# ---------- editors ----------

@bp.get("/admin/submissions")
@admin_required
def admin_list_submissions():
    page, per_page = get_pagination(request.args)
    rows, total = submission_service.list_for_review(
        request.args.get("status", "pending"), page, per_page
    )
    return jsonify(
        data=[serialize_submission(s, admin=True, username=name) for s, name in rows],
        meta={"page": page, "per_page": per_page, "total": total},
    )


@bp.get("/admin/submissions/<int:submission_id>")
@admin_required
def admin_get_submission(submission_id):
    submission, username = submission_service.get_for_review(submission_id)
    return jsonify(data=serialize_submission(submission, admin=True, username=username))


@bp.post("/admin/submissions/<int:submission_id>/approve")
@admin_required
def admin_approve_submission(submission_id):
    submission, artist, warnings = submission_service.approve(_me(), submission_id)
    current_app.logger.info(
        "admin=%s approved submission=%s as artist=%s", current_user.id, submission.id, artist.id
    )
    _, username = submission_service.get_for_review(submission.id)
    data = serialize_submission(submission, admin=True, username=username)
    data["warnings"] = warnings
    return jsonify(data=data)


@bp.post("/admin/submissions/<int:submission_id>/reject")
@admin_required
def admin_reject_submission(submission_id):
    data = request.get_json(silent=True)
    require_fields(data, ["note"])
    unknown = [key for key in data if key != "note"]
    if unknown:
        raise ValidationError("Unknown fields.", details={k: "Unknown field." for k in unknown})
    submission = submission_service.reject(_me(), submission_id, data["note"])
    current_app.logger.info("admin=%s rejected submission=%s", current_user.id, submission.id)
    _, username = submission_service.get_for_review(submission.id)
    return jsonify(data=serialize_submission(submission, admin=True, username=username))