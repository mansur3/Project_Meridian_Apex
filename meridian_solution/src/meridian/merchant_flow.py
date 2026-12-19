"""Merchant acquiring flow, blueprint section 4: contract -> MID -> dispatch -> customs -> proof of delivery (starts the SLA)
-> first successful transaction (activation). Every event is validated, idempotent where it should be, and audited.
Rules: the first valid POD wins and later different ones are refused; a POD needs evidence; nothing happens before the contract;
activation is proven by a real transaction, never by a button."""
import datetime as dt
from . import audit, feeds

EVENTS = ("DISPATCHED", "IN_TRANSIT", "CUSTOMS_HOLD", "CUSTOMS_RELEASED", "DELIVERED_POD", "EXCEPTION")

class Rejected(Exception):
    def __init__(self, code, msg): super().__init__(msg); self.code = code

def _ts(v):
    if isinstance(v, str): v = dt.datetime.fromisoformat(v.replace("Z", "+00:00"))
    return v if v.tzinfo else v.replace(tzinfo=dt.timezone.utc)

def _check_time(conn, ts, A):
    if (ts - dt.datetime.now(dt.timezone.utc)).total_seconds() > float(A.get("merchant_max_clock_skew_min", 5)) * 60:
        raise Rejected("FUTURE_TIMESTAMP", "Event time is in the future")

def _merchant(conn, mid):
    r = conn.execute("""SELECT c.contract_signed_at, s.sla_state FROM merch.merchant_contract c JOIN merch.activation_sla s USING (merchant_id) WHERE c.merchant_id=%s""", (mid,)).fetchone()
    if not r: raise Rejected("UNKNOWN_MERCHANT", "No such merchant contract")
    if r[1] == "CANCELLED": raise Rejected("CANCELLED", "Merchant contract is cancelled")
    return r[0]

def _guard(conn, mid, step, fn):
    """Run fn inside a savepoint; audit rejections too, because a refused event is also a decision."""
    try:
        with conn.transaction():
            return fn()
    except Rejected as e:
        audit.write(conn, "MERCHANT", mid, [{"step": step, "outcome": "REJECTED", "detail": {"code": e.code, "reason": str(e)}}])
        return {"ok": False, "code": e.code, "reason": str(e)}

def state(conn, mid):
    r = conn.execute("SELECT sla_state, carrier_pod_at, sla_due_at, activated_at FROM merch.activation_sla WHERE merchant_id=%s", (mid,)).fetchone()
    return {"sla_state": r[0], "pod_at": r[1], "sla_due_at": r[2], "activated_at": r[3]} if r else None

def register_contract(conn, A, signed_at=None, merchant_id=None):
    """Contract signed -> merchant id and MID generated. The SLA does not start here."""
    ts = _ts(signed_at) if signed_at else dt.datetime.now(dt.timezone.utc)
    mid_ = merchant_id or "MER-" + str(conn.execute("SELECT nextval('merch.mid_seq')").fetchone()[0])
    with conn.transaction():
        conn.execute("INSERT INTO merch.merchant_contract VALUES (%s,%s,%s)", (mid_, ts, int(A.get("merchant_sla_days", 30)) * 24))
        mid = conn.execute("INSERT INTO merch.merchant_account(merchant_id, mid_generated_at) VALUES (%s,%s) RETURNING mid", (mid_, ts)).fetchone()[0]
        audit.write(conn, "MERCHANT", mid_, [{"step": "CONTRACT_SIGNED", "outcome": "PASS", "detail": {"at": str(ts), "sla_starts": "at proof of delivery, not at signature"}},
                                             {"step": "MID_GENERATED", "outcome": "PASS", "detail": {"mid": mid}}])
    return {"ok": True, "merchant_id": mid_, "mid": mid, **state(conn, mid_)}

