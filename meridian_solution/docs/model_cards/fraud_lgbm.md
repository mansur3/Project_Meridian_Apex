# Model card: Fraud Scorer (LightGBM)
*Version lgbm-fraud-v2 · Owner Fraud Ops / FDE · Approval **PENDING_MRM** · Monitoring OK*

**Intended use:** Authorisation-time ALLOW/REVIEW/BLOCK with SHAP reason codes.  
**Not for:** Credit decisions; any use of post-event outcomes.  
**Target:** `is_fraud`  
**Validation:** Chronological 60/15/25 split; threshold tuned on validation window only.

## Features
`transaction_amount`, `amt_ratio`, `num_declined_30d`, `num_chargebacks_ever`, `hour`, `dow`, `merchant_category`, `channel`, `browser`

## Excluded (post-event / leakage)
`fraud_amount_lost`

## Metrics (this run)
- pr_auc: 0.9994
- recall: 0.9929
- precision: 0.9789
- net_benefit_gross_of_recovery: 64094.0200
- reason_code_deterministic: True

## Limitations
- Synthetic extract is perfectly separable by amt_ratio >= 2.41; real performance unknown.
- Review cost $18 from policy; recoveries not loaded, so benefit is gross.
- Block threshold 0.90 is an assumption.