-- Open-item extensions: reason codes, ledger/recovery feeds, registry, HITL, dispatch, monitoring, reconciliation.

-- E2.2 / ECOA: deterministic SHAP reason codes per decision
CREATE TABLE ctrl.reason_code (
  decision_ref text NOT NULL,          -- transaction_id or invoice_row_id
  domain text NOT NULL CHECK (domain IN ('FRAUD','SCF_LATE_DELIVERY')),
  rank smallint NOT NULL, feature text NOT NULL, feature_value text, shap_value double precision NOT NULL,
  reason_code text NOT NULL, reason_text text NOT NULL, model_version text NOT NULL,
  PRIMARY KEY (decision_ref, domain, rank)
);
CREATE TABLE ctrl.scf_late_score (
  invoice_row_id bigint PRIMARY KEY REFERENCES raw.ar_invoices(invoice_row_id),
  late_probability double precision NOT NULL, tier text NOT NULL CHECK (tier IN ('LOW','MEDIUM','HIGH')),
  policy_override text, model_version text NOT NULL
);

-- E1.5 bank cash ledger (Treasury feed). Until populated, true on-time settlement is NOT computable.
CREATE TABLE ctrl.cash_receipt (
  invoice_number text NOT NULL, vendor_id text NOT NULL, cash_received_date date NOT NULL, amount_received numeric(14,2) NOT NULL,
  source text NOT NULL, loaded_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (invoice_number, vendor_id, cash_received_date)
);
CREATE VIEW mart.settlement_true AS
SELECT i.invoice_row_id, i.invoice_number, i.due_date, r.cash_received_date,
       (r.cash_received_date - i.due_date) AS days_late, (r.cash_received_date <= i.due_date) AS on_time,
       (r.cash_received_date - i.invoice_date) AS dso_days, i.total_amount
FROM raw.ar_invoices i JOIN ctrl.funding_decision d USING (invoice_row_id)
JOIN ctrl.cash_receipt r ON r.invoice_number=i.invoice_number AND r.vendor_id=i.vendor_id
WHERE d.decision='ELIGIBLE';

-- E2.4 fraud recoveries / chargeback outcomes
CREATE TABLE ctrl.fraud_recovery (
  transaction_id text PRIMARY KEY REFERENCES raw.card_events(transaction_id), recovered_amount numeric(14,2) NOT NULL CHECK (recovered_amount >= 0),
  recovered_on date NOT NULL, source text NOT NULL, loaded_at timestamptz NOT NULL DEFAULT now()
);
CREATE VIEW mart.fraud_net_savings AS   -- policy 3.1: Net Savings = Recovered principal - alerts x review cost
SELECT count(*) FILTER (WHERE s.action<>'ALLOW') AS alerts,
       coalesce(sum(r.recovered_amount),0) AS recovered,
       coalesce(sum(r.recovered_amount),0) - (SELECT value FROM ctrl.assumption WHERE key='fraud_review_cost')*count(*) FILTER (WHERE s.action<>'ALLOW') AS net_savings,
       count(r.*) AS recoveries_loaded
FROM ctrl.fraud_score s LEFT JOIN ctrl.fraud_recovery r USING (transaction_id);

-- E1.6 cross-lender registry results
CREATE TABLE ctrl.external_registry_check (
  invoice_row_id bigint PRIMARY KEY REFERENCES raw.ar_invoices(invoice_row_id), fingerprint text NOT NULL,
  registry text NOT NULL, hit boolean NOT NULL, other_lender text, other_amount numeric(14,2), checked_at timestamptz NOT NULL DEFAULT now()
);

-- E1.7 bounded extraction + HITL
CREATE TABLE ctrl.hitl_queue (
  case_id bigserial PRIMARY KEY, kind text NOT NULL, ref text NOT NULL, priority text NOT NULL DEFAULT 'NORMAL',
  evidence jsonb NOT NULL, status text NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN','APPROVED','REJECTED')),
  created_at timestamptz NOT NULL DEFAULT now(), resolved_by text, resolved_at timestamptz, resolution_note text
);

-- E3: events for merchant activation
CREATE TABLE merch.alert (
  merchant_id text NOT NULL, kind text NOT NULL, detail text, raised_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY (merchant_id, kind)
);

