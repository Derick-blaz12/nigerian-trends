from datetime import timedelta

import pytest
import sqlalchemy as sa

from app.extensions import db
from app.models import Notification
from app.models.mixins import utcnow
from app.services import (
    artist_service,
    auth_service,
    follow_service,
    notification_service,
    song_service,
)

PASSWORD = "correct-horse-battery"


def make_user(number=1):
    return auth_service.register_user(f"fan{number}@example.com", f"fan_{number}", PASSWORD)


def make_followed_song(user, title="Free Mind"):
    tems = artist_service.create_artist({"name": "Tems"})
    follow_service.follow_artist(user, "tems")
    return song_service.create_song(
        {
            "title": title,
            "release_date": (utcnow().date() - timedelta(days=1)).isoformat(),
            "artists": [{"artist_id": tems.id, "role": "primary"}],
        }
    )


def run(app, *args):
    return app.test_cli_runner().invoke(args=list(args))


def notification_count():
    return db.session.scalar(sa.select(sa.func.count()).select_from(Notification))


@pytest.mark.parametrize("path", ["/following", "/notifications", "/settings"])
def test_follow_pages_render_the_html_shell(client, path):
    response = client.get(path)
    assert response.status_code == 200
    assert response.mimetype == "text/html"
    assert "default-src 'self'" in response.headers["Content-Security-Policy"]
    assert b'id="account"' in response.data
    assert b"/static/js/follow.js" in response.data


def test_the_follow_script_is_served(client):
    assert client.get("/static/js/follow.js").status_code == 200


def test_the_generate_command_creates_notifications_and_is_safe_to_repeat(app):
    make_followed_song(make_user(1))

    first = run(app, "generate-notifications")
    assert first.exit_code == 0, first.output
    assert "Created 1 notification(s): 1 songs, 0 albums, 0 news." in first.output

    second = run(app, "generate-notifications")
    assert second.exit_code == 0, second.output
    assert "Created 0 notification(s)" in second.output
    assert notification_count() == 1


def test_the_cleanup_command_removes_old_read_notifications(app):
    make_followed_song(make_user(1))
    notification_service.generate_notifications()
    (old,) = db.session.scalars(sa.select(Notification)).all()
    old.read_at = utcnow() - timedelta(days=100)
    db.session.commit()

    result = run(app, "cleanup-notifications")

    assert result.exit_code == 0, result.output
    assert "Removed 1 old read notification(s)." in result.output
    assert notification_count() == 0


def test_the_digest_preview_command_shows_what_would_be_sent(app):
    make_followed_song(make_user(1))
    notification_service.generate_notifications()

    result = run(app, "digest-preview", "--username", "fan_1")

    assert result.exit_code == 0, result.output
    assert "1 new thing from artists you follow" in result.output
    assert 'Tems: new song "Free Mind"' in result.output


def test_the_digest_preview_command_handles_quiet_and_unknown_users(app):
    make_user(1)

    quiet = run(app, "digest-preview", "--username", "fan_1")
    assert quiet.exit_code == 0
    assert "Nothing new" in quiet.output

    unknown = run(app, "digest-preview", "--username", "nobody")
    assert unknown.exit_code != 0
    assert "No such user" in unknown.output