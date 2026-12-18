import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATH = ROOT / "data" / "seed_artists.csv"
TIERS = ("established", "rising", "emerging")


def _rows():
    with PATH.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def test_the_seed_list_is_well_formed():
    rows = _rows()
    assert len(rows) >= 100
    assert {"name", "country", "tier"} <= set(rows[0].keys())
    for row in rows:
        assert row["name"].strip(), row
        assert len(row["country"]) == 2 and row["country"].isupper(), row["name"]
        assert row["tier"] in TIERS, row["name"]


def test_the_seed_list_has_no_duplicate_names():
    names = [row["name"].strip().lower() for row in _rows()]
    assert len(names) == len(set(names))