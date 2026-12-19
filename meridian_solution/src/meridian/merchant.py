"""E3: carrier-POD activation workflow. The ERP extract carries real POS Hardware Kit orders: order date = contract proxy and
'shipping date (DateOrders)' = carrier delivery date (it equals order date + days_ship_real). Activation events are not in the pack."""
import pandas as pd
from . import feeds
from .db import PACK

SLA_DAYS = 30                 # FIN-POL-2026-08 SCF-2.4
ALERT_TRANSIT_DAYS = 5        # [Assumption] kits in transit >= 5 days are flagged (inbox: customs holds of 6+ days)

def seed_from_erp(conn):
    e = pd.read_csv(PACK / "datasets" / "erp_supply_chain_orders.csv",
                    usecols=["Order Item Id", "Category Name", "order date (DateOrders)", "shipping date (DateOrders)"])
    k = e[e["Category Name"] == "POS Hardware Kit"]
    od = pd.to_datetime(k["order date (DateOrders)"], format="%m/%d/%Y %H:%M"); pod = pd.to_datetime(k["shipping date (DateOrders)"], format="%m/%d/%Y %H:%M")
    for t in ("alert", "transaction_event", "shipment_event", "cancellation", "merchant_account", "activation_event"): conn.execute(f"DELETE FROM merch.{t}")
    conn.execute("DELETE FROM merch.terminal_shipment"); conn.execute("DELETE FROM merch.merchant_contract")
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO merch.merchant_contract VALUES (%s,%s,%s)", [(f"MER-{i}", o.isoformat() + "+00", SLA_DAYS * 24) for i, o in zip(k["Order Item Id"], od)])
        cur.executemany("INSERT INTO merch.terminal_shipment VALUES (%s,%s)", [(f"MER-{i}", p.isoformat() + "+00") for i, p in zip(k["Order Item Id"], pod)])
    with conn.cursor() as cur:
        cur.executemany("INSERT INTO merch.shipment_event(merchant_id,event_type,occurred_at,proof_ref,note) VALUES (%s,'DELIVERED_POD',%s,%s,'Derived: ERP shipping date = order date + real shipping days')",
                        [(f"MER-{i}", p.isoformat() + "+00", f"ERP:order_item:{i}") for i, p in zip(k["Order Item Id"], pod)])
    n = conn.execute("""INSERT INTO merch.alert SELECT c.merchant_id, 'TRANSIT_RISK', 'Kit in transit '||round(extract(epoch FROM (s.carrier_pod_at-c.contract_signed_at))/86400)||' days'
                        FROM merch.merchant_contract c JOIN merch.terminal_shipment s USING (merchant_id)
                        WHERE s.carrier_pod_at - c.contract_signed_at >= make_interval(days=>%s)""", (ALERT_TRANSIT_DAYS,)).rowcount
    return {"kits": len(k), "transit_alerts": n}

def clock_stolen(conn):
    """How much of the 30-day SLA window the legacy (contract-signature) clock burns before the kit even arrives."""
    r = conn.execute("""SELECT count(*), round(avg(extract(epoch FROM (s.carrier_pod_at-c.contract_signed_at))/86400)::numeric,2),
        round((100*avg(extract(epoch FROM (s.carrier_pod_at-c.contract_signed_at))/86400)/%s)::numeric,1),
        max(extract(epoch FROM (s.carrier_pod_at-c.contract_signed_at))/86400),
        count(*) FILTER (WHERE s.carrier_pod_at-c.contract_signed_at >= make_interval(days=>%s))
        FROM merch.merchant_contract c JOIN merch.terminal_shipment s USING (merchant_id)""", (SLA_DAYS, ALERT_TRANSIT_DAYS)).fetchone()
    dist = conn.execute("""SELECT extract(epoch FROM (s.carrier_pod_at-c.contract_signed_at))::int/86400 AS d, count(*)
                           FROM merch.merchant_contract c JOIN merch.terminal_shipment s USING (merchant_id) GROUP BY 1 ORDER BY 1""").fetchall()
    act, act_mock = feeds.split(conn, "merch.activation_event")
    return {"kits": r[0], "avg_transit_days": float(r[1]), "avg_pct_of_sla_burned_before_delivery": float(r[2]), "max_transit_days": float(r[3]),
            "transit_alerts": r[4], "transit_distribution": [{"days": int(d), "kits": int(n)} for d, n in dist], "sla_days": SLA_DAYS,
            "activation_feed": ("MIXED" if act_mock else "LIVE") if act else "SYNTHETIC" if act_mock else "AWAITING_ACTIVATION_FEED", "activations_loaded": act, "synthetic_activations": act_mock}
