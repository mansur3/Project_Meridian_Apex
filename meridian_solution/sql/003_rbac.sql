-- E5.4 least-privilege roles. NOLOGIN roles; applications SET ROLE after authenticating the user.
DO $$ DECLARE r text; BEGIN
  FOREACH r IN ARRAY ARRAY['m_cfo','m_underwriter','m_fraud_analyst','m_merchant_ops','m_atm_planner','m_mrm','m_data_eng'] LOOP
    EXECUTE format('DROP OWNED BY %I', r) ; EXECUTE format('DROP ROLE %I', r);
  END LOOP;
EXCEPTION WHEN undefined_object THEN NULL; END $$;
CREATE ROLE m_cfo NOLOGIN; CREATE ROLE m_underwriter NOLOGIN; CREATE ROLE m_fraud_analyst NOLOGIN; CREATE ROLE m_merchant_ops NOLOGIN;
CREATE ROLE m_atm_planner NOLOGIN; CREATE ROLE m_mrm NOLOGIN; CREATE ROLE m_data_eng NOLOGIN;

-- customer identifiers are pseudonymised for anyone who does not need them
CREATE VIEW ctrl.fraud_score_masked AS
SELECT s.transaction_id, left(encode(sha256(convert_to(e.customer_id,'UTF8')),'hex'),10) AS customer_pseudonym,
       e.channel, e.transaction_amount, s.score, s.action, s.model_version
FROM ctrl.fraud_score s JOIN raw.card_events e USING (transaction_id);

GRANT USAGE ON SCHEMA mart, ctrl, merch, raw TO m_cfo, m_underwriter, m_fraud_analyst, m_merchant_ops, m_atm_planner, m_mrm, m_data_eng;
-- CFO: KPIs only (mart) + reconciliation + decision log
GRANT SELECT ON ALL TABLES IN SCHEMA mart TO m_cfo;
GRANT SELECT ON ctrl.reconciliation, ctrl.decision_log, ctrl.model_run TO m_cfo;
-- Underwriter: SCF decisions, HITL
GRANT SELECT ON ctrl.funding_decision, ctrl.scf_late_score, ctrl.external_registry_check, mart.adverse_action, mart.invoice_settlement, mart.duplicate_exposure TO m_underwriter;
GRANT SELECT ON ctrl.reason_code TO m_underwriter;
GRANT SELECT, UPDATE ON ctrl.hitl_queue TO m_underwriter;
-- Fraud analyst: masked scores + reasons, never raw customer ids
GRANT SELECT ON ctrl.fraud_score_masked, ctrl.reason_code, mart.fraud_net_savings TO m_fraud_analyst;
-- Merchant ops / ATM planner: own domains
GRANT SELECT ON ALL TABLES IN SCHEMA merch TO m_merchant_ops; GRANT INSERT, UPDATE ON merch.activation_event, merch.terminal_shipment TO m_merchant_ops;
GRANT SELECT ON ctrl.atm_forecast, ctrl.cit_cluster, ctrl.dispatch_plan, ctrl.dispatch_route, raw.atm_balance TO m_atm_planner;
-- MRM: read-only across control + monitoring, no raw PII-bearing data
GRANT SELECT ON ctrl.model_run, ctrl.monitor_result, ctrl.dq_result, ctrl.decision_log, ctrl.reconciliation, ctrl.reason_code TO m_mrm;
-- Data engineering: load raw, no decisions
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA raw TO m_data_eng;
GRANT SELECT, INSERT ON ctrl.cash_receipt, ctrl.fraud_recovery TO m_data_eng;
GRANT USAGE ON ALL SEQUENCES IN SCHEMA raw, ctrl TO m_data_eng;

-- Audit trail: read-only for the roles that must evidence decisions. Nobody but the pipeline owner can write.
GRANT SELECT ON ctrl.audit_event, ctrl.scf_submission TO m_underwriter, m_cfo, m_mrm;

GRANT SELECT ON ctrl.fraud_decision, ctrl.fraud_label, mart.fraud_live_economics TO m_fraud_analyst, m_cfo, m_mrm;
GRANT SELECT ON mart.fraud_retrain_set TO m_mrm;
GRANT INSERT ON ctrl.fraud_label TO m_fraud_analyst;

GRANT INSERT, UPDATE ON merch.merchant_account, merch.shipment_event, merch.transaction_event, merch.cancellation TO m_merchant_ops;
GRANT SELECT ON ctrl.audit_event TO m_merchant_ops;
GRANT USAGE ON SEQUENCE merch.mid_seq, merch.shipment_event_event_id_seq TO m_merchant_ops;

GRANT SELECT ON ctrl.dispatch_execution, ctrl.dispatch_route_actual, ctrl.stockout_event, mart.atm_outcomes TO m_atm_planner, m_cfo, m_mrm;
GRANT INSERT, UPDATE ON ctrl.dispatch_execution, ctrl.dispatch_route_actual, ctrl.stockout_event, raw.atm_balance TO m_data_eng;
GRANT USAGE ON SEQUENCE ctrl.stockout_event_event_id_seq TO m_data_eng;
GRANT SELECT ON ctrl.audit_event TO m_atm_planner;

-- Pipeline 5: governance tables. MRM and CFO read the control plane; only the pipeline owner writes it.
GRANT SELECT ON ctrl.control_result, ctrl.pii_classification, ctrl.model_version, ctrl.model_change_event, ctrl.incident TO m_mrm, m_cfo;
GRANT SELECT ON ctrl.dependency TO m_cfo, m_mrm;

GRANT SELECT ON ctrl.alert, ctrl.scheduler_run TO m_mrm, m_cfo;
