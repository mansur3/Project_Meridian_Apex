# Model card: ATM Cash Quantile Forecaster
*Version hgb-q85-v1 · Owner Retail Cash & CIT / FDE · Approval **PENDING_MRM** · Monitoring OK*

**Intended use:** Daily 85th-percentile cash position per ATM (policy 3.2).  
**Not for:** Operating on a network that differs from the 120-ATM sample without re-validation.  
**Target:** `withdrawal_amount`  
**Validation:** Last 28 days held out; 28 days before used for conformal calibration.

## Features
`dow`, `is_weekend`, `is_salary_window`, `lag7`, `roll28`, `roll7`

## Excluded (post-event / leakage)
none

## Metrics (this run)
- model_stockout: 0.1217
- legacy_stockout: 0.0402
- model_excess: 0.1041
- legacy_excess: 0.3069

## Limitations
- No loaded-balance history: position is the policy output.
- 120 of 1,200 ATMs.