"""Blueprint sections 8-9 and case study sections 10 and 16: delivery control. The system must never claim what only people can grant."""
import datetime as dt, json, uuid, pytest
from meridian import controls, mrm, roadmap
from meridian.mrm import GovernanceError

RUN = uuid.uuid4()
FUTURE = (dt.date.today() + dt.timedelta(days=30)).isoformat()

@pytest.fixture(scope="module")
def res(conn):
    """The slice of run results the roadmap reads, built from the loaded test data instead of a stale file."""
    from meridian import scf, fraud, scf_late, atm, cit, merchant, ledger
    conn.execute("DELETE FROM ctrl.reason_code")            # models are deterministic: re-running regenerates identical rows
    controls.run_all(conn, RUN); conn.commit()
    r = {"scf": scf.kpis(conn), "scf_late": scf_late.run(conn), "fraud": fraud.run(conn), "atm": atm.run(conn)}
    r["cit"] = cit.plan(conn); r["merchant"] = merchant.clock_stolen(conn); r["settlement_true"] = ledger.settlement_status(conn); r["recovery"] = ledger.recovery_status(conn)
    r["reconciliation"] = [{"status": "CONFIRMED"}, {"status": "CONTRADICTED"}, {"status": "NOT_VERIFIABLE"}]
    r["model_cards"] = {m: {"target": "t", "validation": "v", "version": f"{m}-v1"} for m in mrm.ARTEFACTS}
    return r

@pytest.fixture()
def rm(sp, tmp_path, res):
    sp.execute("TRUNCATE ctrl.dependency, ctrl.model_version, ctrl.model_change_event")
    led = tmp_path / "rm.jsonl"
    roadmap.seed(sp, led)
    return sp, led

def get(o, kind, key, val):
    return [x for x in o[kind] if x[key] == val][0]

def crit(o, cid): return [x for p in o["phases"] for x in p["criteria"] if x["id"] == cid][0]

# ------------------------------------------------------------------ dependency register
def test_every_dependency_has_an_owner_a_proposed_day_and_a_basis():
    assert len(roadmap.DEPENDENCIES) == 19 and len({d[0] for d in roadmap.DEPENDENCIES}) == 19
    assert all(d[3] and 1 <= d[4] <= 90 and d[5] and d[6] for d in roadmap.DEPENDENCIES)

def test_contract_only_feeds_are_registered_as_dependencies(rm):
    c, _ = rm
    feeds = {d["source_table"] for d in roadmap.dependencies(c) if d["kind"] == "FEED"}
    assert feeds == {r["table"] for r in controls.CONTRACTS if r["status"] == "CONTRACT_ONLY" and r["table"] not in ("merch.shipment_event",)}

def test_nothing_is_dated_until_an_owner_dates_it(rm):
    deps = roadmap.dependencies(rm[0])
    assert all(d["due_date"] is None for d in deps) and all(d["undated"] for d in deps if d["status"] in ("OPEN", "AWAITING_FEED"))

def test_a_feed_is_delivered_by_data_not_by_declaration(rm):
    c, led = rm
    assert get({"d": roadmap.dependencies(c)}, "d", "dep_id", "DEP-04")["status"] == "AWAITING_FEED"
    with pytest.raises(GovernanceError) as e: roadmap.close(c, "DEP-04", "Ops lead", "We have agreed the feed is basically here now.", led)
    assert e.value.code == "FEED_CLOSES_ON_DATA"
    c.execute("INSERT INTO raw.atm_balance(atm_id,balance_date,closing_balance,loaded_amount) VALUES ('ATM-X','2030-01-01',100,0)")
    d = get({"d": roadmap.dependencies(c)}, "d", "dep_id", "DEP-04")
    assert d["status"] == "DELIVERED" and not d["undated"]

