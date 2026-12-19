"""Blueprint section 2: Verify-Then-Fund flow, one invoice end to end. Written against the contract, not the implementation."""
import joblib, pytest
from meridian import assumptions, db, registry, scf_late, scf_flow

@pytest.fixture()
def env(sp):
    """A brand-new ERP order (uninvoiced), so the happy path is reachable without touching loaded data."""
    sp.execute("""INSERT INTO raw.erp_orders(order_item_id, order_id, shipping_mode, days_ship_sched, category_name, customer_segment, market, order_region, pay_type, order_status)
                  SELECT 900000001, order_id, shipping_mode, days_ship_sched, category_name, customer_segment, market, order_region, pay_type, order_status FROM raw.erp_orders LIMIT 1""")
    A = assumptions.load(sp)
    return sp, joblib.load(scf_late.BUNDLE), registry.build_sandbox(sp), A

def fields(**kw):
    return {"invoice_number": "INV-777000001", "vendor_id": "VEND-9001", "customer_id": "CUST-90001", "amount": "1250.00", "currency": "USD", **kw}

def run(env, **req):
    c, sc, reg, A = env
    base = {"fields": fields(), "order_item_id": 900000001}; base.update(req)
    return scf_flow.submit(c, sc, reg, base, A)

def steps(r): return {t["step"]: t["outcome"] for t in r["trace"]}

def test_happy_path_reserves_collateral_and_audits(env):
    r = run(env)
    assert r["outcome"] == "APPROVED_FOR_FUNDING"
    c = env[0]
    assert c.execute("SELECT count(*) FROM ctrl.collateral_registry WHERE fingerprint=%s", (r["fingerprint"],)).fetchone()[0] == 1
    assert c.execute("SELECT decision FROM ctrl.funding_decision WHERE invoice_row_id=%s", (r["invoice_row_id"],)).fetchone()[0] == "ELIGIBLE"
    assert c.execute("SELECT count(*) FROM ctrl.audit_event WHERE domain='SCF' AND ref='INV-777000001'").fetchone()[0] >= 8

def test_duplicate_submission_is_blocked_and_queued(env):
    run(env)
    c = env[0]
    c.execute("""INSERT INTO raw.erp_orders(order_item_id, order_id, shipping_mode, days_ship_sched, category_name, customer_segment, market, order_region, pay_type, order_status)
                 SELECT 900000002, order_id, shipping_mode, days_ship_sched, category_name, customer_segment, market, order_region, pay_type, order_status FROM raw.erp_orders WHERE order_item_id=900000001""")
    r = run(env, order_item_id=900000002)                      # same PDF re-keyed to a different order item
    assert r["outcome"] == "BLOCKED_DUPLICATE_COLLATERAL"
    assert c.execute("SELECT count(*) FROM ctrl.hitl_queue WHERE kind='DUPLICATE_COLLATERAL' AND ref='INV-777000001'").fetchone()[0] == 1

def test_amount_change_is_a_different_fingerprint(env):
    a = run(env); 
    assert a["outcome"] == "APPROVED_FOR_FUNDING"
    assert run(env, fields=fields(amount="1250.01"), order_item_id=900000001)["outcome"] == "REJECTED_LINKAGE"   # new key, but the order item is now taken

def test_missing_field_goes_to_exception_queue(env):
    r = run(env, fields=fields(vendor_id=None))
    assert r["outcome"] == "EXCEPTION_QUEUE" and steps(r)["VALIDATE"] == "FAIL"
    assert env[0].execute("SELECT count(*) FROM ctrl.hitl_queue WHERE kind='EXTRACTION_EXCEPTION'").fetchone()[0] >= 1

def test_noisy_ocr_text_is_never_auto_accepted(env):
    r = run(env, fields=None, text="Invoice INV-777000002 VEND-9001 CUST-90001 Total 1,2O0.5l USD")
    assert r["outcome"] == "EXCEPTION_QUEUE" and steps(r)["EXTRACT"] == "FAIL"

def test_unknown_order_item_is_rejected(env):
    assert run(env, order_item_id=1)["outcome"] in ("REJECTED_LINKAGE", "BLOCKED_DUPLICATE_COLLATERAL")
    assert run(env, order_item_id=987654321)["outcome"] == "REJECTED_LINKAGE"

def test_paid_without_cash_receipt_is_flagged_not_trusted(env):
    r = run(env, payment_status="Paid")
    assert steps(r)["PAYMENT_TRUTH"] == "WARN"

def test_cancelled_never_funds(env):
    assert run(env, payment_status="Cancelled")["outcome"] == "BLOCKED_CANCELLED"

def test_external_registry_hit_holds_funding(env):
    c, sc, _, A = env
    fp = scf_flow.invoice_fingerprint("VEND-9001", "CUST-90001", "INV-777000001", 1250.0)
    reg = registry.SandboxPartnerRegistry({fp: ("Sandbox Lender Z", 1250.0)})
    r = scf_flow.submit(c, sc, reg, {"fields": fields(), "order_item_id": 900000001}, A)
    assert r["outcome"] == "HOLD_EXTERNAL_DUPLICATE"

def test_model_is_advisory_by_default(env):
    r = run(env)
    assert [t for t in r["trace"] if t["step"] == "RISK_MODEL"][0]["outcome"] == "ADVISORY"

def test_dry_run_leaves_no_trace(env):
    c, sc, reg, A = env
    before = c.execute("SELECT count(*) FROM ctrl.audit_event").fetchone()[0]
    r = scf_flow.submit(c, sc, reg, {"fields": fields(), "order_item_id": 900000001}, A, dry_run=True)
    assert r["outcome"] == "APPROVED_FOR_FUNDING"
    assert c.execute("SELECT count(*) FROM ctrl.audit_event").fetchone()[0] == before
    assert c.execute("SELECT count(*) FROM raw.ar_invoices WHERE order_item_id=900000001").fetchone()[0] == 0

def test_audit_log_is_append_only(env):
    run(env)
    with pytest.raises(Exception):
        env[0].execute("DELETE FROM ctrl.audit_event")
