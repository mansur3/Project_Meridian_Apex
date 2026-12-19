"""E5.3 monitoring: PSI drift, outcome-rate shift and ATM service-level tracking with the escalation rules from the engagement report §15.3."""
import numpy as np, pandas as pd
from . import fraud, scf_late

PSI_WARN, PSI_ESCALATE = 0.10, 0.25

def psi(expected, actual, bins=10):
    e, a = np.asarray(expected, float), np.asarray(actual, float)
    edges = np.unique(np.quantile(e, np.linspace(0, 1, bins + 1)))
    if len(edges) < 3:
        return 0.0
    edges[0], edges[-1] = -np.inf, np.inf
    pe = np.clip(np.histogram(e, edges)[0] / len(e), 1e-4, None); pa = np.clip(np.histogram(a, edges)[0] / len(a), 1e-4, None)
    return float(np.sum((pa - pe) * np.log(pa / pe)))

def _status(v, warn, esc):
    return "ESCALATE" if v >= esc else "WARN" if v >= warn else "OK"

def run(conn, run_id, atm_res):
    out = []
    def put(model, metric, feature, value, warn, esc, status=None):
        status = status or _status(value, warn, esc)
        conn.execute("INSERT INTO ctrl.monitor_result(run_id,model,metric,feature,value,warn_at,escalate_at,status) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                     (run_id, model, metric, feature, value, warn, esc, status))
        out.append({"model": model, "metric": metric, "feature": feature, "value": value, "status": status})
    df = pd.read_sql("SELECT * FROM raw.card_events ORDER BY event_ts", conn)
    for c in ("transaction_amount", "avg_txn_amount_30d"):
        df[c] = df[c].astype(float)
    x = fraud.prepare(df); n = len(x); tr, te = x.iloc[:int(n * .6)], x.iloc[int(n * .75):]
    for f in ("transaction_amount", "amt_ratio", "num_declined_30d", "num_chargebacks_ever", "hour"):
        put("fraud", "psi", f, psi(tr[f].fillna(0), te[f].fillna(0)), PSI_WARN, PSI_ESCALATE)
    put("fraud", "prevalence_shift_abs", None, abs(float(te.is_fraud.mean() - tr.is_fraud.mean())), 0.01, 0.02)
    d = pd.read_sql(scf_late.SQL, conn); cut = int(len(d) * .7)
    for f in ("total_amount", "terms_days", "days_ship_sched"):
        put("scf_late", "psi", f, psi(d[f].iloc[:cut].astype(float), d[f].iloc[cut:].astype(float)), PSI_WARN, PSI_ESCALATE)
    put("scf_late", "late_rate_shift_abs", None, abs(float(d.late_delivery.iloc[cut:].mean() - d.late_delivery.iloc[:cut].mean())), 0.03, 0.06)
    gap = abs(atm_res["model"]["stockout_rate"] - 0.15)          # target service level is 85% => 15% stockout tolerance
    put("atm_q85", "service_level_gap_abs", None, gap, 0.05, 0.10)
    put("atm_q85", "weekend_stockout_rate", None, atm_res["model"]["weekend_stockout_rate"], 0.15, 0.25)
    return out
