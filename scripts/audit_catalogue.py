"""Read-only audit of the artist catalogue. It prints a report and changes nothing.

Run from the project folder:   python scripts\\audit_catalogue.py
"""
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import create_engine, inspect, text  # noqa: E402
from wsgi import app  # noqa: E402

FAMOUS = [
    "Wizkid", "Davido", "Burna Boy", "Rema", "Asake", "Tems", "Ayra Starr", "Fireboy DML",
    "Omah Lay", "CKay", "Olamide", "Tiwa Savage", "Don Jazzy", "Kizz Daniel", "Joeboy",
    "Victony", "Ruger", "Oxlade", "BNXN", "Seyi Vibez", "Zinoleesky", "Naira Marley",
    "Phyno", "Mr Eazi", "Black Sherif", "Stonebwoy", "Sarkodie", "Tyla", "Diamond Platnumz",
    "Sauti Sol", "FOLA", "Mavo", "Shoday",
]
KEYWORDS = ("popular", "listener", "playcount", "play_count", "rank", "score", "tier",
            "source", "provenance", "verified", "mbid", "musicbrainz", "wikidata", "followers")
TEXT_TYPES = ("CHAR", "TEXT", "VARCHAR", "STRING")


def quote(name):
    return '"' + name.replace('"', '""') + '"'


def heading(title):
    print()
    print("=" * 70)
    print(title)
    print("=" * 70)


class Reader:
    """Runs read-only queries. A failing query prints a note and the report carries on."""

    def __init__(self, engine):
        self.conn = engine.connect()

    def rows(self, sql, **params):
        try:
            return self.conn.execute(text(sql), params).fetchall()
        except Exception as error:  # noqa: BLE001
            self.conn.rollback()
            print(f"    (query failed: {type(error).__name__}: {str(error).splitlines()[0][:100]})")
            return []

    def one(self, sql, **params):
        found = self.rows(sql, **params)
        return found[0][0] if found else "?"


