"""Blueprint section 6: governance and operational control plane. Every control is shown to FAIL when it should, not just to pass on clean data."""
import json, uuid, joblib, pytest
from meridian import assumptions, controls, fraud, fraud_flow, incidents, mrm, registry, scf_flow, scf_late, atm

RUN = uuid.uuid4()

def res(rows, area=None, subject=None, check=None):
    return [r for r in rows if (area is None or r["area"] == area) and (subject is None or r["subject"] == subject) and (check is None or r["check"] == check or r["check"].startswith(check))]

@pytest.fixture(scope="module")
def clean(conn):
    """Controls run once against the loaded data. Committed so gate tests can read them."""
    rows = controls.run_all(conn, RUN)
    conn.commit()
    return rows

@pytest.fixture()
def gov(sp, tmp_path):
    """Registry on throwaway artefact files, ledger and archive: tests never touch the real models/ or governance/ directories."""
    models = tmp_path / "models"; models.mkdir()
    for m, f in mrm.ARTEFACTS.items():
        (models / f).write_bytes(f"v1-{m}".encode())
    sp.execute("TRUNCATE ctrl.model_version, ctrl.model_change_event, ctrl.incident")
    g = dict(conn=sp, models=models, ledger=tmp_path / "led.jsonl", archive=tmp_path / "arch", cards={m: {"version": f"{m}-v1"} for m in mrm.ARTEFACTS})
    g["register"] = lambda: mrm.register(sp, g["cards"], g["models"], g["ledger"], g["archive"])
    g["decide"] = lambda m, to, actor="Dr Rao", role="MRM", note="Validated on the holdout window; findings reviewed and accepted.": mrm.decide(sp, m, to, actor, role, note, g["ledger"])
    g["register"]()
    return g

def code(excinfo): return excinfo.value.code

# ------------------------------------------------------------------ data contracts
def test_every_loaded_feed_meets_its_contract(clean):
    assert not [r for r in res(clean, "CONTRACT") if r["status"] == "FAIL"], [r for r in res(clean, "CONTRACT") if r["status"] == "FAIL"]
    assert len({r["subject"] for r in res(clean, "CONTRACT")}) == len(controls.CONTRACTS)

def test_feeds_without_data_wait_for_the_owner_instead_of_failing_or_passing(clean):
    waiting = {r["subject"] for r in res(clean, "CONTRACT") if r["status"] == "AWAITING_FEED"}
    assert {"raw.atm_balance", "ctrl.cash_receipt", "ctrl.fraud_recovery"} <= waiting

def test_contract_detects_a_dropped_column(sp):
    sp.execute("ALTER TABLE ctrl.cash_receipt DROP COLUMN source")
    r = res(controls.check_contracts(sp, RUN), "CONTRACT", "ctrl.cash_receipt", "schema_matches_contract")[0]
    assert r["status"] == "FAIL" and "source missing" in r["observed"]

def test_contract_detects_a_type_change(sp):
    sp.execute("ALTER TABLE ctrl.fraud_recovery ALTER COLUMN source TYPE integer USING NULL")
    r = res(controls.check_contracts(sp, RUN), "CONTRACT", "ctrl.fraud_recovery", "schema_matches_contract")[0]
    assert r["status"] == "FAIL" and "source" in r["observed"]

def test_contract_detects_a_value_rule_violation(sp):
    sp.execute("INSERT INTO raw.atm_logs(atm_id,log_date,withdrawal_amount) VALUES ('ATM-NEG','2030-01-01',-5)")
    rows = controls.check_contracts(sp, RUN)
    assert res(rows, "CONTRACT", "raw.atm_logs", "withdrawal_not_negative")[0]["status"] == "FAIL"

def test_a_delivered_contract_only_feed_is_then_validated(sp):
    sp.execute("INSERT INTO raw.atm_balance(atm_id,balance_date,closing_balance,loaded_amount) VALUES ('ATM-X','2030-01-01',-10,0)")
    rows = res(controls.check_contracts(sp, RUN), "CONTRACT", "raw.atm_balance")
    assert not [r for r in rows if r["status"] == "AWAITING_FEED"]
    assert [r for r in rows if r["check"] == "balance_not_negative"][0]["status"] == "FAIL"

