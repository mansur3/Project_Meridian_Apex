"""The mock pack: deterministic, contract-shaped, loadable through the real ingestors, and never mistaken for a delivered feed."""
import datetime as dt, json, pytest, pandas as pd
from meridian import atm_flow, cit, controls, feeds, ledger, merchant, merchant_flow, mockpack, roadmap

@pytest.fixture()
def pack(sp, tmp_path):
    mockpack.generate(sp, tmp_path); return tmp_path

def test_generation_is_deterministic(sp, tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"; mockpack.generate(sp, a); mockpack.generate(sp, b)
    for f in mockpack.FILES.values(): assert (a / f).read_bytes() == (b / f).read_bytes()

def test_files_match_the_real_feed_contracts(pack):
    assert list(pd.read_csv(pack / "cash_receipts.csv").columns) == ledger.RECEIPT_COLS
    assert list(pd.read_csv(pack / "fraud_recoveries.csv").columns) == ledger.RECOVERY_COLS
    assert list(pd.read_csv(pack / "merchant_activations.csv").columns) == merchant_flow.ACTIVATION_COLS
    assert list(pd.read_csv(pack / "atm_balances.csv").columns) == atm_flow.BALANCE_COLS
    m = json.loads((pack / "MANIFEST.json").read_text()); assert m["synthetic"] is True and "SYNTHETIC" in m["warning"]

def test_every_feed_has_rows(pack):
    for f in mockpack.FILES.values(): assert len(pd.read_csv(pack / f)) >= 5, f

def test_loading_goes_through_the_real_ingestors_with_no_rejections(sp, pack):
    r = mockpack.load(sp, pack)
    for k, v in r.items(): assert v["rejected"] == {} or v["rejected"] == 0, (k, v)
    for k, v in r.items(): assert v["loaded"] > 0, k

def test_every_loaded_row_is_tagged_mock(sp, pack):
    mockpack.load(sp, pack)
    for t in mockpack.TABLES.values():
        real, mock = feeds.split(sp, t); assert real == 0 and mock > 0, t

def test_mock_rows_never_count_as_a_delivered_feed(sp, pack):
    roadmap.seed(sp); mockpack.load(sp, pack)
    deps = {d["dep_id"]: d for d in roadmap.dependencies(sp)}
    for dep in ("DEP-01", "DEP-02", "DEP-03", "DEP-04"):
        assert deps[dep]["status"] == "AWAITING_FEED" and deps[dep]["rows"] == 0 and deps[dep]["synthetic_rows"] > 0
    assert atm_flow.feed_status(sp)["balance_feed"] == "SYNTHETIC" and atm_flow.feed_status(sp)["balances"] == 0
    assert ledger.settlement_status(sp)["status"] == "SYNTHETIC" and ledger.recovery_status(sp)["status"] == "SYNTHETIC"
    assert merchant.clock_stolen(sp)["activation_feed"] == "SYNTHETIC"
    assert atm_flow.feed_status(sp)["execution_feed"] == "SYNTHETIC"

def test_controls_still_say_awaiting_and_mention_the_mock_rows(sp, pack):
    mockpack.load(sp, pack)
    import uuid
    rows = controls.check_contracts(sp, uuid.uuid4())
    fed = [r for r in rows if r["check"] == "feed_delivered" and r["subject"] in mockpack.TABLES.values()]
    assert len(fed) == 4 and all(r["status"] == "AWAITING_FEED" and "synthetic" in r["observed"] for r in fed)

CORE = ["cash_receipts", "fraud_recoveries", "merchant_activations", "atm_balances"]      # the four registered feeds: they come before the plan, so the planner can still be re-run

def test_downstream_marts_and_the_planner_do_run_on_the_mock_rows(sp, pack):
    mockpack.load(sp, pack, only=CORE)
    assert sp.execute("SELECT count(*) FROM mart.settlement_true").fetchone()[0] > 0
    assert sp.execute("SELECT recoveries_loaded FROM mart.fraud_net_savings").fetchone()[0] > 0
    assert sp.execute("SELECT count(*) FROM merch.activation_sla WHERE activated_at IS NOT NULL").fetchone()[0] > 0
    assert cit.plan(sp)["cash_source_counts"].get("BALANCE_FEED", 0) > 0

def test_the_pack_is_realistic_enough_to_exercise_every_branch(sp, pack):
    mockpack.load(sp, pack, only=CORE)
    assert sp.execute("SELECT count(*) FILTER (WHERE on_time), count(*) FILTER (WHERE NOT on_time) FROM mart.settlement_true").fetchone() > (0, 0)
    s = dict(sp.execute("SELECT sla_state, count(*) FROM merch.activation_sla GROUP BY 1").fetchall()); assert s.get("MET") and s.get("SLA_BREACH")
    p = cit.plan(sp); assert "URGENT" in p["priority_counts"]

def test_real_data_is_refused_while_mock_rows_exist(sp, pack):
    mockpack.load(sp, pack)
    with pytest.raises(ValueError, match="unload"): atm_flow.ingest_balances(sp, pd.DataFrame([{"atm_id": "ATM-0001", "balance_date": dt.date.today(), "closing_balance": 1.0}]), "VAULT_FEED")
    with pytest.raises(ValueError, match="unload"): ledger.ingest_cash_receipts(sp, pd.DataFrame(columns=ledger.RECEIPT_COLS), "TREASURY")
    with pytest.raises(ValueError, match="unload"): ledger.ingest_recoveries(sp, pd.DataFrame(columns=ledger.RECOVERY_COLS), "OPS")
    with pytest.raises(ValueError, match="unload"): merchant_flow.ingest_activations(sp, pd.DataFrame(columns=merchant_flow.ACTIVATION_COLS), "ACQ")

def test_the_pack_will_not_load_over_real_rows(sp, pack):
    atm_flow.ingest_balances(sp, pd.DataFrame([{"atm_id": sp.execute("SELECT atm_id FROM raw.atm_logs LIMIT 1").fetchone()[0], "balance_date": dt.date.today() - dt.timedelta(days=400), "closing_balance": 5.0}]), "VAULT_FEED")
    with pytest.raises(ValueError, match="real rows"): mockpack.load(sp, pack)

def test_it_will_not_load_twice(sp, pack):
    mockpack.load(sp, pack)
    with pytest.raises(ValueError, match="unload"): mockpack.load(sp, pack)

def test_unload_removes_every_mock_row_and_nothing_else(sp, pack):
    mockpack.load(sp, pack); before = sp.execute("SELECT count(*) FROM merch.merchant_contract").fetchone()[0]
    n = mockpack.unload(sp); assert all(v > 0 for v in n.values())
    for t in mockpack.TABLES.values(): assert feeds.split(sp, t) == (0, 0)
    assert sp.execute("SELECT count(*) FROM merch.merchant_contract").fetchone()[0] == before
    roadmap.seed(sp); assert roadmap.dependencies(sp) and ledger.settlement_status(sp)["status"] == "AWAITING_TREASURY_FEED"

def test_real_data_loads_after_unload_and_is_not_mock(sp, pack):
    mockpack.load(sp, pack); mockpack.unload(sp)
    a = sp.execute("SELECT atm_id FROM raw.atm_logs LIMIT 1").fetchone()[0]
    assert atm_flow.ingest_balances(sp, pd.DataFrame([{"atm_id": a, "balance_date": dt.date.today() - dt.timedelta(days=3), "closing_balance": 10.0}]), "VAULT_FEED")["loaded"] == 1
    assert feeds.split(sp, "raw.atm_balance") == (1, 0)

def test_a_tampered_file_is_refused(sp, pack):
    (pack / "cash_receipts.csv").write_text((pack / "cash_receipts.csv").read_text().replace("2", "3", 1))
    with pytest.raises(ValueError, match="hash"): mockpack.load(sp, pack)

def test_the_cli_demands_explicit_confirmation(capsys):
    assert mockpack.main(["load"]) == 2 and "--yes-synthetic" in capsys.readouterr().err

# ---- the new real activation ingestor
def test_activation_ingestor_refuses_bad_rows(sp):
    m = sp.execute("SELECT c.merchant_id, s.carrier_pod_at FROM merch.merchant_contract c JOIN merch.terminal_shipment s USING (merchant_id) ORDER BY 1 LIMIT 1").fetchone()
    df = pd.DataFrame([{"merchant_id": "NOPE", "activated_at": "2020-01-01T00:00:00+00:00"},
                       {"merchant_id": m[0], "activated_at": (m[1] - dt.timedelta(days=1)).isoformat()},
                       {"merchant_id": m[0], "activated_at": (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=2)).isoformat()}])
    r = merchant_flow.ingest_activations(sp, df, "ACQ")
    assert r["loaded"] == 0 and r["rejected"] == {"UNKNOWN_MERCHANT": 1, "BEFORE_DELIVERY": 1, "FUTURE_DATE": 1}

