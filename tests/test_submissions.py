import io
from datetime import timedelta
from pathlib import Path

import pytest
import sqlalchemy as sa
from sqlalchemy.exc import IntegrityError

from app.errors import ConflictError, ForbiddenError, NotFoundError, ValidationError
from app.extensions import db
from app.models import Album, ArtistSubmission, Song, User
from app.models.mixins import utcnow
from app.services import artist_service, genre_service, link_service, submission_service

SPOTIFY = {"platform": "spotify", "url": "https://open.spotify.com/artist/abc123"}


def make_user(name="singer_one", role="user"):
    user = User(email=f"{name}@example.com", username=name, role=role)
    user.set_password("a-long-password-1")
    db.session.add(user)
    db.session.commit()
    return user


def submit(user, **extra):
    data = {"name": "Fresh Voice"}
    data.update(extra)
    return submission_service.create_submission(user, data)


def stored_file(app, url):
    relative = url[len(app.config["MEDIA_URL"].rstrip("/")) + 1:]
    return Path(app.config["UPLOAD_DIR"]) / relative


# ---------- sending a submission ----------

def test_a_submission_is_saved_as_pending_with_clean_fields(app):
    genre_service.create_genre("Afrobeats")
    user = make_user()
    release = {"title": "First Song", "kind": "song", "release_date": "2024-05-01"}

    submission = submit(
        user, origin_city="Lagos", debut_year=2022, bio="Writes at night.",
        genres=["afrobeats"], links=[SPOTIFY], releases=[release], note="Hello team",
    )

    assert submission.status == "pending"
    assert submission.user_id == user.id
    assert submission.name == "Fresh Voice"
    assert submission.genres == ["afrobeats"]
    assert submission.links == [SPOTIFY]
    assert submission.releases == [release]
    assert submission.note == "Hello team"


def test_a_name_is_required(app):
    with pytest.raises(ValidationError):
        submission_service.create_submission(make_user(), {"origin_city": "Lagos"})


def test_unknown_fields_are_refused(app):
    with pytest.raises(ValidationError):
        submission_service.create_submission(make_user(), {"name": "Fresh Voice", "role": "admin"})


def test_only_one_submission_can_wait_for_review(app):
    user = make_user()
    submit(user, name="First Act")
    with pytest.raises(ConflictError):
        submit(user, name="Second Act")


def test_a_name_already_on_the_site_is_refused(app):
    artist_service.create_artist({"name": "Rema"})
    with pytest.raises(ConflictError):
        submit(make_user(), name="REMA")


def test_muted_members_cannot_submit(app):
    user = make_user()
    user.muted_until = utcnow() + timedelta(days=1)
    db.session.commit()
    with pytest.raises(ForbiddenError):
        submit(user)


def test_bad_links_are_refused(app):
    with pytest.raises(ValidationError):
        submit(make_user(), links=[{"platform": "spotify", "url": "https://example.com/x"}])


def test_too_many_releases_are_refused(app):
    releases = [{"title": f"Song {n}", "kind": "song"} for n in range(11)]
    with pytest.raises(ValidationError):
        submit(make_user(), releases=releases)


def test_release_kind_must_be_known(app):
    with pytest.raises(ValidationError):
        submit(make_user(), releases=[{"title": "Odd One", "kind": "podcast"}])


def test_unknown_genres_are_refused(app):
    with pytest.raises(ValidationError):
        submit(make_user(), genres=["not-a-genre"])


def test_debut_year_must_be_realistic(app):
    user = make_user()
    with pytest.raises(ValidationError):
        submit(user, debut_year=1800)
    with pytest.raises(ValidationError):
        submit(user, debut_year="2020")


# ---------- the photo ----------

def test_a_photo_needs_the_rights_confirmation(app, make_image):
    user = make_user()
    submission = submit(user)
    with pytest.raises(ValidationError):
        submission_service.set_photo(user, submission.id, make_image(), False)


def test_a_confirmed_photo_is_stored_and_cleaned(app, make_image):
    user = make_user()
    submission = submit(user)

    submission = submission_service.set_photo(user, submission.id, make_image(size=(800, 600)), True)

    assert submission.photo_rights_confirmed is True
    assert submission.photo_url.endswith(".jpg")
    path = stored_file(app, submission.photo_url)
    assert path.exists()
    assert path.read_bytes()[:2] == b"\xff\xd8"


def test_only_the_owner_can_add_a_photo(app, make_image):
    submission = submit(make_user())
    other = make_user("other_one")
    with pytest.raises(NotFoundError):
        submission_service.set_photo(other, submission.id, make_image(), True)


