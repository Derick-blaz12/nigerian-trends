from pathlib import Path

import pytest
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import Artist
from app.services import artist_service

ROOT = Path(__file__).resolve().parents[1]


def test_a_new_artist_starts_as_emerging_with_no_source(app):
    with app.app_context():
        artist = artist_service.create_artist({"name": "Tier Test One"})
        assert artist.tier == "emerging"
        assert artist.origin_country is None
        assert artist.source is None


def test_all_three_tiers_are_accepted(app):
    with app.app_context():
        artist = artist_service.create_artist({"name": "Tier Test Two"})
        for tier in ("established", "rising", "emerging"):
            artist.tier = tier
            db.session.commit()
            assert db.session.get(Artist, artist.id).tier == tier


def test_the_database_refuses_an_unknown_tier(app):
    with app.app_context():
        artist = artist_service.create_artist({"name": "Tier Test Three"})
        artist.tier = "superstar"
        with pytest.raises(IntegrityError):
            db.session.commit()
        db.session.rollback()


def test_the_tier_migration_is_complete():
    files = list((ROOT / "migrations" / "versions").glob("*artist_tier*.py"))
    assert len(files) == 1
    text = files[0].read_text(encoding="utf-8-sig")
    assert "PASTE_HEAD" not in text
    assert "ck_artists_tier" in text and "origin_country" in text and '"source"' in text