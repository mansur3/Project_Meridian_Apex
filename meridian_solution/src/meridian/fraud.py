"""Cost-sensitive fraud scoring (LightGBM, in-VPC) with deterministic SHAP reason codes. Time-ordered validation."""
import numpy as np, pandas as pd, joblib, lightgbm as lgb
from sklearn.metrics import average_precision_score, roc_auc_score
from . import reasons
from .db import ROOT

REVIEW_COST = 18.00        # FIN-POL-2026-08 §3.1: Net Savings = Recovered - Alerts x $18
BLOCK_THRESHOLD = 0.90     # [Assumption] auto-block above this score; policy defines only the net-savings objective
FEATURES = ["transaction_amount", "amt_ratio", "num_declined_30d", "num_chargebacks_ever", "hour", "dow",
            "merchant_category", "channel", "browser"]
CATS = ["merchant_category", "channel", "browser"]
FORBIDDEN = {"fraud_amount_lost", "is_fraud"}
assert not FORBIDDEN & set(FEATURES)
MODEL_VERSION = "lgbm-fraud-v2"
BUNDLE = ROOT / "models" / "fraud_lgbm.joblib"

def prepare(df):
    x = df.copy()
    x["amt_ratio"] = x.transaction_amount / x.avg_txn_amount_30d.replace(0, np.nan)
    x["hour"], x["dow"] = x.event_ts.dt.hour, x.event_ts.dt.dayofweek
    x["browser"] = np.where(x.browser.isna(), np.where(x.channel == "Online", "MISSING_ONLINE", "NOT_APPLICABLE"), x.browser)
    return x

def encode(x, cats):
    out = x[FEATURES].copy()
    for c in CATS:
        out[c] = pd.Categorical(out[c], categories=cats[c]).codes
    return out.astype(float)

def best_threshold(score, amount, y):
    best = (np.inf, 1.0)
    for t in np.unique(np.round(score, 4)):
        flag = score >= t
        cost = amount[(y == 1) & ~flag].sum() + REVIEW_COST * flag.sum()
        if cost < best[0]:
            best = (cost, t)
    return best[1]

def explain(bundle, X_enc, raw_rows):
    """Return per-row top-3 reasons. raw_rows: list of dicts with original (un-encoded) values."""
    sv = reasons.shap_matrix(bundle["model"], X_enc)
    names = list(X_enc.columns)
    return [reasons.top_reasons(names, sv[i], raw_rows[i], raw_rows[i], reasons.FRAUD_CATALOGUE) for i in range(len(X_enc))]

def score_one(bundle, txn: dict):
    """Real-time path used by the API. Reports model latency and SHAP-explanation latency separately."""
    import time
    browser = txn.get("browser")
    if not browser:
        browser = "MISSING_ONLINE" if txn["channel"] == "Online" else "NOT_APPLICABLE"
    row = {"transaction_amount": float(txn["amount"]), "amt_ratio": float(txn["amount"]) / max(float(txn["avg_30d"]), 1e-9),
           "num_declined_30d": int(txn["declines"]), "num_chargebacks_ever": int(txn["chargebacks"]),
           "hour": int(txn["hour"]), "dow": int(txn["dow"]), "merchant_category": txn["merchant_category"],
           "channel": txn["channel"], "browser": browser}
    X = encode(pd.DataFrame([row]), bundle["cats"])
    t0 = time.perf_counter()
    p = float(bundle["model"].predict_proba(X)[0, 1])
    t1 = time.perf_counter()
    action = "BLOCK" if p >= BLOCK_THRESHOLD else "REVIEW" if p >= bundle["threshold"] else "ALLOW"
    prob = float(bundle["calibrator"].predict([p])[0]) if bundle.get("calibrator") is not None else p
    band = {"ALLOW": "LOW", "REVIEW": "MEDIUM", "BLOCK": "HIGH"}[action]
    contrib = reasons.shap_matrix(bundle["model"], X)[0]
    rs = reasons.top_reasons(list(X.columns), contrib, row, row, reasons.FRAUD_CATALOGUE) if action != "ALLOW" else []
    t2 = time.perf_counter()
    return {"score": p, "probability": prob, "band": band, "action": action, "threshold": bundle["threshold"], "model_version": MODEL_VERSION,
            "model_ms": (t1 - t0) * 1000, "explain_ms": (t2 - t1) * 1000,
            "reasons": [{"feature": f, "code": c, "text": t, "shap": s} for f, v, s, c, t in rs],
            "contributions": sorted([{"feature": n, "shap": float(v)} for n, v in zip(X.columns, contrib)], key=lambda d: -abs(d["shap"]))}

