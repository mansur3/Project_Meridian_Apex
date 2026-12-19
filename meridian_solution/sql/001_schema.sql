-- Project Meridian: Verify-Then-Fund schema. Layers: raw (landed, PII-minimised) -> ctrl (controls) -> mart (KPIs)
CREATE SCHEMA raw; CREATE SCHEMA ctrl; CREATE SCHEMA mart; CREATE SCHEMA merch;

-- ---------- RAW ----------
CREATE TABLE raw.ar_invoices (
  invoice_row_id  bigserial PRIMARY KEY,           -- invoice_number is NOT unique in the source
  invoice_number  text NOT NULL,
  order_item_id   bigint NOT NULL UNIQUE,
  invoice_date    date NOT NULL,
  due_date        date NOT NULL,
  vendor_id       text NOT NULL,
  customer_id     text NOT NULL,
  total_amount    numeric(14,2) NOT NULL CHECK (total_amount > 0),
  currency        char(3) NOT NULL,
  payment_status  text NOT NULL CHECK (payment_status IN ('Paid','Overdue','Pending','Cancelled')),
  payment_date    date,        -- WARNING: pre-populated with scheduled date; NOT a cash-receipt date
  order_channel   text,
  CHECK (due_date >= invoice_date)
);
-- ERP: PII columns (email, password hash, names, street, zip) are deliberately NOT landed.
CREATE TABLE raw.erp_orders (
  order_item_id    bigint PRIMARY KEY,             -- the true grain
  order_id         bigint NOT NULL,                -- repeats: header grain
  order_date       date,
  ship_date        date,
  pay_type         text,
  shipping_mode    text,
  days_ship_sched  int,
  days_ship_real   int,                            -- POST-EVENT: leakage for origination scoring
  delivery_status  text,                           -- POST-EVENT
  late_delivery    int,                            -- POST-EVENT label
  category_name    text,
  customer_segment text,
  market           text,
  order_region     text,
  item_total       numeric(14,2),
  order_status     text
);
CREATE TABLE raw.card_events (
  transaction_id text PRIMARY KEY, customer_id text NOT NULL, event_ts timestamp NOT NULL,
  channel text NOT NULL CHECK (channel IN ('Online','In-Store','ATM')),
  transaction_amount numeric(14,2) NOT NULL, avg_txn_amount_30d numeric(14,2),
  num_declined_30d int, num_chargebacks_ever int, merchant_category text,
  browser text,                                    -- NULL is structurally valid for In-Store/ATM
  is_fraud smallint NOT NULL CHECK (is_fraud IN (0,1)),
  fraud_amount_lost numeric(14,2)                  -- POST-EVENT: never a feature
);
CREATE TABLE raw.atm_logs (
  atm_id text NOT NULL, log_date date NOT NULL, lat double precision, lon double precision,
  is_weekend smallint, is_salary_window smallint, withdrawal_amount numeric(14,2) NOT NULL,
  PRIMARY KEY (atm_id, log_date)
);

-- ---------- CTRL ----------
-- SCF-2.1 (FIN-POL-2026-08): SHA-256 over vendor_id, customer_id, invoice_number, amount. Currency deliberately excluded (policy text).
CREATE FUNCTION ctrl.invoice_fingerprint(v text, c text, inv text, amt numeric)
RETURNS text LANGUAGE sql IMMUTABLE AS $$
  SELECT encode(sha256(convert_to(
    upper(trim(v))||'|'||upper(trim(c))||'|'||upper(trim(inv))||'|'||to_char(round(amt,2),'FM999999999990.00'),
    'UTF8')),'hex')
$$;

