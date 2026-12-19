"""Synthetic mock data for the feeds the pack does not contain: the four registered ones (DEP-01 cash receipts, DEP-02 fraud recoveries,
DEP-03 merchant activation events, DEP-04 ATM balances) and the three ATM dispatch-outcome feeds (truck loads, route actuals, stockouts),
so the flows downstream of them can be run, demonstrated and tested. The ATM outcome rows attach to the latest planned day.

THIS IS NOT REAL DATA. The rules that keep it from being mistaken for real data:
* It is generated deterministically from keys already in the database (real invoice numbers, transaction ids, merchants and ATMs), with a
  fixed seed, and written to mock_data/ with a manifest of file hashes.
* It is loaded only through the same validating ingestors a real feed uses, only with an explicit flag, and only into empty feed tables.
* Every row is tagged source 'MOCK:<pack id>'. A feed counts as delivered only when real rows exist, so mock rows never close DEP-01..04,
  never turn a control to PASS and never make a status read LIVE: they read SYNTHETIC.
* Real data cannot be loaded on top of it: the real ingestors refuse until 'unload' has removed the mock rows.
* The distributions (late payments, recovery rates, activation times, balance levels) are invented round numbers chosen to exercise the code.
  They are not estimates of Apex Meridian's behaviour, and nothing computed from them is evidence about it.

  python -m meridian.mockpack generate            write mock_data/*.csv and MANIFEST.json
  python -m meridian.mockpack load --yes-synthetic    load them (empty tables only)
  python -m meridian.mockpack unload              remove every mock row
  python -m meridian.mockpack status
"""
import argparse, datetime as dt, hashlib, json, sys
import numpy as np, pandas as pd
from . import atm_flow, audit, feeds, ledger, merchant_flow
from .db import ROOT

PACK_ID, SEED = "MOCK-2026-1", 2026
SOURCE = f"MOCK:{PACK_ID}"
DEFAULT_DIR = ROOT / "mock_data"
FILES = {"cash_receipts": "cash_receipts.csv", "fraud_recoveries": "fraud_recoveries.csv", "merchant_activations": "merchant_activations.csv", "atm_balances": "atm_balances.csv",
         "atm_executions": "atm_executions.csv", "atm_route_actuals": "atm_route_actuals.csv", "atm_stockouts": "atm_stockouts.csv"}
TABLES = {"cash_receipts": "ctrl.cash_receipt", "fraud_recoveries": "ctrl.fraud_recovery", "merchant_activations": "merch.activation_event", "atm_balances": "raw.atm_balance",
          "atm_executions": "ctrl.dispatch_execution", "atm_route_actuals": "ctrl.dispatch_route_actual", "atm_stockouts": "ctrl.stockout_event"}
BALANCE_DAYS, ATM_COVERAGE = 7, 0.70

def _q(conn, sql, cols, params=None):
    return pd.DataFrame(conn.execute(sql, params).fetchall(), columns=cols)

def gen_cash_receipts(conn, rng, n=1200):
    inv = _q(conn, """SELECT invoice_number, vendor_id, due_date, total_amount::float FROM (
                        SELECT i.*, d.decision, count(*) OVER (PARTITION BY i.invoice_number, i.vendor_id) AS dup FROM raw.ar_invoices i
                        LEFT JOIN ctrl.funding_decision d USING (invoice_row_id)) t WHERE decision='ELIGIBLE' AND dup=1 ORDER BY invoice_number, vendor_id""",
             ["invoice_number", "vendor_id", "due_date", "total_amount"])
    inv = inv.iloc[np.sort(rng.choice(len(inv), size=min(n, len(inv)), replace=False))].reset_index(drop=True)
    k = rng.random(len(inv))                                    # 70% on time, 20% up to 15 days late, 10% 16-45 days late
    late = np.where(k < .70, -rng.integers(0, 6, len(inv)), np.where(k < .90, rng.integers(1, 16, len(inv)), rng.integers(16, 46, len(inv))))
    due = pd.to_datetime(inv.due_date); today = pd.Timestamp(dt.date.today())
    got = (due + pd.to_timedelta(late, unit="D")).clip(upper=today)
    part = rng.random(len(inv)) < .06                           # 6% part-payments
    amt = np.where(part, inv.total_amount * rng.uniform(.5, .95, len(inv)), inv.total_amount).round(2)
    return pd.DataFrame({"invoice_number": inv.invoice_number, "vendor_id": inv.vendor_id, "cash_received_date": got.dt.date, "amount_received": amt})

