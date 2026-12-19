"""Pipeline 6: delivery control (blueprint sections 8 and 9, case study sections 10 and 16).

Principles
* The system may only claim a criterion is MET where a query proves it. Everything a person must grant (agreement, certification,
  approval, UAT) is HUMAN_ONLY or EVIDENCE_READY: evidence assembled, signature outstanding.
* A delivery date is set by a named owner. Until then the gap is shown as undated; the checklist item "every data gap has an owner
  and delivery date" stays unmet.
* "Needed by" days are a proposal (basis stated per row), not a commitment.
Owner decisions persist in governance/roadmap_ledger.jsonl because the pipeline rebuilds the database."""
import json, datetime as dt
from pathlib import Path
from . import audit, db, feeds
from .db import ROOT
from .mrm import GovernanceError

LEDGER = ROOT / "governance" / "roadmap_ledger.jsonl"

# id, title, kind, owner, needed_by_day, basis, blocks, source_table
DEPENDENCIES = [
 ("DEP-01", "Bank cash receipts", "FEED", "Treasury", 35, "Blueprint P0: settlement truth; phase 2 reconciliation design", "True on-time settlement and DSO (story 1.5); first production slice step 4", "ctrl.cash_receipt"),
 ("DEP-02", "Fraud recoveries and chargeback outcomes", "FEED", "Fraud Operations", 65, "Phase 3 threshold optimisation needs net-of-recovery benefit", "Net savings per policy 3.1 (story 2.4)", "ctrl.fraud_recovery"),
 ("DEP-03", "Merchant activation events", "FEED", "Acquiring", 65, "Phase 3 activation tracker", "SLA breach measurement (story 3.3)", "merch.activation_event"),
 ("DEP-04", "ATM cash balance and loaded amounts", "FEED", "ATM switch / CIT partner", 35, "Blueprint P1: ATM data readiness before model and routing build", "Measured balances replace estimates; real URGENT labels (story 4.4)", "raw.atm_balance"),
 ("DEP-05", "Live 3PL proof-of-delivery events", "INTEGRATION", "Merchant Operations / 3PL", 35, "Blueprint P1: POD completeness and SLA UAT", "POD clock on live data (story 3.2); the 2,748 kits today are seeded from ERP", None),
 ("DEP-06", "Real cross-lender duplicate registry", "INTEGRATION", "Risk / partner lenders", 65, "Phase 3 exception workflows", "External duplicate check beyond the sandbox (story 1.6)", None),
 ("DEP-07", "Perimeter OCR / vision extractor", "INTEGRATION", "CTO / Security", 65, "Phase 3 bounded document extraction", "Replaces the rule-based stand-in; must clear the 25-case golden gate (story 1.7)", None),
 ("DEP-08", "Full 1,200-ATM network extract", "INTEGRATION", "ATM switch", 65, "Case study: sample covers 120 of 1,200", "Scaling the cash plan beyond 120 ATMs (story 4.4)", None),
 ("DEP-09", "CIT service windows, vault limits and staffing", "INTEGRATION", "CIT partner", 65, "Blueprint section 5 data dependencies", "Dispatch feasibility beyond stop, capacity and shift checks", None),
 ("DEP-10", "Enterprise identity for API callers (SSO / OIDC and MFA)", "INTEGRATION", "CTO / Security", 65, "Pipeline 7 ships per-user bearer tokens managed by CLI; a bank would federate identity", "Removes static secrets and gives central joiner-mover-leaver control (story 5.13)", None),
 ("DEP-11", "Scheduler and alert delivery for monitoring", "INTEGRATION", "CTO / FDE", 75, "Blueprint P2: operational readiness", "Continuous monitoring and incident alerts (story 5.12)", None),
 ("DEP-12", "Confirm KPI definitions and financial baselines", "DECISION", "CFO / FDE", 15, "Blueprint P0: baseline sign-off", "Every KPI shown in the pack", None),
 ("DEP-13", "Confirm business assumptions with accountable owners", "DECISION", "Each domain owner (see Assumptions)", 15, "Blueprint P0: confirm definitions", "Numbers that rest on an assumption, not policy or interview", None),
 ("DEP-14", "Approve the POD-anchored activation SLA definition", "DECISION", "Merchant Operations / Policy", 35, "Case study recommendation 4", "Merchant SLA clock and breach reporting", None),
 ("DEP-15", "Choose the ATM service-level trade-off", "DECISION", "Head of Retail Cash & CIT", 35, "Forecast trades stockouts against excess cash; the target is a business choice", "Cash position policy and the replacement of flat buffers", None),
 ("DEP-16", "Data Engineering certification of source extracts", "SIGNOFF", "Data Engineering", 15, "Phase 1 exit criterion", "Phase 1 exit", None),
 ("DEP-17", "Security review of the in-perimeter design", "SIGNOFF", "Security", 65, "Phase 3 exit criterion", "Phase 3 exit; controlled pilot", None),
 ("DEP-18", "Business workflow UAT and acceptance criteria", "SIGNOFF", "CFO and domain owners", 65, "Phase 3 exit criterion; blueprint checklist item 10", "Phase 3 exit; controlled pilot", None),
 ("DEP-19", "MRM independent validation of the three models", "SIGNOFF", "Model Risk Management", 80, "Phase 4: MRM validation and approvals", "Any model relied on in production", None),
]