-- E4.3 / E4.4
CREATE TABLE raw.atm_balance (            -- contract for the Vault/CIT balance + dispatch feed (not in the extract)
  atm_id text NOT NULL, balance_date date NOT NULL, closing_balance numeric(14,2) NOT NULL, loaded_amount numeric(14,2),
  source text NOT NULL DEFAULT 'REAL',     -- 'MOCK:<pack>' marks synthetic rows from meridian.mockpack; they never count as a delivered feed
  PRIMARY KEY (atm_id, balance_date)
);
CREATE TABLE ctrl.dispatch_plan (
  plan_date date NOT NULL, cluster_id int NOT NULL, stop_seq int NOT NULL, atm_id text NOT NULL, cash_to_load numeric(14,2) NOT NULL,
  leg_km double precision NOT NULL, target numeric(14,2) NOT NULL, available numeric(14,2) NOT NULL,
  cash_source text NOT NULL CHECK (cash_source IN ('BALANCE_FEED','ESTIMATE')), priority text NOT NULL CHECK (priority IN ('URGENT','ROUTINE')),
  PRIMARY KEY (plan_date, atm_id)
);
CREATE TABLE ctrl.dispatch_route (
  plan_date date NOT NULL, cluster_id int NOT NULL, stops int NOT NULL, km double precision NOT NULL, cash_load numeric(14,2) NOT NULL,
  truck_cost numeric(14,2) NOT NULL, PRIMARY KEY (plan_date, cluster_id)
);

-- E5.3 monitoring
CREATE TABLE ctrl.monitor_result (
  run_id uuid NOT NULL, model text NOT NULL, metric text NOT NULL, feature text, value double precision, warn_at double precision,
  escalate_at double precision, status text NOT NULL CHECK (status IN ('OK','WARN','ESCALATE')), checked_at timestamptz NOT NULL DEFAULT now()
);

-- E2.5 reconciliation of reported vs warehouse-verified claims
CREATE TABLE ctrl.reconciliation (
  claim_id text PRIMARY KEY, claim text NOT NULL, source_doc text NOT NULL, reported text NOT NULL, verified text NOT NULL,
  status text NOT NULL CHECK (status IN ('CONFIRMED','CONTRADICTED','NOT_VERIFIABLE')), explanation text NOT NULL
);

-- ---- E1.1 ECOA adverse action: every blocked/declined advance carries reproducible reasons
CREATE VIEW mart.adverse_action AS
SELECT d.invoice_row_id, i.invoice_number, i.vendor_id, d.decision,
  CASE d.decision WHEN 'BLOCK_DUPLICATE_COLLATERAL' THEN 'AA-01' WHEN 'BLOCK_CANCELLED' THEN 'AA-02' END AS reason_code,
  d.reason, d.original_invoice_row_id, d.fingerprint
FROM ctrl.funding_decision d JOIN raw.ar_invoices i USING (invoice_row_id) WHERE d.decision <> 'ELIGIBLE';

-- Blueprint section 1: "Every action writes to an auditable decision record." Append-only.
CREATE TABLE ctrl.audit_event (
  event_id bigserial PRIMARY KEY, at timestamptz NOT NULL DEFAULT now(), domain text NOT NULL, step text NOT NULL,
  ref text NOT NULL, outcome text NOT NULL, detail jsonb NOT NULL DEFAULT '{}'
);
CREATE INDEX audit_event_ref ON ctrl.audit_event (domain, ref);
CREATE FUNCTION ctrl.audit_immutable() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'ctrl.audit_event is append-only'; END $$;
CREATE TRIGGER audit_no_change BEFORE UPDATE OR DELETE ON ctrl.audit_event FOR EACH ROW EXECUTE FUNCTION ctrl.audit_immutable();

-- One row per invoice submitted through the Verify-Then-Fund flow (blueprint section 2).
CREATE TABLE ctrl.scf_submission (
  submission_id bigserial PRIMARY KEY, received_at timestamptz NOT NULL DEFAULT now(), doc_checksum text NOT NULL,
  outcome text NOT NULL, fingerprint text, invoice_row_id bigint, trace jsonb NOT NULL
);

