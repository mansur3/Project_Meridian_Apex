# Model card: SCF Late-Delivery Scorer (LightGBM)
*Version lgbm-scf-late-v1 · Owner SCF Underwriting / FDE · Approval **PENDING_MRM** · Monitoring OK*

**Intended use:** Origination-time late-delivery risk tier with adverse-action reasons.  
**Not for:** Funding without the deterministic collateral gate.  
**Target:** `late_delivery`  
**Validation:** Chronological 70/30 split by invoice date.

## Features
`total_amount`, `terms_days`, `days_ship_sched`, `shipping_mode`, `category_name`, `customer_segment`, `market`, `order_region`, `pay_type`, `order_channel`

## Excluded (post-event / leakage)
`days_ship_real`, `delivery_status`, `late_delivery`, `ship_date`, `payment_status`, `payment_date`

## Metrics (this run)
- roc_auc: 0.7517
- pr_auc: 0.7506
- base_late_rate: 0.5056
- policy_overrides: 0

## Limitations
- Late delivery is a proxy for credit risk; overdue-risk target is separate and weak (see run report).
- Courier tier carries most of the signal.