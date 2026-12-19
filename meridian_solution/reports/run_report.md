# Run report (numbers from `reports/run_results.json`; fictional training data)

## SCF
- Gate: 14,582 eligible, 223 blocked duplicate collateral, 195 cancelled. All 223 re-use an invoice on a different order item; all are Overdue.
- Blocked principal (not FX-summed): USD 1,383,513 / EUR 352,287 / INR 290,004 / GBP 144,331. Key re-use, not proven cross-lender fraud.
- Paid %: BI logic 100.0% vs status-based 65.45%; 5,183 unpaid invoices carry a payment_date.
- Late-delivery scorer (LightGBM, SHAP): ROC-AUC 0.75 on 4,375 held-out invoices; First Class 81.4% late, Second Class 81.2%, Standard 31.8%. Expedited tiers are never rated LOW. Overdue-risk model remains weak (AUC 0.63).

## Fraud (last 25% by time, 5,000 txns, 140 frauds; $18 review cost)
- Predict-all-legit accuracy 97.2%. Model recall 99.3%, precision 97.9%, 142 alerts, 420 SHAP reason codes, deterministic on re-run.
- Prevented loss $66,650 minus $2,556 review = $64,094 gross of recovery.
- Caveat: the data is perfectly separable by amount/30-day-average (frauds >= 2.41, legit <= 1.75). Not evidence of production accuracy.
- Live scoring: p50 7.4 ms, p99 12.8 ms including SHAP (single process).

## ATM (last 28 days, 120 ATMs; position = policy output, no balance feed)
| | Legacy | q85 (policy) | q95 |
|---|---|---|---|
| Stockout | 4.0% | 12.2% | 3.2% |
| Weekend stockout | 13.4% | 13.0% | 4.3% |
| Excess cash | 30.7% | 10.4% | 14.7% |
| Capital cost / ATM-day | $3.62 | $0.95 | $1.41 |
- At the policy's 85th percentile weekend stockouts do not improve; 90-95% on peak days needs a policy variance.
- Next-day plan (Sunday 2025-09-28, salary window): 120 ATMs, 7 routes, max 18 stops, 614 km, $2,183 truck cost, 0 constraint violations. Model loads $9.26M vs legacy $9.14M (higher demand day).

## Merchant
2,748 real POS kits: average 3.5 days contract-to-delivery (11.7% of the 30-day window), 586 in transit >= 5 days. Activation events not in the pack.

## Extraction / registry / monitoring
25-case golden gate: 16 auto, 9 to humans, 0 wrong auto-accepts (rule-based stand-in). Sandbox registry: 6 hits in 14,582 checks. 12 monitors OK.