def gen_fraud_recoveries(conn, rng):
    f = _q(conn, "SELECT transaction_id, transaction_amount::float, event_ts::date FROM raw.card_events WHERE is_fraud=1 ORDER BY transaction_id", ["transaction_id", "amount", "day"])
    f = f[rng.random(len(f)) < .40].reset_index(drop=True)      # 40% of confirmed frauds recover anything
    got = (pd.to_datetime(f.day) + pd.to_timedelta(rng.integers(5, 76, len(f)), unit="D")).clip(upper=pd.Timestamp(dt.date.today()))
    return pd.DataFrame({"transaction_id": f.transaction_id, "recovered_amount": (f.amount * rng.uniform(.1, .9, len(f))).round(2), "recovered_on": got.dt.date})

def gen_merchant_activations(conn, rng):
    m = _q(conn, """SELECT c.merchant_id, s.carrier_pod_at FROM merch.merchant_contract c JOIN merch.terminal_shipment s USING (merchant_id)
                    LEFT JOIN merch.cancellation x USING (merchant_id) WHERE s.carrier_pod_at IS NOT NULL AND x.merchant_id IS NULL
                    AND NOT EXISTS (SELECT 1 FROM merch.activation_event a WHERE a.merchant_id=c.merchant_id) ORDER BY c.merchant_id""", ["merchant_id", "pod"])
    m = m[rng.random(len(m)) < .78].reset_index(drop=True)      # 78% activate; the rest are still waiting
    hours = np.clip(rng.lognormal(np.log(240), .8, len(m)), 2, 90 * 24)     # median 10 days after delivery; a minority past the 30-day SLA
    at = pd.to_datetime(m.pod, utc=True) + pd.to_timedelta(hours, unit="h")
    keep = at <= pd.Timestamp.now(tz="UTC")
    return pd.DataFrame({"merchant_id": m.merchant_id[keep], "activated_at": at[keep].dt.strftime("%Y-%m-%dT%H:%M:%S+00:00")}).reset_index(drop=True)

def gen_atm_balances(conn, rng):
    w = _q(conn, "SELECT atm_id, log_date, withdrawal_amount::float FROM raw.atm_logs ORDER BY atm_id, log_date", ["atm_id", "log_date", "w"])
    last = w.log_date.max(); ids = np.array(sorted(w.atm_id.unique()))
    chosen = set(ids[np.sort(rng.choice(len(ids), size=int(len(ids) * ATM_COVERAGE), replace=False))])
    d = w[w.atm_id.isin(chosen) & (w.log_date > last - dt.timedelta(days=BALANCE_DAYS))].reset_index(drop=True)
    k = rng.random(len(d))                                      # 4% empty, 20% low, the rest comfortable
    f = np.where(k < .04, 0.0, np.where(k < .24, rng.uniform(.1, .6, len(d)), rng.uniform(.6, 2.5, len(d))))
    loaded = np.where(rng.random(len(d)) < .15, d.w * rng.uniform(1.5, 3, len(d)), np.nan)
    return pd.DataFrame({"atm_id": d.atm_id, "balance_date": d.log_date, "closing_balance": (d.w * f).round(2), "loaded_amount": np.round(loaded, 2)})

def _latest_plan(conn):
    d = conn.execute("SELECT max(plan_date) FROM ctrl.dispatch_plan").fetchone()[0]
    if d is None: raise ValueError("there is no dispatch plan to attach ATM outcomes to; run the pipeline (or cit.plan) first")
    return d

def gen_atm_executions(conn, rng):
    """What the trucks did on the latest planned day: most stops done, loads near the plan, a few short or missed."""
    d = _latest_plan(conn)
    p = _q(conn, "SELECT atm_id, cluster_id, stop_seq, cash_to_load::float FROM ctrl.dispatch_plan WHERE plan_date=%s AND cash_to_load > 0 ORDER BY cluster_id, stop_seq", ["atm_id", "cluster_id", "stop_seq", "plan"], (d,)).reset_index(drop=True)
    done = rng.random(len(p)) < .90                              # 10% of planned stops are not completed
    short = rng.random(len(p)) < .05                             # 5% are loaded short
    amt = (p.plan * np.where(short, rng.uniform(.5, .9, len(p)), rng.uniform(.9, 1.1, len(p)))).round(2)
    at = pd.Timestamp(d, tz="UTC") + pd.to_timedelta(6 * 60 + p.stop_seq * 25 + rng.integers(0, 15, len(p)), unit="m")
    out = pd.DataFrame({"plan_date": d, "atm_id": p.atm_id, "loaded_amount": amt, "loaded_at": at.dt.strftime("%Y-%m-%dT%H:%M:%S+00:00")})
    return out[done].reset_index(drop=True)

