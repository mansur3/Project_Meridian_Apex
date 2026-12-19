"""ATM cash positioning: conformalised 85th-percentile forecast vs legacy flat 30-day mean x 1.40."""
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.cluster import KMeans

COST_OF_CAPITAL = 0.055
LEGACY_BUFFER = 1.40
MAX_STOPS = 18                  # overwritten from ctrl.assumption by assumptions.apply()
TAU = 0.85                      # FIN-POL-2026-08 §3.2: 85th-percentile service level
FEATS = ["dow", "is_weekend", "is_salary_window", "lag7", "roll28", "roll7"]

def features(df):
    df = df.sort_values(["atm_id", "log_date"]).copy()
    g = df.groupby("atm_id").withdrawal_amount
    # shift(1): only information available the day before (point-in-time)
    df["roll28"] = g.transform(lambda s: s.shift(1).rolling(28, min_periods=14).mean())
    df["roll7"] = g.transform(lambda s: s.shift(1).rolling(7, min_periods=4).mean())
    df["roll30"] = g.transform(lambda s: s.shift(1).rolling(30, min_periods=14).mean())
    df["lag7"] = g.shift(7)
    df["dow"] = pd.to_datetime(df.log_date).dt.dayofweek
    return df.dropna(subset=["roll28", "roll7", "lag7"])

def run(conn):
    raw = pd.read_sql("SELECT * FROM raw.atm_logs", conn)
    raw["withdrawal_amount"] = raw.withdrawal_amount.astype(float)
    df = features(raw)
    dates = sorted(df.log_date.unique())
    t0, c0 = dates[-28], dates[-56]                      # test = last 28 days, calibration = the 28 before
    tr, ca, te = df[df.log_date < c0], df[(df.log_date >= c0) & (df.log_date < t0)], df[df.log_date >= t0].copy()
    q = HistGradientBoostingRegressor(loss="quantile", quantile=TAU, max_depth=4, learning_rate=0.05, max_iter=200, random_state=0)
    q.fit(tr[FEATS], tr.withdrawal_amount)
    resid = ca.withdrawal_amount - q.predict(ca[FEATS])
    shift = max(0.0, float(np.quantile(resid, TAU)))      # conformal correction toward target coverage
    te["model_position"] = q.predict(te[FEATS]) + shift
    te["legacy_position"] = te.roll30 * LEGACY_BUFFER
    te = te.dropna(subset=["legacy_position"])
    def kpis(pos):
        act = te.withdrawal_amount
        short = act > pos
        excess = (pos - act).clip(lower=0)
        wk = te.is_weekend == 1
        return {"stockout_rate": float(short.mean()), "weekend_stockout_rate": float(short[wk].mean()),
                "salary_stockout_rate": float(short[te.is_salary_window == 1].mean()),
                "excess_cash_pct": float(excess.sum() / pos.sum()),
                "avg_position": float(pos.mean()),
                "capital_cost_per_atm_day": float((excess * COST_OF_CAPITAL / 365).mean())}
    # service-level frontier: lets the business pick the stockout/excess trade-off instead of a blanket +40%
    frontier = []
    for tau in (0.80, 0.85, 0.90, 0.95, 0.98):
        qt = HistGradientBoostingRegressor(loss="quantile", quantile=tau, max_depth=4, learning_rate=0.05, max_iter=200, random_state=0).fit(tr[FEATS], tr.withdrawal_amount)
        sh = max(0.0, float(np.quantile(ca.withdrawal_amount - qt.predict(ca[FEATS]), tau)))
        k = kpis(qt.predict(te[FEATS]) + sh)
        frontier.append({"service_level": tau, **k})
    import joblib
    from .db import ROOT
    joblib.dump({"model": q, "shift": shift, "features": FEATS}, ROOT / "models" / "atm_q85.joblib")
    out = {"legacy": kpis(te.legacy_position), "model": kpis(te.model_position), "frontier": frontier, "conformal_shift": shift,
           "test_window": [str(t0), str(dates[-1])], "n_atms": int(te.atm_id.nunique())}
    conn.execute("DELETE FROM ctrl.atm_forecast"); conn.execute("DELETE FROM ctrl.cit_cluster")
    rows = [(r.atm_id, r.log_date, r.withdrawal_amount, r.legacy_position, r.model_position) for r in te.itertuples()]
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO ctrl.atm_forecast VALUES (%s,%s,%s,%s,%s)", rows)
    # CIT clustering: ~18 ATMs per route cluster (source operating assumption)
    pos = raw.groupby("atm_id")[["lat", "lon"]].first().reset_index()
    k = int(np.ceil(len(pos) / MAX_STOPS))
    km = KMeans(n_clusters=k, n_init=10, random_state=0).fit(pos[["lat", "lon"]])
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO ctrl.cit_cluster VALUES (%s,%s,%s,%s)",
                        [(a, int(c), la, lo) for a, c, la, lo in zip(pos.atm_id, km.labels_, pos.lat, pos.lon)])
    out["cit_clusters"] = {"k": k, "sizes": sorted(np.bincount(km.labels_).tolist(), reverse=True)}
    return out