# ------------------------------------------------------------------ PII
def test_every_column_is_classified_and_no_direct_identifier_exists(clean):
    assert res(clean, "PII", check="every_column_classified")[0]["status"] == "PASS"
    assert res(clean, "PII", check="no_direct_identifier_columns")[0]["status"] == "PASS"

def test_customer_ids_are_pseudonymous_and_amounts_are_financial(conn, clean):
    cl = dict(((s, t, c), k) for s, t, c, k in conn.execute("SELECT schema_name, table_name, column_name, classification FROM ctrl.pii_classification").fetchall())
    assert cl[("raw", "card_events", "customer_id")] == "PSEUDONYMOUS_ID"
    assert cl[("raw", "card_events", "transaction_amount")] == "SENSITIVE_FINANCIAL"
    assert cl[("merch", "shipment_event", "note")] == "FREE_TEXT_RISK"

def test_an_unclassified_column_fails_the_control(sp):
    sp.execute("ALTER TABLE raw.atm_logs ADD COLUMN mystery_col text")
    r = res(controls.check_pii(sp, RUN), "PII", check="every_column_classified")[0]
    assert r["status"] == "FAIL" and "raw.atm_logs.mystery_col" in r["observed"]

def test_a_direct_identifier_column_is_caught(sp):
    sp.execute("ALTER TABLE raw.card_events ADD COLUMN cardholder_email text")
    r = res(controls.check_pii(sp, RUN), "PII", check="no_direct_identifier_columns")[0]
    assert r["status"] == "FAIL" and "cardholder_email" in r["observed"]

def test_a_grant_that_exposes_pseudonymous_ids_is_caught(sp):
    sp.execute("GRANT SELECT ON raw.card_events TO m_cfo")
    r = res(controls.check_pii(sp, RUN), "PII", check="pseudonymous_ids_unreadable_outside_data_eng")[0]
    assert r["status"] == "FAIL" and "m_cfo can read raw.card_events" in r["observed"]

def test_a_masked_view_that_leaks_the_identifier_is_caught(sp):
    sp.execute("DROP VIEW ctrl.fraud_score_masked")
    sp.execute("CREATE VIEW ctrl.fraud_score_masked AS SELECT s.transaction_id, e.customer_id, e.channel FROM ctrl.fraud_score s JOIN raw.card_events e USING (transaction_id)")
    r = res(controls.check_pii(sp, RUN), "PII", check="masked_view_exposes_no_raw_identifier")[0]
    assert r["status"] == "FAIL" and "customer_id" in r["observed"]

# ------------------------------------------------------------------ lineage, point-in-time, leakage
def test_no_model_uses_a_forbidden_feature(clean):
    rows = res(clean, "LINEAGE", check="no_post_event_feature")
    assert {r["subject"] for r in rows} == {"fraud_lgbm", "scf_late", "atm_q85"} and all(r["status"] == "PASS" for r in rows)

def test_atm_features_are_point_in_time(clean):
    assert res(clean, "LINEAGE", "atm_q85", "point_in_time_future_perturbation")[0]["status"] == "PASS"

def test_the_point_in_time_test_catches_a_leaky_feature(sp, monkeypatch):
    real = atm.features
    def leaky(df):          # roll7 deliberately includes the current day: a look-ahead
        out = real(df); out = out.sort_values(["atm_id", "log_date"]).copy()
        out["roll7"] = out.groupby("atm_id").withdrawal_amount.transform(lambda s: s.rolling(7, min_periods=4).mean())
        return out
    monkeypatch.setattr(atm, "features", leaky)
    r = res(controls.check_lineage(sp, RUN), "LINEAGE", "atm_q85", "point_in_time_future_perturbation")[0]
    assert r["status"] == "FAIL" and r["severity"] == "CRITICAL"

def test_a_post_event_feature_is_caught(sp, monkeypatch):
    monkeypatch.setitem(controls.LINEAGE_MODELS, "scf_late", ({"total_amount", "days_ship_real"}, set(scf_late.FORBIDDEN)))
    r = res(controls.check_lineage(sp, RUN), "LINEAGE", "scf_late", "no_post_event_feature")[0]
    assert r["status"] == "FAIL" and "days_ship_real" in r["observed"]