def test_a_file_that_is_not_an_image_is_refused(app):
    user = make_user()
    submission = submit(user)
    with pytest.raises(ValidationError):
        submission_service.set_photo(user, submission.id, b"definitely not an image", True)


# ---------- withdrawing ----------

def test_withdrawing_marks_it_and_removes_the_photo(app, make_image):
    user = make_user()
    submission = submit(user)
    submission = submission_service.set_photo(user, submission.id, make_image(), True)
    path = stored_file(app, submission.photo_url)
    assert path.exists()

    submission = submission_service.withdraw(user, submission.id)

    assert submission.status == "withdrawn"
    assert submission.photo_url is None
    assert not path.exists()


def test_nobody_else_can_withdraw_it(app):
    submission = submit(make_user())
    with pytest.raises(NotFoundError):
        submission_service.withdraw(make_user("other_one"), submission.id)


def test_an_approved_submission_cannot_be_withdrawn(app):
    user = make_user()
    admin = make_user("boss_one", "admin")
    submission = submit(user)
    submission_service.approve(admin, submission.id)
    with pytest.raises(ConflictError):
        submission_service.withdraw(user, submission.id)


# ---------- approving ----------

def test_approving_creates_the_artist_with_everything(app, make_image):
    genre_service.create_genre("Afrobeats")
    user = make_user()
    admin = make_user("boss_one", "admin")
    submission = submit(
        user, origin_city="Lagos", debut_year=2022, bio="Writes at night.", genres=["afrobeats"],
        links=[SPOTIFY],
        releases=[
            {"title": "First Song", "kind": "song", "release_date": "2024-05-01"},
            {"title": "Debut EP", "kind": "ep"},
        ],
    )
    submission_service.set_photo(user, submission.id, make_image(), True)

    submission, artist, warnings = submission_service.approve(admin, submission.id)

    assert warnings == []
    assert submission.status == "approved"
    assert submission.artist_id == artist.id
    assert submission.reviewed_by == admin.id
    assert artist.name == "Fresh Voice"
    assert artist.origin_city == "Lagos"
    assert artist.debut_year == 2022
    assert [g.slug for g in artist.genres] == ["afrobeats"]
    assert artist.image_url == submission.photo_url
    assert [s.title for s in db.session.scalars(sa.select(Song)).all()] == ["First Song"]
    albums = db.session.scalars(sa.select(Album)).all()
    assert [(a.title, a.album_type) for a in albums] == [("Debut EP", "ep")]
    assert len(link_service.list_links("artist", artist.id)) == 1


def test_approving_reports_what_it_could_not_add(app):
    user = make_user()
    admin = make_user("boss_one", "admin")
    submission = submit(
        user,
        releases=[
            {"title": "Same Title", "kind": "album"},
            {"title": "Same Title", "kind": "album"},
        ],
    )

    submission, artist, warnings = submission_service.approve(admin, submission.id)

    assert submission.status == "approved"
    assert len(warnings) == 1
    assert "Same Title" in warnings[0]
    assert len(db.session.scalars(sa.select(Album)).all()) == 1


def test_approving_fails_when_the_name_was_taken_meanwhile(app):
    admin = make_user("boss_one", "admin")
    submission = submit(make_user(), name="Late Name")
    artist_service.create_artist({"name": "Late Name"})

    with pytest.raises(ConflictError):
        submission_service.approve(admin, submission.id)

    db.session.refresh(submission)
    assert submission.status == "pending"


def test_a_submission_can_only_be_decided_once(app):
    admin = make_user("boss_one", "admin")
    submission = submit(make_user())
    submission_service.approve(admin, submission.id)

    with pytest.raises(ConflictError):
        submission_service.approve(admin, submission.id)
    with pytest.raises(ConflictError):
        submission_service.reject(admin, submission.id, "Too late")


# ---------- rejecting ----------

def test_rejecting_needs_a_note(app):
    admin = make_user("boss_one", "admin")
    submission = submit(make_user())
    with pytest.raises(ValidationError):
        submission_service.reject(admin, submission.id, "")
    with pytest.raises(ValidationError):
        submission_service.reject(admin, submission.id, None)


def test_rejecting_saves_the_note_and_removes_the_photo(app, make_image):
    user = make_user()
    admin = make_user("boss_one", "admin")
    submission = submit(user)
    submission = submission_service.set_photo(user, submission.id, make_image(), True)
    path = stored_file(app, submission.photo_url)

    submission = submission_service.reject(admin, submission.id, "The photo is too small.")

    assert submission.status == "rejected"
    assert submission.review_note == "The photo is too small."
    assert submission.photo_url is None
    assert submission.reviewed_by == admin.id
    assert not path.exists()


