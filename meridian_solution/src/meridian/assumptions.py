"""Business inputs live in ctrl.assumption (owner + source per row). Modules read them from there, never from literals in the UI."""
from . import atm, atm_policy, cit, fraud, merchant

# key, value, unit, label, owner, source, kind   (defaults seeded once; edit the table to change a number)
DEFAULTS = [
 ("atm_cost_of_capital", 0.055, "rate/yr", "Cost of capital on idle ATM cash", "CFO", "FIN-POL-2026-08", "POLICY"),
 ("atm_legacy_buffer", 1.40, "x", "Legacy ATM padding on the 30-day mean", "Ops", "Stakeholder interviews", "INTERVIEW"),
 ("atm_service_level", 0.85, "share", "Policy floor: share of days an ATM must not run dry", "CFO", "FIN-POL-2026-08 3.2", "POLICY"),
 ("atm_network_size", 1200, "ATMs", "ATMs in the full network", "Ops", "Company overview", "INTERVIEW"),
 ("atm_safety_stock_pct", 0.0, "share", "Extra cash on top of the forecast (0 because the q85 forecast already carries a margin)", "Ops / CFO", "Assumption: raise if replenishment lead time exceeds one day", "ASSUMPTION"),
 ("atm_urgent_cover", 0.5, "share", "An ATM is URGENT when the cash it holds is below this share of tomorrow's target", "Ops", "Assumption", "ASSUMPTION"),
 ("atm_min_load", 0.0, "USD", "Skip a stop when the cash needed is no more than this", "Ops / CFO", "Assumption: 0 = visit any ATM that needs cash", "ASSUMPTION"),
 ("cit_max_stops", 18, "stops", "Maximum ATMs per truck route", "Ops", "Stakeholder interviews", "INTERVIEW"),
 ("cit_truck_day", 290.0, "USD/day", "Truck fixed cost", "Ops", "Stakeholder interviews", "INTERVIEW"),
 ("cit_per_mile", 0.40, "USD/mile", "Truck running cost", "Ops", "Stakeholder interviews", "INTERVIEW"),
 ("cit_road_factor", 1.30, "x", "Road distance vs straight line", "Ops", "Assumption, replace with route data", "ASSUMPTION"),
 ("cit_speed_kmh", 30.0, "km/h", "Average truck speed", "Ops", "Assumption, replace with route data", "ASSUMPTION"),
 ("cit_service_h", 0.25, "hours/stop", "Time spent at each ATM", "Ops", "Assumption, replace with route data", "ASSUMPTION"),
 ("cit_shift_h", 10.0, "hours", "Maximum shift length", "Ops", "Assumption, replace with route data", "ASSUMPTION"),
 ("cit_truck_capacity", 2500000.0, "USD", "Cash a truck can carry", "Ops", "Assumption, replace with insurer limit", "ASSUMPTION"),
 ("scf_model_in_funding_path", 0, "0/1", "Let the late-delivery model hold funding (0 = advisory only until MRM approval)", "CRO / MRM", "Blueprint section 8: model stays out of the funding path until MRM approves", "POLICY"),
 ("fraud_review_cost", 18.0, "USD/alert", "Cost of a manual fraud review", "Fraud", "FIN-POL-2026-08 3.1", "POLICY"),
 ("fraud_block_threshold", 0.90, "score", "Score at or above which a payment is held", "Fraud", "Assumption: policy only defines the net-savings objective", "ASSUMPTION"),
 ("fraud_label_maturity_days", 90, "days", "Days before a fraud label is trusted for retraining (chargebacks arrive late)", "Fraud / MRM", "Assumption: confirm with chargeback data", "ASSUMPTION"),
 ("fraud_max_clock_skew_min", 5, "minutes", "Reject payment events time-stamped further than this in the future", "Fraud engineering", "Assumption", "ASSUMPTION"),
 ("merchant_sla_days", 30, "days", "Days allowed to activate a merchant after delivery", "Merchant ops", "FIN-POL-2026-08 SCF-2.4", "POLICY"),
 ("merchant_sla_warn_days", 5, "days", "Warn when activation is due within this many days", "Merchant ops", "Assumption", "ASSUMPTION"),
 ("merchant_max_clock_skew_min", 5, "minutes", "Reject delivery and transaction events time-stamped further than this in the future", "Merchant engineering", "Assumption", "ASSUMPTION"),
 ("merchant_alert_transit_days", 5, "days", "Flag a terminal kit still in transit after this many days", "Merchant ops", "Assumption (inbox: customs holds of 6+ days)", "ASSUMPTION"),
 ("fraud_fallback_amt_ratio", 3.0, "x avg", "Fallback rule: send to REVIEW when amount is at least this multiple of the 30-day average (used only while the fraud model is in fallback)", "Fraud Ops", "Assumption (no source: needs owner)", "ASSUMPTION"),
]

def seed(conn):
    for d in DEFAULTS:
        conn.execute("INSERT INTO ctrl.assumption(key,value,unit,label,owner,source,kind) VALUES (%s,%s,%s,%s,%s,%s,%s) ON CONFLICT (key) DO NOTHING", d)

def load(conn):
    return {r[0]: r[1] for r in conn.execute("SELECT key, value FROM ctrl.assumption").fetchall()}

def apply(conn):
    a = load(conn)
    atm.COST_OF_CAPITAL, atm.LEGACY_BUFFER, atm.TAU = a["atm_cost_of_capital"], a["atm_legacy_buffer"], a["atm_service_level"]
    atm.MAX_STOPS = int(a["cit_max_stops"])
    atm_policy.SAFETY_PCT, atm_policy.URGENT_COVER, atm_policy.MIN_LOAD = a["atm_safety_stock_pct"], a["atm_urgent_cover"], a["atm_min_load"]
    cit.MAX_STOPS, cit.TRUCK_DAY, cit.PER_MILE = int(a["cit_max_stops"]), a["cit_truck_day"], a["cit_per_mile"]
    cit.ROAD_FACTOR, cit.SPEED_KMH, cit.SERVICE_H, cit.SHIFT_H = a["cit_road_factor"], a["cit_speed_kmh"], a["cit_service_h"], a["cit_shift_h"]
    cit.TRUCK_CAPACITY = a["cit_truck_capacity"]
    fraud.REVIEW_COST, fraud.BLOCK_THRESHOLD = a["fraud_review_cost"], a["fraud_block_threshold"]
    merchant.SLA_DAYS, merchant.ALERT_TRANSIT_DAYS = int(a["merchant_sla_days"]), int(a["merchant_alert_transit_days"])
    return a
