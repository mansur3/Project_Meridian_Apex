"""End-to-end: reset -> schema -> load -> funding gate -> DQ -> KPIs -> models(+SHAP) -> dispatch -> registry -> extraction ->
merchant -> reconciliation -> monitoring -> model cards -> HITL seeding -> decision log -> results JSON."""
import json, datetime as dt, uuid
from . import assumptions, evidence, db, load, dq, scf, scf_late, fraud, atm, cit, registry, extraction, merchant, ledger, recon, monitor, modelcards, controls, mrm, incidents, roadmap

def seed_hitl(conn):
    conn.execute("DELETE FROM ctrl.hitl_queue WHERE kind IN ('DUPLICATE_COLLATERAL','SCF_HIGH_RISK')")
    conn.execute("""INSERT INTO ctrl.hitl_queue(kind,ref,priority,evidence)
      SELECT 'DUPLICATE_COLLATERAL', d.invoice_row_id::text, 'HIGH', jsonb_build_object('invoice_number',i.invoice_number,'vendor_id',i.vendor_id,'amount',i.total_amount,
        'currency',i.currency,'original_invoice_row_id',d.original_invoice_row_id,'original_order_item_id',o.order_item_id,'duplicate_order_item_id',i.order_item_id,'reason_code','AA-01')
      FROM ctrl.funding_decision d JOIN raw.ar_invoices i USING(invoice_row_id) JOIN raw.ar_invoices o ON o.invoice_row_id=d.original_invoice_row_id
      WHERE d.decision='BLOCK_DUPLICATE_COLLATERAL' ORDER BY i.total_amount DESC LIMIT 25""")
    conn.execute("""INSERT INTO ctrl.hitl_queue(kind,ref,priority,evidence)
      SELECT 'SCF_HIGH_RISK', s.invoice_row_id::text, 'NORMAL', jsonb_build_object('invoice_number',i.invoice_number,'amount',i.total_amount,'currency',i.currency,
        'late_probability',round(s.late_probability::numeric,3),
        'reasons',(SELECT jsonb_agg(jsonb_build_object('code',r.reason_code,'text',r.reason_text) ORDER BY r.rank) FROM ctrl.reason_code r
                   WHERE r.decision_ref=s.invoice_row_id::text AND r.domain='SCF_LATE_DELIVERY'))
      FROM ctrl.scf_late_score s JOIN raw.ar_invoices i USING(invoice_row_id) WHERE s.tier='HIGH' ORDER BY i.total_amount DESC LIMIT 15""")

def main():
    db.refuse_unconfirmed_reset("rebuild the database")
    srv = db.server()
    with db.connect(srv) as conn:
        for f in ("000_reset.sql", "001_schema.sql", "002_extensions.sql"):
            db.run_sql_file(conn, f)
        assumptions.seed(conn); A = assumptions.apply(conn)
        counts = load.load_all(conn)
        conn.execute("SELECT ctrl.run_funding_gate()")
        run_id, dq_res = dq.run_dq(conn)
        res = {"counts": counts, "scf": scf.kpis(conn), "scf_overdue": scf.risk_model(conn), "scf_late": scf_late.run(conn),
               "fraud": fraud.run(conn), "atm": atm.run(conn)}
        res["cit"] = cit.plan(conn)
        res["registry"] = registry.run_checks(conn, registry.build_sandbox(conn))
        res["extraction"] = extraction.golden_eval(conn)
        res["merchant_seed"] = merchant.seed_from_erp(conn); res["merchant"] = merchant.clock_stolen(conn)
        res["settlement_true"] = ledger.settlement_status(conn); res["recovery"] = ledger.recovery_status(conn)
        res["monitor"] = monitor.run(conn, run_id, res["atm"])
        res["reconciliation"] = recon.run(conn, res)
        res["model_cards"] = modelcards.build(res, res["monitor"])
        seed_hitl(conn)
        for d in evidence.decisions(evidence.facts(conn, res), A):
            conn.execute("INSERT INTO ctrl.decision_log VALUES (%s,%s,'Senior FDE',%s,%s,%s,%s,'CFO / MRM',NULL)", (d[0], dt.date.today(), d[2], d[3], d[1] + " -> " + d[4], d[5]))
        for name in ("scf_overdue", "scf_late", "fraud", "atm"):
            for k, v in res[name].items():
                if isinstance(v, (int, float)) and not isinstance(v, bool):
                    conn.execute("INSERT INTO ctrl.model_run(run_id,model_name,metric,value) VALUES (%s,%s,%s,%s)", (run_id, name, k, v))
        db.run_sql_file(conn, "003_rbac.sql")
        res["mrm"] = mrm.register(conn, res["model_cards"])
        res["controls"] = controls.run_all(conn)
        res["incidents_opened"] = incidents.open_from_monitor(conn)
        res["roadmap_decisions_replayed"] = roadmap.seed(conn)
        res["roadmap"] = roadmap.overview(conn, res)
        conn.commit()
    res["dq"] = [list(r) for r in dq_res]
    (db.ROOT / "reports").mkdir(exist_ok=True)
    (db.ROOT / "reports" / "run_results.json").write_text(json.dumps(res, indent=2, default=str))
    short = {k: res[k] for k in ("scf_late", "fraud", "extraction", "registry", "merchant", "settlement_true", "recovery")}
    short["cit"] = {k: v for k, v in res["cit"].items() if k not in ("routes", "atm_points")}
    short["atm"] = {k: res["atm"][k] for k in ("legacy", "model")}
    (db.ROOT / "docs").mkdir(exist_ok=True)
    (db.ROOT / "docs" / "steering_pack.md").write_text(roadmap.steering_markdown(res["roadmap"], res), encoding="utf-8")
    short["pilot_gate"] = {"verdict": res["roadmap"]["gate"]["verdict"], "blockers": len(res["roadmap"]["gate"]["blockers"]), "signatures": res["roadmap"]["gate"]["signatures_outstanding"], **res["roadmap"]["dependency_summary"]}
    short["controls"] = controls.summary(res["controls"]); short["incidents_opened"] = res["incidents_opened"]
    short["mrm"] = {k: {"replayed": v["replayed"]} for k, v in res["mrm"].items()}
    short["monitor_status"] = {s: sum(m["status"] == s for m in res["monitor"]) for s in ("OK", "WARN", "ESCALATE")}
    print(json.dumps(short, indent=1, default=str))

if __name__ == "__main__":
    main()
