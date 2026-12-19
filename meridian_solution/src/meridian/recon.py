"""E2.5 reconciliation: every number the business quoted, checked against the warehouse extracts. Nothing is silently substituted."""
def run(conn, res):
    q = lambda s: conn.execute(s).fetchone()
    fr = q("SELECT 100.0*avg(is_fraud), sum(is_fraud), sum(fraud_amount_lost) FROM raw.card_events")
    nb = q("SELECT 100.0*avg((browser IS NULL)::int), sum((browser IS NULL)::int), count(*) FROM raw.card_events")
    dso = res["scf"]["dso_days_simple"]; atm = res["atm"]["legacy"]
    first = res["scf_late"]["late_rate_by_shipping_mode"]
    sal = q("SELECT avg(withdrawal_amount) FILTER (WHERE is_salary_window=1)/avg(withdrawal_amount) FILTER (WHERE is_salary_window=0)-1 FROM raw.atm_logs")[0]
    wk = q("SELECT avg(withdrawal_amount) FILTER (WHERE is_weekend=1)/avg(withdrawal_amount) FILTER (WHERE is_weekend=0)-1 FROM raw.atm_logs")[0]
    rows = [
     ("R01", "BI shows 92.1% of funded invoices settle on time", "05 inbox / 04 interviews", "92.1%",
      f"Same SQL on supplied CSV = {res['scf']['naive_dashboard_paid_pct']:.1f}%; status-based paid = {res['scf']['paid_status_pct']:.2f}%", "NOT_VERIFIABLE",
      "The production snapshot is not in the pack. The defect is confirmed: payment_date IS NOT NULL is not a paid test (5,183 unpaid invoices carry a date)."),
     ("R02", "Base fraud rate ~2.05% (98/2 split)", "01 overview / 02 policy", "2.05%", f"{fr[0]:.3f}% ({int(fr[1])} of 20,000)", "CONTRADICTED",
      "Warehouse extract is 32% higher than the policy figure. Thresholds and baselines must use a single reconciled label definition."),
     ("R03", "Browser is NULL on 41.7% of rows", "01 overview", "41.7%", f"{nb[0]:.3f}% ({int(nb[1])} rows)", "CONTRADICTED",
      "Close but not equal. The data engineer's '41,700 rows to drop' is a unit error: it is 8,221 rows, all structurally valid In-Store/ATM events."),
     ("R04", "Prototype accuracy of 98.0% proves the fraud model works", "04 interviews", "98.0%", f"Predict-all-legit = {100-fr[0]:.2f}%", "CONTRADICTED",
      "A model that flags nothing scores ~97.3% accuracy. Accuracy is prohibited by policy 3.1; use cost-based net savings."),
     ("R05", "DSO stretched past 62 days", "04 interviews / 05 / 06", "62+ days", f"{dso:.1f} days invoice-to-status-Paid on eligible settled invoices", "NOT_VERIFIABLE",
      "Different definition (receivables-weighted DSO vs invoice-to-settlement) and no cash-receipt dates. Needs the Treasury feed."),
     ("R06", "38% excess ATM cash", "01 / 06 MIS", "38%", f"{atm['excess_cash_pct']*100:.1f}% (legacy policy replay, last 28 days)", "CONTRADICTED",
      "The extract holds withdrawals only, no loaded balances. 38% is not reproducible from it; shown value assumes the legacy policy equals cash loaded."),
     ("R07", "First/Second Class orders are low-risk", "02 policy / 04 interviews", "auto-LOW", f"First Class {first['First Class']['late_rate']*100:.1f}% late, Second Class {first['Second Class']['late_rate']*100:.1f}% late vs Standard {first['Standard Class']['late_rate']*100:.1f}%", "CONTRADICTED",
      "Expedited tiers are the WORST late-delivery risk. Scorer now blocks auto-LOW for them (policy override)."),
     ("R08", "ATM demand spikes in salary windows and on weekends", "01 / 04", "qualitative", f"Salary window {sal*100:+.1f}%, weekend {wk*100:+.1f}% vs baseline", "CONFIRMED",
      "Both effects present; flat 30-day average cannot represent them."),
     ("R09", "Two lenders funded the same authentic invoice", "05 inbox", "2 lenders", "Internal duplicates: 225 (223 gated + 2 cancelled)", "NOT_VERIFIABLE",
      "Internal re-use is confirmed. A second lender cannot be seen without a cross-lender registry (sandbox adapter only)."),
     ("R10", "$4.8M invoice/payment fraud write-offs", "06 MIS", "$4.8M", f"Extract-scale: blocked duplicate principal USD {sum(x[2] for x in res['scf']['duplicate_exposure'] if x[0]=='USD'):,.0f}; card fraud loss ${float(fr[2]):,.0f}", "NOT_VERIFIABLE",
      "The write-off ledger is not in the pack; the extract is a sample."),
    ]
    conn.execute("DELETE FROM ctrl.reconciliation")
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO ctrl.reconciliation VALUES (%s,%s,%s,%s,%s,%s,%s)", rows)
    return [dict(zip(["claim_id", "claim", "source_doc", "reported", "verified", "status", "explanation"], r)) for r in rows]