def test_activation_ingestor_first_activation_wins(sp):
    m = sp.execute("SELECT c.merchant_id, s.carrier_pod_at FROM merch.merchant_contract c JOIN merch.terminal_shipment s USING (merchant_id) ORDER BY 1 LIMIT 1").fetchone()
    ok = pd.DataFrame([{"merchant_id": m[0], "activated_at": (m[1] + dt.timedelta(days=3)).isoformat()}])
    assert merchant_flow.ingest_activations(sp, ok, "ACQ")["loaded"] == 1
    assert merchant_flow.ingest_activations(sp, ok, "ACQ")["rejected"] == {"ALREADY_ACTIVATED": 1}


# ---- ATM dispatch-outcome feeds: truck loads, route actuals, stockouts
def test_atm_outcome_files_match_the_contracts(pack):
    assert list(pd.read_csv(pack / "atm_executions.csv").columns) == atm_flow.EXECUTION_COLS
    assert list(pd.read_csv(pack / "atm_route_actuals.csv").columns) == atm_flow.ROUTE_ACTUAL_COLS
    assert list(pd.read_csv(pack / "atm_stockouts.csv").columns) == atm_flow.STOCKOUT_COLS

def test_atm_outcomes_attach_to_the_planned_day_and_load_without_rejections(sp, pack):
    r = mockpack.load(sp, pack); day = str(sp.execute("SELECT max(plan_date) FROM ctrl.dispatch_plan").fetchone()[0])
    assert set(pd.read_csv(pack / "atm_executions.csv").plan_date.astype(str)) == {day}
    for k in ("atm_executions", "atm_route_actuals", "atm_stockouts"):
        assert r[k]["loaded"] > 0 and r[k]["rejected"] == {}, (k, r[k])

