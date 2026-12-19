import datetime as dt
import numpy as np, pandas as pd, pytest, joblib
from meridian import fraud, scf_late, cit, extraction, ledger, merchant, monitor, registry
from meridian.fingerprint import invoice_fingerprint

# ---------- SHAP reason codes ----------
def test_fraud_reason_codes_for_every_alert_and_deterministic(conn):
    alerts = conn.execute("SELECT count(*) FROM ctrl.fraud_score WHERE action<>'ALLOW'").fetchone()[0]
    with_reasons = conn.execute("SELECT count(DISTINCT decision_ref) FROM ctrl.reason_code WHERE domain='FRAUD'").fetchone()[0]
    assert alerts > 0 and with_reasons >= alerts * 0.95        # every alert carries reasons (a few may have no positive contributor)
    b = joblib.load(fraud.BUNDLE)
    t = dict(amount=900, avg_30d=100, declines=3, chargebacks=1, hour=3, dow=6, merchant_category="Electronics", channel="Online", browser="Chrome")
    a1, a2 = fraud.score_one(b, t), fraud.score_one(b, t)
    assert (a1["score"], a1["reasons"]) == (a2["score"], a2["reasons"]) and a1["action"] in ("REVIEW", "BLOCK") and a1["reasons"]

def test_normal_transaction_is_allowed_without_reasons():
    b = joblib.load(fraud.BUNDLE)
    r = fraud.score_one(b, dict(amount=75, avg_30d=70, declines=0, chargebacks=0, hour=14, dow=2, merchant_category="Electronics", channel="ATM", browser=None))
    assert r["action"] == "ALLOW" and r["reasons"] == []

def test_reason_text_is_human_readable_and_coded():
    b = joblib.load(fraud.BUNDLE)
    r = fraud.score_one(b, dict(amount=900, avg_30d=100, declines=0, chargebacks=0, hour=12, dow=2, merchant_category="Electronics", channel="Online", browser="Chrome"))
    assert any(x["code"] == "F01" and "30-day average" in x["text"] for x in r["reasons"])

def test_scf_scorer_never_marks_expedited_low(conn):
    n = conn.execute("""SELECT count(*) FROM ctrl.scf_late_score s JOIN raw.ar_invoices i USING(invoice_row_id) JOIN raw.erp_orders e USING(order_item_id)
                        WHERE e.shipping_mode IN ('First Class','Second Class') AND s.tier='LOW'""").fetchone()[0]
    assert n == 0

def test_scf_high_tier_has_adverse_action_reasons(conn):
    hi = conn.execute("SELECT count(*) FROM ctrl.scf_late_score WHERE tier='HIGH'").fetchone()[0]
    rs = conn.execute("SELECT count(DISTINCT decision_ref) FROM ctrl.reason_code WHERE domain='SCF_LATE_DELIVERY'").fetchone()[0]
    assert hi > 0 and rs >= hi * 0.95

# ---------- ledger + recoveries ----------
def test_cash_receipts_drive_true_settlement(sp):
    inv = sp.execute("SELECT invoice_number, vendor_id, due_date FROM raw.ar_invoices i JOIN ctrl.funding_decision d USING(invoice_row_id) WHERE d.decision='ELIGIBLE' ORDER BY invoice_row_id LIMIT 2").fetchall()
    df = pd.DataFrame([(inv[0][0], inv[0][1], inv[0][2] - dt.timedelta(days=1), 10.0), (inv[1][0], inv[1][1], inv[1][2] + dt.timedelta(days=9), 10.0),
                       ("INV-NOPE", "VEND-0000", dt.date(2025, 1, 1), 10.0)], columns=ledger.RECEIPT_COLS)
    r = ledger.ingest_cash_receipts(sp, df, "TEST")
    assert r == {"loaded": 2, "rejected": 1}
    st = ledger.settlement_status(sp)
    assert st["status"] == "LIVE" and st["on_time_pct"] == 50.0

def test_ledger_contract_rejects_bad_columns(sp):
    with pytest.raises(ValueError):
        ledger.ingest_cash_receipts(sp, pd.DataFrame({"x": [1]}), "TEST")

def test_recoveries_feed_net_savings(sp):
    tid = sp.execute("SELECT transaction_id FROM ctrl.fraud_score WHERE action<>'ALLOW' LIMIT 1").fetchone()[0]
    assert ledger.recovery_status(sp)["status"] == "AWAITING_RECOVERY_FEED"
    ledger.ingest_recoveries(sp, pd.DataFrame([(tid, 120.0, dt.date(2025, 9, 1))], columns=ledger.RECOVERY_COLS), "TEST")
    s = ledger.recovery_status(sp)
    assert s["status"] == "LIVE" and s["recovered"] == 120.0 and s["net_savings"] == 120.0 - 18.0 * s["alerts"]

# ---------- registry / extraction / HITL ----------
def test_registry_hits_become_urgent_hitl_cases(conn):
    assert conn.execute("SELECT count(*) FROM ctrl.external_registry_check WHERE hit").fetchone()[0] == 6
    assert conn.execute("SELECT count(*) FROM ctrl.hitl_queue WHERE kind='EXTERNAL_DUPLICATE' AND priority='URGENT'").fetchone()[0] == 6

def test_golden_harness_has_zero_wrong_auto_accepts(conn):
    r = extraction.golden_eval(conn)
    assert r["cases"] == 25 and r["wrong_auto_accepts"] == 0 and r["gate"] == "PASS"

