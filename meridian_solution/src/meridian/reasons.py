"""Deterministic SHAP -> reason-code translation (SR 26-2 / ECOA reproducibility). Same input + same model => same codes."""
import numpy as np
import shap

FRAUD_CATALOGUE = {
    "amt_ratio": ("F01", lambda v, raw: f"Amount is {v:.1f}x the customer's 30-day average"),
    "transaction_amount": ("F02", lambda v, raw: f"Transaction amount of ${v:,.2f} is unusually high"),
    "num_declined_30d": ("F03", lambda v, raw: f"{int(v)} declined attempts in the last 30 days"),
    "num_chargebacks_ever": ("F04", lambda v, raw: f"{int(v)} prior chargebacks on the account"),
    "hour": ("F05", lambda v, raw: f"Unusual time of day ({int(v):02d}:00)"),
    "dow": ("F06", lambda v, raw: "Unusual day-of-week pattern"),
    "merchant_category": ("F07", lambda v, raw: f"Higher-risk merchant category ({raw})"),
    "channel": ("F08", lambda v, raw: f"Channel risk profile ({raw})"),
    "browser": ("F09", lambda v, raw: f"Browser / device signal ({raw})"),
}
SCF_CATALOGUE = {
    "shipping_mode": ("S01", lambda v, raw: f"Courier service tier '{raw}' has a high late-delivery history"),
    "days_ship_sched": ("S02", lambda v, raw: f"Scheduled transit of {int(v)} days leaves little SLA slack"),
    "category_name": ("S03", lambda v, raw: f"Goods category '{raw}' has elevated delay history"),
    "customer_segment": ("S04", lambda v, raw: f"Buyer segment '{raw}'"),
    "market": ("S05", lambda v, raw: f"Trade corridor '{raw}' congestion"),
    "order_region": ("S06", lambda v, raw: f"Destination region '{raw}'"),
    "pay_type": ("S07", lambda v, raw: f"Payment type '{raw}'"),
    "total_amount": ("S08", lambda v, raw: f"Invoice size ${v:,.0f}"),
    "terms_days": ("S09", lambda v, raw: f"Payment terms of {int(v)} days"),
    "order_channel": ("S10", lambda v, raw: f"Order channel '{raw}'"),
}

_EXPLAINERS = {}

def explainer(model):
    """TreeExplainer construction is expensive; build once per model object."""
    k = id(model)
    if k not in _EXPLAINERS:
        _EXPLAINERS[k] = shap.TreeExplainer(model)
    return _EXPLAINERS[k]

def shap_matrix(model, X):
    """SHAP values in log-odds for the positive class, shape (n, n_features), independent of shap/lightgbm version."""
    sv = explainer(model).shap_values(X)
    if isinstance(sv, list):
        sv = sv[1]
    sv = np.asarray(sv)
    if sv.ndim == 3:
        sv = sv[:, :, 1]
    return sv

def top_reasons(feature_names, shap_row, values, raw, catalogue, k=3):
    """Top-k risk-increasing contributions (positive SHAP) as (feature, value, shap, code, text)."""
    order = np.argsort(-shap_row)
    out = []
    for i in order:
        if shap_row[i] <= 0 or len(out) == k:
            break
        f = feature_names[i]
        code, fmt = catalogue[f]
        out.append((f, values[f], float(shap_row[i]), code, fmt(values[f], raw.get(f))))
    return out