-- Blueprint section 3: every authorization decision, the investigator's disposition, and the feedback store.
CREATE TABLE ctrl.fraud_decision (
  transaction_id text PRIMARY KEY, decided_at timestamptz NOT NULL DEFAULT now(), event_ts timestamptz NOT NULL, channel text NOT NULL,
  amount numeric(14,2) NOT NULL, score double precision NOT NULL, probability double precision NOT NULL, band text NOT NULL CHECK (band IN ('LOW','MEDIUM','HIGH')),
  action text NOT NULL CHECK (action IN ('APPROVE','STEP_UP','HOLD')), model_version text NOT NULL, features jsonb NOT NULL, reasons jsonb NOT NULL DEFAULT '[]', case_id bigint
);
CREATE TABLE ctrl.fraud_label (
  transaction_id text PRIMARY KEY REFERENCES ctrl.fraud_decision, label text NOT NULL CHECK (label IN ('CONFIRMED_FRAUD','FALSE_POSITIVE')),
  source text NOT NULL, labeled_at timestamptz NOT NULL DEFAULT now(), labeled_by text NOT NULL, amount_lost numeric(14,2) NOT NULL DEFAULT 0 CHECK (amount_lost >= 0),
  recovered_amount numeric(14,2) NOT NULL DEFAULT 0 CHECK (recovered_amount >= 0), note text
);
-- Net Savings = Recovered principal - alerts x review cost (policy 3.1). False alarms and missed fraud are shown beside it, not hidden.
CREATE VIEW mart.fraud_live_economics AS
WITH c AS (SELECT value AS cost FROM ctrl.assumption WHERE key='fraud_review_cost')
SELECT count(*) AS decisions,
  count(*) FILTER (WHERE d.action<>'APPROVE') AS alerts,
  count(*) FILTER (WHERE d.action<>'APPROVE' AND l.label='CONFIRMED_FRAUD') AS true_alerts,
  count(*) FILTER (WHERE d.action<>'APPROVE' AND l.label='FALSE_POSITIVE') AS false_alarms,
  count(*) FILTER (WHERE d.action<>'APPROVE' AND l.label IS NULL) AS awaiting_review,
  count(*) FILTER (WHERE d.action='APPROVE' AND l.label='CONFIRMED_FRAUD') AS missed_fraud,
  coalesce(sum(l.amount_lost) FILTER (WHERE d.action<>'APPROVE' AND l.label='CONFIRMED_FRAUD'),0) AS prevented_loss,
  coalesce(sum(l.amount_lost) FILTER (WHERE d.action='APPROVE' AND l.label='CONFIRMED_FRAUD'),0) AS missed_loss,
  coalesce(sum(l.recovered_amount),0) AS recovered,
  (SELECT cost FROM c) AS review_cost_each,
  count(*) FILTER (WHERE d.action<>'APPROVE') * (SELECT cost FROM c) AS review_cost,
  coalesce(sum(l.recovered_amount),0) - count(*) FILTER (WHERE d.action<>'APPROVE') * (SELECT cost FROM c) AS net_savings
FROM ctrl.fraud_decision d LEFT JOIN ctrl.fraud_label l USING (transaction_id);
-- Only labels old enough for chargebacks to have arrived may be used to retrain (label maturity).
CREATE VIEW mart.fraud_retrain_set AS
SELECT d.transaction_id, d.features, (l.label='CONFIRMED_FRAUD')::int AS is_fraud, d.decided_at
FROM ctrl.fraud_decision d JOIN ctrl.fraud_label l USING (transaction_id)
WHERE d.decided_at <= now() - make_interval(days => (SELECT value FROM ctrl.assumption WHERE key='fraud_label_maturity_days')::int);