-- Collateral registry: the uniqueness constraint IS the funding gate (cannot be bypassed by application code).
CREATE TABLE ctrl.collateral_registry (
  fingerprint text PRIMARY KEY,
  first_invoice_row_id bigint NOT NULL REFERENCES raw.ar_invoices(invoice_row_id),
  registered_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE ctrl.funding_decision (
  invoice_row_id bigint PRIMARY KEY REFERENCES raw.ar_invoices(invoice_row_id),
  fingerprint text NOT NULL,
  decision text NOT NULL CHECK (decision IN ('ELIGIBLE','BLOCK_DUPLICATE_COLLATERAL','BLOCK_CANCELLED')),
  original_invoice_row_id bigint,
  reason text NOT NULL,
  decided_at timestamptz NOT NULL DEFAULT now()
);
-- Gate: deterministic, ordered (invoice_date, order_item_id) so the earliest claim owns the collateral.
CREATE FUNCTION ctrl.run_funding_gate() RETURNS void LANGUAGE plpgsql AS $$
DECLARE r record; owner bigint;
BEGIN
  FOR r IN SELECT *, ctrl.invoice_fingerprint(vendor_id,customer_id,invoice_number,total_amount) AS fp
           FROM raw.ar_invoices ORDER BY invoice_date, order_item_id LOOP
    IF r.payment_status = 'Cancelled' THEN
      INSERT INTO ctrl.funding_decision VALUES (r.invoice_row_id, r.fp,'BLOCK_CANCELLED',NULL,'Invoice cancelled',now());
      CONTINUE;
    END IF;
    INSERT INTO ctrl.collateral_registry(fingerprint, first_invoice_row_id) VALUES (r.fp, r.invoice_row_id)
      ON CONFLICT (fingerprint) DO NOTHING;
    SELECT first_invoice_row_id INTO owner FROM ctrl.collateral_registry WHERE fingerprint = r.fp;
    IF owner = r.invoice_row_id THEN
      INSERT INTO ctrl.funding_decision VALUES (r.invoice_row_id, r.fp,'ELIGIBLE',NULL,'First claim on collateral',now());
    ELSE
      INSERT INTO ctrl.funding_decision VALUES (r.invoice_row_id, r.fp,'BLOCK_DUPLICATE_COLLATERAL',owner,
        'Fingerprint already registered to invoice_row_id '||owner,now());
    END IF;
  END LOOP;
END $$;

CREATE TABLE ctrl.dq_result (
  run_id uuid NOT NULL, check_name text NOT NULL, entity text NOT NULL,
  passed boolean NOT NULL, observed text, expected text, severity text NOT NULL, checked_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE ctrl.decision_log (
  decision_id text PRIMARY KEY, decided_on date NOT NULL, owner_role text NOT NULL, context text NOT NULL,
  evidence text NOT NULL, decision text NOT NULL, risks text, approver text, follow_up text
);
CREATE TABLE ctrl.model_run (
  run_id uuid NOT NULL, model_name text NOT NULL, metric text NOT NULL, value double precision, detail jsonb,
  created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE ctrl.atm_forecast (
  atm_id text, log_date date, actual numeric(14,2), legacy_position numeric(14,2), model_position numeric(14,2),
  PRIMARY KEY (atm_id, log_date)
);
CREATE TABLE ctrl.cit_cluster (atm_id text PRIMARY KEY, cluster_id int NOT NULL, lat double precision, lon double precision);
CREATE TABLE ctrl.fraud_score (
  transaction_id text PRIMARY KEY, score double precision NOT NULL, action text NOT NULL CHECK (action IN ('ALLOW','REVIEW','BLOCK')),
  model_version text NOT NULL, scored_at timestamptz NOT NULL DEFAULT now()
);

-- ---------- MART ----------
-- Settlement truth: paid = payment_status 'Paid' (until bank cash ledger lands). payment_date is NEVER used as a paid test.
CREATE VIEW mart.invoice_settlement AS
SELECT i.*, d.decision AS funding_decision,
  (payment_status = 'Paid')                                   AS is_cash_settled,
  CASE WHEN payment_status='Paid' THEN (payment_date - invoice_date) END AS days_to_settle,
  CASE WHEN payment_status='Paid' THEN (payment_date > due_date) END     AS paid_after_due
FROM raw.ar_invoices i JOIN ctrl.funding_decision d USING (invoice_row_id);

CREATE VIEW mart.scf_kpi AS
SELECT
  100.0*count(*) FILTER (WHERE payment_date IS NOT NULL)/count(*)            AS naive_dashboard_paid_pct,   -- the defect
  100.0*count(*) FILTER (WHERE payment_status='Paid')/count(*)               AS paid_status_pct,
  count(*) FILTER (WHERE payment_status<>'Paid' AND payment_date IS NOT NULL) AS unpaid_with_payment_date,
  count(*)                                                                    AS invoices
FROM raw.ar_invoices;

CREATE VIEW mart.duplicate_exposure AS
SELECT i.currency, count(*) AS blocked_invoices, sum(i.total_amount) AS blocked_amount,
       sum(i.total_amount) FILTER (WHERE i.payment_status='Overdue') AS blocked_overdue_amount
FROM ctrl.funding_decision d JOIN raw.ar_invoices i USING (invoice_row_id)
WHERE d.decision='BLOCK_DUPLICATE_COLLATERAL' GROUP BY i.currency;

CREATE VIEW mart.invoice_logistics AS   -- item-grain join; cardinality asserted by DQ checks
SELECT i.invoice_row_id, i.order_item_id, i.payment_status, e.order_id, e.shipping_mode, e.days_ship_sched, e.category_name, e.late_delivery
FROM raw.ar_invoices i JOIN raw.erp_orders e USING (order_item_id);

-- ---------- MERCHANT (POD-anchored activation SLA). Source events NOT in the pack: [DATA GAP] ----------
CREATE TABLE merch.merchant_contract (merchant_id text PRIMARY KEY, contract_signed_at timestamptz NOT NULL, sla_hours int NOT NULL DEFAULT 720);
CREATE TABLE merch.terminal_shipment (merchant_id text PRIMARY KEY REFERENCES merch.merchant_contract, carrier_pod_at timestamptz);
CREATE TABLE merch.activation_event (merchant_id text PRIMARY KEY REFERENCES merch.merchant_contract, activated_at timestamptz NOT NULL, source text NOT NULL DEFAULT 'REAL');
CREATE TABLE merch.cancellation (merchant_id text PRIMARY KEY REFERENCES merch.merchant_contract, cancelled_at timestamptz NOT NULL DEFAULT now(), reason text NOT NULL);
CREATE VIEW merch.activation_sla AS
SELECT c.merchant_id, c.contract_signed_at, s.carrier_pod_at, a.activated_at,
  extract(epoch FROM (a.activated_at - c.contract_signed_at))/3600 AS legacy_hours_from_contract,
  extract(epoch FROM (a.activated_at - s.carrier_pod_at))/3600     AS hours_from_pod,
  CASE WHEN x.merchant_id IS NOT NULL THEN 'CANCELLED'
       WHEN s.carrier_pod_at IS NULL THEN 'AWAITING_POD'
       WHEN a.activated_at IS NULL AND now() > s.carrier_pod_at + make_interval(hours=>c.sla_hours) THEN 'SLA_BREACH_OPEN'
       WHEN a.activated_at IS NULL THEN 'IN_SLA'
       WHEN a.activated_at <= s.carrier_pod_at + make_interval(hours=>c.sla_hours) THEN 'MET' ELSE 'SLA_BREACH' END AS sla_state,
  s.carrier_pod_at + make_interval(hours=>c.sla_hours) AS sla_due_at
FROM merch.merchant_contract c LEFT JOIN merch.terminal_shipment s USING (merchant_id) LEFT JOIN merch.activation_event a USING (merchant_id)
LEFT JOIN merch.cancellation x USING (merchant_id);

-- Business inputs that drive the numbers. One row per assumption, with an owner and a source, so nothing is buried in code.
CREATE TABLE ctrl.assumption (
  key text PRIMARY KEY, value double precision NOT NULL, unit text NOT NULL, label text NOT NULL,
  owner text NOT NULL, source text NOT NULL, kind text NOT NULL CHECK (kind IN ('POLICY','INTERVIEW','ASSUMPTION')),
  updated_at timestamptz NOT NULL DEFAULT now()
);