def test_a_near_perfect_single_feature_is_reported_as_a_finding(clean):
    f = res(clean, "LINEAGE", "fraud_lgbm", "single_feature_auc:amt_ratio")[0]
    assert f["status"] == "FAIL" and f["severity"] == "HIGH"        # synthetic extract: separable by amt_ratio (also stated in the model card)

# ------------------------------------------------------------------ GenAI boundary
def test_decision_code_has_no_llm_or_network_client(clean):
    assert res(clean, "GENAI_BOUNDARY", check="no_llm_or_network_client")[0]["status"] == "PASS"
    assert res(clean, "GENAI_BOUNDARY", check="extraction_never_feeds_a_scoring_module")[0]["status"] == "PASS"
    assert res(clean, "GENAI_BOUNDARY", check="extraction_is_confidence_gated_to_hitl")[0]["status"] == "PASS"

def test_boundary_check_catches_an_llm_import_and_an_ungated_intake(sp, tmp_path, monkeypatch):
    (tmp_path / "fraud.py").write_text("import anthropic\n"); (tmp_path / "scf_late.py").write_text("from . import extraction\n"); (tmp_path / "scf_flow.py").write_text("x = 1\n")
    monkeypatch.setattr(controls, "SRC", tmp_path)
    rows = controls.check_genai_boundary(sp, RUN)
    assert res(rows, check="no_llm_or_network_client")[0]["status"] == "FAIL" and "fraud: anthropic" in res(rows, check="no_llm_or_network_client")[0]["observed"]
    assert res(rows, check="extraction_never_feeds_a_scoring_module")[0]["status"] == "FAIL"
    assert res(rows, check="extraction_is_confidence_gated_to_hitl")[0]["status"] == "FAIL"

def test_audit_tables_refuse_updates(clean):
    assert [r["status"] for r in res(clean, "AUDIT")] == ["PASS", "PASS"]

# ------------------------------------------------------------------ MRM lifecycle and change control
def test_new_artefact_starts_in_validation_and_runs_shadow(gov):
    c = gov["conn"]
    assert {m: mrm.current(c, m)["status"] for m in mrm.ARTEFACTS} == {m: "IN_VALIDATION" for m in mrm.ARTEFACTS}
    assert mrm.mode(c, "scf_late") == "SHADOW"

def test_only_mrm_can_approve_and_never_the_developer(gov):
    with pytest.raises(mrm.GovernanceError) as e: gov["decide"]("scf_late", "APPROVED", role="DEVELOPER")
    assert code(e) == "ROLE_NOT_PERMITTED"
    with pytest.raises(mrm.GovernanceError) as e: gov["decide"]("scf_late", "APPROVED", actor="Senior FDE")
    assert code(e) == "SEGREGATION_OF_DUTIES"
    assert mrm.current(gov["conn"], "scf_late")["status"] == "IN_VALIDATION"

def test_a_decision_needs_a_real_note_and_a_legal_transition(gov):
    with pytest.raises(mrm.GovernanceError) as e: gov["decide"]("scf_late", "APPROVED", note="ok")
    assert code(e) == "NOTE_REQUIRED"
    gov["decide"]("scf_late", "APPROVED")
    with pytest.raises(mrm.GovernanceError) as e: gov["decide"]("scf_late", "APPROVED")
    assert code(e) == "ILLEGAL_TRANSITION"
    with pytest.raises(mrm.GovernanceError) as e: gov["decide"]("nope", "APPROVED")
    assert code(e) == "UNKNOWN_MODEL"

def test_approval_makes_a_model_live_and_is_logged_in_the_ledger_and_audit(gov, clean):
    out = gov["decide"]("scf_late", "APPROVED")
    assert out["to"] == "APPROVED" and mrm.mode(gov["conn"], "scf_late") == "LIVE"
    led = [json.loads(l) for l in gov["ledger"].read_text().splitlines()]
    assert led[-1]["model_id"] == "scf_late" and led[-1]["actor"] == "Dr Rao" and len(led[-1]["sha"]) == 64
    assert gov["conn"].execute("SELECT count(*) FROM ctrl.audit_event WHERE domain='GOVERNANCE' AND ref='scf_late' AND step='MRM_DECISION'").fetchone()[0] == 1

