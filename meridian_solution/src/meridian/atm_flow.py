"""ATM / CIT feeds and outcomes, blueprint section 5 (nodes C, N, O, P).
These are contracts: the pack has no balance, dispatch-execution or stockout data, so nothing here is seeded. Each function validates,
refuses bad rows with a reason, and audits. Outcomes are computed only from what has actually been loaded."""
import datetime as dt
import pandas as pd
from . import audit, feeds

BALANCE_COLS = ["atm_id", "balance_date", "closing_balance", "loaded_amount"]

def ingest_balances(conn, df: pd.DataFrame, source: str):
    """Vault / CIT balance feed (node C). Returns counts and the reasons rows were refused."""
    feeds.refuse_if_mock(conn, "raw.atm_balance", source)
    missing = set(BALANCE_COLS[:3]) - set(df.columns)
    if missing: raise ValueError(f"balances: missing columns {sorted(missing)}; contract is {BALANCE_COLS}")
    known = {r[0] for r in conn.execute("SELECT DISTINCT atm_id FROM raw.atm_logs").fetchall()}
    today = dt.date.today(); ok, bad = 0, {}
    for r in df.itertuples(index=False):
        d = pd.to_datetime(r.balance_date).date(); la = getattr(r, "loaded_amount", None)
        why = ("UNKNOWN_ATM" if r.atm_id not in known else "FUTURE_DATE" if d > today else "NEGATIVE_BALANCE" if r.closing_balance < 0
               else "NEGATIVE_LOAD" if la is not None and not pd.isna(la) and la < 0 else None)
        if why: bad[why] = bad.get(why, 0) + 1; continue
        conn.execute("""INSERT INTO raw.atm_balance(atm_id,balance_date,closing_balance,loaded_amount,source) VALUES (%s,%s,%s,%s,%s) ON CONFLICT (atm_id, balance_date) DO UPDATE
                        SET closing_balance=EXCLUDED.closing_balance, loaded_amount=EXCLUDED.loaded_amount, source=EXCLUDED.source""",
                     (r.atm_id, d, float(r.closing_balance), None if la is None or pd.isna(la) else float(la), source if str(source).startswith("MOCK") else "REAL")); ok += 1
    audit.write(conn, "ATM", f"balances:{source}", [{"step": "BALANCES_LOADED", "outcome": "PASS" if not bad else "PARTIAL", "detail": {"loaded": ok, "rejected": bad, "source": source}}])
    return {"loaded": ok, "rejected": bad}

def _mock_block(conn, table, source):
    """Single-event path: real data is refused, with a code the API turns into a 422, while synthetic mock rows are loaded."""
    try: feeds.refuse_if_mock(conn, table, source)
    except ValueError as e: return {"ok": False, "code": "MOCK_DATA_LOADED", "reason": str(e)}
    return None

def record_execution(conn, plan_date, atm_id, loaded_amount, loaded_at, by, source="REAL"):
    """The truck loaded this ATM (node N). Must match a planned stop; reports the variance against the plan."""
    blocked = _mock_block(conn, "ctrl.dispatch_execution", source)
    if blocked: return blocked
    p = conn.execute("SELECT cash_to_load FROM ctrl.dispatch_plan WHERE plan_date=%s AND atm_id=%s", (plan_date, atm_id)).fetchone()
    if not p: return {"ok": False, "code": "NOT_A_PLANNED_STOP", "reason": "This ATM was not on that day's plan"}
    if float(loaded_amount) < 0: return {"ok": False, "code": "NEGATIVE_LOAD", "reason": "Loaded amount cannot be negative"}
    ts = loaded_at if isinstance(loaded_at, dt.datetime) else dt.datetime.fromisoformat(str(loaded_at).replace("Z", "+00:00"))
    if ts.tzinfo is None: ts = ts.replace(tzinfo=dt.timezone.utc)
    if ts > dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=5): return {"ok": False, "code": "FUTURE_TIMESTAMP", "reason": "Load time is in the future"}
    conn.execute("""INSERT INTO ctrl.dispatch_execution(plan_date,atm_id,loaded_amount,loaded_at,recorded_by,source) VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT (plan_date, atm_id) DO UPDATE
                    SET loaded_amount=EXCLUDED.loaded_amount, loaded_at=EXCLUDED.loaded_at, recorded_by=EXCLUDED.recorded_by, recorded_at=now(), source=EXCLUDED.source""",
                 (plan_date, atm_id, float(loaded_amount), ts, by, source if str(source).startswith("MOCK") else "REAL"))
    planned = float(p[0]); var = (float(loaded_amount) - planned) / planned if planned else None
    audit.write(conn, "ATM", f"{plan_date}:{atm_id}", [{"step": "LOADED", "outcome": "PASS", "detail": {"planned": planned, "loaded": float(loaded_amount), "variance_pct": var, "by": by}}])
    return {"ok": True, "planned": planned, "loaded": float(loaded_amount), "variance_pct": var}

