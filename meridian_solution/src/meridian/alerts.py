"""Alert channel. An alert is a row in ctrl.alert (always visible in the app) and, when a webhook is configured, a message pushed out.

* One live alert per condition (dedupe_key). A condition that stays true does not re-alert every cycle; one that clears is closed.
* Delivery is a signed JSON POST to MERIDIAN_ALERT_WEBHOOK_URL (https only; set MERIDIAN_ALERT_ALLOW_HTTP=1 for a local test sink).
  The body has a "text" field, which Slack and Teams incoming webhooks accept. MERIDIAN_ALERT_WEBHOOK_SECRET adds an HMAC-SHA256
  signature in the X-Meridian-Signature header. The URL and secret come only from the environment and are never stored or returned.
* Failed deliveries are retried on each cycle, up to MAX_ATTEMPTS, and then stay FAILED where people can see them.
* With no webhook configured nothing leaves the building: alerts stay PENDING and the status page says so."""
import hashlib, hmac, json, os, urllib.parse, urllib.request
from contextlib import nullcontext
from . import audit
from .mrm import GovernanceError

MAX_ATTEMPTS, DELIVER = 5, ("HIGH", "MEDIUM")
COLS = ("alert_id", "created_at", "severity", "kind", "subject", "message", "dedupe_key", "status", "acked_by", "acked_at", "cleared_at",
        "delivery_status", "delivery_attempts", "last_attempt_at", "delivered_at", "last_error")

def channel():
    """The configured channel, including the URL. Internal use only; use public_channel() for anything shown to a person."""
    url = (os.environ.get("MERIDIAN_ALERT_WEBHOOK_URL") or "").strip()
    if not url:
        return {"configured": False, "kind": "none", "target": None, "problem": None}
    p = urllib.parse.urlparse(url)
    if not p.hostname or not (p.scheme == "https" or (p.scheme == "http" and os.environ.get("MERIDIAN_ALERT_ALLOW_HTTP") == "1")):
        return {"configured": False, "kind": "webhook", "target": None, "problem": "MERIDIAN_ALERT_WEBHOOK_URL must be an https URL"}
    return {"configured": True, "kind": "webhook", "target": p.hostname, "problem": None, "url": url}

def public_channel():
    c = channel()
    return {k: v for k, v in c.items() if k != "url"}

def _row(r):
    d = dict(zip(COLS, r))
    for k in ("created_at", "acked_at", "cleared_at", "last_attempt_at", "delivered_at"):
        d[k] = d[k].isoformat() if d[k] else None
    return d

def raise_alert(conn, severity, kind, subject, message, dedupe_key):
    """Returns the new alert id, or None when this condition already has a live alert."""
    r = conn.execute("""INSERT INTO ctrl.alert(severity,kind,subject,message,dedupe_key,delivery_status) VALUES (%s,%s,%s,%s,%s,%s)
                        ON CONFLICT (dedupe_key) WHERE status <> 'CLEARED' DO NOTHING RETURNING alert_id""",
                     (severity, kind, subject, message, dedupe_key, "PENDING" if severity in DELIVER else "IN_APP_ONLY")).fetchone()
    if r:
        audit.write(conn, "OPS", f"alert:{r[0]}", [{"step": "ALERT_RAISED", "outcome": severity, "detail": {"kind": kind, "subject": subject, "dedupe_key": dedupe_key}}])
    return r[0] if r else None

def clear(conn, dedupe_key):
    r = conn.execute("UPDATE ctrl.alert SET status='CLEARED', cleared_at=now() WHERE dedupe_key=%s AND status<>'CLEARED' RETURNING alert_id", (dedupe_key,)).fetchone()
    if r:
        audit.write(conn, "OPS", f"alert:{r[0]}", [{"step": "ALERT_CLEARED", "outcome": "CLEARED", "detail": {"dedupe_key": dedupe_key}}])
    return r[0] if r else None

def ack(conn, alert_id, actor):
    actor = (actor or "").strip()
    if not actor:
        raise GovernanceError("ACTOR_REQUIRED", "A named person must acknowledge an alert", 422)
    r = conn.execute("SELECT status FROM ctrl.alert WHERE alert_id=%s", (alert_id,)).fetchone()
    if not r:
        raise GovernanceError("UNKNOWN_ALERT", f"alert {alert_id} not found", 404)
    if r[0] != "OPEN":
        raise GovernanceError("ILLEGAL_TRANSITION", f"alert is {r[0]}; only an OPEN alert can be acknowledged", 409)
    conn.execute("UPDATE ctrl.alert SET status='ACKNOWLEDGED', acked_by=%s, acked_at=now() WHERE alert_id=%s", (actor, alert_id))
    audit.write(conn, "OPS", f"alert:{alert_id}", [{"step": "ALERT_ACKNOWLEDGED", "outcome": "ACKNOWLEDGED", "detail": {"actor": actor}}])
    return get(conn, alert_id)