def test_a_critical_lineage_failure_blocks_approval_but_a_finding_does_not(gov, clean):
    c = gov["conn"]
    assert mrm.gate_report(c, "fraud_lgbm")["can_approve"]                      # amt_ratio is a HIGH finding: shown, not blocking
    assert mrm.gate_report(c, "fraud_lgbm")["open_findings"]
    c.execute("INSERT INTO ctrl.control_result(area,subject,check_name,status,severity) VALUES ('LINEAGE','atm_q85','no_post_event_feature','FAIL','CRITICAL')")
    with pytest.raises(mrm.GovernanceError) as e: gov["decide"]("atm_q85", "APPROVED")
    assert code(e) == "GATES_NOT_MET"

def test_an_open_incident_or_an_escalation_blocks_approval(gov, clean):
    c = gov["conn"]
    incidents.open_incident(c, "scf_late", "late_rate_shift_abs = 0.07", "HIGH", "MONITOR")
    with pytest.raises(mrm.GovernanceError) as e: gov["decide"]("scf_late", "APPROVED")
    assert code(e) == "GATES_NOT_MET"
    c.execute("INSERT INTO ctrl.monitor_result(run_id,model,metric,value,warn_at,escalate_at,status) VALUES (%s,'fraud','psi',0.4,0.1,0.25,'ESCALATE')", (RUN,))
    with pytest.raises(mrm.GovernanceError): gov["decide"]("fraud_lgbm", "APPROVED")

def test_restricted_shadow_and_resubmission_path(gov, clean):
    gov["decide"]("atm_q85", "RESTRICTED_SHADOW")
    assert mrm.mode(gov["conn"], "atm_q85") == "SHADOW"
    gov["decide"]("atm_q85", "IN_VALIDATION", role="MRM")
    gov["decide"]("atm_q85", "APPROVED")
    assert mrm.mode(gov["conn"], "atm_q85") == "LIVE"

def test_model_change_log_is_append_only(gov):
    with pytest.raises(Exception): gov["conn"].execute("UPDATE ctrl.model_change_event SET note='edited'")

def test_a_signoff_survives_a_rerun_only_for_the_same_artefact(gov, clean):
    c = gov["conn"]
    gov["decide"]("scf_late", "APPROVED")
    c.execute("TRUNCATE ctrl.model_version, ctrl.model_change_event")              # what a pipeline rebuild does
    r = gov["register"]()
    assert r["scf_late"]["replayed"] == 1 and mrm.current(c, "scf_late")["status"] == "APPROVED"
    assert r["fraud_lgbm"]["replayed"] == 0 and mrm.current(c, "fraud_lgbm")["status"] == "IN_VALIDATION"
    (gov["models"] / mrm.ARTEFACTS["scf_late"]).write_bytes(b"retrained weights")   # retrain: a different artefact
    c.execute("TRUNCATE ctrl.model_version, ctrl.model_change_event")
    r = gov["register"]()
    assert r["scf_late"]["replayed"] == 0 and mrm.current(c, "scf_late")["status"] == "IN_VALIDATION"
    assert "sign-off void" in c.execute("SELECT string_agg(note, ' | ') FROM ctrl.model_change_event WHERE model_id='scf_late'").fetchone()[0]

def test_rollback_restores_the_previously_approved_artefact_and_nothing_else(gov, clean):
    c = gov["conn"]; f = gov["models"] / mrm.ARTEFACTS["scf_late"]
    with pytest.raises(mrm.GovernanceError) as e: mrm.rollback(c, "scf_late", "Dr Rao", "MRM", "Restoring the last good model after drift.", ledger=gov["ledger"], models_dir=gov["models"], archive=gov["archive"])
    assert code(e) == "NO_ROLLBACK_TARGET"
    gov["decide"]("scf_late", "APPROVED")
    old_sha = mrm.current(c, "scf_late")["sha"]
    f.write_bytes(b"v2 weights"); c.execute("TRUNCATE ctrl.model_version, ctrl.model_change_event"); gov["register"]()
    assert mrm.current(c, "scf_late")["sha"] != old_sha
    with pytest.raises(mrm.GovernanceError) as e: mrm.rollback(c, "scf_late", "Ops", "OPS", "Restoring the last good model after drift.", ledger=gov["ledger"], models_dir=gov["models"], archive=gov["archive"])
    assert code(e) == "ROLE_NOT_PERMITTED"
    out = mrm.rollback(c, "scf_late", "Dr Rao", "MRM", "Restoring the last good model after drift.", ledger=gov["ledger"], models_dir=gov["models"], archive=gov["archive"])
    assert out["restored_sha"] == old_sha and f.read_bytes() == b"v1-scf_late"
    cur = mrm.current(c, "scf_late"); assert cur["sha"] == old_sha and cur["status"] == "APPROVED"
    with pytest.raises(mrm.GovernanceError) as e: mrm.rollback(c, "scf_late", "Dr Rao", "MRM", "Rolling back again for no reason at all.", ledger=gov["ledger"], models_dir=gov["models"], archive=gov["archive"])
    assert code(e) == "NO_ROLLBACK_TARGET"      # the pulled artefact is not a valid target, and there is nothing else signed