def run(conn):
    df = pd.read_sql("SELECT * FROM raw.card_events ORDER BY event_ts", conn)
    for c in ("transaction_amount", "avg_txn_amount_30d", "fraud_amount_lost"):
        df[c] = df[c].astype(float)
    x = prepare(df)
    cats = {c: sorted(x[c].dropna().unique()) for c in CATS}
    n = len(x); a, b = int(n * 0.6), int(n * 0.75)
    tr, va, te = x.iloc[:a], x.iloc[a:b], x.iloc[b:]
    spw = (1 - tr.is_fraud.mean()) / tr.is_fraud.mean()
    model = lgb.LGBMClassifier(n_estimators=200, learning_rate=0.05, num_leaves=15, min_child_samples=10, subsample=0.8, subsample_freq=1,
                               colsample_bytree=0.9, scale_pos_weight=spw, random_state=0, verbose=-1)
    model.fit(encode(tr, cats), tr.is_fraud, categorical_feature=[FEATURES.index(c) for c in CATS])
    s_va, s_te = model.predict_proba(encode(va, cats))[:, 1], model.predict_proba(encode(te, cats))[:, 1]
    thr = float(best_threshold(s_va, va.transaction_amount.values, va.is_fraud.values))
    flag, y = s_te >= thr, te.is_fraud.values
    prevented = te.fraud_amount_lost.values[flag & (y == 1)].sum()
    # Probability calibration (blueprint: "probability + calibrated risk band"). scale_pos_weight inflates raw scores, so they are ranks, not probabilities.
    from sklearn.isotonic import IsotonicRegression
    from sklearn.metrics import brier_score_loss
    cal = IsotonicRegression(out_of_bounds="clip", y_min=0.0, y_max=1.0).fit(s_va, va.is_fraud.values)
    p_te = cal.predict(s_te); edges = [0, 0.1, 0.3, 0.5, 0.7, 0.9, 1.0000001]
    cal_bins = []
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (s_te >= lo) & (s_te < hi)
        if m.any():
            cal_bins.append({"score_from": lo, "score_to": min(hi, 1.0), "n": int(m.sum()), "frauds": int(te.is_fraud.values[m].sum()),
                             "observed_rate": float(te.is_fraud.values[m].mean()), "calibrated_probability": float(p_te[m].mean()), "raw_score_mean": float(s_te[m].mean())})
    calibration = {"method": "isotonic, fitted on the validation window, checked on the test window", "brier_raw": float(brier_score_loss(te.is_fraud.values, s_te)),
                   "brier_calibrated": float(brier_score_loss(te.is_fraud.values, p_te)), "bins": cal_bins}
    bundle = {"model": model, "cats": cats, "threshold": thr, "version": MODEL_VERSION, "calibrator": cal}
    joblib.dump(bundle, BUNDLE)

    act = np.where(s_te >= BLOCK_THRESHOLD, "BLOCK", np.where(flag, "REVIEW", "ALLOW"))
    conn.execute("DELETE FROM ctrl.fraud_score")
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO ctrl.fraud_score(transaction_id,score,action,model_version) VALUES (%s,%s,%s,%s)",
                        [(t, float(s), a_, MODEL_VERSION) for t, s, a_ in zip(te.transaction_id, s_te, act)])
    # SHAP reason codes for every non-ALLOW decision (ECOA/SR 26-2 reproducibility)
    idx = np.where(act != "ALLOW")[0]
    Xte = encode(te, cats)
    rs = explain(bundle, Xte.iloc[idx], [te.iloc[i][FEATURES].to_dict() for i in idx])
    rows = []
    for i, reasons_ in zip(idx, rs):
        for rank, (f, v, s, code, text) in enumerate(reasons_, 1):
            rows.append((te.transaction_id.iloc[i], "FRAUD", rank, f, str(v), s, code, text, MODEL_VERSION))
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO ctrl.reason_code VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)", rows)
    # determinism check: explaining the same rows twice must give identical codes
    again = explain(bundle, Xte.iloc[idx[:25]], [te.iloc[i][FEATURES].to_dict() for i in idx[:25]])
    deterministic = all([(r[3], round(r[2], 9)) for r in a_] == [(r[3], round(r[2], 9)) for r in b_] for a_, b_ in zip(rs[:25], again))
    from sklearn.inspection import permutation_importance
    pi = permutation_importance(model, Xte, y, scoring="average_precision", n_repeats=5, random_state=0)
    codes = pd.Series([r[6] for r in rows]).value_counts().to_dict()
    return {
        "calibration": calibration,
        "test_rows": len(te), "test_frauds": int(y.sum()), "prevalence": float(y.mean()),
        "naive_accuracy_predict_all_legit": float(1 - y.mean()),
        "pr_auc": float(average_precision_score(y, s_te)), "roc_auc": float(roc_auc_score(y, s_te)),
        "threshold": thr, "flagged": int(flag.sum()),
        "precision": float(y[flag].mean()) if flag.any() else 0.0, "recall": float(flag[y == 1].mean()) if y.sum() else 0.0,
        "prevented_loss": float(prevented), "review_cost": float(REVIEW_COST * flag.sum()),
        "net_benefit_gross_of_recovery": float(prevented - REVIEW_COST * flag.sum()),
        "reason_code_deterministic": bool(deterministic), "reason_code_rows": len(rows), "reason_code_mix": codes,
        "top_features": dict(sorted(zip(FEATURES, map(float, pi.importances_mean)), key=lambda kv: -kv[1])[:5]),
        "actions": {k: int(v) for k, v in zip(*np.unique(act, return_counts=True))},
    }