def _read(ledger):
    return [json.loads(l) for l in Path(ledger).read_text(encoding="utf-8").splitlines() if l.strip()] if Path(ledger).exists() else []

def _append(ledger, e):
    if not db.files_writable(): return          # hosted: the database is durable and the code directory is read-only
    Path(ledger).parent.mkdir(parents=True, exist_ok=True)
    with open(ledger, "a", encoding="utf-8") as f:
        f.write(json.dumps(e, default=str) + "\n")

def seed(conn, ledger=LEDGER):
    """Create the register and replay owner decisions (latest wins)."""
    for d in DEPENDENCIES:
        conn.execute("INSERT INTO ctrl.dependency(dep_id,title,kind,owner,needed_by_day,basis,blocks,source_table) VALUES (%s,%s,%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING", d)
    n = 0
    for e in _read(ledger):
        if e["kind"] == "DUE":
            conn.execute("UPDATE ctrl.dependency SET due_date=%s, due_set_by=%s, due_set_at=%s WHERE dep_id=%s", (e["due_date"], e["actor"], e["at"], e["dep_id"]))
        elif e["kind"] == "CLOSE":
            conn.execute("UPDATE ctrl.dependency SET closed_by=%s, closed_at=%s, close_note=%s WHERE dep_id=%s AND kind<>'FEED'", (e["actor"], e["at"], e["note"], e["dep_id"]))
        n += 1
    return n

def _dep(conn, dep_id):
    r = conn.execute("SELECT dep_id, kind FROM ctrl.dependency WHERE dep_id=%s", (dep_id,)).fetchone()
    if not r:
        raise GovernanceError("UNKNOWN_DEPENDENCY", f"{dep_id} is not in the register", 404)
    return r

def set_due(conn, dep_id, due_date, actor, note, ledger=LEDGER, today=None):
    today = today or dt.date.today()
    _dep(conn, dep_id)
    actor, note = (actor or "").strip(), (note or "").strip()
    try:
        d = dt.date.fromisoformat(str(due_date))
    except ValueError:
        raise GovernanceError("BAD_DATE", "due_date must be an ISO date, e.g. 2027-02-15", 422)
    if d < today:
        raise GovernanceError("DATE_IN_PAST", "A delivery date cannot be in the past", 422)
    if not actor or len(note) < 10:
        raise GovernanceError("ACTOR_AND_NOTE_REQUIRED", "The owner's name and a note (10+ characters) saying who committed to the date are required", 422)
    at = dt.datetime.now(dt.timezone.utc).isoformat()
    conn.execute("UPDATE ctrl.dependency SET due_date=%s, due_set_by=%s, due_set_at=%s WHERE dep_id=%s", (d, actor, at, dep_id))
    audit.write(conn, "ROADMAP", dep_id, [{"step": "DUE_DATE_SET", "outcome": str(d), "detail": {"actor": actor, "note": note}}])
    _append(ledger, {"at": at, "kind": "DUE", "dep_id": dep_id, "due_date": str(d), "actor": actor, "note": note})
    return {"dep_id": dep_id, "due_date": str(d)}