def test_rollback_refuses_a_tampered_archive(gov, clean):
    c = gov["conn"]
    gov["decide"]("scf_late", "APPROVED"); sha = mrm.current(c, "scf_late")["sha"]
    (gov["models"] / mrm.ARTEFACTS["scf_late"]).write_bytes(b"v2"); c.execute("TRUNCATE ctrl.model_version, ctrl.model_change_event"); gov["register"]()
    (gov["archive"] / f"scf_late-{sha[:12]}.joblib").write_bytes(b"tampered")
    with pytest.raises(mrm.GovernanceError) as e: mrm.rollback(c, "scf_late", "Dr Rao", "MRM", "Restoring the last good model after drift.", ledger=gov["ledger"], models_dir=gov["models"], archive=gov["archive"])
    assert code(e) == "ARCHIVE_CORRUPT" and (gov["models"] / mrm.ARTEFACTS["scf_late"]).read_bytes() == b"v2"

# ------------------------------------------------------------------ incidents, fallback, review
def test_escalation_opens_one_incident_and_proposes_but_does_not_activate_a_fallback(gov):
    c = gov["conn"]
    c.execute("INSERT INTO ctrl.monitor_result(run_id,model,metric,feature,value,warn_at,escalate_at,status) VALUES (%s,'fraud','psi','amt_ratio',0.4,0.1,0.25,'ESCALATE')", (RUN,))
    assert len(incidents.open_from_monitor(c)) == 1 and incidents.open_from_monitor(c) == []
    inc = incidents.listing(c)[0]
    assert inc["model_id"] == "fraud_lgbm" and inc["status"] == "OPEN" and inc["proposed_fallback"] == "RULES_REVIEW"
    assert incidents.active_fallback(c, "fraud_lgbm") is None

def test_fallback_and_closure_need_a_person_and_a_review(gov):
    c = gov["conn"]; iid = incidents.open_incident(c, "fraud_lgbm", "manual: scores look wrong", "HIGH", "MANUAL")["incident_id"]
    with pytest.raises(mrm.GovernanceError) as e: incidents.activate_fallback(c, iid, "", "x")
    assert code(e) == "ACTOR_AND_NOTE_REQUIRED"
    incidents.activate_fallback(c, iid, "Ops lead", "Scores diverge from analyst outcomes")
    assert incidents.active_fallback(c, "fraud_lgbm") == "RULES_REVIEW" and mrm.mode(c, "fraud_lgbm", "RULES_REVIEW") == "FALLBACK"
    with pytest.raises(mrm.GovernanceError) as e: incidents.activate_fallback(c, iid, "Ops lead", "again please")
    assert code(e) == "ILLEGAL_TRANSITION"
    with pytest.raises(mrm.GovernanceError) as e: incidents.resolve(c, iid, "Ops lead", "fixed", "")
    assert code(e) == "REVIEW_REQUIRED" and incidents.active_fallback(c, "fraud_lgbm")
    incidents.resolve(c, iid, "Ops lead", "Feature feed was duplicating amounts; impact limited to 40 minutes.", "Add a contract check on amount range")
    assert incidents.active_fallback(c, "fraud_lgbm") is None

def test_bad_incident_input_is_rejected(gov):
    for kw in (dict(model_id="nope", trigger="t"), dict(model_id="fraud_lgbm", trigger="t", severity="PANIC"), dict(model_id="fraud_lgbm", trigger=" ")):
        with pytest.raises(mrm.GovernanceError): incidents.open_incident(gov["conn"], **kw)

