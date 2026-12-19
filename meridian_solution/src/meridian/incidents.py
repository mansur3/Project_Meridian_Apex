"""Pipeline 5: threshold breach -> alert -> human fallback -> incident review (blueprint section 6).

A monitor ESCALATE opens an incident and PROPOSES a fallback. A named person activates it: switching a live control off is a
human decision, and doing it automatically on a drift number from a synthetic extract would be worse than the problem.
Closing an incident needs a review note and a corrective action."""
from . import audit
from .mrm import GovernanceError, MONITOR_KEY

FALLBACKS = {
 "fraud_lgbm": ("RULES_REVIEW", "Model scores suspended. A transaction goes to REVIEW when amount is at least fraud_fallback_amt_ratio times its 30-day average, otherwise ALLOW. Nothing is auto-blocked."),
 "scf_late": ("MANUAL_UNDERWRITING", "Late-delivery tier suspended: every invoice is UNSCORED and goes to an underwriter. The deterministic collateral gate is not affected."),
 "atm_q85": ("LEGACY_POLICY", "Planner uses the legacy position (30-day mean x buffer) until the forecast is revalidated."),
}
MODEL_FOR_MONITOR = {v: k for k, v in MONITOR_KEY.items()}
ACTIVE = ("OPEN", "FALLBACK_ACTIVE")
COLS = ("incident_id", "opened_at", "model_id", "trigger", "severity", "source", "status", "proposed_fallback", "fallback_activated_by", "fallback_activated_at", "resolved_by", "resolved_at", "review_note", "corrective_action")

def _row(r):
    d = dict(zip(COLS, r))
    d["fallback_description"] = FALLBACKS.get(d["model_id"], ("", ""))[1]
    return d

def get(conn, incident_id):
    r = conn.execute(f"SELECT {','.join(COLS)} FROM ctrl.incident WHERE incident_id=%s", (incident_id,)).fetchone()
    if not r:
        raise GovernanceError("UNKNOWN_INCIDENT", f"incident {incident_id} not found", 404)
    return _row(r)

def listing(conn):
    return [_row(r) for r in conn.execute(f"SELECT {','.join(COLS)} FROM ctrl.incident ORDER BY incident_id DESC").fetchall()]

def open_incident(conn, model_id, trigger, severity="HIGH", source="MANUAL"):
    if model_id not in FALLBACKS:
        raise GovernanceError("UNKNOWN_MODEL", f"{model_id} has no defined fallback", 404)
    if severity not in ("HIGH", "MEDIUM", "LOW"):
        raise GovernanceError("BAD_SEVERITY", "severity must be HIGH, MEDIUM or LOW", 422)
    if not (trigger or "").strip():
        raise GovernanceError("TRIGGER_REQUIRED", "say what triggered the incident", 422)
    dup = conn.execute("SELECT incident_id FROM ctrl.incident WHERE model_id=%s AND trigger=%s AND status IN ('OPEN','FALLBACK_ACTIVE')", (model_id, trigger)).fetchone()
    if dup:
        return {"incident_id": dup[0], "created": False}
    iid = conn.execute("INSERT INTO ctrl.incident(model_id,trigger,severity,source,proposed_fallback) VALUES (%s,%s,%s,%s,%s) RETURNING incident_id",
                       (model_id, trigger, severity, source, FALLBACKS[model_id][0])).fetchone()[0]
    audit.write(conn, "GOVERNANCE", model_id, [{"step": "INCIDENT_OPENED", "outcome": severity, "detail": {"incident_id": iid, "trigger": trigger, "source": source, "proposed_fallback": FALLBACKS[model_id][0]}}])
    return {"incident_id": iid, "created": True}

