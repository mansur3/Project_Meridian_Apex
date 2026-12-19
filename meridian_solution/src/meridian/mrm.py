"""Pipeline 5: model risk lifecycle and change control (blueprint section 6: independent MRM validation, controlled deployment).

* Identity of a model is its artefact hash. A retrained artefact is a new registry row and starts IN_VALIDATION, so an old
  sign-off can never silently cover new weights.
* Sign-offs are written to a durable ledger (governance/mrm_signoffs.jsonl) because the pipeline rebuilds the database. On the
  next run the ledger is replayed, but only for an artefact whose hash matches.
* Only an APPROVED artefact is labelled LIVE. Anything else is SHADOW: not independently validated, so its output is advisory.
  Where code relies on a model (the SCF funding path), it asks mode() and refuses to rely on a SHADOW model.
"""
import hashlib, json, shutil, datetime as dt
from pathlib import Path
from . import audit, db
from .db import ROOT

LEDGER = ROOT / "governance" / "mrm_signoffs.jsonl"
MODELS = ROOT / "models"
ARCHIVE = ROOT / "models" / "archive"
ARTEFACTS = {"fraud_lgbm": "fraud_lgbm.joblib", "scf_late": "scf_late_lgbm.joblib", "atm_q85": "atm_q85.joblib"}
DEVELOPER = "Senior FDE"
MONITOR_KEY = {"fraud_lgbm": "fraud", "scf_late": "scf_late", "atm_q85": "atm_q85"}

TRANSITIONS = {
    "IN_VALIDATION": {"APPROVED", "RESTRICTED_SHADOW", "REJECTED"},
    "RESTRICTED_SHADOW": {"IN_VALIDATION", "RETIRED"},
    "REJECTED": {"IN_VALIDATION", "RETIRED"},
    "APPROVED": {"IN_VALIDATION", "RETIRED"},          # revalidation or change request; retirement
    "RETIRED": set(), "SUPERSEDED": set(), "ROLLED_BACK": set(),
}
MRM_ONLY = {"APPROVED", "RESTRICTED_SHADOW", "REJECTED", "RETIRED"}

class GovernanceError(Exception):
    def __init__(self, code, message, http=409):
        super().__init__(message); self.code, self.message, self.http = code, message, http

def sha256(path: Path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()

def _ledger_read(ledger):
    return [json.loads(l) for l in Path(ledger).read_text(encoding="utf-8").splitlines() if l.strip()] if Path(ledger).exists() else []

def _ledger_append(ledger, entry):
    if not db.files_writable(): return          # hosted: the database is durable and the code directory is read-only
    Path(ledger).parent.mkdir(parents=True, exist_ok=True)
    with open(ledger, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, default=str) + "\n")

def _event(conn, m, sha, version, frm, to, actor, role, note, evidence):
    conn.execute("INSERT INTO ctrl.model_change_event(model_id,artefact_sha256,version,from_status,to_status,actor,role,note,evidence) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb)",
                 (m, sha, version, frm, to, actor, role, note, json.dumps(evidence, default=str)))

def current(conn, model_id):
    r = conn.execute("SELECT model_id, artefact_sha256, version, developer, status FROM ctrl.model_version WHERE model_id=%s AND is_current", (model_id,)).fetchone()
    return dict(zip(("model_id", "sha", "version", "developer", "status"), r)) if r else None

def register(conn, cards, models_dir=MODELS, ledger=LEDGER, archive=ARCHIVE):
    """Register the artefacts the pipeline just produced, archive them for rollback, then replay valid sign-offs."""
    archive.mkdir(parents=True, exist_ok=True)
    out = {}
    for m, fname in ARTEFACTS.items():
        p = models_dir / fname
        if not p.exists():
            continue
        sha, version = sha256(p), cards[m]["version"]
        arch = archive / f"{m}-{sha[:12]}.joblib"
        if not arch.exists():
            shutil.copy2(p, arch)
        conn.execute("INSERT INTO ctrl.model_version(model_id,artefact_sha256,version,developer,status) VALUES (%s,%s,%s,%s,'IN_VALIDATION')", (m, sha, version, DEVELOPER))
        _event(conn, m, sha, version, None, "IN_VALIDATION", DEVELOPER, "DEVELOPER", "Registered by the pipeline; independent validation required", {"artefact": fname})
        for f in sorted(archive.glob(f"{m}-*.joblib")):                       # earlier artefacts become rollback candidates
            if f.name != arch.name:
                psha = _full_sha(ledger, m, f.stem.split("-", 1)[1])
                if psha:
                    conn.execute("INSERT INTO ctrl.model_version(model_id,artefact_sha256,version,developer,status,is_current) VALUES (%s,%s,%s,%s,'SUPERSEDED',false) ON CONFLICT DO NOTHING", (m, psha, "prior", DEVELOPER))
        out[m] = {"sha": sha, "replayed": _replay(conn, m, sha, version, ledger)}
    return out

