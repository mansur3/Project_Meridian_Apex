"""SCF: settlement-truth KPIs, duplicate exposure, and an origination-time overdue-risk model (shadow only)."""
import numpy as np, pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.metrics import roc_auc_score, average_precision_score

FEATURES = ["total_amount", "terms_days", "currency", "order_channel", "shipping_mode", "days_ship_sched",
            "category_name", "customer_segment", "market"]
CATS = ["currency", "order_channel", "shipping_mode", "category_name", "customer_segment", "market"]
FORBIDDEN = {"days_ship_real", "delivery_status", "late_delivery", "payment_status", "payment_date"}  # known only after origination
assert not FORBIDDEN & set(FEATURES)

def kpis(conn):
    k = conn.execute("SELECT * FROM mart.scf_kpi").fetchone()
    gate = dict(conn.execute("SELECT decision, count(*) FROM ctrl.funding_decision GROUP BY 1").fetchall())
    expo = conn.execute("SELECT currency, blocked_invoices, blocked_amount, blocked_overdue_amount FROM mart.duplicate_exposure ORDER BY 1").fetchall()
    dso = conn.execute("""SELECT round(avg(days_to_settle),1), round(sum(days_to_settle*total_amount)/sum(total_amount),1),
                                 round(100.0*avg(paid_after_due::int),1)
                          FROM mart.invoice_settlement WHERE is_cash_settled AND funding_decision='ELIGIBLE'""").fetchone()
    same_item = conn.execute("""SELECT count(*) FROM ctrl.funding_decision d JOIN raw.ar_invoices a USING(invoice_row_id)
                                JOIN raw.ar_invoices o ON o.invoice_row_id=d.original_invoice_row_id
                                WHERE d.decision='BLOCK_DUPLICATE_COLLATERAL' AND a.order_item_id<>o.order_item_id""").fetchone()[0]
    return {"naive_dashboard_paid_pct": float(k[0]), "paid_status_pct": float(k[1]), "unpaid_with_payment_date": k[2], "invoices": k[3],
            "gate": gate, "duplicate_exposure": [(c, n, float(a), float(o or 0)) for c, n, a, o in expo],
            "dups_on_different_order_item": same_item,
            "dso_days_simple": float(dso[0]), "dso_days_amount_weighted": float(dso[1]), "paid_after_due_pct": float(dso[2])}

def risk_model(conn):
    df = pd.read_sql("""SELECT i.invoice_row_id, i.invoice_date, i.total_amount::float AS total_amount, (i.due_date-i.invoice_date) AS terms_days,
        i.currency, i.order_channel, i.payment_status, e.shipping_mode, e.days_ship_sched, e.category_name, e.customer_segment, e.market
        FROM raw.ar_invoices i JOIN ctrl.funding_decision d USING(invoice_row_id) JOIN raw.erp_orders e USING(order_item_id)
        WHERE d.decision='ELIGIBLE' AND i.payment_status IN ('Paid','Overdue') ORDER BY i.invoice_date""", conn)
    df["y"] = (df.payment_status == "Overdue").astype(int)    # matured outcomes only; Pending excluded
    X = df[FEATURES].copy()
    for c in CATS:
        X[c] = pd.Categorical(X[c]).codes
    cut = int(len(df) * 0.7)                                   # chronological split
    m = HistGradientBoostingClassifier(max_depth=3, learning_rate=0.05, max_iter=150, random_state=0,
                                       categorical_features=[FEATURES.index(c) for c in CATS])
    m.fit(X.iloc[:cut], df.y.iloc[:cut])
    p = m.predict_proba(X.iloc[cut:])[:, 1]; y = df.y.iloc[cut:]
    return {"n_train": cut, "n_test": len(y), "base_overdue_rate": float(y.mean()),
            "roc_auc": float(roc_auc_score(y, p)), "pr_auc": float(average_precision_score(y, p))}