def close(conn, dep_id, actor, note, ledger=LEDGER):
    _, kind = _dep(conn, dep_id)
    if kind == "FEED":
        raise GovernanceError("FEED_CLOSES_ON_DATA", "A feed is delivered when its data arrives and passes its contract; it cannot be closed by hand", 409)
    actor, note = (actor or "").strip(), (note or "").strip()
    if not actor or len(note) < 20:
        raise GovernanceError("EVIDENCE_REQUIRED", "A named actor and a note (20+ characters) pointing to the evidence are required to close a dependency", 422)
    if conn.execute("SELECT closed_at FROM ctrl.dependency WHERE dep_id=%s", (dep_id,)).fetchone()[0]:
        raise GovernanceError("ALREADY_CLOSED", f"{dep_id} is already closed", 409)
    at = dt.datetime.now(dt.timezone.utc).isoformat()
    conn.execute("UPDATE ctrl.dependency SET closed_by=%s, closed_at=%s, close_note=%s WHERE dep_id=%s", (actor, at, note, dep_id))
    audit.write(conn, "ROADMAP", dep_id, [{"step": "DEPENDENCY_CLOSED", "outcome": "CLOSED", "detail": {"actor": actor, "note": note}}])
    _append(ledger, {"at": at, "kind": "CLOSE", "dep_id": dep_id, "actor": actor, "note": note})
    return {"dep_id": dep_id, "closed": True}

def dependencies(conn):
    out = []
    n_assume = conn.execute("SELECT count(*) FROM ctrl.assumption WHERE kind='ASSUMPTION'").fetchone()[0]
    cols = ("dep_id", "title", "kind", "owner", "needed_by_day", "basis", "blocks", "source_table", "due_date", "due_set_by", "closed_by", "closed_at", "close_note")
    for r in conn.execute(f"SELECT {','.join(cols)} FROM ctrl.dependency ORDER BY dep_id").fetchall():
        d = dict(zip(cols, r))
        if d["kind"] == "FEED":
            n, mock = feeds.split(conn, d["source_table"])          # synthetic mock rows never count as a delivery
            d["status"] = "DELIVERED" if n else "AWAITING_FEED"; d["rows"] = n; d["synthetic_rows"] = mock
        else:
            d["status"] = "CLOSED" if d["closed_at"] else "OPEN"
        if d["dep_id"] == "DEP-13":
            d["title"] = f"Confirm business assumptions with accountable owners ({n_assume} inputs are assumptions)"
        d["due_date"] = str(d["due_date"]) if d["due_date"] else None
        d["closed_at"] = str(d["closed_at"]) if d["closed_at"] else None
        d["undated"] = d["due_date"] is None and d["status"] not in ("DELIVERED", "CLOSED")
        out.append(d)
    return out

# ---------------------------------------------------------------- phase exit criteria
def _one(conn, sql, p=()):
    return conn.execute(sql, p).fetchone()[0]

