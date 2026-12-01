import pytest
import sqlalchemy as sa

from app.errors import AuthenticationError, ConflictError, NotFoundError, ValidationError
from app.extensions import db
from app.models import (
    ArtistFollow,
    Comment,
    CommentReport,
    Notification,
    NotificationPreference,
    Reaction,
    User,
)
from app.services import (
    account_service,
    artist_service,
    auth_service,
    comment_service,
    follow_service,
    moderation_service,
    preference_service,
    reaction_service,
    song_service,
)

PASSWORD = "correct-horse-battery"
NEW_PASSWORD = "another-long-passphrase-9"


def make_user(number):
    return auth_service.register_user(f"fan{number}@example.com", f"fan_{number}", PASSWORD)


def make_song(title="Free Mind", artist=None):
    artist = artist or artist_service.create_artist({"name": f"Artist for {title}"})
    return song_service.create_song(
        {"title": title, "artists": [{"artist_id": artist.id, "role": "primary"}]}
    )


# ---------- changing the password ----------

def test_changing_the_password(app):
    fan = make_user(1)

    account_service.change_password(fan, PASSWORD, NEW_PASSWORD)

    assert fan.check_password(NEW_PASSWORD) and not fan.check_password(PASSWORD)
    with pytest.raises(AuthenticationError):
        auth_service.authenticate("fan_1", PASSWORD)
    assert auth_service.authenticate("fan_1", NEW_PASSWORD).id == fan.id


@pytest.mark.parametrize("current", ["wrong-password-1", "", None, 12345])
def test_the_current_password_must_be_right(app, current):
    fan = make_user(1)

    with pytest.raises(ValidationError) as excinfo:
        account_service.change_password(fan, current, NEW_PASSWORD)

    assert "current_password" in excinfo.value.details
    assert fan.check_password(PASSWORD)


@pytest.mark.parametrize("new", ["short", "password123", PASSWORD, None])
def test_the_new_password_must_be_acceptable(app, new):
    fan = make_user(1)

    with pytest.raises(ValidationError) as excinfo:
        account_service.change_password(fan, PASSWORD, new)

    assert "new_password" in excinfo.value.details
    assert fan.check_password(PASSWORD)


def test_the_sign_in_token_follows_the_password(app):
    fan = make_user(1)
    before = fan.session_token

    assert fan.session_token == before
    assert fan.get_id() == f"{fan.id}:{before}"

    account_service.change_password(fan, PASSWORD, NEW_PASSWORD)

    assert fan.session_token != before


# ---------- deleting an account ----------

def test_deleting_an_account_erases_personal_data_but_keeps_other_peoples_replies(app):
    fan, other = make_user(1), make_user(2)
    tems = artist_service.create_artist({"name": "Tems"})
    follow_service.follow_artist(fan, "tems")
    song = make_song("Free Mind", tems)
    preference_service.update_preferences(fan, {"email_digest": True})
    reaction_service.set_reaction(fan, song.id, "like")
    db.session.add(Notification(user_id=fan.id, artist_id=tems.id, kind="song", item_id=song.id))
    db.session.commit()
    parent = comment_service.create_comment(fan, song.id, {"body": "My opinion"})
    comment_service.create_comment(other, song.id, {"body": "A reply", "parent_id": parent.id})
    fan_id = fan.id

    account_service.delete_account(fan, PASSWORD)

    gone = db.session.get(User, fan_id)
    assert (gone.email, gone.username) == (f"deleted-{fan_id}", f"deleted-{fan_id}")
    assert (gone.is_active, gone.role, gone.password_hash) == (False, "user", "!")
    assert gone.deleted_at is not None and gone.muted_until is None
    for model in (Reaction, ArtistFollow, Notification, NotificationPreference):
        count = db.session.scalar(
            sa.select(sa.func.count()).select_from(model).where(model.user_id == fan_id)
        )
        assert count == 0, model.__name__

    erased = db.session.get(Comment, parent.id)
    assert erased.body == "" and erased.deleted_at is not None
    thread = comment_service.list_comments(song.id, 1, 20)["threads"][0]
    assert comment_service.comment_state(thread["comment"]) == "deleted"
    assert [r.body for r in thread["replies"]] == ["A reply"]

    again = auth_service.register_user("fan1@example.com", "fan_1", PASSWORD)
    assert again.id != fan_id


