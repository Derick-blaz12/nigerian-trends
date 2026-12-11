from flask import current_app, jsonify, request
from flask_login import current_user

from app.api import bp
from app.extensions import db
from app.models import Artist
from app.security import admin_required
from app.services import lead_service
from app.utils.pagination import get_pagination


def serialize_lead(lead):
    artist_slug = None
    if lead.artist_id:
        artist = db.session.get(Artist, lead.artist_id)
        artist_slug = artist.slug if artist else None
    return {
        "id": lead.id,
        "name": lead.name,
        "status": lead.status,
        "source": lead.source,
        "listeners": lead.listeners,
        "playcount": lead.playcount,
        "mbid": lead.mbid,
        "url": lead.url,
        "tags": lead.tags,
        "artist_id": lead.artist_id,
        "artist_slug": artist_slug,
    }


@bp.get("/admin/leads")
@admin_required
def admin_list_leads():
    page, per_page = get_pagination(request.args)
    rows, total = lead_service.list_leads(request.args.get("status", "new"), page, per_page)
    return jsonify(
        data=[serialize_lead(lead) for lead in rows],
        meta={"page": page, "per_page": per_page, "total": total},
    )


@bp.post("/admin/leads/<int:lead_id>/add")
@admin_required
def admin_add_lead(lead_id):
    lead, artist = lead_service.add_lead(lead_id)
    current_app.logger.info("admin=%s added lead=%s as artist=%s", current_user.id, lead.id, artist.id)
    return jsonify(data=serialize_lead(lead))


@bp.post("/admin/leads/<int:lead_id>/dismiss")
@admin_required
def admin_dismiss_lead(lead_id):
    lead = lead_service.dismiss_lead(lead_id)
    return jsonify(data=serialize_lead(lead))