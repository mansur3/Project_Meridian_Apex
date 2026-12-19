"""Fraud authorization flow, blueprint section 3, one payment at a time.

validate -> channel-aware features -> GBDT score -> calibrated probability and band -> deterministic policy -> case queue -> audit.
The model only produces a score and reasons; the action comes from thresholds that live in ctrl.assumption.
Disposition and outcomes feed ctrl.fraud_label, and only mature labels reach the retraining set."""
import datetime as dt, json, uuid
import psycopg
from . import audit, fraud, incidents

CHANNELS = {"Online", "In-Store", "ATM"}
ACTION = {"ALLOW": "APPROVE", "REVIEW": "STEP_UP", "BLOCK": "HOLD"}
PLAIN = {"APPROVE": "Approve", "STEP_UP": "Ask the customer for extra proof", "HOLD": "Hold the payment and alert fraud operations"}

def authorize(conn, bundle, ev: dict, A: dict, dry_run=False):
    tr = []
    add = lambda step, outcome, **d: tr.append({"step": step, "outcome": outcome, "detail": d})
    out = {"transaction_id": ev.get("transaction_id") or "AUTH-" + uuid.uuid4().hex[:12].upper()}
    try:
        with conn.transaction():
            _flow(conn, bundle, ev, A, tr, add, out)
            if dry_run:
                raise psycopg.Rollback()
    except psycopg.Rollback:
        pass
    return {**out, "dry_run": dry_run, "trace": tr}

def _fail(conn, tr, add, out, why, **d):
    add("DECISION", "REJECTED", reason=why, **d)
    out.update(action="REJECTED", band=None); audit.write(conn, "FRAUD", out["transaction_id"], tr)

def _flow(conn, bundle, ev, A, tr, add, out):
    tid = out["transaction_id"]
    prior = conn.execute("SELECT action, score, probability, band, decided_at FROM ctrl.fraud_decision WHERE transaction_id=%s", (tid,)).fetchone()
    if prior:                                           # idempotent: a retried authorization returns the original decision
        add("RECEIVED", "PASS", note="Already decided; returning the original decision (no second score)")
        add("DECISION", prior[0], original_decision_at=str(prior[4]))
        out.update(action=prior[0], score=prior[1], probability=prior[2], band=prior[3], replay=True); return
    # 1. schema + sanity
    bad = [k for k in ("amount", "avg_30d", "merchant_category", "channel") if ev.get(k) in (None, "")]
    try: amount = float(ev.get("amount")); bad += ["amount"] if amount <= 0 else []
    except (TypeError, ValueError): amount = None
    if ev.get("channel") and ev["channel"] not in CHANNELS: bad.append("channel")
    add("VALIDATE", "FAIL" if bad else "PASS", invalid=sorted(set(bad)))
    if bad: return _fail(conn, tr, add, out, "Event failed schema validation")
    # 2. scoring timestamp: decisions are time-stamped, and the future is refused
    now = dt.datetime.now(dt.timezone.utc)
    ts = ev.get("event_ts"); ts = dt.datetime.fromisoformat(ts.replace("Z", "+00:00")) if isinstance(ts, str) else ts
    if ts is not None and ts.tzinfo is None: ts = ts.replace(tzinfo=dt.timezone.utc)
    skew = float(A.get("fraud_max_clock_skew_min", 5))
    if ts and (ts - now).total_seconds() > skew * 60:
        add("TIMESTAMP", "FAIL", event_ts=str(ts), note=f"More than {skew:g} minutes in the future"); return _fail(conn, tr, add, out, "Event time is in the future")
    ts = ts or now
    hour, dow = (ts.hour, ts.weekday()) if ev.get("event_ts") else (int(ev.get("hour", ts.hour)), int(ev.get("dow", ts.weekday())))
    add("TIMESTAMP", "PASS", event_ts=str(ts), hour=hour, dow=dow, **({} if ev.get("event_ts") else {"note": "No event time supplied: hour and day taken from the request"}))
    # 3. channel-aware feature handling: a missing browser means different things per channel
    browser = ev.get("browser") or None
    sem = "browser supplied" if browser else "MISSING_ONLINE (suspicious: an online payment should have a browser)" if ev["channel"] == "Online" else "NOT_APPLICABLE (in-store and ATM have no browser; not treated as missing)"
    add("CHANNEL_FEATURES", "PASS", channel=ev["channel"], browser=sem)
    feats = {"amount": amount, "avg_30d": float(ev["avg_30d"]), "declines": int(ev.get("declines", 0)), "chargebacks": int(ev.get("chargebacks", 0)), "hour": hour, "dow": dow,
             "merchant_category": ev["merchant_category"], "channel": ev["channel"], "browser": browser}
    # 4. score + calibrated probability + band
    fb = incidents.active_fallback(conn, "fraud_lgbm")
    sc = incidents.fraud_fallback_score(feats, float(A.get("fraud_fallback_amt_ratio", 3.0))) if fb else fraud.score_one(bundle, feats)
    out["mode"] = "FALLBACK" if fb else "MODEL"
    add("SCORE", "PASS", score=round(sc["score"], 4), probability=round(sc["probability"], 4), band=sc["band"], model_version=sc["model_version"], latency_ms=round(sc["model_ms"] + sc["explain_ms"], 1))
    # 5. deterministic policy: thresholds are policy inputs, not model output
    action = ACTION[sc["action"]]
    add("POLICY", "PASS", action=action, rule=sc["rule"] if fb else f"score >= {A.get('fraud_block_threshold', fraud.BLOCK_THRESHOLD):g} holds; score >= {sc['threshold']:.3f} asks for extra proof; otherwise approve")
    reasons = [{"code": r["code"], "text": r["text"], "shap": round(r["shap"], 3)} for r in sc["reasons"]]
    # 6. case queue for anything that is not an approval
    case_id = None
    if action != "APPROVE":
        case_id = conn.execute("INSERT INTO ctrl.hitl_queue(kind,ref,priority,evidence) VALUES ('FRAUD_REVIEW',%s,%s,%s::jsonb) RETURNING case_id",
                               (tid, "HIGH" if action == "HOLD" else "NORMAL", json.dumps({"action": action, "amount": amount, "channel": ev["channel"], "probability": round(sc["probability"], 4), "reasons": reasons}))).fetchone()[0]
        add("CASE", "QUEUED", case_id=case_id, priority="HIGH" if action == "HOLD" else "NORMAL")
    conn.execute("""INSERT INTO ctrl.fraud_decision(transaction_id,event_ts,channel,amount,score,probability,band,action,model_version,features,reasons,case_id)
                    VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,%s::jsonb,%s)""",
                 (tid, ts, ev["channel"], amount, sc["score"], sc["probability"], sc["band"], action, sc["model_version"], json.dumps(feats), json.dumps(reasons), case_id))
    add("DECISION", action, plain=PLAIN[action])
    out.update(action=action, band=sc["band"], score=sc["score"], probability=sc["probability"], reasons=reasons, case_id=case_id)
    audit.write(conn, "FRAUD", tid, tr)