def criteria(conn, res, deps):
    crit_fail = _one(conn, "SELECT count(*) FROM ctrl.control_result WHERE status='FAIL' AND severity='CRITICAL'")
    lineage_crit = _one(conn, "SELECT count(*) FROM ctrl.control_result WHERE area='LINEAGE' AND status='FAIL' AND severity='CRITICAL'")
    findings = _one(conn, "SELECT count(*) FROM ctrl.control_result WHERE status='FAIL' AND severity<>'CRITICAL'")
    approved = _one(conn, "SELECT count(*) FROM ctrl.model_version WHERE is_current AND status='APPROVED'")
    models = _one(conn, "SELECT count(*) FROM ctrl.model_version WHERE is_current")
    dup_blocked = _one(conn, "SELECT count(*) FROM ctrl.funding_decision WHERE decision='BLOCK_DUPLICATE_COLLATERAL'")
    dup_eligible = _one(conn, "SELECT count(*) - count(DISTINCT fingerprint) FROM ctrl.funding_decision WHERE decision='ELIGIBLE'")
    awaiting = [d for d in deps if d["status"] == "AWAITING_FEED"]
    undated = [d for d in deps if d["undated"]]
    unowned = [d for d in deps if not d["owner"]]
    open_by_kind = lambda k: [d for d in deps if d["kind"] == k and d["status"] == "OPEN"]
    dep = {d["dep_id"]: d for d in deps}
    def c(i, text, state, evidence, owner):
        return {"id": i, "criterion": text, "state": state, "evidence": evidence, "owner": owner}
    receipts = res["settlement_true"]["receipts_loaded"]
    contract_pass = _one(conn, "SELECT count(*) FROM ctrl.control_result WHERE area='CONTRACT' AND status='PASS'")
    contracts_ok = _one(conn, "SELECT count(*) FROM ctrl.control_result WHERE area='CONTRACT' AND check_name='schema_matches_contract' AND status='PASS'")
    contracts_all = _one(conn, "SELECT count(*) FROM ctrl.control_result WHERE area='CONTRACT' AND check_name='schema_matches_contract'")
    ph = [
     {"phase": 1, "name": "Discovery and forensic audit", "days": "1-15", "criteria": [
       c("1.1", "Business owners agree on the problem definitions", "HUMAN_ONLY" if dep["DEP-12"]["status"] != "CLOSED" else "MET", f"KPI baselines and {len(res['reconciliation'])} reported-vs-verified claims are assembled; agreement is a person's act", "CFO / FDE"),
       c("1.2", "Data Engineering certifies source extracts", "EVIDENCE_READY" if dep["DEP-16"]["status"] != "CLOSED" else "MET", f"{contract_pass} contract checks pass; {len(awaiting)} feeds have a contract but no data; DQ findings are listed under Data quality", "Data Engineering"),
       c("1.3", "MRM confirms model scope and validation requirements", "EVIDENCE_READY", f"{models} model cards state intended use, not-for, target, validation and limitations", "Model Risk Management"),
       c("1.4", "Missing data owners and delivery dates are assigned", "MET" if not undated and not unowned else "NOT_MET", f"{len(deps) - len(unowned)} of {len(deps)} dependencies have an owner; {len(deps) - len(undated)} have a delivery date or are already delivered", "Programme lead"),
     ]},
     {"phase": 2, "name": "Foundational controls", "days": "16-35", "criteria": [
       c("2.1", "Duplicate invoice test cases are blocked deterministically", "MET" if dup_blocked > 0 and dup_eligible == 0 else "NOT_MET", f"{dup_blocked} duplicate-collateral invoices blocked; {dup_eligible} duplicate fingerprints among ELIGIBLE invoices; the registry rejects a second claim even from raw SQL (tested)", "SCF Operations"),
       c("2.2", "Payment reporting matches reconciled source-of-truth status", "BLOCKED_ON_FEED" if receipts == 0 else "MET", f"Status-based paid rate {res['scf']['paid_status_pct']:.1f}% replaces the naive {res['scf']['naive_dashboard_paid_pct']:.0f}%; true on-time settlement needs bank receipts ({receipts} loaded)", "Treasury"),
       c("2.3", "Event schemas are approved", "EVIDENCE_READY", f"{contracts_ok} of {contracts_all} data contracts match their live schema; approval of the merchant event schema is outstanding", "Merchant Operations / Engineering"),
       c("2.4", "Feature timing and leakage rules are documented", "MET" if lineage_crit == 0 else "NOT_MET", f"{lineage_crit} critical lineage failures; ATM features proven point-in-time by perturbation; {findings} non-critical finding(s) for the approver (fraud amt_ratio separates the extract perfectly)", "FDE / MRM"),
     ]},
     {"phase": 3, "name": "Intelligence and workflow build", "days": "36-65", "criteria": [
       c("3.1", "Models pass initial out-of-time validation", "PARTIAL", f"Chronological splits: SCF late-delivery ROC-AUC {res['scf_late']['roc_auc']:.2f}; ATM model vs legacy backtest on the last 28 days. Fraud PR-AUC {res['fraud']['pr_auc']:.3f} is not informative: the synthetic extract is separable by one feature", "FDE / MRM"),
       c("3.2", "SHAP / reason-code outputs are reproducible", "MET" if res["fraud"]["reason_code_deterministic"] else "NOT_MET", f"Deterministic across repeated runs on {res['fraud']['reason_code_rows']} fraud reason rows; SCF HIGH tier carries reasons", "FDE"),
       c("3.3", "Business users complete workflow UAT", "HUMAN_ONLY" if dep["DEP-18"]["status"] != "CLOSED" else "MET", "Operations consoles for SCF, fraud, merchant and ATM exist; no UAT session is recorded", "CFO and domain owners"),
       c("3.4", "Security and MRM reviews have no unresolved critical blockers", "HUMAN_ONLY" if dep["DEP-17"]["status"] != "CLOSED" else ("MET" if crit_fail == 0 else "NOT_MET"), f"{crit_fail} critical control failures in the automated checks; no security or MRM review is recorded", "Security / MRM"),
     ]},
     {"phase": 4, "name": "Pilot, validation and handover", "days": "66-90", "criteria": [
       c("4.1", "MRM approval for in-scope quantitative models", "MET" if models and approved == models else "NOT_MET", (f"{approved} of {models} current models approved" if models else "no model is registered, so nothing can be approved"), "Model Risk Management"),
       c("4.2", "Incident, fallback and rollback processes validated", "PARTIAL", "Incident, fallback (fraud, SCF and ATM enforced) and review are tested. Rollback has only been exercised in tests, never on a signed production artefact", "CTO / MRM"),
       c("4.3", "Shadow-mode comparison with legacy decisions", "PARTIAL", "ATM model vs legacy policy is backtested. No legacy fraud or SCF decision log is in the pack to compare against", "Domain owners"),
       c("4.4", "Formal business-owner approval", "HUMAN_ONLY", "No business-owner approval is recorded; acceptance criteria are unsigned", "CFO"),
       c("4.5", "Runbooks, training and handover", "EVIDENCE_READY", "Fallback and rollback procedures are written into the steering pack appendix; no training is recorded", "FDE / Operations"),
     ]},
    ]
    for p in ph:
        s = {}
        for x in p["criteria"]:
            s[x["state"]] = s.get(x["state"], 0) + 1
        p["summary"] = s
    return ph