def gen_atm_route_actuals(conn, rng):
    d = _latest_plan(conn)
    r = _q(conn, "SELECT cluster_id, km, truck_cost::float FROM ctrl.dispatch_route WHERE plan_date=%s ORDER BY cluster_id", ["cluster_id", "km", "cost"], (d,))
    r = r[rng.random(len(r)) < .85].reset_index(drop=True)       # 85% of routes report back
    return pd.DataFrame({"plan_date": d, "cluster_id": r.cluster_id, "actual_km": (r.km * rng.uniform(.95, 1.25, len(r))).round(1), "actual_cost": (r.cost * rng.uniform(.97, 1.20, len(r))).round(2)})

def gen_atm_stockouts(conn, rng):
    """About 6% of ATMs run dry during the planned day, for 1-9 hours; one in ten is still dry (no end time)."""
    d = _latest_plan(conn)
    ids = np.array(sorted(a for (a,) in conn.execute("SELECT DISTINCT atm_id FROM raw.atm_logs").fetchall()))
    hit = ids[np.sort(rng.choice(len(ids), size=max(1, int(len(ids) * .06)), replace=False))]
    start = pd.Timestamp(d, tz="UTC") + pd.to_timedelta(rng.integers(10 * 60, 22 * 60, len(hit)), unit="m")
    end = start + pd.to_timedelta(rng.integers(60, 9 * 60 + 1, len(hit)), unit="m")
    fmt = lambda s: s.dt.strftime("%Y-%m-%dT%H:%M:%S+00:00")
    open_ = rng.random(len(hit)) < .10
    return pd.DataFrame({"atm_id": hit, "started_at": fmt(pd.Series(start)), "ended_at": fmt(pd.Series(end)).where(~open_, "")})

def _sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def generate(conn, out=DEFAULT_DIR, receipts=1200):
    out.mkdir(parents=True, exist_ok=True); rng = np.random.default_rng(SEED)
    frames = {"cash_receipts": gen_cash_receipts(conn, rng, receipts), "fraud_recoveries": gen_fraud_recoveries(conn, rng),
              "merchant_activations": gen_merchant_activations(conn, rng), "atm_balances": gen_atm_balances(conn, rng),
              "atm_executions": gen_atm_executions(conn, rng), "atm_route_actuals": gen_atm_route_actuals(conn, rng), "atm_stockouts": gen_atm_stockouts(conn, rng)}
    files = {}
    for k, df in frames.items():
        p = out / FILES[k]; df.to_csv(p, index=False, lineterminator="\n"); files[FILES[k]] = {"rows": len(df), "sha256": _sha(p)}
    (out / "MANIFEST.json").write_text(json.dumps({"pack_id": PACK_ID, "synthetic": True, "seed": SEED, "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "feeds": {"DEP-01": FILES["cash_receipts"], "DEP-02": FILES["fraud_recoveries"], "DEP-03": FILES["merchant_activations"], "DEP-04": FILES["atm_balances"],
                  "ATM-EXECUTION": FILES["atm_executions"], "ATM-ROUTE-ACTUAL": FILES["atm_route_actuals"], "ATM-STOCKOUT": FILES["atm_stockouts"]},
        "files": files, "warning": "SYNTHETIC. Invented distributions for exercising code. Not Apex Meridian data and not evidence about its behaviour."}, indent=2) + "\n", encoding="utf-8")
    (out / "README.md").write_text(f"# SYNTHETIC MOCK DATA ({PACK_ID})\n\nNot real data. Generated by `python -m meridian.mockpack generate` from keys in the database, with seed {SEED}.\n"
        "Rows load as source `MOCK:...`, never count as a delivered feed, and are removed by `python -m meridian.mockpack unload`.\nSee the module docstring and docs/mock_data.md.\n", encoding="utf-8")
    return {k: len(v) for k, v in frames.items()}

