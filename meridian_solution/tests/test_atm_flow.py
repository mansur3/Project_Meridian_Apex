"""Blueprint section 5: cash policy, real balances, execution feedback. Contracts are tested with synthetic rows inside a rolled-back savepoint."""
import datetime as dt, numpy as np, pandas as pd, pytest
from meridian import assumptions, atm_policy, atm_flow, cit

def frame(**kw):
    d = {"atm_id": ["A1", "A2", "A3"], "target": [100.0, 100.0, 100.0], "carry_model": [10.0, 80.0, 150.0]}; d.update(kw); return pd.DataFrame(d)

def test_need_is_forecast_plus_safety_minus_available(monkeypatch):
    monkeypatch.setattr(atm_policy, "SAFETY_PCT", 0.10)
    r = atm_policy.needs(frame(), {}).set_index("atm_id")
    assert r.loc["A1", "need"] == pytest.approx(100 * 1.10 - 10) and r.loc["A2", "need"] == pytest.approx(30) and r.loc["A3", "need"] == 0

def test_priority_urgent_routine_skip(monkeypatch):
    monkeypatch.setattr(atm_policy, "URGENT_COVER", 0.5); monkeypatch.setattr(atm_policy, "SAFETY_PCT", 0.0); monkeypatch.setattr(atm_policy, "MIN_LOAD", 0.0)
    r = atm_policy.needs(frame(), {"A1": 10.0, "A2": 80.0, "A3": 150.0}).set_index("atm_id")        # same cash, but measured
    assert (r.loc["A1", "priority"], r.loc["A2", "priority"], r.loc["A3", "priority"]) == ("URGENT", "ROUTINE", "SKIP")

def test_an_estimate_alone_can_never_make_an_atm_urgent():
    r = atm_policy.needs(frame(), {})
    assert "URGENT" not in set(r.priority) and set(r.priority) == {"ROUTINE", "SKIP"}

def test_small_needs_can_be_skipped(monkeypatch):
    monkeypatch.setattr(atm_policy, "MIN_LOAD", 25.0); monkeypatch.setattr(atm_policy, "SAFETY_PCT", 0.0)
    assert atm_policy.needs(frame(), {}).set_index("atm_id").loc["A2", "priority"] == "SKIP"        # needs 20, below the 25 minimum

def test_real_balance_overrides_the_estimate_and_says_so():
    r = atm_policy.needs(frame(), {"A1": 95.0}).set_index("atm_id")
    assert r.loc["A1", "cash_source"] == "BALANCE_FEED" and r.loc["A1", "available"] == 95.0 and r.loc["A1", "need"] == pytest.approx(5)
    assert r.loc["A2", "cash_source"] == "ESTIMATE"

def test_plan_declares_which_atms_run_on_estimates(sp):
    p = cit.plan(sp)
    assert p["cash_source_counts"].get("ESTIMATE") == 120 and "BALANCE_FEED" not in p["cash_source_counts"]
    assert sp.execute("SELECT count(*) FROM ctrl.dispatch_plan WHERE cash_source='ESTIMATE'").fetchone()[0] == p["atms_planned"]

def test_plan_uses_real_balance_when_the_feed_has_one(sp):
    base = cit.plan(sp); last = dt.date.fromisoformat(base["plan_date"]) - dt.timedelta(days=1)
    atm_id = base["routes"][0]["path"][0]["atm_id"]; target = [x for x in base["atm_points"] if x["atm_id"] == atm_id][0]["target"]
    atm_flow.ingest_balances(sp, pd.DataFrame([{"atm_id": atm_id, "balance_date": last, "closing_balance": target * 2}]), "test")      # full ATM: no stop needed
    after = cit.plan(sp)
    row = [x for x in after["atm_points"] if x["atm_id"] == atm_id][0]
    assert row["cash_source"] == "BALANCE_FEED" and row["priority"] == "SKIP" and row["load"] == 0
    assert after["atms_planned"] == base["atms_planned"] - 1

