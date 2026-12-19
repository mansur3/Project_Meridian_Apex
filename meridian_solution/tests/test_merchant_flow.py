"""Blueprint section 4: POD-led activation. The SLA clock starts at proven delivery and ends at a real first transaction."""
import datetime as dt, pytest
from meridian import assumptions, merchant_flow as mf

UTC = dt.timezone.utc
def ago(days): return dt.datetime.now(UTC) - dt.timedelta(days=days)

@pytest.fixture()
def env(sp):
    return sp, assumptions.load(sp)

def new(env, signed_days_ago=20):
    c, A = env
    return mf.register_contract(c, A, signed_at=ago(signed_days_ago))["merchant_id"]

def delivered(env, days_ago=10, mid=None):
    c, A = env; mid = mid or new(env)
    r = mf.record_event(c, A, mid, "DELIVERED_POD", ago(days_ago), carrier="DHL", tracking_id="TRK1", proof_ref="SIG-1")
    return mid, r

def test_contract_creates_mid_and_does_not_start_the_clock(env):
    c, A = env; r = mf.register_contract(c, A, signed_at=ago(3))
    assert r["mid"].startswith("MID") and r["sla_state"] == "AWAITING_POD" and r["sla_due_at"] is None

def test_pod_starts_the_sla_from_delivery_not_signature(env):
    mid, r = delivered(env, days_ago=10)
    assert r["ok"] and r["sla_state"] == "IN_SLA"
    assert abs((r["sla_due_at"] - r["pod_at"]).days - int(env[1]["merchant_sla_days"])) == 0

def test_pod_without_evidence_is_refused(env):
    c, A = env; mid = new(env)
    r = mf.record_event(c, A, mid, "DELIVERED_POD", ago(5))
    assert not r["ok"] and r["code"] == "NO_EVIDENCE" and state(c, mid) == "AWAITING_POD"

def test_first_pod_wins_and_a_different_one_is_refused(env):
    mid, _ = delivered(env, 10); c, A = env
    again = mf.record_event(c, A, mid, "DELIVERED_POD", ago(2), tracking_id="T2")
    assert not again["ok"] and again["code"] == "POD_ALREADY_RECORDED"

def test_same_pod_resent_is_idempotent(env):
    c, A = env; mid = new(env); t = ago(8)
    mf.record_event(c, A, mid, "DELIVERED_POD", t, tracking_id="T")
    assert mf.record_event(c, A, mid, "DELIVERED_POD", t, tracking_id="T")["idempotent"]
    assert c.execute("SELECT count(*) FROM merch.shipment_event WHERE merchant_id=%s AND event_type='DELIVERED_POD'", (mid,)).fetchone()[0] == 1

def test_nothing_can_happen_before_the_contract(env):
    mid = new(env, 5); c, A = env
    assert mf.record_event(c, A, mid, "DELIVERED_POD", ago(9), tracking_id="T")["code"] == "BEFORE_CONTRACT"

def test_future_events_are_refused(env):
    c, A = env; mid = new(env)
    assert mf.record_event(c, A, mid, "DELIVERED_POD", dt.datetime.now(UTC) + dt.timedelta(days=2), tracking_id="T")["code"] == "FUTURE_TIMESTAMP"

def test_delivery_cannot_precede_dispatch(env):
    c, A = env; mid = new(env)
    assert mf.record_event(c, A, mid, "DISPATCHED", ago(5), carrier="DHL", tracking_id="T")["ok"]
    assert mf.record_event(c, A, mid, "DELIVERED_POD", ago(7), tracking_id="T")["code"] == "POD_BEFORE_DISPATCH"

def test_dispatch_needs_a_mid(env):
    c, A = env      # a legacy merchant (contract only, no account)
    c.execute("INSERT INTO merch.merchant_contract VALUES ('LEGACY-1', %s, 720)", (ago(30),))
    assert mf.record_event(c, A, "LEGACY-1", "DISPATCHED", ago(20), tracking_id="T")["code"] == "NO_MID"

def test_activation_comes_from_a_real_first_transaction(env):
    mid, _ = delivered(env, 10); c, A = env
    assert state(c, mid) == "IN_SLA"
    r = mf.record_transaction(c, A, mid, "TX1", ago(7), 55.0)
    assert r["activated_now"] and r["sla_state"] == "MET"
    second = mf.record_transaction(c, A, mid, "TX2", ago(6), 20.0)
    assert not second["activated_now"] and second["activated_at"] == r["activated_at"]

def test_declined_transaction_does_not_activate(env):
    mid, _ = delivered(env, 10); c, A = env
    assert not mf.record_transaction(c, A, mid, "TXD", ago(7), 55.0, status="DECLINED")["activated_now"]

def test_transaction_before_delivery_is_refused(env):
    mid, _ = delivered(env, 10); c, A = env
    assert mf.record_transaction(c, A, mid, "TXB", ago(12), 5.0)["code"] == "BEFORE_DELIVERY"
    assert mf.record_transaction(c, A, new(env), "TXN", ago(1), 5.0)["code"] == "NO_DELIVERY"

