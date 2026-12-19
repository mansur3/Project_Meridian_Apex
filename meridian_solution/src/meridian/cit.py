"""CIT router: capacity-constrained (<=18 ATMs/route) clustering + next-day dispatch plan with 2-opt routing and truck cost model.
Costs from interview notes: $290/day/truck + $0.40/mile. Road factor, truck capacity, speed, service time are [Assumptions]."""
import datetime as dt
import numpy as np, pandas as pd, joblib
from sklearn.cluster import KMeans
from . import atm, atm_policy, audit, incidents
from .db import ROOT

MAX_STOPS = 18
TRUCK_DAY, PER_MILE = 290.0, 0.40
ROAD_FACTOR, SPEED_KMH, SERVICE_H, SHIFT_H = 1.30, 30.0, 0.25, 10.0   # [Assumptions]
TRUCK_CAPACITY = 2_500_000.0                                           # [Assumption] USD per truck

def haversine(a, b):
    la1, lo1, la2, lo2 = map(np.radians, (a[0], a[1], b[0], b[1]))
    h = np.sin((la2 - la1) / 2) ** 2 + np.cos(la1) * np.cos(la2) * np.sin((lo2 - lo1) / 2) ** 2
    return 6371.0 * 2 * np.arcsin(np.sqrt(h)) * ROAD_FACTOR

def balanced_clusters(pts, k, cap=None, iters=15, seed=0):
    """Balanced k-means: nearest-centroid assignment with a hard capacity, regret-ordered."""
    cap = cap or MAX_STOPS
    assert k * cap >= len(pts)
    cent = KMeans(n_clusters=k, n_init=10, random_state=seed).fit(pts).cluster_centers_
    for _ in range(iters):
        d = np.linalg.norm(pts[:, None, :] - cent[None, :, :], axis=2)
        regret = np.sort(d, axis=1)[:, 1] - np.sort(d, axis=1)[:, 0] if k > 1 else np.zeros(len(pts))
        lab, load = -np.ones(len(pts), int), np.zeros(k, int)
        for i in np.argsort(-regret):
            for c in np.argsort(d[i]):
                if load[c] < cap:
                    lab[i], load[c] = c, load[c] + 1
                    break
        new = np.array([pts[lab == c].mean(axis=0) if (lab == c).any() else cent[c] for c in range(k)])
        if np.allclose(new, cent):
            break
        cent = new
    return lab

def route(depot, pts):
    """Nearest-neighbour + 2-opt on a closed tour from the depot. Returns visiting order (indices into pts) and km."""
    n = len(pts)
    if n == 0:
        return [], 0.0
    nodes = [depot] + [tuple(p) for p in pts]
    D = np.array([[haversine(a, b) for b in nodes] for a in nodes])
    tour, left = [0], set(range(1, n + 1))
    while left:
        nxt = min(left, key=lambda j: D[tour[-1], j]); tour.append(nxt); left.remove(nxt)
    tour.append(0)
    improved = True
    while improved:
        improved = False
        for i in range(1, len(tour) - 2):
            for j in range(i + 1, len(tour) - 1):
                if D[tour[i - 1], tour[j]] + D[tour[i], tour[j + 1]] < D[tour[i - 1], tour[i]] + D[tour[j], tour[j + 1]] - 1e-9:
                    tour[i:j + 1] = tour[i:j + 1][::-1]; improved = True
    km = float(sum(D[tour[i], tour[i + 1]] for i in range(len(tour) - 1)))
    return [t - 1 for t in tour[1:-1]], km

def calendar_flags(d: dt.date):
    return int(d.weekday() >= 5), int(d.day <= 5 or d.day >= 26)       # policy windows: days 1-5 and 26-31