def open_from_monitor(conn, run_id=None):
    """One incident per escalated monitor metric. Called by the pipeline after monitoring runs, and by the scheduler for its own run
    (run_id): only that run's results count, so an old escalation cannot reopen an incident that has since been closed."""
    opened = []
    for model, metric, feature, value in conn.execute("SELECT model, metric, feature, value FROM ctrl.monitor_result WHERE status='ESCALATE' AND (%s::uuid IS NULL OR run_id=%s::uuid) ORDER BY model, metric, feature", (run_id, run_id)).fetchall():
        mid = MODEL_FOR_MONITOR.get(model)
        if mid:
            head = f"{metric}{':' + feature if feature else ''}"
            # a metric that stays escalated while its value drifts is one incident, not one per run
            if conn.execute("SELECT 1 FROM ctrl.incident WHERE model_id=%s AND status IN ('OPEN','FALLBACK_ACTIVE') AND left(trigger, %s)=%s", (mid, len(head) + 3, head + " = ")).fetchone():
                continue
            r = open_incident(conn, mid, f"{head} = {value:.3f}", "HIGH", "MONITOR")
            if r["created"]:
                opened.append(r["incident_id"])
    return opened

def activate_fallback(conn, incident_id, actor, note):
    actor, note = (actor or "").strip(), (note or "").strip()
    if not actor or len(note) < 10:
        raise GovernanceError("ACTOR_AND_NOTE_REQUIRED", "A named actor and a note of at least 10 characters are required", 422)
    inc = get(conn, incident_id)
    if inc["status"] != "OPEN":
        raise GovernanceError("ILLEGAL_TRANSITION", f"incident is {inc['status']}; fallback can only be activated on an OPEN incident", 409)
    conn.execute("UPDATE ctrl.incident SET status='FALLBACK_ACTIVE', fallback_activated_by=%s, fallback_activated_at=now() WHERE incident_id=%s", (actor, incident_id))
    audit.write(conn, "GOVERNANCE", inc["model_id"], [{"step": "FALLBACK_ACTIVATED", "outcome": inc["proposed_fallback"], "detail": {"incident_id": incident_id, "actor": actor, "note": note}}])
    return get(conn, incident_id)

def resolve(conn, incident_id, actor, review_note, corrective_action):
    actor, rn, ca = (actor or "").strip(), (review_note or "").strip(), (corrective_action or "").strip()
    if not actor or len(rn) < 20 or len(ca) < 10:
        raise GovernanceError("REVIEW_REQUIRED", "Closing needs a named actor, a review note (20+ characters: cause and impact) and a corrective action (10+ characters)", 422)
    inc = get(conn, incident_id)
    if inc["status"] == "RESOLVED":
        raise GovernanceError("ILLEGAL_TRANSITION", "incident is already resolved", 409)
    conn.execute("UPDATE ctrl.incident SET status='RESOLVED', resolved_by=%s, resolved_at=now(), review_note=%s, corrective_action=%s WHERE incident_id=%s", (actor, rn, ca, incident_id))
    audit.write(conn, "GOVERNANCE", inc["model_id"], [{"step": "INCIDENT_RESOLVED", "outcome": "RESOLVED", "detail": {"incident_id": incident_id, "actor": actor, "corrective_action": ca}}])
    return get(conn, incident_id)

def active_fallback(conn, model_id):
    """The fallback code currently in force for a model, or None."""
    r = conn.execute("SELECT proposed_fallback FROM ctrl.incident WHERE model_id=%s AND status='FALLBACK_ACTIVE' ORDER BY incident_id DESC LIMIT 1", (model_id,)).fetchone()
    return r[0] if r else None

def fraud_fallback_score(feats, ratio):
    """Rules-only result shaped like fraud.score_one, used while the fraud model is in fallback.
    It can ALLOW or REVIEW; it never BLOCKs, because only a person blocks in this mode. score and probability are 0 by
    construction (no model ran): rows carry model_version 'rules-fallback' so analytics and retraining can exclude them."""
    r = float(feats["amount"]) / max(float(feats["avg_30d"]), 1e-9)
    rule = f"amount >= {ratio:g} x 30-day average (fallback rule; ratio seen {r:.2f})"
    review = r >= ratio
    return {"score": 0.0, "probability": 0.0, "band": "MEDIUM" if review else "LOW", "action": "REVIEW" if review else "ALLOW", "threshold": 1.0,
            "model_version": "rules-fallback", "model_ms": 0.0, "explain_ms": 0.0, "rule": rule, "mode": "FALLBACK", "amt_ratio": r,
            "reasons": [{"feature": "amt_ratio", "code": "FB-01", "text": f"Fallback rule: payment is {r:.1f}x the 30-day average", "shap": 0.0}] if review else [], "contributions": []}