def test_setting_a_date_needs_a_named_owner_a_real_date_and_a_note(rm):
    c, led = rm
    for kw, code in ((dict(due_date="soon", actor="Treasury lead", note="Committed in steering call"), "BAD_DATE"),
                     (dict(due_date="2020-01-01", actor="Treasury lead", note="Committed in steering call"), "DATE_IN_PAST"),
                     (dict(due_date=FUTURE, actor="", note="Committed in steering call"), "ACTOR_AND_NOTE_REQUIRED"),
                     (dict(due_date=FUTURE, actor="Treasury lead", note="ok"), "ACTOR_AND_NOTE_REQUIRED")):
        with pytest.raises(GovernanceError) as e: roadmap.set_due(c, "DEP-01", ledger=led, **kw)
        assert e.value.code == code
    with pytest.raises(GovernanceError) as e: roadmap.set_due(c, "DEP-99", FUTURE, "x", "Committed in steering call", led)
    assert e.value.code == "UNKNOWN_DEPENDENCY"
    assert not led.exists()                       # nothing rejected reaches the ledger
    roadmap.set_due(c, "DEP-01", FUTURE, "Treasury lead", "Committed in steering call", led)
    d = get({"d": roadmap.dependencies(c)}, "d", "dep_id", "DEP-01")
    assert d["due_date"] == FUTURE and d["due_set_by"] == "Treasury lead" and not d["undated"]
    assert c.execute("SELECT count(*) FROM ctrl.audit_event WHERE domain='ROADMAP' AND ref='DEP-01'").fetchone()[0] == 1

def test_closing_a_non_feed_needs_evidence_and_cannot_be_repeated(rm):
    c, led = rm
    with pytest.raises(GovernanceError) as e: roadmap.close(c, "DEP-12", "CFO", "agreed", led)
    assert e.value.code == "EVIDENCE_REQUIRED"
    roadmap.close(c, "DEP-12", "CFO", "KPI definitions signed in the 2027-01 steering minutes.", led)
    assert get({"d": roadmap.dependencies(c)}, "d", "dep_id", "DEP-12")["status"] == "CLOSED"
    with pytest.raises(GovernanceError) as e: roadmap.close(c, "DEP-12", "CFO", "KPI definitions signed in the 2027-01 steering minutes.", led)
    assert e.value.code == "ALREADY_CLOSED"

def test_owner_decisions_survive_a_rebuild_via_the_ledger(rm):
    c, led = rm
    roadmap.set_due(c, "DEP-02", FUTURE, "Fraud Ops lead", "Committed in steering call", led)
    roadmap.close(c, "DEP-12", "CFO", "KPI definitions signed in the 2027-01 steering minutes.", led)
    c.execute("TRUNCATE ctrl.dependency")
    assert roadmap.seed(c, led) == 2
    deps = {d["dep_id"]: d for d in roadmap.dependencies(c)}
    assert deps["DEP-02"]["due_date"] == FUTURE and deps["DEP-12"]["status"] == "CLOSED"

# ------------------------------------------------------------------ criteria never overclaim
def test_human_gates_are_never_met_by_the_system(rm, res):
    o = roadmap.overview(rm[0], res)
    for cid in ("1.1", "3.3", "3.4", "4.4"):
        assert crit(o, cid)["state"] == "HUMAN_ONLY", cid
    assert crit(o, "1.2")["state"] == "EVIDENCE_READY" and crit(o, "2.3")["state"] == "EVIDENCE_READY"
    assert get(o, "checklist", "n", 10)["state"] == "HUMAN_ONLY"

def test_a_human_criterion_is_met_only_after_the_owner_closes_the_dependency(rm, res):
    c, led = rm
    roadmap.close(c, "DEP-18", "CFO", "UAT completed 12 users, signed 2027-03-02 (ref UAT-7).", led)
    assert crit(roadmap.overview(c, res), "3.3")["state"] == "MET"

def test_proven_criteria_are_met_and_blocked_ones_say_why(rm, res):
    o = roadmap.overview(rm[0], res)
    assert crit(o, "2.1")["state"] == "MET" and crit(o, "2.4")["state"] == "MET" and crit(o, "3.2")["state"] == "MET"
    assert crit(o, "2.2")["state"] == "BLOCKED_ON_FEED" and "bank receipts" in crit(o, "2.2")["evidence"]
    assert crit(o, "4.1")["state"] == "NOT_MET" and "no model is registered" in crit(o, "4.1")["evidence"]
    rm[0].execute("INSERT INTO ctrl.model_version(model_id,artefact_sha256,version,developer,status) SELECT m,'s-'||m,'v1','Senior FDE','IN_VALIDATION' FROM unnest(%s::text[]) m", (list(mrm.ARTEFACTS),))
    x = crit(roadmap.overview(rm[0], res), "4.1")
    assert x["state"] == "NOT_MET" and "0 of 3" in x["evidence"]