def main():
    with app.app_context():
        db = app.extensions["sqlalchemy"]
        engine = db.engine
        if engine.dialect.name == "postgresql":
            # every connection of this script refuses writes
            engine = create_engine(engine.url, connect_args={"options": "-c default_transaction_read_only=on"})
        insp = inspect(engine)
        tables = sorted(insp.get_table_names())
        columns = {t: {c["name"]: str(c["type"]).upper() for c in insp.get_columns(t)} for t in tables}
        r = Reader(engine)

        heading("1. Tables and row counts")
        for t in tables:
            print(f"  {t:<32} {r.one(f'SELECT count(*) FROM {quote(t)}')}")

        artist_table = "artists" if "artists" in tables else next(
            (t for t in tables if "artist" in t and "name" in columns[t] and "slug" in columns[t]), None)
        if not artist_table:
            print("\nCould not find the artists table. Stopping.")
            return
        cols = columns[artist_table]
        A = quote(artist_table)
        active = f"{quote('archived_at')} IS NULL" if "archived_at" in cols else "1=1"
        active_a = f"a.{quote('archived_at')} IS NULL" if "archived_at" in cols else "1=1"

        heading(f"2. The artists table: {artist_table}")
        total = r.one(f"SELECT count(*) FROM {A}")
        live = r.one(f"SELECT count(*) FROM {A} WHERE {active}")
        print(f"  all rows: {total}    active (not archived): {live}")
        print("  columns:", ", ".join(f"{c} ({t.split('(')[0].lower()})" for c, t in cols.items()))
        print("\n  How complete is each column? (active artists with a real value)")
        for c, t in cols.items():
            if c == "id" or "JSON" in t:
                continue
            blank = f" AND CAST({quote(c)} AS TEXT) <> ''" if any(k in t for k in TEXT_TYPES) else ""
            filled = r.one(f"SELECT count(*) FROM {A} WHERE {active} AND {quote(c)} IS NOT NULL{blank}")
            pct = (100.0 * filled / live) if isinstance(filled, int) and isinstance(live, int) and live else 0
            print(f"    {c:<26} {filled!s:>5} of {live}  ({pct:5.1f}%)")

        heading("3. What do active artists have? (artists with at least one linked row)")
        link_tables = [t for t in tables if t != artist_table and "artist_id" in columns[t]]
        for t in link_tables:
            n = r.one(f"SELECT count(DISTINCT x.artist_id) FROM {quote(t)} x JOIN {A} a ON a.id = x.artist_id WHERE {active_a}")
            print(f"  {t:<32} {n!s:>5} of {live} artists")
        parts = [f"NOT EXISTS (SELECT 1 FROM {quote(t)} x WHERE x.artist_id = a.id)" for t in link_tables]
        for c in ("image_url", "bio"):
            if c in cols:
                parts.append(f"(a.{quote(c)} IS NULL OR CAST(a.{quote(c)} AS TEXT) = '')")
        if parts:
            hollow = r.one(f"SELECT count(*) FROM {A} a WHERE {active_a} AND " + " AND ".join(parts))
            print(f"\n  'Empty' artists (no photo, no bio, nothing linked at all): {hollow}")

        heading("4. Do we record popularity or where an artist came from?")
        found = [(t, c) for t in tables for c in columns[t] if any(k in c.lower() for k in KEYWORDS)]
        for t, c in found:
            print(f"  {t}.{c}")
        if not any(k in c.lower() for _, c in found for k in ("popular", "tier", "rank")):
            print("\n  -> No popularity, rank or tier column found. Established vs emerging cannot be told apart.")
        for t in tables:
            if "external" in t:
                for c in ("source", "provider", "system", "namespace"):
                    if c in columns[t]:
                        print(f"\n  {t} grouped by {c}:")
                        for row in r.rows(f"SELECT {quote(c)}, count(*) FROM {quote(t)} GROUP BY 1 ORDER BY 2 DESC"):
                            print(f"    {row[0]!s:<24} {row[1]}")

        heading("5. How did artists get in? (rows created per day, latest 15 days)")
        if "created_at" in cols:
            for row in r.rows(f"SELECT CAST(created_at AS DATE), count(*) FROM {A} GROUP BY 1 ORDER BY 1 DESC LIMIT 15"):
                print(f"  {row[0]}   {row[1]}")
        lead_table = next((t for t in tables if "lead" in t), None)
        if lead_table and "status" in columns[lead_table]:
            print(f"\n  Scouting leads ({lead_table}), by status:")
            for row in r.rows(f"SELECT status, count(*) FROM {quote(lead_table)} GROUP BY 1 ORDER BY 2 DESC"):
                print(f"    {row[0]!s:<12} {row[1]}")

        heading("6. Well-known artists: in the catalogue? in the leads? found by search?")
        client = app.test_client()
        print(f"  {'artist':<18} {'catalogue':<10} {'leads':<8} {'search':<8} {'directory'}")
        missing = []
        for name in FAMOUS:
            pat = "%" + name.lower() + "%"
            in_cat = r.one(f"SELECT count(*) FROM {A} WHERE lower(name) LIKE :p AND {active}", p=pat)
            in_leads = r.one(f"SELECT count(*) FROM {quote(lead_table)} WHERE lower(name) LIKE :p", p=pat) if lead_table else "-"
            hits = dirs = "?"
            try:
                page = client.get("/api/v1/search?limit=5&q=" + name.replace(" ", "%20"))
                hits = len(page.get_json()["data"]["artists"]) if page.status_code == 200 else f"HTTP {page.status_code}"
                time.sleep(0.4)
                page = client.get("/api/v1/directory/artists?per_page=5&q=" + name.replace(" ", "%20"))
                dirs = len(page.get_json()["data"]) if page.status_code == 200 else f"HTTP {page.status_code}"
                time.sleep(0.4)
            except Exception as error:  # noqa: BLE001
                hits = f"error: {type(error).__name__}"
            print(f"  {name:<18} {in_cat!s:<10} {in_leads!s:<8} {hits!s:<8} {dirs}")
            if in_cat == 0:
                missing.append(name)
        print(f"\n  Not in the catalogue at all: {len(missing)} of {len(FAMOUS)}")
        print("  " + (", ".join(missing) if missing else "(none)"))

        heading("7. What the public site shows")
        try:
            page = client.get("/api/v1/directory/artists?per_page=1")
            print(f"  Artists visible in the public directory: {page.get_json().get('meta', {}).get('total', '?')}")
        except Exception as error:  # noqa: BLE001
            print("  (could not read the directory:", type(error).__name__, ")")
        print("\nDone. Nothing was changed.")


if __name__ == "__main__":
    main()