"""Database access. Two modes:
* local (default): a private PostgreSQL 16 started by pgserver in .pgdata, so the solution runs without touching other databases.
* hosted: any PostgreSQL reachable by URL (Neon on Vercel), chosen when a connection URL is in the environment. Nothing is started locally.

The URL comes only from the environment, in this order: MERIDIAN_DATABASE_URL, then the names Vercel's Neon integration sets."""
import os
from pathlib import Path
import psycopg

def _find_root():
    """The project folder (the one holding sql/ and pyproject.toml). MERIDIAN_ROOT overrides; otherwise look upward from this file, then
    from the working directory, so it also works when the package is installed somewhere else (as on a serverless host)."""
    if os.environ.get("MERIDIAN_ROOT"):
        return Path(os.environ["MERIDIAN_ROOT"]).resolve()
    for start in (Path(__file__).resolve(), Path.cwd().resolve()):
        for p in (start, *start.parents):
            if (p / "sql").is_dir() and (p / "pyproject.toml").is_file():
                return p
    return Path(__file__).resolve().parents[2]

ROOT = _find_root()
PACK = ROOT.parent
SQL = ROOT / "sql"
URL_VARS = ("MERIDIAN_DATABASE_URL", "DATABASE_URL_UNPOOLED", "POSTGRES_URL_NON_POOLING", "DATABASE_URL", "POSTGRES_URL")

def database_url():
    for k in URL_VARS:
        v = (os.environ.get(k) or "").strip()
        if v:
            return v
    return None

def hosted():
    """True when a database URL is set: the database is remote and durable, and destructive local tools must be told twice."""
    return database_url() is not None

def files_writable():
    """False on Vercel, where the code directory is read-only. The hosted database is durable, so the file ledgers (which exist to survive a
    local database rebuild) are skipped there."""
    return not os.environ.get("VERCEL")

def server():
    if hosted():
        return None
    import pgserver                                  # imported here so a hosted deployment does not need it
    return pgserver.get_server(ROOT / ".pgdata", cleanup_mode="stop")

def connect(srv):
    if srv is None:
        # prepare_threshold=None: no server-side prepared statements, which a pooled (pgbouncer) endpoint does not support
        return psycopg.connect(database_url(), prepare_threshold=None, connect_timeout=15)
    return psycopg.connect(srv.get_uri())

def refuse_unconfirmed_reset(what):
    """Rebuilding or resetting wipes the database. Against a hosted one, that needs MERIDIAN_CONFIRM_RESET=yes in the environment."""
    if hosted() and os.environ.get("MERIDIAN_CONFIRM_RESET") != "yes":
        raise SystemExit(f"Refusing to {what}: a hosted database URL is set. If you mean to wipe and rebuild that database, set MERIDIAN_CONFIRM_RESET=yes.")

def run_sql_file(conn, name):
    conn.execute((SQL / name).read_text(encoding="utf-8"))

def copy_df(conn, table, df):
    df = df.astype(object).where(df.notna(), None)   # numpy scalars -> python, NaN -> NULL
    cols = ",".join(df.columns)
    with conn.cursor() as cur, cur.copy(f"COPY {table} ({cols}) FROM STDIN") as cp:
        for row in df.itertuples(index=False, name=None):
            cp.write_row(row)