def record_outcome(conn, transaction_id, outcome, by, amount_lost=0.0, recovered=0.0, source="INVESTIGATOR", note=None):
    """Investigator disposition or a later chargeback. Closes the open case and writes the label the feedback loop uses."""
    if outcome not in ("CONFIRMED_FRAUD", "FALSE_POSITIVE"):
        raise ValueError("outcome must be CONFIRMED_FRAUD or FALSE_POSITIVE")
    d = conn.execute("SELECT amount, action, case_id FROM ctrl.fraud_decision WHERE transaction_id=%s", (transaction_id,)).fetchone()
    if not d: raise LookupError("unknown transaction")
    if outcome == "CONFIRMED_FRAUD" and amount_lost <= 0: amount_lost = float(d[0])
    if outcome == "FALSE_POSITIVE": amount_lost = recovered = 0.0
    if recovered > amount_lost: raise ValueError("recovered cannot exceed the amount lost")
    conn.execute("""INSERT INTO ctrl.fraud_label(transaction_id,label,source,labeled_by,amount_lost,recovered_amount,note) VALUES (%s,%s,%s,%s,%s,%s,%s)
                    ON CONFLICT (transaction_id) DO UPDATE SET label=EXCLUDED.label, source=EXCLUDED.source, labeled_at=now(), labeled_by=EXCLUDED.labeled_by,
                    amount_lost=EXCLUDED.amount_lost, recovered_amount=EXCLUDED.recovered_amount, note=EXCLUDED.note""",
                 (transaction_id, outcome, source, by, amount_lost, recovered, note))
    if d[2]:
        conn.execute("UPDATE ctrl.hitl_queue SET status=%s, resolved_by=%s, resolved_at=now(), resolution_note=%s WHERE case_id=%s AND status='OPEN'",
                     ("APPROVED" if outcome == "CONFIRMED_FRAUD" else "REJECTED", by, note or outcome, d[2]))
    kind = ("TRUE_POSITIVE" if d[1] != "APPROVE" else "MISSED_FRAUD") if outcome == "CONFIRMED_FRAUD" else ("FALSE_ALARM" if d[1] != "APPROVE" else "CONFIRMED_LEGIT")
    audit.write(conn, "FRAUD", transaction_id, [{"step": "OUTCOME", "outcome": outcome, "detail": {"by": by, "source": source, "amount_lost": amount_lost, "recovered": recovered, "result": kind}}])
    return {"transaction_id": transaction_id, "label": outcome, "result": kind}
