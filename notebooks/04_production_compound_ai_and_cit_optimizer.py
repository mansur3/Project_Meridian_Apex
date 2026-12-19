# NOTEBOOK 04: PRODUCTION VERIFY-THEN-FUND PIPELINE & CIT ROUTE OPTIMIZER
import hashlib
import numpy as np
import pandas as pd
from sklearn.cluster import KMeans
from sklearn.ensemble import HistGradientBoostingRegressor

invoices = pd.read_csv("../datasets/ar_b2b_invoices.csv")
atm = pd.read_csv("../datasets/atm_cash_logs.csv")

# 1. Cryptographic Collateral Gate
seen = {}
blocked_amt = 0.0
blocked_cnt = 0
for _, r in invoices.iterrows():
    h = hashlib.sha256(f"{r['vendor_id']}|{r['customer_id']}|{r['invoice_number']}|{r['total_amount']:.2f}".encode()).hexdigest()
    if h in seen:
        blocked_cnt += 1
        blocked_amt += r["total_amount"]
    else:
        seen[h] = r["order_item_id"]

print(f"[CRYPTO GATE] Blocked {blocked_cnt} double-pledged invoices totaling ${blocked_amt:,.2f}")

# 2. ATM Quantile Forecaster + 18-ATM K-Means CIT Route Clustering
atm["date"] = pd.to_datetime(atm["date"])
atm = atm.sort_values(["atm_id", "date"])
atm["lag_1d"] = atm.groupby("atm_id")["withdrawal_amount"].shift(1)
atm["lag_7d"] = atm.groupby("atm_id")["withdrawal_amount"].shift(7)
atm["roll_mean_14d"] = atm.groupby("atm_id")["withdrawal_amount"].transform(lambda s: s.rolling(14).mean().shift(1))
atm["dow"] = atm["date"].dt.dayofweek
atm["dom"] = atm["date"].dt.day

df_m = atm.dropna().copy()
cutoff = df_m["date"].max() - pd.Timedelta(days=30)
tr, te = df_m[df_m["date"] <= cutoff], df_m[df_m["date"] > cutoff].copy()

feats = ["is_weekend", "is_salary_window", "dow", "dom", "lag_1d", "lag_7d", "roll_mean_14d"]
model = HistGradientBoostingRegressor(loss="quantile", quantile=0.85, max_iter=150, random_state=42)
model.fit(tr[feats], tr["withdrawal_amount"])
te["ai_load"] = np.maximum(0, model.predict(te[feats]))
te["legacy_load"] = te["roll_mean_14d"] * 1.40

print(f"Legacy Idle Cash/ATM/Day: ${(te['legacy_load'] - te['withdrawal_amount']).clip(lower=0).mean():,.2f}")
print(f"AI Quantile Idle Cash/ATM/Day: ${(te['ai_load'] - te['withdrawal_amount']).clip(lower=0).mean():,.2f}")

last_day = te[te["date"] == te["date"].max()].copy()
k = max(1, int(np.ceil(len(last_day) / 18.0)))
last_day["route_cluster"] = KMeans(n_clusters=k, random_state=42, n_init=10).fit_predict(last_day[["lat", "lon"]])
print(f"[CIT ROUTER] Assigned {len(last_day)} ATMs into {k} armored routes (~18 ATMs/route).")
