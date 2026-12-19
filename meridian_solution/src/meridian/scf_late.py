"""SCF Late-Delivery Scorer (policy SCF-2.2): origination-time features only, SHAP reasons, courier-tier policy override."""
import numpy as np, pandas as pd, joblib, lightgbm as lgb
from sklearn.metrics import roc_auc_score, average_precision_score
from . import reasons
from .db import ROOT

FEATURES = ["total_amount", "terms_days", "days_ship_sched", "shipping_mode", "category_name", "customer_segment", "market",
            "order_region", "pay_type", "order_channel"]
CATS = ["shipping_mode", "category_name", "customer_segment", "market", "order_region", "pay_type", "order_channel"]
FORBIDDEN = {"days_ship_real", "delivery_status", "late_delivery", "payment_status", "payment_date", "ship_date"}
assert not FORBIDDEN & set(FEATURES)
MODEL_VERSION = "lgbm-scf-late-v1"
BUNDLE = ROOT / "models" / "scf_late_lgbm.joblib"
LOW_MAX, MED_MAX = 0.35, 0.65
EXPEDITED = {"First Class", "Second Class"}       # policy audit: these were being auto-marked low risk

SQL = """SELECT i.invoice_row_id, i.invoice_date, i.total_amount::float AS total_amount, (i.due_date-i.invoice_date) AS terms_days,
  i.order_channel, e.days_ship_sched, e.shipping_mode, e.category_name, e.customer_segment, e.market, e.order_region, e.pay_type, e.late_delivery
  FROM raw.ar_invoices i JOIN ctrl.funding_decision d USING(invoice_row_id) JOIN raw.erp_orders e USING(order_item_id)
  WHERE d.decision='ELIGIBLE' ORDER BY i.invoice_date, i.invoice_row_id"""

def _enc(df, cats):
    X = df[FEATURES].copy()
    for c in CATS:
        X[c] = pd.Categorical(X[c], categories=cats[c]).codes
    return X.astype(float)

def tier(p, mode):
    t = "LOW" if p < LOW_MAX else "MEDIUM" if p < MED_MAX else "HIGH"
    override = None
    if t == "LOW" and mode in EXPEDITED:
        t, override = "MEDIUM", "SCF-2.2: expedited courier tier can never be auto-LOW"
    return t, override

def score_one(bundle, inv: dict):
    row = {**inv}
    X = _enc(pd.DataFrame([row]), bundle["cats"])
    p = float(bundle["model"].predict_proba(X)[0, 1])
    t, ov = tier(p, inv["shipping_mode"])
    sv = reasons.shap_matrix(bundle["model"], X)[0]
    rs = reasons.top_reasons(list(X.columns), sv, row, row, reasons.SCF_CATALOGUE)
    return {"late_probability": p, "tier": t, "policy_override": ov, "model_version": MODEL_VERSION,
            "reasons": [{"feature": f, "code": c, "text": txt, "shap": s} for f, v, s, c, txt in rs]}

def run(conn):
    df = pd.read_sql(SQL, conn)
    cats = {c: sorted(df[c].dropna().unique()) for c in CATS}
    cut = int(len(df) * 0.7)
    tr, te = df.iloc[:cut], df.iloc[cut:].copy()
    model = lgb.LGBMClassifier(n_estimators=150, learning_rate=0.05, num_leaves=15, min_child_samples=40, random_state=0, verbose=-1)
    model.fit(_enc(tr, cats), tr.late_delivery, categorical_feature=[FEATURES.index(c) for c in CATS])
    bundle = {"model": model, "cats": cats, "version": MODEL_VERSION}
    joblib.dump(bundle, BUNDLE)
    Xte = _enc(te, cats)
    p = model.predict_proba(Xte)[:, 1]
    tiers = [tier(pp, m) for pp, m in zip(p, te.shipping_mode)]
    te["p"], te["tier"], te["ov"] = p, [t[0] for t in tiers], [t[1] for t in tiers]
    conn.execute("DELETE FROM ctrl.scf_late_score")
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO ctrl.scf_late_score VALUES (%s,%s,%s,%s,%s)",
                        [(int(r.invoice_row_id), float(r.p), r.tier, r.ov, MODEL_VERSION) for r in te.itertuples()])
    # adverse-action style reasons for every HIGH-tier advance
    hi = np.where(te.tier.values == "HIGH")[0]
    sv = reasons.shap_matrix(model, Xte.iloc[hi]) if len(hi) else np.zeros((0, len(FEATURES)))
    rows = []
    for k, i in enumerate(hi):
        raw = te.iloc[i][FEATURES].to_dict()
        for rank, (f, v, s, code, text) in enumerate(reasons.top_reasons(FEATURES, sv[k], raw, raw, reasons.SCF_CATALOGUE), 1):
            rows.append((str(int(te.invoice_row_id.iloc[i])), "SCF_LATE_DELIVERY", rank, f, str(v), s, code, text, MODEL_VERSION))
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO ctrl.reason_code VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)", rows)
    seg = df.groupby("shipping_mode").late_delivery.agg(["mean", "count"]).round(4).reset_index()
    legacy_low = int(te.shipping_mode.isin(EXPEDITED).sum())
    return {
        "n_train": len(tr), "n_test": len(te), "base_late_rate": float(te.late_delivery.mean()),
        "roc_auc": float(roc_auc_score(te.late_delivery, p)), "pr_auc": float(average_precision_score(te.late_delivery, p)),
        "tier_mix": te.tier.value_counts().to_dict(), "policy_overrides": int(te.ov.notna().sum()),
        "expedited_invoices_in_test": legacy_low, "high_tier_with_reasons": int(len(hi)),
        "late_rate_by_shipping_mode": {r.shipping_mode: {"late_rate": float(r["mean"]), "n": int(r["count"])} for _, r in seg.iterrows()},
    }