-- Blueprint section 4: MID, shipment/customs events with POD evidence, first successful transaction, MDR contract, what needs action now.
CREATE SEQUENCE merch.mid_seq START 1000000001;
CREATE TABLE merch.merchant_account (
  merchant_id text PRIMARY KEY REFERENCES merch.merchant_contract, mid text NOT NULL UNIQUE DEFAULT ('MID' || nextval('merch.mid_seq')),
  mid_generated_at timestamptz NOT NULL DEFAULT now(), mdr_rate numeric(6,5) CHECK (mdr_rate >= 0)     -- DATA GAP: merchant-level MDR is not in the pack
);
CREATE TABLE merch.shipment_event (
  event_id bigserial PRIMARY KEY, merchant_id text NOT NULL REFERENCES merch.merchant_contract,
  event_type text NOT NULL CHECK (event_type IN ('DISPATCHED','IN_TRANSIT','CUSTOMS_HOLD','CUSTOMS_RELEASED','DELIVERED_POD','EXCEPTION')),
  occurred_at timestamptz NOT NULL, carrier text, tracking_id text, proof_ref text, note text, recorded_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (merchant_id, event_type, occurred_at)
);
CREATE TABLE merch.transaction_event (
  txn_id text PRIMARY KEY, merchant_id text NOT NULL REFERENCES merch.merchant_contract, txn_at timestamptz NOT NULL,
  amount numeric(14,2) NOT NULL CHECK (amount > 0), status text NOT NULL CHECK (status IN ('APPROVED','DECLINED'))
);
-- What needs a person today. Read-only and always current. SLA-based rows only cover merchants whose events we hold (those with a MID),
-- so kits that predate the event feed are never reported as breaches that nobody can verify.
CREATE VIEW merch.attention AS
WITH p AS (SELECT (SELECT value FROM ctrl.assumption WHERE key='merchant_alert_transit_days')::int AS transit_days,
                  (SELECT value FROM ctrl.assumption WHERE key='merchant_sla_warn_days')::int AS warn_days),
last_ev AS (SELECT DISTINCT ON (merchant_id) merchant_id, event_type, occurred_at FROM merch.shipment_event
            WHERE event_type IN ('CUSTOMS_HOLD','CUSTOMS_RELEASED','DELIVERED_POD') ORDER BY merchant_id, occurred_at DESC, event_id DESC)
SELECT s.merchant_id, 'KIT_STUCK' AS kind, c.contract_signed_at AS since,
       'No proof of delivery ' || round(extract(epoch FROM now()-c.contract_signed_at)/86400) || ' days after contract' AS detail
  FROM merch.activation_sla s JOIN merch.merchant_contract c USING (merchant_id) CROSS JOIN p
 WHERE s.sla_state='AWAITING_POD' AND now()-c.contract_signed_at >= make_interval(days=>p.transit_days)
UNION ALL
SELECT l.merchant_id, 'CUSTOMS_HOLD', l.occurred_at, 'Held in customs for ' || round(extract(epoch FROM now()-l.occurred_at)/86400) || ' days'
  FROM last_ev l CROSS JOIN p JOIN merch.activation_sla s USING (merchant_id)
 WHERE l.event_type='CUSTOMS_HOLD' AND s.sla_state<>'CANCELLED' AND now()-l.occurred_at >= make_interval(days=>p.transit_days)
UNION ALL
SELECT s.merchant_id, 'SLA_AT_RISK', s.carrier_pod_at, 'Activation due in ' || round(extract(epoch FROM s.sla_due_at-now())/86400) || ' days'
  FROM merch.activation_sla s JOIN merch.merchant_account USING (merchant_id) CROSS JOIN p
 WHERE s.sla_state='IN_SLA' AND s.sla_due_at - now() <= make_interval(days=>p.warn_days)
UNION ALL
SELECT s.merchant_id, 'SLA_BREACH_OPEN', s.sla_due_at, 'Activation overdue by ' || round(extract(epoch FROM now()-s.sla_due_at)/86400) || ' days'
  FROM merch.activation_sla s JOIN merch.merchant_account USING (merchant_id)
 WHERE s.sla_state='SLA_BREACH_OPEN';

