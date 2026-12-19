import hashlib
import pandas as pd

orders = pd.read_csv("../datasets/erp_supply_chain_orders.csv")
invoices = pd.read_csv("../datasets/ar_b2b_invoices.csv")
cards = pd.read_csv("../datasets/card_payment_events.csv")
atm = pd.read_csv("../datasets/atm_cash_logs.csv")

print("=== AUDIT 1: GRAIN DUPLICATION ===")
print(f"Total rows: {len(orders):,} | Unique Order Id: {orders['Order Id'].nunique():,} | Unique Order Item Id: {orders['Order Item Id'].nunique():,}")

print("\n=== AUDIT 2: PAYMENT_DATE SCHEDULED MASKING TRAP ===")
unpaid = invoices[invoices["payment_status"] != "Paid"]
print(f"payment_date nulls: {invoices['payment_date'].isna().sum()} | Unpaid rows with non-null payment_date: {unpaid['payment_date'].notna().sum():,}/{len(unpaid):,}")

print("\n=== AUDIT 3: FRAUD IMBALANCE & CHANNEL NULLS ===")
print(f"Base fraud rate: {cards['is_fraud'].mean():.2%} | Null browser rows (In-Store/ATM): {cards['browser'].isna().sum():,}")

print("\n=== AUDIT 4: DOUBLE-PLEDGE COLLATERAL HASH CHECK ===")
invoices["collateral_hash"] = invoices.apply(
    lambda r: hashlib.sha256(f"{r['vendor_id']}|{r['customer_id']}|{r['invoice_number']}|{r['total_amount']:.2f}".encode()).hexdigest(),
    axis=1,
)
dups = invoices[invoices.duplicated("collateral_hash", keep=False)]
print(f"Duplicate collateral rows detected: {len(dups):,} | Unique double-pledged invoices: {dups['collateral_hash'].nunique():,}")