def plan(conn):
    raw = pd.read_sql("SELECT * FROM raw.atm_logs ORDER BY atm_id, log_date", conn)
    raw["withdrawal_amount"] = raw.withdrawal_amount.astype(float)
    raw["log_date"] = pd.to_datetime(raw.log_date)
    # calendar rule must reproduce the flags in the extract before we trust it for tomorrow
    wk = raw.log_date.dt.weekday.ge(5).astype(int); sal = ((raw.log_date.dt.day <= 5) | (raw.log_date.dt.day >= 26)).astype(int)
    agree = {"weekend": float((wk == raw.is_weekend).mean()), "salary_window": float((sal == raw.is_salary_window).mean())}
    last = raw.log_date.max().date(); day = last + dt.timedelta(days=1)
    is_wk, is_sal = calendar_flags(day)
    art = joblib.load(ROOT / "models" / "atm_q85.joblib")
    rows = []
    for a, g in raw.groupby("atm_id"):
        s = g.withdrawal_amount.values
        feat = {"dow": day.weekday(), "is_weekend": is_wk, "is_salary_window": is_sal, "lag7": s[-6], "roll28": s[-28:].mean(), "roll7": s[-7:].mean()}
        rows.append({"atm_id": a, **feat, "legacy": s[-30:].mean() * atm.LEGACY_BUFFER, "lat": g.lat.iloc[0], "lon": g.lon.iloc[0], "actual_prev": s[-1]})
    f = pd.DataFrame(rows)
    f["target"] = art["model"].predict(f[art["features"]]) + art["shift"]
    prev = pd.read_sql("SELECT atm_id, model_position::float AS mp, legacy_position::float AS lp FROM ctrl.atm_forecast WHERE log_date=%s",
                       conn, params=(last,)).set_index("atm_id")
    f = f.join(prev, on="atm_id")
    # twin: cash carried over = yesterday's position - yesterday's withdrawals (no balance feed in the pack: [DATA GAP] atm_balance)
    f["carry_model"] = (f.mp - f.actual_prev).clip(lower=0); f["carry_legacy"] = (f.lp - f.actual_prev).clip(lower=0)
    # Enforced fallback: while a named person has activated LEGACY_POLICY on an atm_q85 incident, the forecast is not used. The target is the
    # legacy position (30-day mean x buffer) and the estimated carry-over comes from the legacy position too. Real balances still apply.
    fb = incidents.active_fallback(conn, "atm_q85")
    policy_mode = "FALLBACK" if fb == "LEGACY_POLICY" else "MODEL"
    if policy_mode == "FALLBACK":
        f["target"] = f["legacy"]; f["carry_model"] = f["carry_legacy"]
    # cash policy engine: need = forecast + safety stock - available cash; real balances replace the estimate wherever the feed has them
    f = atm_policy.needs(f, atm_policy.latest_balances(conn, last))
    f["load_model"] = np.where(f.priority == "SKIP", 0.0, f.need); f["load_legacy"] = (f.legacy - f.carry_legacy).clip(lower=0)
    pts_all = f[["lat", "lon"]].values
    k = int(np.ceil(len(f) / MAX_STOPS))
    f["cluster"] = balanced_clusters(pts_all, k)
    conn.execute("DELETE FROM ctrl.cit_cluster")
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO ctrl.cit_cluster VALUES (%s,%s,%s,%s)", [(r.atm_id, int(r.cluster), r.lat, r.lon) for r in f.itertuples()])
    depot = tuple(pts_all.mean(axis=0))
    if conn.execute("SELECT 1 FROM ctrl.dispatch_execution WHERE plan_date=%s LIMIT 1", (day,)).fetchone():
        raise RuntimeError(f"Plan for {day} already has recorded executions; it cannot be regenerated")
    conn.execute("DELETE FROM ctrl.dispatch_plan WHERE plan_date=%s", (day,)); conn.execute("DELETE FROM ctrl.dispatch_route WHERE plan_date=%s", (day,))
    routes, violations = [], []
    for c, g in f[f.priority != "SKIP"].groupby("cluster"):
        order, km = route(depot, g[["lat", "lon"]].values)
        g = g.iloc[order]
        cash = float(g.load_model.sum()); miles = km * 0.621371
        hours = km / SPEED_KMH + SERVICE_H * len(g)
        cost = TRUCK_DAY + PER_MILE * miles
        if len(g) > MAX_STOPS or cash > TRUCK_CAPACITY or hours > SHIFT_H:
            violations.append({"cluster": int(c), "stops": len(g), "cash": cash, "hours": hours})
        conn.execute("INSERT INTO ctrl.dispatch_route VALUES (%s,%s,%s,%s,%s,%s)", (day, int(c), len(g), km, cash, cost))
        prev_pt, seq = depot, 0
        for r in g.itertuples():
            seq += 1; leg = float(haversine(prev_pt, (r.lat, r.lon))); prev_pt = (r.lat, r.lon)
            conn.execute("INSERT INTO ctrl.dispatch_plan(plan_date,cluster_id,stop_seq,atm_id,cash_to_load,leg_km,target,available,cash_source,priority) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                         (day, int(c), seq, r.atm_id, float(r.load_model), leg, float(r.target), float(r.available), r.cash_source, r.priority))
        routes.append({"cluster": int(c), "stops": len(g), "km": km, "cash": cash, "hours": hours, "truck_cost": cost,
                       "path": [{"atm_id": r.atm_id, "lat": r.lat, "lon": r.lon, "load": float(r.load_model)} for r in g.itertuples()]})
    pc, sc = f.priority.value_counts().to_dict(), f.cash_source.value_counts().to_dict()
    audit.write(conn, "ATM", day, [
        {"step": "NEEDS_CALCULATED", "outcome": "FALLBACK" if policy_mode == "FALLBACK" else "PASS", "detail": {"policy_mode": policy_mode, "target_source": "legacy position (30-day mean x buffer): atm_q85 is in LEGACY_POLICY fallback" if policy_mode == "FALLBACK" else "atm_q85 forecast", "formula": "target + safety stock - available cash", "priority": pc, "cash_source": sc,
                                                                  "note": "ESTIMATE = carried over from yesterday's position; no balance feed for those ATMs" if sc.get("ESTIMATE") else "all from the balance feed"}},
        {"step": "CLUSTERED", "outcome": "PASS", "detail": {"clusters": int(k), "max_stops": MAX_STOPS, "sizes": sorted(np.bincount(f.cluster).tolist(), reverse=True)}},
        {"step": "ROUTED", "outcome": "PASS", "detail": {"routes": len(routes), "total_km": round(float(sum(r["km"] for r in routes)), 1), "method": "nearest neighbour + 2-opt per cluster; not a full vehicle-routing solution"}},
        {"step": "CONSTRAINTS_CHECKED", "outcome": "FAIL" if violations else "PASS", "detail": {"violations": violations, "checked": ["stops per route", "truck capacity", "shift hours"],
                                                                                              "not_checked": ["service windows", "vault limits", "staffing"]}},
        {"step": "PLAN_PUBLISHED", "outcome": "PASS", "detail": {"stops": int(sum(r["stops"] for r in routes)), "cash_to_load": round(float(f.load_model.sum()), 2)}}])
    return {"policy_mode": policy_mode, "priority_counts": pc, "cash_source_counts": sc, "plan_date": str(day), "is_weekend": is_wk, "is_salary_window": is_sal, "calendar_agreement": agree, "depot": depot,
            "atms_planned": int(sum(r["stops"] for r in routes)), "routes": routes, "violations": violations,
            "max_stops": max(r["stops"] for r in routes), "cluster_sizes": sorted(np.bincount(f.cluster).tolist(), reverse=True),
            "total_km": float(sum(r["km"] for r in routes)), "total_truck_cost": float(sum(r["truck_cost"] for r in routes)),
            "cash_to_load_model": float(f.load_model.sum()), "cash_to_load_legacy": float(f.load_legacy.sum()),
            "target_model_total": float(f.target.sum()), "legacy_total": float(f.legacy.sum()),
            "atm_points": [{"atm_id": r.atm_id, "lat": r.lat, "lon": r.lon, "cluster": int(r.cluster), "target": float(r.target), "legacy": float(r.legacy), "load": float(r.load_model), "priority": r.priority, "cash_source": r.cash_source} for r in f.itertuples()]}