-- Blueprint section 5: what the trucks actually did, and what happened after. Contracts: no data for these exists in the pack.
CREATE TABLE ctrl.dispatch_execution (
  plan_date date NOT NULL, atm_id text NOT NULL, loaded_amount numeric(14,2) NOT NULL CHECK (loaded_amount >= 0), loaded_at timestamptz NOT NULL,
  recorded_by text NOT NULL, recorded_at timestamptz NOT NULL DEFAULT now(), source text NOT NULL DEFAULT 'REAL', PRIMARY KEY (plan_date, atm_id),
  FOREIGN KEY (plan_date, atm_id) REFERENCES ctrl.dispatch_plan (plan_date, atm_id)
);
CREATE TABLE ctrl.dispatch_route_actual (
  plan_date date NOT NULL, cluster_id int NOT NULL, actual_km double precision NOT NULL CHECK (actual_km >= 0), actual_cost numeric(14,2) NOT NULL CHECK (actual_cost >= 0),
  recorded_at timestamptz NOT NULL DEFAULT now(), source text NOT NULL DEFAULT 'REAL', PRIMARY KEY (plan_date, cluster_id), FOREIGN KEY (plan_date, cluster_id) REFERENCES ctrl.dispatch_route (plan_date, cluster_id)
);
CREATE TABLE ctrl.stockout_event (
  event_id bigserial PRIMARY KEY, atm_id text NOT NULL, started_at timestamptz NOT NULL, ended_at timestamptz, source text NOT NULL,
  CHECK (ended_at IS NULL OR ended_at >= started_at), UNIQUE (atm_id, started_at)
);
CREATE VIEW mart.atm_outcomes AS
WITH realized AS (   -- feedback: once the real withdrawals for a planned day are loaded, did the target cover them?
  SELECT p.plan_date, avg((l.withdrawal_amount <= p.target)::int) AS realized_service_level, count(*) AS days_with_actuals
  FROM ctrl.dispatch_plan p JOIN raw.atm_logs l ON l.atm_id = p.atm_id AND l.log_date = p.plan_date GROUP BY 1)
SELECT p.plan_date, count(*) AS planned_stops, count(e.atm_id) AS executed_stops, count(*) FILTER (WHERE e.atm_id IS NULL) AS unexecuted_stops,
       sum(p.cash_to_load) AS planned_cash, coalesce(sum(e.loaded_amount),0) AS loaded_cash,
       (SELECT sum(km) FROM ctrl.dispatch_route r WHERE r.plan_date=p.plan_date) AS planned_km,
       (SELECT sum(truck_cost) FROM ctrl.dispatch_route r WHERE r.plan_date=p.plan_date) AS planned_cost,
       (SELECT sum(actual_km) FROM ctrl.dispatch_route_actual a WHERE a.plan_date=p.plan_date) AS actual_km,
       (SELECT sum(actual_cost) FROM ctrl.dispatch_route_actual a WHERE a.plan_date=p.plan_date) AS actual_cost,
       (SELECT count(DISTINCT s.atm_id) FROM ctrl.stockout_event s WHERE s.started_at::date BETWEEN p.plan_date AND p.plan_date + 1) AS stockout_atms,
       (SELECT avg(b.closing_balance) FROM raw.atm_balance b WHERE b.balance_date = p.plan_date) AS avg_closing_balance,
       max(r.realized_service_level) AS realized_service_level, max(r.days_with_actuals) AS days_with_actuals
FROM ctrl.dispatch_plan p LEFT JOIN ctrl.dispatch_execution e USING (plan_date, atm_id) LEFT JOIN realized r ON r.plan_date = p.plan_date
GROUP BY p.plan_date;

-- ================= Pipeline 5: governance and operational control plane (blueprint section 6) =================
-- One row per automated control check (data contract, PII, lineage/leakage, GenAI boundary, append-only proof).
CREATE TABLE ctrl.control_result (
  result_id bigserial PRIMARY KEY, run_id uuid, at timestamptz NOT NULL DEFAULT now(),
  area text NOT NULL CHECK (area IN ('CONTRACT','PII','LINEAGE','GENAI_BOUNDARY','AUDIT')),
  subject text NOT NULL, check_name text NOT NULL,
  status text NOT NULL CHECK (status IN ('PASS','FAIL','AWAITING_FEED')),
  severity text NOT NULL CHECK (severity IN ('CRITICAL','HIGH','MEDIUM','INFO')),
  observed text, expected text
);
CREATE INDEX control_result_area ON ctrl.control_result (area, subject);

CREATE TABLE ctrl.pii_classification (
  schema_name text NOT NULL, table_name text NOT NULL, column_name text NOT NULL,
  classification text NOT NULL CHECK (classification IN ('DIRECT_ID','PSEUDONYMOUS_ID','SENSITIVE_FINANCIAL','BUSINESS_ID','FREE_TEXT_RISK','NON_PERSONAL')),
  handling text NOT NULL, basis text NOT NULL, PRIMARY KEY (schema_name, table_name, column_name)
);

