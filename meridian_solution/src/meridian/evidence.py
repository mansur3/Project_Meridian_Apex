"""Evidence figures are computed from the loaded data every run. No number in the decision log is typed by hand."""
from .fingerprint import invoice_fingerprint  # noqa: F401  (fingerprint rule lives in SQL: ctrl.invoice_fingerprint)

def facts(conn, res):
    one = lambda sql: conn.execute(sql).fetchone()[0]
    f = {}
    f["dup_fingerprints"] = one("SELECT count(*) FROM (SELECT 1 FROM raw.ar_invoices GROUP BY ctrl.invoice_fingerprint(vendor_id,customer_id,invoice_number,total_amount) HAVING count(*)>1) x")
    f["unpaid_with_date"] = one("SELECT count(*) FROM raw.ar_invoices WHERE payment_status<>'Paid' AND payment_date IS NOT NULL")
    f["naive_on_time_pct"] = res["scf"]["naive_dashboard_paid_pct"]
    f["order_ids"] = one("SELECT count(DISTINCT order_id) FROM raw.erp_orders"); f["order_items"] = one("SELECT count(*) FROM raw.erp_orders")
    f["card_rows"] = one("SELECT count(*) FROM raw.card_events")
    f["browser_null_offline"] = one("SELECT count(*) FROM raw.card_events WHERE browser IS NULL AND channel<>'Online'")
    f["browser_null_online_pct"] = float(one("SELECT round(100.0*avg((browser IS NULL)::int),1) FROM raw.card_events WHERE channel='Online'"))
    f["fraud_prevalence_pct"] = float(one("SELECT round(100.0*avg(is_fraud),1) FROM raw.card_events"))
    f["late_by_mode"] = {m: float(p) for m, p in conn.execute("SELECT shipping_mode, round(100.0*avg(late_delivery),1) FROM raw.erp_orders GROUP BY 1").fetchall()}
    f["atms_in_extract"] = one("SELECT count(DISTINCT atm_id) FROM raw.atm_logs")
    f["avg_transit_days"] = res["merchant"]["avg_transit_days"]
    f["golden_cases"] = res["extraction"]["cases"]
    return f

def decisions(f, a):
    n = lambda x: f"{x:,}"
    m = f["late_by_mode"]
    return [
 ("D-001", "Funding gate = database uniqueness constraint on the SCF-2.1 fingerprint (vendor, customer, invoice#, amount)", "Duplicate collateral must be impossible to fund, even by a buggy client",
  f"{n(f['dup_fingerprints'])} duplicate fingerprints in ar_b2b_invoices, each on a different order_item_id", "Approved for pilot", "Duplicates prove key reuse, not confirmed cross-lender fraud"),
 ("D-002", "payment_status='Paid' replaces payment_date IS NOT NULL as paid test (SCF-2.3)", "payment_date is pre-filled with the scheduled date",
  f"{n(f['unpaid_with_date'])} unpaid rows have payment_date; naive on-time KPI = {f['naive_on_time_pct']}%", "Approved interim; Treasury cash feed required for true on-time rate", "Paid-after-due % is indicative until cash dates land"),
 ("D-003", "Join invoices to ERP at Order Item Id only", "Order Id repeats (header grain)", f"{n(f['order_ids'])} order ids vs {n(f['order_items'])} items", "Approved", "None"),
 ("D-004", "Keep structurally-null browser rows; encode NOT_APPLICABLE", "Browser exists only for Online",
  f"ATM/In-Store 100% null ({n(f['browser_null_offline'])} rows), Online {f['browser_null_online_pct']}% null", "Approved", f"Reject the interview-notes suggestion to drop NULL-browser rows (notes cite 41,700; this extract has {n(f['browser_null_offline'])} offline rows, all structural)"),
 ("D-005", f"Fraud judged on net savings with ${a['fraud_review_cost']:.0f} review cost (policy 3.1), never accuracy; chronological split", f"{f['fraud_prevalence_pct']}% prevalence makes accuracy meaningless",
  f"Predict-all-legit = {100 - f['fraud_prevalence_pct']:.1f}% accuracy", "Approved", "Recoveries not loaded: benefit is gross"),
 ("D-006", f"ATM position = conformalised q{round(a['atm_service_level']*100)} forecast (policy 3.2); +{round((a['atm_legacy_buffer']-1)*100)}% dispatcher padding retired", "Salary/weekend effects ignored by legacy policy",
  "Salary-window and weekend uplift measured in extract", "Approved for shadow run", f"{f['atms_in_extract']}-of-{n(int(a['atm_network_size']))} ATMs; no loaded-balance history"),
 ("D-007", "ERP PII columns never landed", "Minimisation; no PII needed for any control", "Email, password hash, names, street, zip present in extract", "Approved", "None"),
 ("D-008", "LightGBM + deterministic SHAP reason codes for fraud and SCF scorers", "SR 26-2 requires reproducible reason codes; RFC-042 LLM scoring vetoed", "Reason codes verified deterministic on re-run", "Approved", "Reason text catalogue needs MRM/legal wording review"),
 ("D-009", f"Merchant activation clock = {int(a['merchant_sla_days'])} days from carrier POD (SCF-2.4)", "Clock started at contract signature", f"Kits spend avg ~{f['avg_transit_days']} days in transit before the legacy clock even matters", "Approved", "Activation events feed missing"),
 ("D-010", "Expedited courier tiers can never be auto-LOW (SCF-2.2)", "First/Second Class were auto-marked low risk", f"First Class {m.get('First Class')}% late, Second Class {m.get('Second Class')}% late", "Approved", "None"),
 ("D-011", "Generative models limited to bounded extraction behind HITL + golden harness", "SR 26-2 boundary", f"{f['golden_cases']}-case golden harness requires zero wrong auto-accepts", "Approved", "Bundled extractor is rule-based; VLM to be swapped in under same harness"),
]