def test_the_outcomes_mart_runs_on_the_mock_rows(sp, pack):
    mockpack.load(sp, pack); day = sp.execute("SELECT max(plan_date) FROM ctrl.dispatch_plan").fetchone()[0]
    o = sp.execute("SELECT planned_stops, executed_stops, unexecuted_stops, planned_cash, loaded_cash, planned_km, actual_km, actual_cost, stockout_atms FROM mart.atm_outcomes WHERE plan_date=%s", (day,)).fetchone()
    assert 0 < o[1] < o[0] and o[2] == o[0] - o[1] and float(o[4]) > 0 and float(o[6]) > 0 and float(o[7]) > 0 and o[8] > 0

def test_the_pack_includes_short_loads_missed_stops_and_unresolved_stockouts(sp, pack):
    ex, st = pd.read_csv(pack / "atm_executions.csv"), pd.read_csv(pack / "atm_stockouts.csv")
    plan = dict(sp.execute("SELECT atm_id, cash_to_load::float FROM ctrl.dispatch_plan").fetchall())
    ratio = ex.apply(lambda r: r.loaded_amount / plan[r.atm_id], axis=1)
    assert (ratio < .9).any() and (ratio >= .9).any() and len(ex) < len(plan) and st.ended_at.isna().any() and st.ended_at.notna().any()

def test_outcome_feeds_read_synthetic_never_live(sp, pack):
    mockpack.load(sp, pack); s = atm_flow.feed_status(sp)
    assert s["execution_feed"] == "SYNTHETIC" and (s["executions"], s["route_actuals"], s["stockouts"]) == (0, 0, 0)
    assert s["synthetic_executions"] > 0 and s["synthetic_route_actuals"] > 0 and s["synthetic_stockouts"] > 0

def test_real_outcome_events_are_refused_while_mock_rows_exist(sp, pack):
    mockpack.load(sp, pack); day = str(sp.execute("SELECT max(plan_date) FROM ctrl.dispatch_plan").fetchone()[0]); now = dt.datetime.now(dt.timezone.utc)
    atm = sp.execute("SELECT atm_id FROM ctrl.dispatch_plan LIMIT 1").fetchone()[0]
    assert atm_flow.record_execution(sp, day, atm, 1.0, now, "ops")["code"] == "MOCK_DATA_LOADED"
    assert atm_flow.record_route_actual(sp, day, 0, 1.0, 1.0)["code"] == "MOCK_DATA_LOADED"
    assert atm_flow.record_stockout(sp, atm, now)["code"] == "MOCK_DATA_LOADED"

def test_a_plan_cannot_be_rebuilt_over_mock_truck_loads(sp, pack):
    mockpack.load(sp, pack)
    with pytest.raises(RuntimeError): cit.plan(sp)

def test_unload_clears_outcomes_and_real_events_work_again(sp, pack):
    mockpack.load(sp, pack); mockpack.unload(sp)
    assert atm_flow.feed_status(sp)["execution_feed"] == "AWAITING_CIT_EXECUTION_FEED"
    day = str(sp.execute("SELECT max(plan_date) FROM ctrl.dispatch_plan").fetchone()[0]); atm = sp.execute("SELECT atm_id FROM ctrl.dispatch_plan LIMIT 1").fetchone()[0]
    assert atm_flow.record_execution(sp, day, atm, 1.0, dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=1), "ops")["ok"]
    assert feeds.split(sp, "ctrl.dispatch_execution") == (1, 0)

def test_generation_without_a_plan_says_so(sp, tmp_path):
    sp.execute("DELETE FROM ctrl.dispatch_plan")
    with pytest.raises(ValueError, match="dispatch plan"): mockpack.generate(sp, tmp_path)

def test_partial_load_loads_only_the_named_feeds_and_rejects_unknown_names(sp, pack):
    mockpack.load(sp, pack, only=["atm_balances"])
    assert feeds.split(sp, "raw.atm_balance")[1] > 0 and feeds.split(sp, "ctrl.cash_receipt") == (0, 0)
    with pytest.raises(ValueError, match="unknown feed"): mockpack.load(sp, pack, only=["nope"])
    mockpack.load(sp, pack, only=["atm_executions"])         # a second partial load of a different feed is fine
    assert feeds.split(sp, "ctrl.dispatch_execution")[1] > 0