-- Model registry. Identity is the artefact hash: a retrained artefact is a new row and starts IN_VALIDATION.
CREATE TABLE ctrl.model_version (
  model_id text NOT NULL, artefact_sha256 text NOT NULL, version text NOT NULL, developer text NOT NULL,
  status text NOT NULL CHECK (status IN ('IN_VALIDATION','APPROVED','RESTRICTED_SHADOW','REJECTED','RETIRED','SUPERSEDED','ROLLED_BACK')),
  is_current boolean NOT NULL DEFAULT true, registered_at timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (model_id, artefact_sha256)
);
CREATE TABLE ctrl.model_change_event (
  event_id bigserial PRIMARY KEY, at timestamptz NOT NULL DEFAULT now(), model_id text NOT NULL, artefact_sha256 text NOT NULL, version text NOT NULL,
  from_status text, to_status text NOT NULL, actor text NOT NULL, role text NOT NULL, note text NOT NULL, evidence jsonb NOT NULL DEFAULT '{}'
);
CREATE FUNCTION ctrl.model_event_immutable() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'ctrl.model_change_event is append-only'; END $$;
CREATE TRIGGER model_event_no_change BEFORE UPDATE OR DELETE ON ctrl.model_change_event FOR EACH ROW EXECUTE FUNCTION ctrl.model_event_immutable();

CREATE TABLE ctrl.incident (
  incident_id bigserial PRIMARY KEY, opened_at timestamptz NOT NULL DEFAULT now(), model_id text NOT NULL, trigger text NOT NULL,
  severity text NOT NULL CHECK (severity IN ('HIGH','MEDIUM','LOW')), source text NOT NULL,
  status text NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN','FALLBACK_ACTIVE','RESOLVED')),
  proposed_fallback text NOT NULL, fallback_activated_by text, fallback_activated_at timestamptz,
  resolved_by text, resolved_at timestamptz, review_note text, corrective_action text
);

-- ================= Pipeline 6: delivery control (blueprint sections 8 and 9) =================
-- Every missing feed, integration, decision and sign-off, with an accountable owner. A due date is set by a person, never by the system.
CREATE TABLE ctrl.dependency (
  dep_id text PRIMARY KEY, title text NOT NULL, kind text NOT NULL CHECK (kind IN ('FEED','INTEGRATION','DECISION','SIGNOFF')),
  owner text NOT NULL, needed_by_day int NOT NULL CHECK (needed_by_day BETWEEN 1 AND 90), basis text NOT NULL, blocks text NOT NULL, source_table text,
  due_date date, due_set_by text, due_set_at timestamptz, closed_by text, closed_at timestamptz, close_note text
);

-- ---- Monitoring scheduler and alert channel
CREATE TABLE ctrl.alert (
  alert_id serial PRIMARY KEY, created_at timestamptz NOT NULL DEFAULT now(),
  severity text NOT NULL CHECK (severity IN ('HIGH','MEDIUM','LOW')), kind text NOT NULL, subject text NOT NULL, message text NOT NULL,
  dedupe_key text NOT NULL, status text NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN','ACKNOWLEDGED','CLEARED')),
  acked_by text, acked_at timestamptz, cleared_at timestamptz,
  delivery_status text NOT NULL DEFAULT 'PENDING' CHECK (delivery_status IN ('PENDING','DELIVERED','FAILED','IN_APP_ONLY')),
  delivery_attempts int NOT NULL DEFAULT 0, last_attempt_at timestamptz, delivered_at timestamptz, last_error text
);
-- one live alert per condition: a condition that stays true does not raise a new alert every cycle
CREATE UNIQUE INDEX alert_live_dedupe ON ctrl.alert (dedupe_key) WHERE status <> 'CLEARED';
CREATE TABLE ctrl.scheduler_run (
  run_id serial PRIMARY KEY, started_at timestamptz NOT NULL DEFAULT now(), finished_at timestamptz, trigger text NOT NULL CHECK (trigger IN ('SCHEDULE','MANUAL')),
  status text NOT NULL DEFAULT 'RUNNING' CHECK (status IN ('RUNNING','OK','DEGRADED','FAILED')), detail jsonb NOT NULL DEFAULT '{}'
);
