"""E1.5 / E2.4: Treasury cash-receipt feed and fraud-recovery feed. Both are CONTRACTS: no data exists in the pack, none is invented."""
import pandas as pd
from . import feeds

RECEIPT_COLS = ["invoice_number", "vendor_id", "cash_received_date", "amount_received"]
RECOVERY_COLS = ["transaction_id", "recovered_amount", "recovered_on"]

def _check(df, cols, name):
    missing = set(cols) - set(df.columns)
    if missing:
        raise ValueError(f"{name}: missing columns {sorted(missing)}; contract is {cols}")

def ingest_cash_receipts(conn, df: pd.DataFrame, source: str):
    _check(df, RECEIPT_COLS, "cash_receipts"); feeds.refuse_if_mock(conn, "ctrl.cash_receipt", source)
    ok = rejected = 0
    for r in df.itertuples(index=False):
        hit = conn.execute("SELECT 1 FROM raw.ar_invoices WHERE invoice_number=%s AND vendor_id=%s", (r.invoice_number, r.vendor_id)).fetchone()
        if not hit or r.amount_received <= 0:
            rejected += 1; continue
        conn.execute("INSERT INTO ctrl.cash_receipt(invoice_number,vendor_id,cash_received_date,amount_received,source) VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                     (r.invoice_number, r.vendor_id, r.cash_received_date, r.amount_received, source)); ok += 1
    return {"loaded": ok, "rejected": rejected}

def ingest_recoveries(conn, df: pd.DataFrame, source: str):
    _check(df, RECOVERY_COLS, "fraud_recoveries"); feeds.refuse_if_mock(conn, "ctrl.fraud_recovery", source)
    ok = rejected = 0
    for r in df.itertuples(index=False):
        if not conn.execute("SELECT 1 FROM raw.card_events WHERE transaction_id=%s", (r.transaction_id,)).fetchone() or r.recovered_amount < 0:
            rejected += 1; continue
        conn.execute("INSERT INTO ctrl.fraud_recovery(transaction_id,recovered_amount,recovered_on,source) VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING",
                     (r.transaction_id, r.recovered_amount, r.recovered_on, source)); ok += 1
    return {"loaded": ok, "rejected": rejected}

def settlement_status(conn):
    n, mock = feeds.split(conn, "ctrl.cash_receipt")
    if n == 0 and mock == 0:
        return {"status": "AWAITING_TREASURY_FEED", "receipts_loaded": 0,
                "contract": {"table": "ctrl.cash_receipt", "columns": RECEIPT_COLS, "note": "True on-time settlement and DSO are not computable without it."}}
    r = conn.execute("SELECT count(*), round(100.0*avg(on_time::int),2), round(avg(dso_days),1) FROM mart.settlement_true").fetchone()
    return {"status": "SYNTHETIC" if n == 0 else "MIXED" if mock else "LIVE", "synthetic_receipts": mock, "contract": {"table": "ctrl.cash_receipt", "columns": RECEIPT_COLS},
            "receipts_loaded": n, "matched_invoices": r[0], "on_time_pct": float(r[1] or 0), "dso_days": float(r[2] or 0)}

def recovery_status(conn):
    r = conn.execute("SELECT alerts, recovered, net_savings, recoveries_loaded FROM mart.fraud_net_savings").fetchone()
    real, mock = feeds.split(conn, "ctrl.fraud_recovery")
    if r[3] == 0:
        return {"status": "AWAITING_RECOVERY_FEED", "alerts": r[0], "contract": {"table": "ctrl.fraud_recovery", "columns": RECOVERY_COLS},
                "note": "Net savings per policy 3.1 needs recovered principal; the benefit shown elsewhere is gross of recovery."}
    return {"status": "SYNTHETIC" if real == 0 else "MIXED" if mock else "LIVE", "synthetic_recoveries": mock, "contract": {"table": "ctrl.fraud_recovery", "columns": RECOVERY_COLS},
            "alerts": r[0], "recovered": float(r[1]), "net_savings": float(r[2]), "recoveries_loaded": r[3]}
