"""Private PostgreSQL 16 (pgserver) so the solution runs without touching other local databases."""
from pathlib import Path
import pgserver, psycopg

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT.parent
SQL = ROOT / "sql"

def server():
    return pgserver.get_server(ROOT / ".pgdata", cleanup_mode="stop")

def connect(srv):
    return psycopg.connect(srv.get_uri())

def run_sql_file(conn, name):
    conn.execute((SQL / name).read_text(encoding="utf-8"))

def copy_df(conn, table, df):
    df = df.astype(object).where(df.notna(), None)   # numpy scalars -> python, NaN -> NULL
    cols = ",".join(df.columns)
    with conn.cursor() as cur, cur.copy(f"COPY {table} ({cols}) FROM STDIN") as cp:
        for row in df.itertuples(index=False, name=None):
            cp.write_row(row)
