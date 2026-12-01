from flask import jsonify, request, session
from flask_login import current_user, login_required, login_user, logout_user

from app.api import bp
from app.errors import ValidationError
from app.extensions import limiter
from app.security import user_or_ip_key
from app.services import account_service
from app.utils.pagination import get_pagination
from app.utils.validation import require_fields


def _me():
    return current_user._get_current_object()


def _only(data, allowed):
    unknown = [key for key in data if key not in allowed]
    if unknown:
        raise ValidationError("Unknown fields.", details={k: "Unknown field." for k in unknown})


@bp.post("/me/password")
@login_required
@limiter.limit("5 per hour", key_func=user_or_ip_key)
def change_password():
    data = request.get_json(silent=True)
    require_fields(data, ["current_password", "new_password"])
    _only(data, ("current_password", "new_password"))
    user = _me()
    account_service.change_password(user, data["current_password"], data["new_password"])
    login_user(user)  # this device gets a fresh cookie; every other device is signed out
    session.permanent = True
    return jsonify(data={"message": "Password changed. Other devices have been signed out."})


@bp.post("/me/delete-account")
@login_required
@limiter.limit("5 per hour", key_func=user_or_ip_key)
def delete_account():
    data = request.get_json(silent=True)
    require_fields(data, ["password"])
    _only(data, ("password",))
    account_service.delete_account(_me(), data["password"])
    logout_user()
    return jsonify(data={"message": "Your account has been deleted."})


@bp.get("/users/<username>")
def public_profile(username):
    profile = account_service.get_profile(username)
    return jsonify(
        data={
            "username": profile["username"],
            "joined_at": profile["joined_at"].isoformat(),
            "comments": profile["comments"],
        }
    )


@bp.get("/users/<username>/comments")
def public_profile_comments(username):
    page, per_page = get_pagination(request.args)
    items, total = account_service.profile_comments(username, page, per_page)
    return jsonify(
        data=[
            {
                "id": comment.id,
                "body": comment.body,
                "created_at": comment.created_at.isoformat(),
                "edited_at": comment.edited_at.isoformat() if comment.edited_at else None,
                "song": {"id": song.id, "title": song.title},
            }
            for comment, song in items
        ],
        meta={"page": page, "per_page": per_page, "total": total},
    )