def record_event(conn, A, merchant_id, event_type, occurred_at, carrier=None, tracking_id=None, proof_ref=None, note=None):
    def run():
        if event_type not in EVENTS: raise Rejected("BAD_EVENT", f"event_type must be one of {', '.join(EVENTS)}")
        signed = _merchant(conn, merchant_id); ts = _ts(occurred_at)
        _check_time(conn, ts, A)
        if ts < signed: raise Rejected("BEFORE_CONTRACT", "Event is dated before the contract was signed")
        if event_type == "DISPATCHED" and not conn.execute("SELECT 1 FROM merch.merchant_account WHERE merchant_id=%s", (merchant_id,)).fetchone():
            raise Rejected("NO_MID", "A kit cannot be dispatched before a MID exists")
        if event_type == "DELIVERED_POD":
            if not (proof_ref or tracking_id): raise Rejected("NO_EVIDENCE", "Proof of delivery needs a tracking id or proof reference")
            have = state(conn, merchant_id)["pod_at"]
            if have is not None:
                if have == ts: return {"ok": True, "idempotent": True, **state(conn, merchant_id)}
                raise Rejected("POD_ALREADY_RECORDED", f"Delivery was already recorded at {have}; a correction needs review")
            disp = conn.execute("SELECT min(occurred_at) FROM merch.shipment_event WHERE merchant_id=%s AND event_type='DISPATCHED'", (merchant_id,)).fetchone()[0]
            if disp and ts < disp: raise Rejected("POD_BEFORE_DISPATCH", "Delivery cannot be before dispatch")
        n = conn.execute("""INSERT INTO merch.shipment_event(merchant_id,event_type,occurred_at,carrier,tracking_id,proof_ref,note) VALUES (%s,%s,%s,%s,%s,%s,%s)
                            ON CONFLICT (merchant_id,event_type,occurred_at) DO NOTHING""", (merchant_id, event_type, ts, carrier, tracking_id, proof_ref, note)).rowcount
        if event_type == "DELIVERED_POD" and n:
            conn.execute("INSERT INTO merch.terminal_shipment VALUES (%s,%s) ON CONFLICT (merchant_id) DO UPDATE SET carrier_pod_at=EXCLUDED.carrier_pod_at", (merchant_id, ts))
        st = state(conn, merchant_id)
        detail = {"at": str(ts), "tracking_id": tracking_id, "proof_ref": proof_ref, "duplicate": not n}
        if event_type == "DELIVERED_POD": detail["sla_due_at"] = str(st["sla_due_at"])
        audit.write(conn, "MERCHANT", merchant_id, [{"step": event_type, "outcome": "PASS", "detail": detail}])
        return {"ok": True, "idempotent": not n, **st}
    return _guard(conn, merchant_id, event_type, run)

def record_transaction(conn, A, merchant_id, txn_id, txn_at, amount, status="APPROVED"):
    """First approved transaction after delivery = activation completed."""
    def run():
        _merchant(conn, merchant_id); ts = _ts(txn_at); _check_time(conn, ts, A)
        if status not in ("APPROVED", "DECLINED") or float(amount) <= 0: raise Rejected("BAD_TRANSACTION", "status must be APPROVED or DECLINED and amount must be positive")
        pod = state(conn, merchant_id)["pod_at"]
        if pod is None: raise Rejected("NO_DELIVERY", "No proof of delivery yet, so the terminal cannot be transacting")
        if ts < pod: raise Rejected("BEFORE_DELIVERY", "Transaction is dated before the terminal was delivered")
        n = conn.execute("INSERT INTO merch.transaction_event VALUES (%s,%s,%s,%s,%s) ON CONFLICT (txn_id) DO NOTHING", (txn_id, merchant_id, ts, amount, status)).rowcount
        activated = False
        if n and status == "APPROVED" and state(conn, merchant_id)["activated_at"] is None:
            conn.execute("INSERT INTO merch.activation_event VALUES (%s,%s)", (merchant_id, ts)); activated = True
        st = state(conn, merchant_id)
        audit.write(conn, "MERCHANT", merchant_id, [{"step": "FIRST_TRANSACTION" if activated else "TRANSACTION", "outcome": st["sla_state"] if activated else "PASS",
                                                      "detail": {"txn_id": txn_id, "at": str(ts), "amount": float(amount), "status": status, "activated": activated, "hours_from_pod": round((ts - pod).total_seconds() / 3600, 1)}}])
        return {"ok": True, "activated_now": activated, "idempotent": not n, **st}
    return _guard(conn, merchant_id, "TRANSACTION", run)

def cancel(conn, merchant_id, reason):
    def run():
        _merchant(conn, merchant_id)
        if not reason or not reason.strip(): raise Rejected("NO_REASON", "A cancellation needs a reason")
        conn.execute("INSERT INTO merch.cancellation(merchant_id, reason) VALUES (%s,%s)", (merchant_id, reason.strip()))
        audit.write(conn, "MERCHANT", merchant_id, [{"step": "CANCELLED", "outcome": "PASS", "detail": {"reason": reason.strip()}}])
        return {"ok": True, **state(conn, merchant_id)}
    return _guard(conn, merchant_id, "CANCEL", run)

def timeline(conn, merchant_id):
    ev = conn.execute("SELECT occurred_at, event_type, carrier, tracking_id, proof_ref, note FROM merch.shipment_event WHERE merchant_id=%s ORDER BY occurred_at", (merchant_id,)).fetchall()
    c = conn.execute("SELECT contract_signed_at FROM merch.merchant_contract WHERE merchant_id=%s", (merchant_id,)).fetchone()
    if not c: return None
    acct = conn.execute("SELECT mid, mid_generated_at FROM merch.merchant_account WHERE merchant_id=%s", (merchant_id,)).fetchone()
    tx = conn.execute("SELECT txn_at, amount FROM merch.transaction_event WHERE merchant_id=%s AND status='APPROVED' ORDER BY txn_at LIMIT 1", (merchant_id,)).fetchone()
    can = conn.execute("SELECT cancelled_at, reason FROM merch.cancellation WHERE merchant_id=%s", (merchant_id,)).fetchone()
    out = [{"at": c[0], "event": "CONTRACT_SIGNED"}] + ([{"at": acct[1], "event": "MID_GENERATED", "mid": acct[0]}] if acct else [])
    out += [{"at": e[0], "event": e[1], "carrier": e[2], "tracking_id": e[3], "proof_ref": e[4], "note": e[5]} for e in ev]
    if tx: out.append({"at": tx[0], "event": "FIRST_TRANSACTION", "amount": float(tx[1])})
    if can: out.append({"at": can[0], "event": "CANCELLED", "reason": can[1]})
    return {"merchant_id": merchant_id, "mid": acct[0] if acct else None, "state": state(conn, merchant_id), "timeline": sorted(out, key=lambda x: x["at"])}