@pytest.mark.parametrize("password", ["wrong-password-1", "", None])
def test_deleting_needs_the_right_password(app, password):
    fan = make_user(1)

    with pytest.raises(ValidationError):
        account_service.delete_account(fan, password)

    assert fan.is_active is True and fan.deleted_at is None and fan.username == "fan_1"


def test_the_only_administrator_cannot_delete_their_account(app):
    boss = make_user(1)
    boss.role = "admin"
    db.session.commit()

    with pytest.raises(ConflictError) as excinfo:
        account_service.delete_account(boss, PASSWORD)
    assert excinfo.value.code == "last_admin"

    second = make_user(2)
    second.role = "admin"
    db.session.commit()
    boss_id = boss.id
    account_service.delete_account(boss, PASSWORD)

    assert db.session.get(User, boss_id).role == "user"


def test_a_deleted_account_cannot_sign_in(app):
    fan = make_user(1)
    fan_id = fan.id
    account_service.delete_account(fan, PASSWORD)

    for identifier in ("fan_1", "fan1@example.com", f"deleted-{fan_id}"):
        with pytest.raises(AuthenticationError):
            auth_service.authenticate(identifier, PASSWORD)


def test_open_reports_on_the_comments_of_a_deleted_account_are_closed(app):
    fan, reporter, song = make_user(1), make_user(2), make_song()
    comment = comment_service.create_comment(fan, song.id, {"body": "Borderline"})
    moderation_service.report_comment(reporter, comment.id, "abuse")

    account_service.delete_account(fan, PASSWORD)

    assert db.session.scalar(sa.select(CommentReport)).status == "reviewed"


# ---------- public profiles ----------

def test_a_profile_counts_only_visible_comments_on_public_songs(app):
    fan, other = make_user(1), make_user(2)
    song, hidden_song = make_song("Free Mind"), make_song("Hidden Song")
    comment_service.create_comment(fan, song.id, {"body": "Shown"})
    deleted = comment_service.create_comment(fan, song.id, {"body": "Deleted later"})
    comment_service.delete_comment(fan, deleted.id)
    flagged = comment_service.create_comment(fan, song.id, {"body": "Flagged"})
    flagged.status = "hidden"
    db.session.commit()
    comment_service.create_comment(fan, hidden_song.id, {"body": "On an archived song"})
    song_service.archive_song(hidden_song)
    comment_service.create_comment(other, song.id, {"body": "Someone else"})

    profile = account_service.get_profile("FAN_1")
    items, total = account_service.profile_comments("fan_1", 1, 10)

    assert profile["username"] == "fan_1" and profile["comments"] == 1
    assert profile["joined_at"] is not None
    assert total == 1
    assert [(c.body, s.title) for c, s in items] == [("Shown", "Free Mind")]


def test_unknown_disabled_and_deleted_users_have_no_profile(app):
    fan, disabled, leaver = make_user(1), make_user(2), make_user(3)
    disabled.is_active = False
    db.session.commit()
    leaver_id = leaver.id
    account_service.delete_account(leaver, PASSWORD)

    assert account_service.get_profile("fan_1")["username"] == "fan_1"
    for name in ("nobody", "fan_2", "fan_3", f"deleted-{leaver_id}", "", None):
        with pytest.raises(NotFoundError):
            account_service.get_profile(name)
        with pytest.raises(NotFoundError):
            account_service.profile_comments(name, 1, 10)


def test_profile_comments_are_newest_first_and_paginated(app):
    fan, song = make_user(1), make_song()
    for number in range(1, 4):
        comment_service.create_comment(fan, song.id, {"body": f"Comment {number}"})

    first, total = account_service.profile_comments("fan_1", 1, 2)
    second, _ = account_service.profile_comments("fan_1", 2, 2)

    assert total == 3
    assert [c.body for c, _ in first] == ["Comment 3", "Comment 2"]
    assert [c.body for c, _ in second] == ["Comment 1"]