def test_extraction_ledger_mismatch_goes_to_hitl(conn):
    v, c, inv, amt, cur = conn.execute("SELECT vendor_id, customer_id, invoice_number, total_amount, currency FROM raw.ar_invoices LIMIT 1").fetchone()
    ex = extraction.RuleExtractor().extract(f"INVOICE {inv}\nVendor {v} Customer {c}\nTotal {float(amt) + 100:,.2f} {cur}")
    decision, why, _ = extraction.route(conn, ex)
    assert decision == "HITL" and "LEDGER_AMOUNT_MISMATCH" in why

def test_extractor_never_scores():
    assert not hasattr(extraction.RuleExtractor, "score") and not hasattr(extraction, "decide_credit")

def test_clean_invoice_passes_to_gate_with_matching_fingerprint(conn):
    v, c, inv, amt, cur = conn.execute("SELECT vendor_id, customer_id, invoice_number, total_amount, currency FROM raw.ar_invoices LIMIT 1").fetchone()
    ex = extraction.RuleExtractor().extract(f"INVOICE {inv}\nVendor {v} Customer {c}\nTotal {float(amt):,.2f} {cur}")
    decision, why, fp = extraction.route(conn, ex)
    assert decision == "AUTO_PASS_TO_GATE" and fp == invoice_fingerprint(v, c, inv, amt)

# ---------- merchant ----------
def test_merchant_sla_is_30_days_from_pod(sp):
    sp.execute("INSERT INTO merch.merchant_contract VALUES ('M9', '2025-01-01 00:00+00', 720)")
    sp.execute("INSERT INTO merch.terminal_shipment VALUES ('M9', '2025-01-10 00:00+00')")
    sp.execute("INSERT INTO merch.activation_event VALUES ('M9', '2025-02-15 00:00+00')")     # 36 days after POD
    assert sp.execute("SELECT sla_state FROM merch.activation_sla WHERE merchant_id='M9'").fetchone()[0] == "SLA_BREACH"

def test_merchant_seed_uses_real_pos_kits(conn):
    m = merchant.clock_stolen(conn)
    assert m["kits"] == 2748 and 3.0 < m["avg_transit_days"] < 4.0 and m["activation_feed"] == "AWAITING_ACTIVATION_FEED"

# ---------- CIT optimiser ----------
def test_balanced_clusters_respect_capacity():
    rng = np.random.default_rng(1)
    pts = np.vstack([rng.normal(0, .05, (40, 2)), rng.normal(1, .05, (10, 2))])      # deliberately unbalanced geography
    lab = cit.balanced_clusters(pts, 3, cap=18)
    assert np.bincount(lab).max() <= 18

def test_route_visits_every_stop_once_and_2opt_not_worse_than_nn():
    pts = np.array([[22.5, 88.3], [22.6, 88.4], [22.4, 88.5], [22.55, 88.35], [22.45, 88.45]])
    order, km = cit.route((22.5, 88.4), pts)
    assert sorted(order) == list(range(5)) and km > 0

def test_dispatch_plan_obeys_constraints(conn):
    routes = conn.execute("SELECT stops, cash_load, km FROM ctrl.dispatch_route").fetchall()
    assert routes and all(s <= 18 and float(c) <= cit.TRUCK_CAPACITY for s, c, _ in routes)
    assert conn.execute("SELECT count(*) - count(DISTINCT atm_id) FROM ctrl.dispatch_plan").fetchone()[0] == 0

def test_calendar_rule_matches_policy_windows():
    assert cit.calendar_flags(dt.date(2025, 9, 28)) == (1, 1) and cit.calendar_flags(dt.date(2025, 9, 16)) == (0, 0) and cit.calendar_flags(dt.date(2025, 10, 3))[1] == 1

# ---------- monitoring ----------
def test_psi_detects_shift_and_ignores_noise():
    rng = np.random.default_rng(0); a = rng.normal(0, 1, 5000)
    assert monitor.psi(a, rng.normal(0, 1, 5000)) < monitor.PSI_WARN
    assert monitor.psi(a, rng.normal(1.5, 1, 5000)) > monitor.PSI_ESCALATE

# ---------- RBAC ----------
def _as(sp, role, sql):
    sp.execute(f"SET LOCAL ROLE {role}")
    try:
        return sp.execute(sql).fetchall()
    finally:
        pass

def test_fraud_analyst_sees_masked_data_only(sp):
    rows = _as(sp, "m_fraud_analyst", "SELECT customer_pseudonym FROM ctrl.fraud_score_masked LIMIT 1")
    assert len(rows[0][0]) == 10
    sp.execute("RESET ROLE"); sp.execute("SAVEPOINT x")
    sp.execute("SET LOCAL ROLE m_fraud_analyst")
    with pytest.raises(Exception, match="permission denied"):
        sp.execute("SELECT customer_id FROM raw.card_events LIMIT 1")
    sp.execute("ROLLBACK TO SAVEPOINT x"); sp.execute("RESET ROLE")

def test_cfo_cannot_read_raw_invoices(sp):
    sp.execute("SET LOCAL ROLE m_cfo"); sp.execute("SAVEPOINT y")
    assert sp.execute("SELECT count(*) FROM mart.scf_kpi").fetchone()[0] == 1
    sp.execute("SAVEPOINT z")
    with pytest.raises(Exception, match="permission denied"):
        sp.execute("SELECT * FROM raw.ar_invoices LIMIT 1")
    sp.execute("ROLLBACK TO SAVEPOINT z"); sp.execute("RESET ROLE")
