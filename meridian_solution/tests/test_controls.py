import pytest
from meridian.fingerprint import invoice_fingerprint
from meridian import scf, fraud, dq

def test_fingerprint_sql_python_parity(conn):
    cases = [(" vend-1 ", "cust-2", "inv-9", "1234.5", "usd"), ("V", "C", "I", "0.005", "EUR"), ("V", "C", "I", "99.995", "INR")]
    for v, c, i, a, cur in cases:
        sql = conn.execute("SELECT ctrl.invoice_fingerprint(%s,%s,%s,%s::numeric)", (v, c, i, a)).fetchone()[0]
        assert sql == invoice_fingerprint(v, c, i, a)

def test_fingerprint_is_normalised():
    assert invoice_fingerprint("a", "b", "i", "10") == invoice_fingerprint(" A ", "B", "I", "10.00")

def test_no_duplicate_collateral_is_eligible(conn):
    assert conn.execute("""SELECT count(*) - count(DISTINCT fingerprint) FROM ctrl.funding_decision WHERE decision='ELIGIBLE'""").fetchone()[0] == 0

def test_registry_constraint_rejects_second_claim_even_from_raw_sql(sp):
    fp, rid = sp.execute("SELECT fingerprint, first_invoice_row_id FROM ctrl.collateral_registry LIMIT 1").fetchone()
    with pytest.raises(Exception):
        sp.execute("INSERT INTO ctrl.collateral_registry(fingerprint, first_invoice_row_id) VALUES (%s,%s)", (fp, rid))

def test_naive_paid_kpi_is_the_defect(conn):
    k = scf.kpis(conn)
    assert k["naive_dashboard_paid_pct"] == 100.0           # reproduces the BI defect
    assert round(k["paid_status_pct"], 4) == 65.4467        # matches the case-study audit
    assert k["unpaid_with_payment_date"] == 5183

def test_every_duplicate_row_is_blocked_or_cancelled(conn):
    blocked = dict(conn.execute("SELECT decision, count(*) FROM ctrl.funding_decision GROUP BY 1").fetchall())
    assert blocked["BLOCK_DUPLICATE_COLLATERAL"] + 2 == 225   # 2 of the 225 duplicate rows are Cancelled, caught earlier

def test_erp_join_is_item_grain_without_fanout(conn):
    assert conn.execute("SELECT count(*) FROM mart.invoice_logistics").fetchone()[0] == 15000

def test_no_pii_columns_landed(conn):
    _, res = dq.run_dq(conn)
    assert all(r[2] for r in res if r[0] == "no_pii_landed")

def test_models_never_use_post_event_features():
    assert not (scf.FORBIDDEN & set(scf.FEATURES))
    assert not (fraud.FORBIDDEN & set(fraud.FEATURES))

def test_merchant_sla_anchored_at_pod(sp):
    sp.execute("INSERT INTO merch.merchant_contract VALUES ('M1', '2025-01-01 00:00+00', 720)")
    sp.execute("INSERT INTO merch.terminal_shipment VALUES ('M1', '2025-01-10 00:00+00')")      # POD 9 days after contract
    sp.execute("INSERT INTO merch.activation_event VALUES ('M1', '2025-01-12 00:00+00')")       # 48h after POD
    r = sp.execute("SELECT sla_state, legacy_hours_from_contract, hours_from_pod FROM merch.activation_sla WHERE merchant_id='M1'").fetchone()
    assert r[0] == "MET" and r[2] == 48 and r[1] == 264      # legacy clock would have called this a breach

def test_merchant_awaiting_pod(sp):
    sp.execute("INSERT INTO merch.merchant_contract VALUES ('M2', '2025-01-01 00:00+00', 720)")
    assert sp.execute("SELECT sla_state FROM merch.activation_sla WHERE merchant_id='M2'").fetchone()[0] == "AWAITING_POD"