# ---------------------------------------------------------------- board checklist (blueprint section 9)
def checklist(conn, res, deps, phases):
    exists = lambda t: bool(_one(conn, "SELECT to_regclass(%s) IS NOT NULL", (t,)))
    undated = [d for d in deps if d["undated"]]
    slice_ok = all(exists(t) for t in ("ctrl.collateral_registry", "mart.invoice_settlement", "ctrl.hitl_queue", "ctrl.audit_event", "mart.scf_kpi", "ctrl.scf_submission"))
    cards = res["model_cards"]
    cards_ok = all(c.get("target") and c.get("validation") for c in cards.values())
    ev_missing = _one(conn, "SELECT count(*) FROM ctrl.hitl_queue WHERE evidence = '{}'::jsonb")
    recon = {}
    for r in res["reconciliation"]:
        recon[r["status"]] = recon.get(r["status"], 0) + 1
    crit_sec = _one(conn, "SELECT count(*) FROM ctrl.control_result WHERE status='FAIL' AND severity='CRITICAL'")
    def k(i, text, state, evidence):
        return {"n": i, "item": text, "state": state, "evidence": evidence}
    return [
     k(1, "Every business symptom maps to a verified or explicitly unverified root cause", "MET", f"{len(res['reconciliation'])} claims checked: {recon.get('CONFIRMED', 0)} confirmed, {recon.get('CONTRADICTED', 0)} contradicted, {recon.get('NOT_VERIFIABLE', 0)} explicitly not verifiable from the pack"),
     k(2, "Every root cause maps to a control, workflow or data remediation", "EVIDENCE_READY", "Architecture page and decision log map each; a reviewer must agree"),
     k(3, "Every data gap has an owner and delivery date", "MET" if not undated else "NOT_MET", f"{len(deps)} dependencies, all with an owner; {len(undated)} have no delivery date: " + ", ".join(d["dep_id"] for d in undated[:6]) + (" ..." if len(undated) > 6 else "")),
     k(4, "Every model has a defined target, decision timestamp and validation plan", "PARTIAL", f"Target and validation plan are on {'all' if cards_ok else 'not all'} {len(cards)} model cards; the decision timestamp is not a recorded card field"),
     k(5, "Every high-impact action has a deterministic policy gate", "EVIDENCE_READY", "Funding gate (registry constraint), fraud thresholds from policy, dispatch constraints; a reviewer must agree the list is complete"),
     k(6, "Every exception has a human owner and evidence packet", "PARTIAL", f"{ev_missing} queue cases lack an evidence packet; the queue records who resolved a case but has no assignee field"),
     k(7, "Every business outcome is measured from reconciled source data", "PARTIAL", f"Fraud benefit is gross of recovery ({res['recovery']['status']}); settlement is status-based until receipts load ({res['settlement_true']['receipts_loaded']} loaded); ATM outcome feeds are contracts only"),
     k(8, "Security, privacy, MRM and operational resilience are represented", "PARTIAL" if crit_sec == 0 else "NOT_MET", f"{crit_sec} critical control failures; the control-plane scorecard lists the gaps (encryption, secrets, SSO and MFA, scheduler)"),
     k(9, "The first pilot slice is achievable with available data and integrations", "MET" if slice_ok else "NOT_MET", "SCF verify-then-fund slice: invoice intake, fingerprint, atomic reservation, payment reconciliation, underwriter queue, audit and CFO dashboard all exist and run on the supplied data"),
     k(10, "CFO and domain owners approve acceptance criteria", "HUMAN_ONLY", "No acceptance is recorded"),
    ]