def _full_sha(ledger, model_id, short):
    for e in _ledger_read(ledger):
        if e["model_id"] == model_id and e["sha"].startswith(short):
            return e["sha"]
    return None

def _replay(conn, m, sha, version, ledger):
    entries = [e for e in _ledger_read(ledger) if e["model_id"] == m]
    mine = [e for e in entries if e["sha"] == sha and e.get("kind", "DECISION") == "DECISION"]
    stale = [e for e in entries if e["sha"] != sha and e.get("kind", "DECISION") == "DECISION" and e["to_status"] == "APPROVED"]
    if stale and not mine:
        _event(conn, m, sha, version, "IN_VALIDATION", "IN_VALIDATION", "pipeline", "SYSTEM",
               "Prior sign-off void: artefact changed since approval; revalidation required", {"signed_sha": stale[-1]["sha"], "new_sha": sha})
    n = 0
    for e in mine:
        cur = current(conn, m)["status"]
        if e["to_status"] in TRANSITIONS.get(cur, set()):
            conn.execute("UPDATE ctrl.model_version SET status=%s WHERE model_id=%s AND artefact_sha256=%s", (e["to_status"], m, sha))
            _event(conn, m, sha, version, cur, e["to_status"], e["actor"], e["role"], e["note"] + " [replayed from ledger]", {"signed_at": e["at"], **e.get("evidence", {})})
            n += 1
    return n

def mode(conn, model_id, fallback=None):
    """LIVE only for an APPROVED artefact with no active fallback."""
    if fallback:
        return "FALLBACK"
    c = current(conn, model_id)
    return "LIVE" if c and c["status"] == "APPROVED" else "SHADOW"

def gate_report(conn, model_id):
    """Everything an approver must look at. Blocking items stop an approval; the rest is shown, not hidden."""
    blocking = [dict(zip(("check", "observed"), r)) for r in conn.execute(
        "SELECT check_name, observed FROM ctrl.control_result WHERE area='LINEAGE' AND subject=%s AND status='FAIL' AND severity='CRITICAL'", (model_id,)).fetchall()]
    findings = [dict(zip(("check", "observed", "severity"), r)) for r in conn.execute(
        "SELECT check_name, observed, severity FROM ctrl.control_result WHERE area='LINEAGE' AND subject=%s AND status='FAIL' AND severity<>'CRITICAL'", (model_id,)).fetchall()]
    inc = conn.execute("SELECT count(*) FROM ctrl.incident WHERE model_id=%s AND status<>'RESOLVED'", (model_id,)).fetchone()[0]
    esc = conn.execute("SELECT count(*) FROM ctrl.monitor_result WHERE model=%s AND status='ESCALATE'", (MONITOR_KEY[model_id],)).fetchone()[0]
    return {"blocking_lineage_failures": blocking, "open_findings": findings, "open_incidents": inc, "monitor_escalations": esc,
            "can_approve": not blocking and inc == 0 and esc == 0}

def decide(conn, model_id, to_status, actor, role, note, ledger=LEDGER):
    actor, note = (actor or "").strip(), (note or "").strip()
    c = current(conn, model_id)
    if not c:
        raise GovernanceError("UNKNOWN_MODEL", f"{model_id} is not registered", 404)
    if to_status not in TRANSITIONS:
        raise GovernanceError("UNKNOWN_STATUS", f"{to_status} is not a lifecycle status", 422)
    if not actor:
        raise GovernanceError("ACTOR_REQUIRED", "A named actor is required", 422)
    if len(note) < 20:
        raise GovernanceError("NOTE_REQUIRED", "A decision note of at least 20 characters is required: say what was validated and what was found", 422)
    if to_status not in TRANSITIONS[c["status"]]:
        raise GovernanceError("ILLEGAL_TRANSITION", f"{c['status']} -> {to_status} is not permitted", 409)
    if to_status in MRM_ONLY and role != "MRM":
        raise GovernanceError("ROLE_NOT_PERMITTED", f"{to_status} is an independent-validation decision: role MRM required", 403)
    if actor.lower() == c["developer"].lower() and to_status in MRM_ONLY:
        raise GovernanceError("SEGREGATION_OF_DUTIES", "The developer cannot validate their own model", 403)
    gates = gate_report(conn, model_id)
    if to_status == "APPROVED" and not gates["can_approve"]:
        raise GovernanceError("GATES_NOT_MET", "Approval blocked: " + json.dumps({k: v for k, v in gates.items() if k != "open_findings" and v}, default=str), 409)
    frm = c["status"]
    conn.execute("UPDATE ctrl.model_version SET status=%s WHERE model_id=%s AND artefact_sha256=%s", (to_status, model_id, c["sha"]))
    _event(conn, model_id, c["sha"], c["version"], frm, to_status, actor, role, note, {"gates": gates})
    entry = {"at": dt.datetime.now(dt.timezone.utc).isoformat(), "kind": "DECISION", "model_id": model_id, "sha": c["sha"], "version": c["version"],
             "to_status": to_status, "actor": actor, "role": role, "note": note, "evidence": {"open_findings": gates["open_findings"]}}
    audit.write(conn, "GOVERNANCE", model_id, [{"step": "MRM_DECISION", "outcome": to_status, "detail": {"from": frm, "actor": actor, "role": role, "sha": c["sha"][:12]}}])
    _ledger_append(ledger, entry)          # last: nothing after this can fail and leave a signed-off entry without its database record
    return {"model_id": model_id, "from": frm, "to": to_status, "sha": c["sha"], "gates": gates}