def test_empty_atm_becomes_urgent(sp):
    base = cit.plan(sp); last = dt.date.fromisoformat(base["plan_date"]) - dt.timedelta(days=1); atm_id = base["routes"][0]["path"][0]["atm_id"]
    atm_flow.ingest_balances(sp, pd.DataFrame([{"atm_id": atm_id, "balance_date": last, "closing_balance": 0.0}]), "test")
    assert [x for x in cit.plan(sp)["atm_points"] if x["atm_id"] == atm_id][0]["priority"] == "URGENT"

def test_balance_feed_rejects_bad_rows_with_reasons(sp):
    df = pd.DataFrame([{"atm_id": "NOPE", "balance_date": "2025-01-01", "closing_balance": 5},
                       {"atm_id": "ATM-0001", "balance_date": "2999-01-01", "closing_balance": 5},
                       {"atm_id": "ATM-0001", "balance_date": "2025-01-01", "closing_balance": -5}])
    r = atm_flow.ingest_balances(sp, df, "test")
    assert r["loaded"] == 0 and r["rejected"] == {"UNKNOWN_ATM": 1, "FUTURE_DATE": 1, "NEGATIVE_BALANCE": 1}

def test_balance_feed_contract_requires_columns(sp):
    with pytest.raises(ValueError): atm_flow.ingest_balances(sp, pd.DataFrame([{"atm_id": "ATM-0001"}]), "test")

def test_execution_must_be_a_planned_stop_and_reports_variance(sp):
    p = cit.plan(sp); day = p["plan_date"]; stop = p["routes"][0]["path"][0]; now = dt.datetime.now(dt.timezone.utc)
    assert atm_flow.record_execution(sp, day, "NOT-AN-ATM", 10, now, "ops")["code"] == "NOT_A_PLANNED_STOP"
    r = atm_flow.record_execution(sp, day, stop["atm_id"], stop["load"] * 0.9, now, "ops")
    assert r["ok"] and r["variance_pct"] == pytest.approx(-0.1)
    assert atm_flow.record_execution(sp, day, stop["atm_id"], 1, now + dt.timedelta(days=2), "ops")["code"] == "FUTURE_TIMESTAMP"

def test_executed_plan_cannot_be_regenerated(sp):
    p = cit.plan(sp); stop = p["routes"][0]["path"][0]
    atm_flow.record_execution(sp, p["plan_date"], stop["atm_id"], stop["load"], dt.datetime.now(dt.timezone.utc), "ops")
    with pytest.raises(RuntimeError): cit.plan(sp)

def test_outcomes_compare_plan_with_what_happened(sp):
    p = cit.plan(sp); day = p["plan_date"]; r0 = p["routes"][0]; s = r0["path"][0]; now = dt.datetime.now(dt.timezone.utc)
    atm_flow.record_execution(sp, day, s["atm_id"], s["load"], now, "ops")
    atm_flow.record_route_actual(sp, day, r0["cluster"], r0["km"] * 1.2, r0["truck_cost"] * 1.1)
    noon = dt.datetime.fromisoformat(day).replace(hour=12, tzinfo=dt.timezone.utc)
    atm_flow.record_stockout(sp, s["atm_id"], noon, noon + dt.timedelta(hours=3))
    atm_flow.record_stockout(sp, s["atm_id"], noon + dt.timedelta(days=30), None)        # outside the plan window: must not count
    o = sp.execute("SELECT planned_stops, executed_stops, unexecuted_stops, planned_km, actual_km, stockout_atms FROM mart.atm_outcomes WHERE plan_date=%s", (day,)).fetchone()
    assert o[0] == p["atms_planned"] and o[1] == 1 and o[2] == o[0] - 1 and float(o[4]) == pytest.approx(r0["km"] * 1.2) and o[5] == 1

def test_stockout_cannot_end_before_it_starts(sp):
    now = dt.datetime.now(dt.timezone.utc)
    assert atm_flow.record_stockout(sp, "ATM-0001", now, now - dt.timedelta(hours=1))["code"] == "BAD_INTERVAL"

def test_feed_status_is_honest_when_nothing_is_loaded(sp):
    s = atm_flow.feed_status(sp)
    assert s["balance_feed"] == "AWAITING_VAULT_BALANCE_FEED" and s["execution_feed"] == "AWAITING_CIT_EXECUTION_FEED"