def kpis(conn):
    """Funnel and time-to-first-transaction. MDR is reported only if merchant-level rates exist (they are a data gap)."""
    one = lambda sql: conn.execute(sql).fetchone()
    f = one("""SELECT count(*), count(*) FILTER (WHERE sla_state='CANCELLED'), count(carrier_pod_at), count(activated_at) FROM merch.activation_sla""")
    acct = one("SELECT count(*) FROM merch.merchant_account")[0]
    disp = one("SELECT count(DISTINCT merchant_id) FROM merch.shipment_event WHERE event_type='DISPATCHED'")[0]
    t = one("""SELECT count(*), round(avg(hours_from_pod)::numeric,1), round((percentile_cont(0.5) WITHIN GROUP (ORDER BY hours_from_pod))::numeric,1)
               FROM merch.activation_sla WHERE activated_at IS NOT NULL AND carrier_pod_at IS NOT NULL""")
    sla = dict(conn.execute("SELECT sla_state, count(*) FROM merch.activation_sla GROUP BY 1").fetchall())
    mdr = one("""SELECT count(*) FILTER (WHERE a.mdr_rate IS NOT NULL), coalesce(sum(t.amount*a.mdr_rate),0), coalesce(sum(t.amount),0)
                 FROM merch.merchant_account a LEFT JOIN merch.transaction_event t ON t.merchant_id=a.merchant_id AND t.status='APPROVED'""")
    return {"funnel": {"contracts": f[0], "mid_generated": acct, "dispatched": disp, "delivered": f[2], "activated": f[3], "cancelled": f[1]},
            "time_to_first_transaction": {"activated": t[0], "avg_hours_from_delivery": float(t[1]) if t[1] is not None else None, "median_hours_from_delivery": float(t[2]) if t[2] is not None else None},
            "sla": sla, "mdr": {"merchants_with_rate": mdr[0], "revenue": float(mdr[1]) if mdr[0] else None, "approved_volume": float(mdr[2]),
                                "status": "AVAILABLE" if mdr[0] else "AWAITING_MERCHANT_MDR_RATES"}}


ACTIVATION_COLS = ["merchant_id", "activated_at"]

def ingest_activations(conn, df, source: str):
    """Acquiring's activation-event feed (DEP-03), in bulk. Returns counts and the reasons rows were refused.
    An activation must be for a known, non-cancelled merchant whose terminal has been delivered, must not precede that delivery and must not
    be in the future. The first activation wins: a merchant already activated is refused, not overwritten."""
    feeds.refuse_if_mock(conn, "merch.activation_event", source)
    missing = set(ACTIVATION_COLS) - set(df.columns)
    if missing: raise ValueError(f"activations: missing columns {sorted(missing)}; contract is {ACTIVATION_COLS}")
    now = dt.datetime.now(dt.timezone.utc); ok, bad = 0, {}
    for r in df.itertuples(index=False):
        ts = _ts(r.activated_at)
        row = conn.execute("""SELECT s.carrier_pod_at, x.merchant_id, a.merchant_id FROM merch.merchant_contract c LEFT JOIN merch.terminal_shipment s USING (merchant_id)
                              LEFT JOIN merch.cancellation x USING (merchant_id) LEFT JOIN merch.activation_event a USING (merchant_id) WHERE c.merchant_id=%s""", (r.merchant_id,)).fetchone()
        why = ("UNKNOWN_MERCHANT" if not row else "CANCELLED" if row[1] else "NO_DELIVERY" if row[0] is None else "ALREADY_ACTIVATED" if row[2]
               else "FUTURE_DATE" if ts > now else "BEFORE_DELIVERY" if ts < row[0] else None)
        if why: bad[why] = bad.get(why, 0) + 1; continue
        conn.execute("INSERT INTO merch.activation_event(merchant_id, activated_at, source) VALUES (%s,%s,%s)", (r.merchant_id, ts, source if str(source).startswith("MOCK") else "REAL")); ok += 1
    audit.write(conn, "MERCHANT", f"activations:{source}", [{"step": "ACTIVATIONS_LOADED", "outcome": "PASS" if not bad else "PARTIAL", "detail": {"loaded": ok, "rejected": bad, "source": source}}])
    return {"loaded": ok, "rejected": bad}