def test_a_duplicate_among_eligible_invoices_breaks_criterion_2_1(rm, res):
    c, _ = rm
    c.execute("UPDATE ctrl.funding_decision SET decision='ELIGIBLE' WHERE invoice_row_id=(SELECT invoice_row_id FROM ctrl.funding_decision WHERE decision='BLOCK_DUPLICATE_COLLATERAL' LIMIT 1)")
    x = crit(roadmap.overview(c, res), "2.1")
    assert x["state"] == "NOT_MET" and "1 duplicate fingerprints among ELIGIBLE" in x["evidence"]

def test_a_critical_lineage_failure_breaks_criterion_2_4(rm, res):
    c, _ = rm
    c.execute("INSERT INTO ctrl.control_result(area,subject,check_name,status,severity) VALUES ('LINEAGE','fraud_lgbm','no_post_event_feature','FAIL','CRITICAL')")
    assert crit(roadmap.overview(c, res), "2.4")["state"] == "NOT_MET"

def test_approving_every_model_meets_4_1(rm, res):
    c, _ = rm
    c.execute("INSERT INTO ctrl.model_version(model_id,artefact_sha256,version,developer,status) SELECT m,'sha-'||m,'v1','Senior FDE','APPROVED' FROM unnest(%s::text[]) m", (list(mrm.ARTEFACTS),))
    assert crit(roadmap.overview(c, res), "4.1")["state"] == "MET"

# ------------------------------------------------------------------ pilot gate and decisions
def test_the_pilot_gate_is_not_ready_until_blockers_clear_and_names_them(rm, res):
    c, led = rm
    g = roadmap.overview(c, res)["gate"]
    assert g["verdict"] == "NOT_READY" and any("delivery date" in b for b in g["blockers"]) and any(b.startswith("2.2") for b in g["blockers"]) and any(b.startswith("4.1") for b in g["blockers"])
    assert g["signatures_outstanding"] >= 1

def test_even_with_no_blockers_the_gate_waits_for_signatures(rm, res):
    c, led = rm
    for d in roadmap.DEPENDENCIES:
        if d[2] != "FEED":                                   # feeds are delivered by data, below
            roadmap.close(c, d[0], "Owner", "Closed with evidence reference in the programme minutes.", led)
    c.execute("INSERT INTO raw.atm_balance(atm_id,balance_date,closing_balance,loaded_amount) VALUES ('ATM-X','2030-01-01',100,0)")
    c.execute("INSERT INTO ctrl.cash_receipt(invoice_number,vendor_id,cash_received_date,amount_received,source) VALUES ('I','V','2030-01-01',1,'t')")
    c.execute("INSERT INTO ctrl.model_version(model_id,artefact_sha256,version,developer,status) SELECT m,'sha-'||m,'v1','Senior FDE','APPROVED' FROM unnest(%s::text[]) m", (list(mrm.ARTEFACTS),))
    res2 = {**res, "settlement_true": {"status": "LOADED", "receipts_loaded": 1}}
    g = roadmap.overview(c, res2)["gate"]
    assert not [b for b in g["blockers"] if b.startswith(("2.2", "4.1"))]
    assert g["verdict"] in ("READY_PENDING_SIGNATURES", "NOT_READY")      # never READY while any criterion still needs a person or is partial

def test_the_eight_decisions_carry_evidence_and_their_conditions(rm, res):
    ds = roadmap.overview(rm[0], res)["decisions"]
    assert [d["n"] for d in ds] == list(range(1, 9)) and all(d["evidence"] and d["conditions"] for d in ds)
    atm = ds[5]
    assert "Stockouts rise" in " ".join(atm["conditions"]) and atm["recommendation"] == "APPROVE WITH CONDITIONS"
    assert "AUC 1.000" in " ".join(ds[4]["conditions"]) and ds[4]["recommendation"] == "APPROVE DEVELOPMENT, NOT DEPLOYMENT"
    assert ds[7]["recommendation"] == "APPROVE, GATED"

def test_the_steering_pack_states_what_it_does_not_prove(rm, res):
    c, _ = rm
    md = roadmap.steering_markdown(roadmap.overview(c, res), res)
    for must in ("Pilot gate: NOT READY", "Decisions requested", "Dependency register", "What this pack does not prove", "No sign-off has been recorded", "not set"):
        assert must in md
    assert "| 8 |" in md and "DEP-19" in md