def test_late_first_transaction_is_a_breach(env):
    c, A = env; mid = new(env, 80)
    mf.record_event(c, A, mid, "DELIVERED_POD", ago(60), tracking_id="T")
    assert mf.record_transaction(c, A, mid, "TXL", ago(10), 9.0)["sla_state"] == "SLA_BREACH"

def test_legacy_clock_would_have_judged_this_merchant_unfairly(env):
    """Delivery after 12 of the 30 days: the contract-signature clock says breach, the POD clock says met."""
    c, A = env; mid = new(env, 40)
    mf.record_event(c, A, mid, "DELIVERED_POD", ago(28), tracking_id="T"); mf.record_transaction(c, A, mid, "TXF", ago(5), 9.0)
    h_contract, h_pod, st = c.execute("SELECT legacy_hours_from_contract, hours_from_pod, sla_state FROM merch.activation_sla WHERE merchant_id=%s", (mid,)).fetchone()
    assert h_contract > 720 and h_pod < 720 and st == "MET"

def test_cancelled_merchants_leave_the_sla_counts_and_refuse_events(env):
    mid, _ = delivered(env, 10); c, A = env
    assert mf.cancel(c, mid, "Merchant withdrew")["sla_state"] == "CANCELLED"
    assert mf.record_transaction(c, A, mid, "TXC", ago(1), 5.0)["code"] == "CANCELLED"
    assert mf.cancel(c, new(env), "  ")["code"] == "NO_REASON"

def test_customs_hold_raises_attention_and_release_clears_it(env):
    c, A = env; mid = new(env, 12)
    mf.record_event(c, A, mid, "DISPATCHED", ago(11), tracking_id="T")
    mf.record_event(c, A, mid, "CUSTOMS_HOLD", ago(9), note="paperwork")
    kinds = {r[0] for r in c.execute("SELECT kind FROM merch.attention WHERE merchant_id=%s", (mid,)).fetchall()}
    assert {"CUSTOMS_HOLD", "KIT_STUCK"} <= kinds
    mf.record_event(c, A, mid, "CUSTOMS_RELEASED", ago(1))
    assert "CUSTOMS_HOLD" not in {r[0] for r in c.execute("SELECT kind FROM merch.attention WHERE merchant_id=%s", (mid,)).fetchall()}

def test_overdue_activation_needs_attention_only_for_merchants_we_hold_events_for(env):
    c, A = env; mid = new(env, 80); mf.record_event(c, A, mid, "DELIVERED_POD", ago(50), tracking_id="T")
    assert "SLA_BREACH_OPEN" in {r[0] for r in c.execute("SELECT kind FROM merch.attention WHERE merchant_id=%s", (mid,)).fetchall()}
    c.execute("INSERT INTO merch.merchant_contract VALUES ('OLD-1', %s, 720)", (ago(90),)); c.execute("INSERT INTO merch.terminal_shipment VALUES ('OLD-1', %s)", (ago(60),))
    assert c.execute("SELECT count(*) FROM merch.attention WHERE merchant_id='OLD-1'").fetchone()[0] == 0

def test_every_event_and_every_refusal_is_audited(env):
    mid, _ = delivered(env, 10); c, A = env
    mf.record_event(c, A, mid, "DELIVERED_POD", ago(2), tracking_id="X")           # refused
    steps = [(r[0], r[1]) for r in c.execute("SELECT step, outcome FROM ctrl.audit_event WHERE domain='MERCHANT' AND ref=%s ORDER BY event_id", (mid,)).fetchall()]
    assert ("MID_GENERATED", "PASS") in steps and ("DELIVERED_POD", "PASS") in steps and ("DELIVERED_POD", "REJECTED") in steps

def test_kpis_report_funnel_and_flag_the_missing_mdr_feed(env):
    mid, _ = delivered(env, 10); c, A = env; mf.record_transaction(c, A, mid, "TXK", ago(8), 30.0)
    k = mf.kpis(c)
    assert k["funnel"]["activated"] >= 1 and k["time_to_first_transaction"]["avg_hours_from_delivery"] is not None
    assert k["mdr"]["status"] == "AWAITING_MERCHANT_MDR_RATES" and k["mdr"]["revenue"] is None

def test_timeline_is_ordered_and_complete(env):
    mid, _ = delivered(env, 10); c, A = env; mf.record_transaction(c, A, mid, "TXT", ago(8), 30.0)
    ev = [e["event"] for e in mf.timeline(c, mid)["timeline"]]
    assert ev == ["CONTRACT_SIGNED", "MID_GENERATED", "DELIVERED_POD", "FIRST_TRANSACTION"]

def state(c, mid): return c.execute("SELECT sla_state FROM merch.activation_sla WHERE merchant_id=%s", (mid,)).fetchone()[0]
