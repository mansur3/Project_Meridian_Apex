"""Land the four source extracts into raw.*. PII columns of the ERP extract are dropped here (data minimisation)."""
import pandas as pd
from .db import PACK, copy_df

D = PACK / "datasets"
ERP_MAP = {  # source column -> raw.erp_orders column. Anything not listed (email, password hash, names, street, zip...) is never landed.
    "Order Item Id": "order_item_id", "Order Id": "order_id", "order date (DateOrders)": "order_date",
    "shipping date (DateOrders)": "ship_date", "Type": "pay_type", "Shipping Mode": "shipping_mode",
    "Days for shipment (scheduled)": "days_ship_sched", "Days for shipping (real)": "days_ship_real",
    "Delivery Status": "delivery_status", "Late_delivery_risk": "late_delivery", "Category Name": "category_name",
    "Customer Segment": "customer_segment", "Market": "market", "Order Region": "order_region",
    "Order Item Total": "item_total", "Order Status": "order_status",
}

def load_all(conn):
    ar = pd.read_csv(D / "ar_b2b_invoices.csv")
    copy_df(conn, "raw.ar_invoices", ar)
    erp = pd.read_csv(D / "erp_supply_chain_orders.csv", usecols=list(ERP_MAP)).rename(columns=ERP_MAP)
    for c in ("order_date", "ship_date"):
        erp[c] = pd.to_datetime(erp[c], format="%m/%d/%Y %H:%M").dt.date
    copy_df(conn, "raw.erp_orders", erp)
    cd = pd.read_csv(D / "card_payment_events.csv").rename(columns={
        "timestamp": "event_ts", "avg_transaction_amount_30d": "avg_txn_amount_30d", "num_declined_last_30d": "num_declined_30d"})
    copy_df(conn, "raw.card_events", cd)
    atm = pd.read_csv(D / "atm_cash_logs.csv").rename(columns={"date": "log_date"})
    copy_df(conn, "raw.atm_logs", atm)
    return {"ar_invoices": len(ar), "erp_orders": len(erp), "card_events": len(cd), "atm_logs": len(atm)}
