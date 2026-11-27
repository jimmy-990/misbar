"""Prepare the MISBAR database (local SQLite or Neon Postgres) with the demo simulation data.

Usage:
    python init_db.py                 # create tables; load the demo data if the database is empty
    python init_db.py --reset         # wipe everything and reload the demo data
    python init_db.py --from data/misbar.db   # load from an existing SQLite file instead of a fresh seed

On Postgres the simulation (18.5 days of 5-minute readings, run through the real MISBAR engine)
is generated in a temporary local SQLite file first and then copied to Neon in bulk. That takes
under a minute, instead of the hours it would take to run every reading over the network.

Safe reset on Render: set the environment variable MISBAR_RESET_TOKEN to any new value
(for example today's date). On the next start the demo data is reloaded once; restarts with the
same value do nothing.
"""
from __future__ import annotations

import argparse
import os
import sqlite3
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

from misbar_core import db  # noqa: E402

SKIP = {"sessions", "misbar_meta"}          # never copy logins or bookkeeping


def _fresh_seed_sqlite() -> str:
    """Run the normal local seed into a temporary SQLite file (no DATABASE_URL)."""
    path = os.path.join(tempfile.gettempdir(), "misbar_seed.db")
    for suffix in ("", "-wal", "-shm"):
        try:
            os.remove(path + suffix)
        except FileNotFoundError:
            pass
    env = {k: v for k, v in os.environ.items() if k != "DATABASE_URL"}
    env["MISBAR_DB"] = path
    t = time.time()
    subprocess.run([sys.executable, "-c", "import server; server.db.conn(); server.seed()"],
                   cwd=HERE, env=env, check=True)
    print(f"  simulation generated in {time.time() - t:.0f}s")
    return path


def _copy_sqlite_to_pg(src: str):
    s = sqlite3.connect(src)
    pg = db.conn()
    t = time.time()
    with pg.cursor() as cur:
        for table in db.TABLES:
            if table in SKIP:
                continue
            cols = [r[1] for r in s.execute(f"PRAGMA table_info({table})")]
            if not cols:
                continue
            rows = s.execute(f"SELECT {','.join(cols)} FROM {table}").fetchall()
            if rows:
                with cur.copy(f"COPY {table} ({','.join(cols)}) FROM STDIN") as cp:
                    for r in rows:
                        cp.write_row(r)
            print(f"  {table}: {len(rows)} rows")
        for table in db.ID_TABLES:
            cur.execute(f"SELECT setval(pg_get_serial_sequence('{table}','id'), "
                        f"COALESCE((SELECT MAX(id) FROM {table}), 1), (SELECT MAX(id) FROM {table}) IS NOT NULL)")
    s.close()
    print(f"  copied to Postgres in {time.time() - t:.1f}s")


def _wipe():
    if db.BACKEND == "postgres":
        names = ", ".join(t for t in db.TABLES if t != "misbar_meta")
        db.x(f"TRUNCATE {names} RESTART IDENTITY")
    else:
        for t in db.TABLES:
            if t != "misbar_meta":
                db.x(f"DELETE FROM {t}")


def _is_empty() -> bool:
    return db.q("SELECT id FROM users LIMIT 1", one=True) is None


def ensure(reset: bool = False, source: str | None = None, seed_fn=None):
    db.conn()                                    # creates the tables if needed
    token = (os.environ.get("MISBAR_RESET_TOKEN") or "").strip()
    if token and token != db.meta_get("reset_token"):
        print(f"MISBAR_RESET_TOKEN changed -> reloading the demo data")
        reset = True
    if reset:
        _wipe()
    if not _is_empty():
        print(f"database ready ({db.BACKEND}); demo data already loaded")
        if token:
            db.meta_set("reset_token", token)
        return
    print(f"loading the demo data into {db.BACKEND} ...")
    if db.BACKEND == "postgres":
        _copy_sqlite_to_pg(source or _fresh_seed_sqlite())
    else:
        if source:
            raise SystemExit("--from is only for Postgres targets")
        if seed_fn is None:
            import server
            seed_fn = server.seed
        seed_fn()
    db.meta_set("seeded_at", db.now_iso())
    if token:
        db.meta_set("reset_token", token)
    print("demo data loaded")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--reset", action="store_true", help="wipe and reload the demo data")
    ap.add_argument("--from", dest="source", help="copy from this SQLite file (Postgres only)")
    a = ap.parse_args()
    ensure(reset=a.reset, source=a.source)
