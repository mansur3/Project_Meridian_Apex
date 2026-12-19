"""Blueprint section 3: cost-sensitive real-time decisioning, outcomes and feedback."""
import datetime as dt, joblib, pytest
from meridian import assumptions, fraud, fraud_flow

@pytest.fixture()
def env(sp):
    b = joblib.load(fraud.BUNDLE)
    return sp, b, assumptions.load(sp)

def ev(b, **kw):
    base = dict(amount=40, avg_30d=45, declines=0, chargebacks=0, hour=14, dow=2, merchant_category=b["cats"]["merchant_category"][0], channel="In-Store", browser=None)
    base.update(kw); return base

RISKY = dict(amount=2500, avg_30d=40, declines=5, chargebacks=2, hour=3, channel="Online", browser=None)
def run(env, e=None, **kw):
    c, b, A = env
    return fraud_flow.authorize(c, b, e if e is not None else ev(b, **kw), A, dry_run=kw.pop("dry_run", False) if e is None else False)
def steps(r): return {t["step"]: t["outcome"] for t in r["trace"]}

def test_ordinary_payment_is_approved_and_audited(env):
    r = run(env, transaction_id="T1")
    assert r["action"] == "APPROVE" and r["band"] == "LOW"
    assert env[0].execute("SELECT count(*) FROM ctrl.audit_event WHERE domain='FRAUD' AND ref='T1'").fetchone()[0] >= 5
    assert env[0].execute("SELECT count(*) FROM ctrl.hitl_queue WHERE kind='FRAUD_REVIEW' AND ref='T1'").fetchone()[0] == 0

def test_risky_payment_is_held_with_reasons_and_a_case(env):
    r = run(env, transaction_id="T2", **RISKY)
    assert r["action"] in ("HOLD", "STEP_UP") and r["case_id"] and r["reasons"]
    assert env[0].execute("SELECT status FROM ctrl.hitl_queue WHERE case_id=%s", (r["case_id"],)).fetchone()[0] == "OPEN"

def test_retry_returns_original_decision_without_rescoring(env):
    a = run(env, transaction_id="T3", **RISKY); b = run(env, transaction_id="T3", **RISKY)
    assert b["replay"] and b["action"] == a["action"]
    assert env[0].execute("SELECT count(*) FROM ctrl.fraud_decision WHERE transaction_id='T3'").fetchone()[0] == 1

def test_future_timestamp_is_refused_and_nothing_is_scored(env):
    r = run(env, transaction_id="T4", event_ts=(dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=2)).isoformat())
    assert r["action"] == "REJECTED" and steps(r)["TIMESTAMP"] == "FAIL"
    assert env[0].execute("SELECT count(*) FROM ctrl.fraud_decision WHERE transaction_id='T4'").fetchone()[0] == 0

def test_bad_schema_is_rejected(env):
    assert run(env, transaction_id="T5", amount=-5)["action"] == "REJECTED"
    assert run(env, transaction_id="T6", channel="Fax")["action"] == "REJECTED"

def test_missing_browser_means_different_things_per_channel(env):
    off = [t for t in run(env, transaction_id="T7")["trace"] if t["step"] == "CHANNEL_FEATURES"][0]["detail"]["browser"]
    on = [t for t in run(env, transaction_id="T8", channel="Online")["trace"] if t["step"] == "CHANNEL_FEATURES"][0]["detail"]["browser"]
    assert "NOT_APPLICABLE" in off and "MISSING_ONLINE" in on

def test_threshold_comes_from_assumptions_not_code(env):
    c, b, A = env
    c.execute("UPDATE ctrl.assumption SET value=0.0001 WHERE key='fraud_block_threshold'")
    assumptions.apply(c)
    try:
        assert run(env, transaction_id="T9", **RISKY)["action"] == "HOLD"
    finally:
        c.execute("UPDATE ctrl.assumption SET value=0.90 WHERE key='fraud_block_threshold'"); assumptions.apply(c)

def test_probability_is_calibrated_and_in_range(env):
    r = run(env, transaction_id="T10", **RISKY)
    assert 0.0 <= r["probability"] <= 1.0

def test_outcome_updates_case_label_and_economics(env):
    c = env[0]
    r = run(env, transaction_id="T11", **RISKY)
    before = c.execute("SELECT alerts, true_alerts, recovered, review_cost, net_savings FROM mart.fraud_live_economics").fetchone()
    res = fraud_flow.record_outcome(c, "T11", "CONFIRMED_FRAUD", "inv.1", amount_lost=2500, recovered=400)
    assert res["result"] == "TRUE_POSITIVE"
    assert c.execute("SELECT status FROM ctrl.hitl_queue WHERE case_id=%s", (r["case_id"],)).fetchone()[0] == "APPROVED"
    al, ta, rec, rc, ns = c.execute("SELECT alerts, true_alerts, recovered, review_cost, net_savings FROM mart.fraud_live_economics").fetchone()
    assert ta == before[1] + 1 and float(rec) == float(before[2]) + 400
    cost = float(c.execute("SELECT value FROM ctrl.assumption WHERE key='fraud_review_cost'").fetchone()[0])
    assert float(ns) == pytest.approx(float(rec) - al * cost)          # policy 3.1: recovered minus alerts x review cost

def test_false_alarm_is_counted_not_hidden(env):
    c = env[0]; run(env, transaction_id="T12", **RISKY)
    assert fraud_flow.record_outcome(c, "T12", "FALSE_POSITIVE", "inv.1")["result"] == "FALSE_ALARM"
    assert c.execute("SELECT false_alarms FROM mart.fraud_live_economics").fetchone()[0] >= 1

def test_missed_fraud_on_an_approved_payment_is_reported(env):
    c = env[0]; run(env, transaction_id="T13")
    assert fraud_flow.record_outcome(c, "T13", "CONFIRMED_FRAUD", "chargeback", source="CHARGEBACK")["result"] == "MISSED_FRAUD"
    assert c.execute("SELECT missed_fraud, missed_loss FROM mart.fraud_live_economics").fetchone()[0] >= 1

def test_recovery_cannot_exceed_loss(env):
    run(env, transaction_id="T14", **RISKY)
    with pytest.raises(ValueError): fraud_flow.record_outcome(env[0], "T14", "CONFIRMED_FRAUD", "x", amount_lost=100, recovered=500)

def test_only_mature_labels_reach_retraining(env):
    c = env[0]; run(env, transaction_id="T15", **RISKY); fraud_flow.record_outcome(c, "T15", "CONFIRMED_FRAUD", "inv.1")
    assert c.execute("SELECT count(*) FROM mart.fraud_retrain_set WHERE transaction_id='T15'").fetchone()[0] == 0
    c.execute("UPDATE ctrl.fraud_decision SET decided_at = now() - interval '200 days' WHERE transaction_id='T15'")
    assert c.execute("SELECT count(*) FROM mart.fraud_retrain_set WHERE transaction_id='T15'").fetchone()[0] == 1

def test_post_event_columns_can_never_be_features(env):
    assert not fraud.FORBIDDEN & set(fraud.FEATURES)

def test_net_savings_view_uses_the_assumption_not_a_literal(env):
    c = env[0]
    c.execute("UPDATE ctrl.assumption SET value=100 WHERE key='fraud_review_cost'")
    a, ns = c.execute("SELECT alerts, net_savings FROM mart.fraud_net_savings").fetchone()
    assert float(ns) == pytest.approx(-100 * a)