def pilot_gate(phases, deps, items):
    bad = [(p["phase"], x) for p in phases for x in p["criteria"] if x["state"] in ("NOT_MET", "BLOCKED_ON_FEED")]
    human = [x for p in phases for x in p["criteria"] if x["state"] in ("HUMAN_ONLY", "EVIDENCE_READY")]
    undated = [d for d in deps if d["undated"]]
    blockers = [f"{x['id']} {x['criterion']}: {x['evidence']}" for _, x in bad]
    if undated:
        blockers.append(f"{len(undated)} dependencies have no delivery date")
    return {"verdict": "NOT_READY" if blockers else ("READY_PENDING_SIGNATURES" if human else "READY"),
            "blockers": blockers, "signatures_outstanding": len(human),
            "rule": "READY only when no criterion is NOT_MET or BLOCKED_ON_FEED and every dependency is dated. Signatures remain people's."}

# ---------------------------------------------------------------- the eight decisions requested of the steering committee (case study section 16)
def decisions(conn, res, deps, gate):
    a, m, l = res["atm"], res["atm"]["model"], res["atm"]["legacy"]
    sc, fr, me = res["scf"], res["fraud"], res["merchant"]
    undated = [d for d in deps if d["undated"]]
    approved = _one(conn, "SELECT count(*) FROM ctrl.model_version WHERE is_current AND status='APPROVED'")
    def d(n, ask, rec, evidence, conditions):
        return {"n": n, "decision": ask, "recommendation": rec, "evidence": evidence, "conditions": conditions}
    return [
     d(1, "Reject RFC-042 as the quantitative scoring architecture", "APPROVE",
       "Scoring, funding and dispatch code contains no LLM or network client (scanned); models are in-perimeter gradient-boosted trees with deterministic reasons; generative AI is limited to bounded extraction behind a confidence gate.",
       ["Per blueprint section 6; the RFC text itself is not part of this pack's data and was not re-tested here"]),
     d(2, "Approve Verify-Then-Fund as the target architecture", "APPROVE",
       f"{sc['dups_on_different_order_item']} fingerprints repeat across different order items; the gate blocks them and the registry rejects a second claim even from raw SQL.",
       ["Duplicate fingerprints prove key reuse, not confirmed cross-lender fraud", "Cross-lender check is a sandbox until DEP-06 is delivered"]),
     d(3, "Prioritise deterministic SCF collateral and settlement controls first", "APPROVE",
       f"The legacy dashboard reports {sc['naive_dashboard_paid_pct']:.0f}% paid; payment status says {sc['paid_status_pct']:.1f}%. {sc['unpaid_with_payment_date']:,} unpaid invoices carry a payment date.",
       ["True on-time settlement needs bank receipts (DEP-01); today's figure is status-based"]),
     d(4, "Re-anchor merchant activation to carrier proof of delivery", "APPROVE WITH CONDITIONS",
       f"Kits spend {me['avg_transit_days']:.1f} days in transit on average ({me['avg_pct_of_sla_burned_before_delivery']:.1f}% of the {me['sla_days']}-day SLA) before delivery; {me['transit_alerts']} kits are flagged in transit.",
       ["Needs the approved SLA definition (DEP-14)", "POD events are seeded from ERP; live 3PL events are DEP-05", f"Activation feed not loaded ({me['activations_loaded']} events)"]),
     d(5, "Develop cost-sensitive fraud decisioning inside the bank perimeter", "APPROVE DEVELOPMENT, NOT DEPLOYMENT",
       f"Reason-coded model on a time-ordered split: gross benefit ${fr['net_benefit_gross_of_recovery']:,.0f} on the test window after ${fr['review_cost']:,.0f} of review cost.",
       ["The extract is separable by one feature (AUC 1.000), so real performance is unknown", "Benefit is gross of recovery: recoveries not loaded (DEP-02)", f"{approved} of 3 models approved by MRM"]),
     d(6, "Replace flat ATM cash buffers with a validated quantile forecast and constrained CIT planning", "APPROVE WITH CONDITIONS",
       f"Backtest on the last 28 days: excess cash {l['excess_cash_pct']*100:.1f}% -> {m['excess_cash_pct']*100:.1f}%, capital cost per ATM-day ${l['capital_cost_per_atm_day']:.2f} -> ${m['capital_cost_per_atm_day']:.2f}. Plan for {a['n_atms']} ATMs: {res['cit']['total_km']:.1f} km, ${res['cit']['total_truck_cost']:,.0f} truck cost, no constraint violations.",
       [f"Stockouts rise from {l['stockout_rate']*100:.1f}% to {m['stockout_rate']*100:.1f}% (the 85th-percentile target tolerates 15%): the business must choose this trade-off (DEP-15)", "120 of 1,200 ATMs; no balance history (DEP-04, DEP-08)", "Routing is per cluster, not a full vehicle-routing solution; no service windows or vault limits (DEP-09)"]),
     d(7, "Assign owners and deadlines for all missing data dependencies", "ACTION REQUIRED",
       f"{len(deps)} dependencies are registered, all with an owner and a proposed needed-by day. {len(undated)} still have no delivery date.",
       ["Dates must come from the owners; the system will not fill them in"]),
     d(8, "Fund a 90-day controlled pilot with MRM, Security and business sign-off gates", "APPROVE, GATED" if gate["verdict"] != "READY" else "APPROVE",
       f"Pilot gate today: {gate['verdict'].replace('_', ' ')} with {len(gate['blockers'])} blocker(s) and {gate['signatures_outstanding']} signature(s) outstanding.",
       ["Start with the SCF verify-then-fund slice; keep the predictive model out of the funding path until MRM approves it", "Gate is mechanical: see the blockers list"]),
    ]