def test_planning_is_audited_with_what_was_not_checked(sp):
    p = cit.plan(sp)
    d = sp.execute("SELECT detail FROM ctrl.audit_event WHERE domain='ATM' AND ref=%s AND step='CONSTRAINTS_CHECKED' ORDER BY event_id DESC LIMIT 1", (p["plan_date"],)).fetchone()[0]
    assert "service windows" in d["not_checked"] and "truck capacity" in d["checked"]

# ---- ATM fallback enforcement (atm_q85 -> LEGACY_POLICY) ----
from meridian import incidents

def _activate_atm_fallback(c):
    iid = incidents.open_incident(c, "atm_q85", "manual: forecast under-covers weekends", "HIGH", "MANUAL")["incident_id"]
    incidents.activate_fallback(c, iid, "Ops lead", "Forecast diverges from observed withdrawals")
    return iid

def test_plan_is_model_mode_without_an_active_fallback(sp):
    assert cit.plan(sp)["policy_mode"] == "MODEL"

def test_an_open_but_not_activated_incident_does_not_change_the_plan(sp):
    incidents.open_incident(sp, "atm_q85", "manual: looks off", "HIGH", "MANUAL")      # proposed only; a person has not activated it
    assert cit.plan(sp)["policy_mode"] == "MODEL"

def test_active_fallback_plans_from_the_legacy_position(sp):
    base = cit.plan(sp)
    _activate_atm_fallback(sp)
    fb = cit.plan(sp)
    assert fb["policy_mode"] == "FALLBACK"
    pts = {x["atm_id"]: x for x in fb["atm_points"]}
    assert all(p["target"] == pytest.approx(p["legacy"]) for p in pts.values())
    assert fb["target_model_total"] == pytest.approx(fb["legacy_total"]) and fb["target_model_total"] != pytest.approx(base["target_model_total"])

def test_fallback_is_audited_and_visible_in_the_stored_plan(sp):
    _activate_atm_fallback(sp); p = cit.plan(sp)
    d = sp.execute("SELECT outcome, detail FROM ctrl.audit_event WHERE domain='ATM' AND ref=%s AND step='NEEDS_CALCULATED' ORDER BY event_id DESC LIMIT 1", (p["plan_date"],)).fetchone()
    assert d[0] == "FALLBACK" and d[1]["policy_mode"] == "FALLBACK"
    assert sp.execute("SELECT count(*) FROM ctrl.dispatch_plan WHERE plan_date=%s", (p["plan_date"],)).fetchone()[0] == p["atms_planned"]

def test_real_balances_still_apply_in_fallback(sp):
    base = cit.plan(sp); last = dt.date.fromisoformat(base["plan_date"]) - dt.timedelta(days=1); atm_id = base["routes"][0]["path"][0]["atm_id"]
    _activate_atm_fallback(sp)
    legacy = [x for x in cit.plan(sp)["atm_points"] if x["atm_id"] == atm_id][0]["legacy"]
    atm_flow.ingest_balances(sp, pd.DataFrame([{"atm_id": atm_id, "balance_date": last, "closing_balance": legacy * 2}]), "test")
    row = [x for x in cit.plan(sp)["atm_points"] if x["atm_id"] == atm_id][0]
    assert row["cash_source"] == "BALANCE_FEED" and row["priority"] == "SKIP"

def test_resolving_the_incident_restores_the_model_plan(sp):
    iid = _activate_atm_fallback(sp); assert cit.plan(sp)["policy_mode"] == "FALLBACK"
    incidents.resolve(sp, iid, "Ops lead", "Forecast was revalidated against the last 28 days of data", "Retrain monthly and add weekend check")
    assert cit.plan(sp)["policy_mode"] == "MODEL"

def test_fallback_on_another_model_does_not_affect_the_atm_plan(sp):
    iid = incidents.open_incident(sp, "fraud_lgbm", "manual: scores look wrong", "HIGH", "MANUAL")["incident_id"]
    incidents.activate_fallback(sp, iid, "Ops lead", "Scores diverge from analyst outcomes")
    assert cit.plan(sp)["policy_mode"] == "MODEL"