def get(conn, alert_id):
    r = conn.execute(f"SELECT {','.join(COLS)} FROM ctrl.alert WHERE alert_id=%s", (alert_id,)).fetchone()
    if not r:
        raise GovernanceError("UNKNOWN_ALERT", f"alert {alert_id} not found", 404)
    return _row(r)

def listing(conn, status=None, limit=100):
    rows = conn.execute(f"SELECT {','.join(COLS)} FROM ctrl.alert WHERE (%s::text IS NULL OR status=%s) ORDER BY alert_id DESC LIMIT %s", (status, status, limit)).fetchall()
    return [_row(r) for r in rows]

def counts(conn):
    c = {s: n for s, n in conn.execute("SELECT status, count(*) FROM ctrl.alert GROUP BY 1").fetchall()}
    live = "status<>'CLEARED'"
    pend = conn.execute(f"SELECT count(*) FROM ctrl.alert WHERE {live} AND delivery_status='PENDING'").fetchone()[0]
    failed = conn.execute(f"SELECT count(*) FROM ctrl.alert WHERE {live} AND delivery_status='FAILED'").fetchone()[0]
    return {"open": c.get("OPEN", 0), "acknowledged": c.get("ACKNOWLEDGED", 0), "cleared": c.get("CLEARED", 0), "undelivered": pend, "delivery_failed": failed}

def payload(a):
    return {"alert_id": a["alert_id"], "severity": a["severity"], "kind": a["kind"], "subject": a["subject"], "message": a["message"], "created_at": a["created_at"],
            "text": f"[Meridian {a['severity']}] {a['subject']}: {a['message']}"}

def post(ch, body: dict, timeout=5):
    """Send one webhook. Returns (ok, error). The error never contains the URL."""
    raw = json.dumps(body, default=str).encode()
    headers = {"Content-Type": "application/json", "User-Agent": "meridian-alerts/1"}
    secret = os.environ.get("MERIDIAN_ALERT_WEBHOOK_SECRET")
    if secret:
        headers["X-Meridian-Signature"] = "sha256=" + hmac.new(secret.encode(), raw, hashlib.sha256).hexdigest()
    try:
        with urllib.request.urlopen(urllib.request.Request(ch["url"], data=raw, headers=headers, method="POST"), timeout=timeout) as r:
            return (200 <= r.status < 300), (None if 200 <= r.status < 300 else f"HTTP {r.status}")
    except Exception as e:
        return False, f"{type(e).__name__}: {str(e).replace(ch['url'], '<url>')}"[:200]

def deliver_pending(conn, lock=None, send=post):
    """Push undelivered alerts. The network call is made without holding the database lock."""
    lock = lock or nullcontext()
    with lock:
        rows = [_row(r) for r in conn.execute(
            f"""SELECT {','.join(COLS)} FROM ctrl.alert WHERE status<>'CLEARED' AND delivery_status IN ('PENDING','FAILED') AND delivery_attempts<%s
                AND severity = ANY(%s) ORDER BY alert_id LIMIT 50""", (MAX_ATTEMPTS, list(DELIVER))).fetchall()]
    ch = channel()
    if not ch["configured"]:
        return {"sent": 0, "failed": 0, "waiting_for_channel": len(rows)}
    sent = failed = 0
    for a in rows:
        ok, err = send(ch, payload(a))
        with lock:
            conn.execute("""UPDATE ctrl.alert SET delivery_attempts=delivery_attempts+1, last_attempt_at=now(), delivery_status=%s,
                            delivered_at=CASE WHEN %s THEN now() ELSE delivered_at END, last_error=%s WHERE alert_id=%s""",
                         ("DELIVERED" if ok else "FAILED", ok, err, a["alert_id"]))
            audit.write(conn, "OPS", f"alert:{a['alert_id']}", [{"step": "ALERT_DELIVERED" if ok else "ALERT_DELIVERY_FAILED", "outcome": "PASS" if ok else "FAIL",
                                                                 "detail": {"channel": ch["kind"], "target": ch["target"], "error": err}}])
        sent, failed = sent + ok, failed + (not ok)
    return {"sent": sent, "failed": failed, "waiting_for_channel": 0}

def send_test(conn, actor, lock=None, send=post):
    """Send a one-off test message to prove the channel works. Not stored as an alert."""
    ch = channel()
    if not ch["configured"]:
        raise GovernanceError("NO_CHANNEL", ch["problem"] or "No alert channel is configured (set MERIDIAN_ALERT_WEBHOOK_URL)", 409)
    ok, err = send(ch, {"alert_id": 0, "severity": "LOW", "kind": "TEST", "subject": "Channel test", "message": f"Test message requested by {actor}", "created_at": None,
                        "text": f"[Meridian TEST] Channel test requested by {actor}"})
    with (lock or nullcontext()):
        audit.write(conn, "OPS", "channel-test", [{"step": "CHANNEL_TEST", "outcome": "PASS" if ok else "FAIL", "detail": {"actor": actor, "target": ch["target"], "error": err}}])
    return {"ok": ok, "target": ch["target"], "error": err}