def overview(conn, res):
    deps = dependencies(conn)
    ph = criteria(conn, res, deps)
    items = checklist(conn, res, deps, ph)
    gate = pilot_gate(ph, deps, items)
    return {"dependencies": deps, "phases": ph, "checklist": items, "gate": gate, "decisions": decisions(conn, res, deps, gate),
            "dependency_summary": {"total": len(deps), "undated": sum(d["undated"] for d in deps), "awaiting_feed": sum(d["status"] == "AWAITING_FEED" for d in deps),
                                   "closed_or_delivered": sum(d["status"] in ("CLOSED", "DELIVERED") for d in deps)}}

# ---------------------------------------------------------------- steering pack
def steering_markdown(o, res):
    from .incidents import FALLBACKS
    L = ["# Project Meridian: steering committee pack", "",
         f"*Generated {dt.date.today()} from the live control plane. Every figure is computed from the run; states a person must grant are marked as such.*", "",
         "## Where we stand", "",
         f"- **Pilot gate: {o['gate']['verdict'].replace('_', ' ')}.** {len(o['gate']['blockers'])} blocker(s), {o['gate']['signatures_outstanding']} signature(s) outstanding.",
         f"- Dependencies: {o['dependency_summary']['total']} registered, {o['dependency_summary']['undated']} undated, {o['dependency_summary']['awaiting_feed']} feeds awaiting data.", "",
         "## Decisions requested", "", "| # | Decision | FDE recommendation | Evidence | Conditions |", "|---|---|---|---|---|"]
    for x in o["decisions"]:
        L.append(f"| {x['n']} | {x['decision']} | **{x['recommendation']}** | {x['evidence']} | {'; '.join(x['conditions'])} |")
    L += ["", "## Blockers to a controlled pilot", ""] + [f"- {b}" for b in o["gate"]["blockers"]]
    L += ["", "## 90-day phases: exit criteria", ""]
    for p in o["phases"]:
        L += [f"### Phase {p['phase']}: {p['name']} (days {p['days']})", "", "| Criterion | State | Evidence | Owner |", "|---|---|---|---|"]
        L += [f"| {x['id']} {x['criterion']} | {x['state']} | {x['evidence']} | {x['owner']} |" for x in p["criteria"]] + [""]
    L += ["## Board review checklist (blueprint section 9)", "", "| # | Item | State | Evidence |", "|---|---|---|---|"]
    L += [f"| {x['n']} | {x['item']} | {x['state']} | {x['evidence']} |" for x in o["checklist"]]
    L += ["", "## Dependency register", "", "| ID | Dependency | Kind | Owner | Needed by day (proposed) | Delivery date | Status |", "|---|---|---|---|---|---|---|"]
    L += [f"| {d['dep_id']} | {d['title']} | {d['kind']} | {d['owner']} | {d['needed_by_day']} | {d['due_date'] or 'not set'} | {d['status']} |" for d in o["dependencies"]]
    L += ["", "## Appendix: runbooks", "",
          "**When a monitor escalates:** an incident opens and a fallback is *proposed*. A named person activates it (`POST /api/governance/incidents/{id}/fallback`); scoring switches immediately. Close it with a review note and a corrective action.", ""]
    for m, (code, desc) in FALLBACKS.items():
        L.append(f"- `{m}` -> **{code}**: {desc}")
    L += ["", "**Rollback:** `POST /api/governance/models/{id}/rollback` by the MRM role restores a previously signed artefact from the archive after verifying its hash. It refuses when no earlier signed artefact exists; use the fallback then. The pipeline retrains on every run, so a rollback holds until the next run.", "",
          "## What this pack does not prove", "",
          "- Performance on real data: the extracts are synthetic and one fraud feature separates the classes perfectly.",
          "- That any person has agreed, certified or approved anything. No sign-off has been recorded.",
          "- Behaviour at the 1,200-ATM scale, with real balances, or with live 3PL, Treasury or recovery feeds.",
          "- That a token holder is the person it was issued to: tokens are static secrets with no SSO or MFA, and the API connects to the database as its owner."]
    return "\n".join(L) + "\n"
