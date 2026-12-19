import pandas as pd

orders = pd.read_csv("../datasets/erp_supply_chain_orders.csv")
invoices = pd.read_csv("../datasets/ar_b2b_invoices.csv")
atm = pd.read_csv("../datasets/atm_cash_logs.csv")

merged = orders.merge(invoices, left_on="Order Item Id", right_on="order_item_id", how="inner")
merged["is_overdue_verified"] = (merged["payment_status"] == "Overdue").astype(int)

print("=== SCENARIO 1: SHIPPING MODE PARADOX & SCF OVERDUE RATE ===")
print(merged.groupby("Shipping Mode").agg(
    count=("Order Item Id", "count"),
    sched_days=("Days for shipment (scheduled)", "mean"),
    real_days=("Days for shipping (real)", "mean"),
    late_rate=("Late_delivery_risk", "mean"),
    overdue_rate=("is_overdue_verified", "mean"),
    avg_profit=("Order Profit Per Order", "mean"),
).round(3))

print("\n=== SCENARIO 3: POS TERMINAL HARDWARE DELAY ===")
pos = merged[merged["Category Name"] == "POS Hardware Kit"]
print(f"POS Kits: {len(pos):,} | Late delivery rate: {pos['Late_delivery_risk'].mean():.2%}")

print("\n=== SCENARIO 4: ATM LEGACY 30-DAY MA + 40% BUFFER ===")
atm = atm.sort_values(["atm_id", "date"])
atm["ma30"] = atm.groupby("atm_id")["withdrawal_amount"].transform(lambda s: s.rolling(30, min_periods=7).mean().shift(1))
atm["loaded"] = atm["ma30"] * 1.40
valid = atm.dropna()
idle = (valid["loaded"] - valid["withdrawal_amount"]).clip(lower=0).mean()
stockout = (valid["withdrawal_amount"] > valid["loaded"]).mean()
print(f"Mean Daily Idle Cash/ATM: ${idle:,.2f} | Residual Stockout Rate: {stockout:.2%}")