def test_fraud_flow_in_fallback_uses_rules_never_blocks_and_records_it(gov):
    c = gov["conn"]; b = joblib.load(fraud.BUNDLE); A = assumptions.load(c)
    iid = incidents.open_incident(c, "fraud_lgbm", "t: model degraded", "HIGH")["incident_id"]; incidents.activate_fallback(c, iid, "Ops lead", "Model degraded; use rules")
    base = dict(declines=0, chargebacks=0, hour=14, dow=2, merchant_category=b["cats"]["merchant_category"][0], channel="In-Store", browser=None)
    big = fraud_flow.authorize(c, b, dict(transaction_id="FB1", amount=900, avg_30d=100, **base), A)
    ok = fraud_flow.authorize(c, b, dict(transaction_id="FB2", amount=90, avg_30d=100, **base), A)
    assert big["mode"] == "FALLBACK" and big["action"] == "STEP_UP" and big["case_id"] and big["action"] != "HOLD"
    assert ok["action"] == "APPROVE"
    assert c.execute("SELECT model_version FROM ctrl.fraud_decision WHERE transaction_id='FB1'").fetchone()[0] == "rules-fallback"
    incidents.resolve(c, iid, "Ops lead", "Cause found and corrected in the feed.", "Add monitoring on input range")
    assert fraud_flow.authorize(c, b, dict(transaction_id="FB3", amount=90, avg_30d=100, **base), A)["mode"] == "MODEL"

def test_scf_in_fallback_sends_every_invoice_to_an_underwriter(gov):
    c = gov["conn"]
    c.execute("""INSERT INTO raw.erp_orders(order_item_id, order_id, shipping_mode, days_ship_sched, category_name, customer_segment, market, order_region, pay_type, order_status)
                 SELECT 900000002, order_id, shipping_mode, days_ship_sched, category_name, customer_segment, market, order_region, pay_type, order_status FROM raw.erp_orders LIMIT 1""")
    iid = incidents.open_incident(c, "scf_late", "t: tiering drifted", "HIGH")["incident_id"]; incidents.activate_fallback(c, iid, "Underwriting lead", "Tiering drifted; manual review")
    r = scf_flow.submit(c, joblib.load(scf_late.BUNDLE), registry.build_sandbox(c), {"fields": {"invoice_number": "INV-777000002", "vendor_id": "VEND-9001", "customer_id": "CUST-90001", "amount": "800.00", "currency": "USD"}, "order_item_id": 900000002}, assumptions.load(c))
    assert r["outcome"] == "HOLD_UNDERWRITER"
    assert {t["step"]: t["outcome"] for t in r["trace"]}["RISK_MODEL"] == "FALLBACK"

def test_policy_switch_alone_cannot_put_an_unapproved_model_in_the_funding_path(gov):
    c = gov["conn"]; A = {**assumptions.load(c), "scf_model_in_funding_path": 1}
    c.execute("""INSERT INTO raw.erp_orders(order_item_id, order_id, shipping_mode, days_ship_sched, category_name, customer_segment, market, order_region, pay_type, order_status)
                 SELECT 900000003, order_id, shipping_mode, days_ship_sched, category_name, customer_segment, market, order_region, pay_type, order_status FROM raw.erp_orders LIMIT 1""")
    r = scf_flow.submit(c, joblib.load(scf_late.BUNDLE), registry.build_sandbox(c), {"fields": {"invoice_number": "INV-777000003", "vendor_id": "VEND-9001", "customer_id": "CUST-90001", "amount": "800.00", "currency": "USD"}, "order_item_id": 900000003}, A)
    step = [t for t in r["trace"] if t["step"] == "RISK_MODEL"][0]
    assert step["outcome"] == "ADVISORY" and step["detail"]["in_funding_path"] is False and "not approved" in step["detail"]["note"]

# ------------------------------------------------------------------ scorecard
def test_scorecard_covers_the_eight_mandatory_controls_and_states_its_gaps(gov, clean):
    sc = controls.scorecard(gov["conn"])
    assert len(sc) == 8 and all(x["gap"] and x["evidence"] for x in sc)
    assert {x["state"] for x in sc} <= {"VERIFIED", "BUILT_AWAITING_INPUT", "PARTIAL", "NOT_IN_REPO"}
    mc = [x for x in sc if x["control"].startswith("Model cards")][0]
    assert mc["state"] == "BUILT_AWAITING_INPUT" and "0 of 3" in mc["gap"]