def _read(dir_, key):
    df = pd.read_csv(dir_ / FILES[key])
    for c in ("cash_received_date", "recovered_on", "balance_date", "plan_date"):
        if c in df: df[c] = pd.to_datetime(df[c]).dt.date
    return df

def verify(dir_):
    m = json.loads((dir_ / "MANIFEST.json").read_text(encoding="utf-8"))
    if not m.get("synthetic") or m.get("pack_id") != PACK_ID: raise ValueError("MANIFEST.json is not this mock pack")
    for name, meta in m["files"].items():
        if _sha(dir_ / name) != meta["sha256"]: raise ValueError(f"{name} does not match its hash in MANIFEST.json; regenerate the pack")
    return m

def load(conn, dir_=DEFAULT_DIR, only=None):
    """Load the pack, or just the feeds named in `only` (keys of FILES). Loading the ATM truck loads freezes that day's plan: once trucks are
    recorded against a plan it cannot be rebuilt (the same rule as real data), so load only the feeds that come before the plan if you need to replan."""
    verify(dir_)
    keys = list(FILES) if only is None else list(only)
    bad = [k for k in keys if k not in FILES]
    if bad: raise ValueError(f"unknown feed {bad}; choose from {sorted(FILES)}")
    for key in keys:
        table = TABLES[key]; real, mock = feeds.split(conn, table)
        if real: raise ValueError(f"{table} already holds {real:,} real rows; the mock pack loads only into empty feed tables")
        if mock: raise ValueError(f"{table} already holds mock rows; run unload first")
    loaders = {"cash_receipts": lambda d: ledger.ingest_cash_receipts(conn, d, SOURCE), "fraud_recoveries": lambda d: ledger.ingest_recoveries(conn, d, SOURCE),
               "merchant_activations": lambda d: merchant_flow.ingest_activations(conn, d, SOURCE), "atm_balances": lambda d: atm_flow.ingest_balances(conn, d, SOURCE),
               "atm_executions": lambda d: atm_flow.ingest_executions(conn, d, SOURCE, "mock pack"), "atm_route_actuals": lambda d: atm_flow.ingest_route_actuals(conn, d, SOURCE),
               "atm_stockouts": lambda d: atm_flow.ingest_stockouts(conn, d, SOURCE)}
    out = {k: loaders[k](_read(dir_, k)) for k in keys}
    audit.write(conn, "MOCK", PACK_ID, [{"step": "MOCK_PACK_LOADED", "outcome": "SYNTHETIC", "detail": out}])
    return out

def unload(conn):
    n = {}
    for key, table in TABLES.items():
        n[key] = conn.execute(f"DELETE FROM {table} WHERE source LIKE 'MOCK%'").rowcount
    audit.write(conn, "MOCK", PACK_ID, [{"step": "MOCK_PACK_UNLOADED", "outcome": "REMOVED", "detail": n}])
    return n

def status(conn):
    return {key: dict(zip(("real_rows", "mock_rows"), feeds.split(conn, table))) for key, table in TABLES.items()}

def main(argv=None):
    ap = argparse.ArgumentParser(prog="meridian.mockpack", description="Synthetic mock data for the four missing feeds. NOT real data.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate"); g.add_argument("--out", default=str(DEFAULT_DIR)); g.add_argument("--receipts", type=int, default=1200)
    l = sub.add_parser("load"); l.add_argument("--dir", default=str(DEFAULT_DIR)); l.add_argument("--only", help="comma-separated feeds to load: " + ", ".join(FILES)); l.add_argument("--yes-synthetic", action="store_true", help="confirm you are loading synthetic data")
    sub.add_parser("unload"); sub.add_parser("status")
    a = ap.parse_args(argv)
    if a.cmd == "load" and not a.yes_synthetic:
        print("Refusing: this loads SYNTHETIC rows. Re-run with --yes-synthetic to confirm.", file=sys.stderr); return 2
    from . import db
    srv = db.server()
    with db.connect(srv) as conn:
        try:
            r = (generate(conn, __import__("pathlib").Path(a.out), a.receipts) if a.cmd == "generate" else load(conn, __import__("pathlib").Path(a.dir), a.only.split(",") if a.only else None) if a.cmd == "load"
                 else unload(conn) if a.cmd == "unload" else status(conn))
        except ValueError as e:
            print(f"Refusing: {e}", file=sys.stderr); return 1
        conn.commit()
    print(json.dumps(r, indent=2, default=str)); return 0

if __name__ == "__main__":
    sys.exit(main())
