"""Data-trust layer: grain, semantics, cardinality, PII and gate-integrity checks, persisted to ctrl.dq_result."""
import uuid

def _one(conn, sql):
    return conn.execute(sql).fetchone()[0]

def run_dq(conn):
    run_id = uuid.uuid4()
    res = []
    def check(name, entity, passed, observed, expected, severity):
        res.append((name, entity, bool(passed), str(observed), expected, severity))
        conn.execute("INSERT INTO ctrl.dq_result(run_id,check_name,entity,passed,observed,expected,severity) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                     (run_id, name, entity, bool(passed), str(observed), expected, severity))

    n = _one(conn, "SELECT count(*) FROM raw.ar_invoices")
    d = _one(conn, "SELECT count(*) - count(DISTINCT invoice_number) FROM raw.ar_invoices")
    check("invoice_number_unique", "ar_invoices", d == 0, f"{d} repeated invoice_numbers", "0", "CRITICAL")
    u = _one(conn, "SELECT count(*) FROM raw.ar_invoices WHERE payment_status<>'Paid' AND payment_date IS NOT NULL")
    check("payment_date_is_not_cash_date", "ar_invoices", u == 0, f"{u} unpaid rows carry a payment_date", "0 (else payment_date unusable as paid test)", "HIGH")
    e_items = _one(conn, "SELECT count(DISTINCT order_item_id) FROM raw.erp_orders")
    e_rows = _one(conn, "SELECT count(*) FROM raw.erp_orders")
    e_orders = _one(conn, "SELECT count(DISTINCT order_id) FROM raw.erp_orders")
    check("erp_item_grain", "erp_orders", e_items == e_rows, f"{e_rows} rows / {e_items} items / {e_orders} orders", "items == rows", "CRITICAL")
    check("erp_order_id_not_a_key", "erp_orders", e_orders < e_rows, f"{e_orders} order ids for {e_rows} rows", "order_id repeats (header grain)", "INFO")
    j = _one(conn, "SELECT count(*) FROM mart.invoice_logistics")
    check("invoice_erp_join_one_to_one", "ar_invoices x erp_orders", j == n, f"{j} joined rows vs {n} invoices", "equal (no fan-out, no orphans)", "CRITICAL")
    on = _one(conn, "SELECT count(*) FROM raw.card_events WHERE channel='Online' AND browser IS NULL")
    off = _one(conn, "SELECT count(*) FROM raw.card_events WHERE channel<>'Online' AND browser IS NOT NULL")
    check("browser_null_structural", "card_events", on == 0 and off == 0, f"online-null={on}, offline-nonnull={off}", "null iff not Online -> never drop these rows", "HIGH")
    cnt = conn.execute("SELECT count(DISTINCT atm_id), count(*) FROM raw.atm_logs").fetchone()
    check("atm_panel_complete", "atm_logs", cnt[1] == cnt[0] * 180, f"{cnt[0]} ATMs, {cnt[1]} rows", "ATMs x 180 days", "MEDIUM")
    check("atm_sample_coverage", "atm_logs", cnt[0] == 1200, f"{cnt[0]} of 1,200 ATMs", "full network", "MEDIUM")
    pii = _one(conn, """SELECT count(*) FROM information_schema.columns WHERE table_schema='raw' AND table_name='erp_orders'
                        AND (column_name ILIKE '%email%' OR column_name ILIKE '%password%' OR column_name ILIKE '%street%'
                             OR column_name ILIKE '%fname%' OR column_name ILIKE '%lname%' OR column_name ILIKE '%zip%')""")
    check("no_pii_landed", "erp_orders", pii == 0, f"{pii} PII-like columns", "0", "CRITICAL")
    leak = _one(conn, """SELECT count(*) FROM ctrl.funding_decision d1 JOIN ctrl.funding_decision d2
                         ON d1.fingerprint=d2.fingerprint AND d1.invoice_row_id<d2.invoice_row_id
                         WHERE d1.decision='ELIGIBLE' AND d2.decision='ELIGIBLE'""")
    check("gate_no_duplicate_eligible", "funding_decision", leak == 0, f"{leak} duplicate fingerprints both ELIGIBLE", "0", "CRITICAL")
    return run_id, res