def rollback(conn, model_id, actor, role, note, to_sha=None, models_dir=MODELS, ledger=LEDGER, archive=ARCHIVE):
    """Restore a previously APPROVED artefact from the archive. Never restores an artefact that was not signed."""
    if not db.files_writable():
        raise GovernanceError("NOT_AVAILABLE_HOSTED", "Rollback restores model files on the server, and this deployment's files are read-only. Roll back by redeploying the approved artefact.", 409)
    if role != "MRM":
        raise GovernanceError("ROLE_NOT_PERMITTED", "Rollback is an MRM decision", 403)
    if len((note or "").strip()) < 20:
        raise GovernanceError("NOTE_REQUIRED", "A rollback note of at least 20 characters is required", 422)
    c = current(conn, model_id)
    if not c:
        raise GovernanceError("UNKNOWN_MODEL", f"{model_id} is not registered", 404)
    led = _ledger_read(ledger)
    rolled_back = {e["sha"] for e in led if e["model_id"] == model_id and e.get("kind") == "ROLLBACK"}     # an artefact pulled once is not a valid target again
    signed = [e for e in led if e["model_id"] == model_id and e.get("kind", "DECISION") == "DECISION" and e["to_status"] == "APPROVED" and e["sha"] != c["sha"] and e["sha"] not in rolled_back]
    if to_sha:
        signed = [e for e in signed if e["sha"] == to_sha]
    target = signed[-1] if signed else None
    if not target:
        raise GovernanceError("NO_ROLLBACK_TARGET", "No earlier approved artefact exists for this model. Use the fallback instead", 409)
    src = archive / f"{model_id}-{target['sha'][:12]}.joblib"
    if not src.exists():
        raise GovernanceError("ARCHIVE_MISSING", f"Approved artefact {target['sha'][:12]} is not in the archive", 409)
    if sha256(src) != target["sha"]:
        raise GovernanceError("ARCHIVE_CORRUPT", "Archived artefact does not match its signed hash; refusing to restore", 409)
    conn.execute("UPDATE ctrl.model_version SET status='ROLLED_BACK', is_current=false WHERE model_id=%s AND artefact_sha256=%s", (model_id, c["sha"]))
    conn.execute("""INSERT INTO ctrl.model_version(model_id,artefact_sha256,version,developer,status,is_current) VALUES (%s,%s,%s,%s,'APPROVED',true)
                    ON CONFLICT (model_id,artefact_sha256) DO UPDATE SET status='APPROVED', is_current=true""", (model_id, target["sha"], target["version"], DEVELOPER))
    _event(conn, model_id, c["sha"], c["version"], c["status"], "ROLLED_BACK", actor, role, note, {"restored_sha": target["sha"]})
    _event(conn, model_id, target["sha"], target["version"], "SUPERSEDED", "APPROVED", actor, role, "Restored by rollback: " + note, {"signed_by": target["actor"], "signed_at": target["at"]})
    audit.write(conn, "GOVERNANCE", model_id, [{"step": "ROLLBACK", "outcome": "RESTORED", "detail": {"from": c["sha"][:12], "to": target["sha"][:12], "actor": actor}}])
    shutil.copy2(src, models_dir / ARTEFACTS[model_id])
    _ledger_append(ledger, {"at": dt.datetime.now(dt.timezone.utc).isoformat(), "kind": "ROLLBACK", "model_id": model_id, "sha": c["sha"], "version": c["version"],
                            "to_status": "ROLLED_BACK", "actor": actor, "role": role, "note": note, "evidence": {"restored_sha": target["sha"]}})
    return {"model_id": model_id, "restored_sha": target["sha"], "restored_version": target["version"], "reload_required": True}

def registry_view(conn):
    models = [dict(zip(("model_id", "sha", "version", "developer", "status", "is_current", "registered_at"), r)) for r in conn.execute(
        "SELECT model_id, artefact_sha256, version, developer, status, is_current, registered_at FROM ctrl.model_version ORDER BY model_id, is_current DESC, registered_at DESC").fetchall()]
    events = [dict(zip(("event_id", "at", "model_id", "sha", "version", "from_status", "to_status", "actor", "role", "note"), r)) for r in conn.execute(
        "SELECT event_id, at, model_id, artefact_sha256, version, from_status, to_status, actor, role, note FROM ctrl.model_change_event ORDER BY event_id DESC LIMIT 100").fetchall()]
    return {"models": models, "events": events}