def record_route_actual(conn, plan_date, cluster_id, actual_km, actual_cost, source="REAL"):
    blocked = _mock_block(conn, "ctrl.dispatch_route_actual", source)
    if blocked: return blocked
    if not conn.execute("SELECT 1 FROM ctrl.dispatch_route WHERE plan_date=%s AND cluster_id=%s", (plan_date, cluster_id)).fetchone():
        return {"ok": False, "code": "NOT_A_PLANNED_ROUTE", "reason": "No such route on that day's plan"}
    conn.execute("""INSERT INTO ctrl.dispatch_route_actual(plan_date,cluster_id,actual_km,actual_cost,source) VALUES (%s,%s,%s,%s,%s)
                    ON CONFLICT (plan_date, cluster_id) DO UPDATE SET actual_km=EXCLUDED.actual_km, actual_cost=EXCLUDED.actual_cost, recorded_at=now(), source=EXCLUDED.source""",
                 (plan_date, cluster_id, actual_km, actual_cost, source if str(source).startswith("MOCK") else "REAL"))
    audit.write(conn, "ATM", f"{plan_date}:route{cluster_id}", [{"step": "ROUTE_ACTUAL", "outcome": "PASS", "detail": {"actual_km": actual_km, "actual_cost": actual_cost}}])
    return {"ok": True}

def record_stockout(conn, atm_id, started_at, ended_at=None, source="CIT_OPS"):
    blocked = _mock_block(conn, "ctrl.stockout_event", source)
    if blocked: return blocked
    if not conn.execute("SELECT 1 FROM raw.atm_logs WHERE atm_id=%s LIMIT 1", (atm_id,)).fetchone():
        return {"ok": False, "code": "UNKNOWN_ATM", "reason": "No such ATM"}
    try:
        conn.execute("INSERT INTO ctrl.stockout_event(atm_id,started_at,ended_at,source) VALUES (%s,%s,%s,%s) ON CONFLICT (atm_id, started_at) DO UPDATE SET ended_at=EXCLUDED.ended_at",
                     (atm_id, started_at, ended_at, source))
    except Exception as e:                      # CHECK (ended_at >= started_at)
        return {"ok": False, "code": "BAD_INTERVAL", "reason": "A stockout cannot end before it starts"} if "check" in str(e).lower() else (_ for _ in ()).throw(e)
    audit.write(conn, "ATM", atm_id, [{"step": "STOCKOUT", "outcome": "RECORDED", "detail": {"started_at": str(started_at), "ended_at": str(ended_at), "source": source}}])
    return {"ok": True}

def feed_status(conn):
    """Counts are real deliveries only. Synthetic mock rows are reported separately and never make a feed LIVE."""
    sp = {k: feeds.split(conn, t) for k, t in (("balances", "raw.atm_balance"), ("executions", "ctrl.dispatch_execution"),
                                               ("route_actuals", "ctrl.dispatch_route_actual"), ("stockouts", "ctrl.stockout_event"))}
    state = lambda real, mock, waiting: "LIVE" if real and not mock else "MIXED" if real else "SYNTHETIC" if mock else waiting
    n = {k: v[0] for k, v in sp.items()}
    return {**n, **{f"synthetic_{k}": v[1] for k, v in sp.items()},
            "balance_feed": state(*sp["balances"], "AWAITING_VAULT_BALANCE_FEED"), "execution_feed": state(*sp["executions"], "AWAITING_CIT_EXECUTION_FEED")}

# ---- bulk loaders for the dispatch-outcome feeds (CIT partner), built on the single-event functions above
EXECUTION_COLS = ["plan_date", "atm_id", "loaded_amount", "loaded_at"]
ROUTE_ACTUAL_COLS = ["plan_date", "cluster_id", "actual_km", "actual_cost"]
STOCKOUT_COLS = ["atm_id", "started_at", "ended_at"]

def _bulk(conn, df, cols, name, table, source, one):
    feeds.refuse_if_mock(conn, table, source)
    missing = set(cols) - set(df.columns)
    if missing: raise ValueError(f"{name}: missing columns {sorted(missing)}; contract is {cols}")
    ok, bad = 0, {}
    for r in df.itertuples(index=False):
        res = one(r)
        if res.get("ok"): ok += 1
        else: bad[res["code"]] = bad.get(res["code"], 0) + 1
    audit.write(conn, "ATM", f"{name}:{source}", [{"step": f"{name.upper()}_LOADED", "outcome": "PASS" if not bad else "PARTIAL", "detail": {"loaded": ok, "rejected": bad, "source": source}}])
    return {"loaded": ok, "rejected": bad}

def _none(v):
    return None if v is None or (not isinstance(v, str) and pd.isna(v)) else v

def ingest_executions(conn, df, source, by="CIT feed"):
    return _bulk(conn, df, EXECUTION_COLS, "executions", "ctrl.dispatch_execution", source,
                 lambda r: record_execution(conn, str(r.plan_date)[:10], r.atm_id, r.loaded_amount, str(r.loaded_at), by, source))

def ingest_route_actuals(conn, df, source):
    return _bulk(conn, df, ROUTE_ACTUAL_COLS, "route_actuals", "ctrl.dispatch_route_actual", source,
                 lambda r: record_route_actual(conn, str(r.plan_date)[:10], int(r.cluster_id), float(r.actual_km), float(r.actual_cost), source))

def ingest_stockouts(conn, df, source):
    return _bulk(conn, df, STOCKOUT_COLS, "stockouts", "ctrl.stockout_event", source,
                 lambda r: record_stockout(conn, r.atm_id, str(r.started_at), _none(r.ended_at) and str(r.ended_at), source))