def test_after_a_rejection_the_member_can_submit_again(app):
    user = make_user()
    admin = make_user("boss_one", "admin")
    first = submit(user, name="First Try")
    submission_service.reject(admin, first.id, "Please add your links.")

    second = submit(user, name="Second Try")

    assert second.status == "pending"


# ---------- lists ----------

def test_members_see_only_their_own_newest_first(app):
    user = make_user()
    admin = make_user("boss_one", "admin")
    first = submit(user, name="First Try")
    submission_service.reject(admin, first.id, "Not yet.")
    submit(user, name="Second Try")
    submit(make_user("other_one"), name="Someone Else")

    mine = submission_service.list_for_user(user)

    assert [s.name for s in mine] == ["Second Try", "First Try"]


def test_the_review_queue_filters_by_status_and_names_the_member(app):
    admin = make_user("boss_one", "admin")
    waiting = submit(make_user("singer_one"), name="Waiting Act")
    done = submit(make_user("singer_two"), name="Done Act")
    submission_service.approve(admin, done.id)

    rows, total = submission_service.list_for_review("pending", 1, 20)
    assert total == 1
    assert [(s.name, username) for s, username in rows] == [("Waiting Act", "singer_one")]

    rows, total = submission_service.list_for_review("approved", 1, 20)
    assert [s.name for s, _ in rows] == ["Done Act"]

    with pytest.raises(ValidationError):
        submission_service.list_for_review("nonsense", 1, 20)
    assert waiting.status == "pending"


# ---------- the database ----------

def test_the_database_refuses_a_photo_without_rights(app):
    user = make_user()
    db.session.add(
        ArtistSubmission(
            user_id=user.id, name="Sneaky", genres=[], links=[], releases=[],
            photo_url="/media/x.jpg", photo_rights_confirmed=False,
        )
    )
    with pytest.raises(IntegrityError):
        db.session.commit()
    db.session.rollback()


# ---------- through the API ----------

def test_anonymous_visitors_cannot_submit(client):
    response = client.post("/api/v1/me/submissions", json={"name": "Nobody"})
    assert response.status_code == 401


def test_a_member_can_submit_and_see_it_listed(user_client):
    created = user_client.post("/api/v1/me/submissions", json={"name": "Api Artist"})
    assert created.status_code == 201
    assert created.get_json()["data"]["status"] == "pending"

    listed = user_client.get("/api/v1/me/submissions").get_json()["data"]
    assert [item["name"] for item in listed] == ["Api Artist"]


def test_a_member_can_upload_a_photo(user_client, make_image):
    submission_id = user_client.post(
        "/api/v1/me/submissions", json={"name": "Photo Artist"}
    ).get_json()["data"]["id"]

    response = user_client.post(
        f"/api/v1/me/submissions/{submission_id}/photo",
        data={"image": (io.BytesIO(make_image()), "me.png"), "rights_confirmed": "true"},
        content_type="multipart/form-data",
    )

    assert response.status_code == 200
    assert response.get_json()["data"]["photo_url"]


def test_members_cannot_open_the_review_queue(user_client):
    assert user_client.get("/api/v1/admin/submissions").status_code == 403


def test_an_admin_can_approve_and_the_artist_appears(user_client, admin_client):
    created = user_client.post("/api/v1/me/submissions", json={"name": "Approved Act"})
    submission_id = created.get_json()["data"]["id"]

    response = admin_client.post(f"/api/v1/admin/submissions/{submission_id}/approve")

    assert response.status_code == 200
    data = response.get_json()["data"]
    assert data["status"] == "approved"
    assert data["warnings"] == []
    assert admin_client.get(f"/api/v1/artists/{data['artist_slug']}").status_code == 200


def test_an_admin_must_give_a_reason_to_reject(app, user_client, admin_client):
    member = db.session.scalar(sa.select(User).where(User.email == "fan@example.com"))
    submission = submit(member, name="Maybe Later")
    url = f"/api/v1/admin/submissions/{submission.id}/reject"

    assert admin_client.post(url, json={}).status_code == 422

    response = admin_client.post(url, json={"note": "Please add a link."})
    assert response.status_code == 200
    assert response.get_json()["data"]["status"] == "rejected"


def test_a_member_can_withdraw_through_the_api(app, user_client):
    member = db.session.scalar(sa.select(User).where(User.email == "fan@example.com"))
    submission = submit(member, name="Changed Mind")
    url = f"/api/v1/me/submissions/{submission.id}/withdraw"

    first = user_client.post(url)
    assert first.status_code == 200
    assert first.get_json()["data"]["status"] == "withdrawn"
    assert user_client.post(url).status_code == 409