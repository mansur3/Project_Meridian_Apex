"""E5.2 model cards generated from the actual run (SR 26-2 documentation). Approval status is always PENDING until MRM signs."""
import json
from .db import ROOT

def build(res, monitor):
    st = lambda m: [x for x in monitor if x["model"] == m]
    worst = lambda m: max((x["status"] for x in st(m)), key=["OK", "WARN", "ESCALATE"].index)
    f, s, a = res["fraud"], res["scf_late"], res["atm"]
    cards = {
     "fraud_lgbm": {"name": "Fraud Scorer (LightGBM)", "version": "lgbm-fraud-v2", "owner": "Fraud Ops / FDE", "intended_use": "Authorisation-time ALLOW/REVIEW/BLOCK with SHAP reason codes.",
        "not_for": "Credit decisions; any use of post-event outcomes.", "target": "is_fraud", "features": ["transaction_amount", "amt_ratio", "num_declined_30d", "num_chargebacks_ever", "hour", "dow", "merchant_category", "channel", "browser"],
        "excluded_leakage": ["fraud_amount_lost"], "validation": "Chronological 60/15/25 split; threshold tuned on validation window only.",
        "metrics": {"pr_auc": f["pr_auc"], "recall": f["recall"], "precision": f["precision"], "net_benefit_gross_of_recovery": f["net_benefit_gross_of_recovery"], "reason_code_deterministic": f["reason_code_deterministic"]},
        "limitations": ["Synthetic extract is perfectly separable by amt_ratio >= 2.41; real performance unknown.", "Review cost $18 from policy; recoveries not loaded, so benefit is gross.", "Block threshold 0.90 is an assumption."],
        "monitoring": worst("fraud"), "approval": "PENDING_MRM"},
     "scf_late": {"name": "SCF Late-Delivery Scorer (LightGBM)", "version": "lgbm-scf-late-v1", "owner": "SCF Underwriting / FDE", "intended_use": "Origination-time late-delivery risk tier with adverse-action reasons.",
        "not_for": "Funding without the deterministic collateral gate.", "target": "late_delivery", "features": ["total_amount", "terms_days", "days_ship_sched", "shipping_mode", "category_name", "customer_segment", "market", "order_region", "pay_type", "order_channel"],
        "excluded_leakage": ["days_ship_real", "delivery_status", "late_delivery", "ship_date", "payment_status", "payment_date"], "validation": "Chronological 70/30 split by invoice date.",
        "metrics": {"roc_auc": s["roc_auc"], "pr_auc": s["pr_auc"], "base_late_rate": s["base_late_rate"], "policy_overrides": s["policy_overrides"]},
        "limitations": ["Late delivery is a proxy for credit risk; overdue-risk target is separate and weak (see run report).", "Courier tier carries most of the signal."], "monitoring": worst("scf_late"), "approval": "PENDING_MRM"},
     "atm_q85": {"name": "ATM Cash Quantile Forecaster", "version": "hgb-q85-v1", "owner": "Retail Cash & CIT / FDE", "intended_use": "Daily 85th-percentile cash position per ATM (policy 3.2).",
        "not_for": "Operating on a network that differs from the 120-ATM sample without re-validation.", "target": "withdrawal_amount", "features": ["dow", "is_weekend", "is_salary_window", "lag7", "roll28", "roll7"],
        "excluded_leakage": [], "validation": "Last 28 days held out; 28 days before used for conformal calibration.",
        "metrics": {"model_stockout": a["model"]["stockout_rate"], "legacy_stockout": a["legacy"]["stockout_rate"], "model_excess": a["model"]["excess_cash_pct"], "legacy_excess": a["legacy"]["excess_cash_pct"]},
        "limitations": ["No loaded-balance history: position is the policy output.", "120 of 1,200 ATMs."], "monitoring": worst("atm_q85"), "approval": "PENDING_MRM"},
    }
    d = ROOT / "docs" / "model_cards"; d.mkdir(parents=True, exist_ok=True)
    for k, c in cards.items():
        md = [f"# Model card: {c['name']}", f"*Version {c['version']} · Owner {c['owner']} · Approval **{c['approval']}** · Monitoring {c['monitoring']}*", "",
              f"**Intended use:** {c['intended_use']}  ", f"**Not for:** {c['not_for']}  ", f"**Target:** `{c['target']}`  ", f"**Validation:** {c['validation']}", "",
              "## Features", ", ".join(f"`{x}`" for x in c["features"]), "", "## Excluded (post-event / leakage)", ", ".join(f"`{x}`" for x in c["excluded_leakage"]) or "none", "",
              "## Metrics (this run)"] + [f"- {m}: {v:.4f}" if isinstance(v, float) else f"- {m}: {v}" for m, v in c["metrics"].items()] + ["", "## Limitations"] + [f"- {x}" for x in c["limitations"]]
        (d / f"{k}.md").write_text("\n".join(md), encoding="utf-8")
    (d / "cards.json").write_text(json.dumps(cards, indent=2))
    return cards
