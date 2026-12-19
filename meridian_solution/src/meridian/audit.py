"""Append-only decision record (ctrl.audit_event). Every flow step in every domain writes here."""
import json

def write(conn, domain, ref, steps):
    """steps: iterable of dicts with step, outcome and optional detail."""
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO ctrl.audit_event(domain, step, ref, outcome, detail) VALUES (%s,%s,%s,%s,%s::jsonb)",
                        [(domain, s["step"], str(ref), s["outcome"], json.dumps(s.get("detail", {}), default=str)) for s in steps])
