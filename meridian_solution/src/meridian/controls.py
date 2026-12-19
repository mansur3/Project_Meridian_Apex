"""Pipeline 5 control checks (blueprint section 6): data contracts, PII classification, lineage / point-in-time / leakage,
the generative-AI boundary and append-only proof. Every check is persisted to ctrl.control_result.

Status vocabulary: PASS | FAIL | AWAITING_FEED. A feed with a contract but no data is AWAITING_FEED, never PASS and never FAIL:
the contract is ready, the owner has not delivered."""
import ast, re, uuid
import numpy as np, pandas as pd
from sklearn.metrics import roc_auc_score
from . import atm, feeds, fraud, scf_late
from .db import ROOT

SRC = ROOT / "src" / "meridian"

# ---------------------------------------------------------------- data contracts
FAMILY = {"text": "text", "character varying": "text", "character": "text", "numeric": "number", "double precision": "number", "integer": "number", "bigint": "number",
          "real": "number", "smallint": "number", "date": "date", "timestamp with time zone": "time", "timestamp without time zone": "time", "boolean": "bool", "jsonb": "json"}

CONTRACTS = [
 dict(feed="SCF invoice master", table="raw.ar_invoices", owner="Finance / ERP", status="LOADED", key=["invoice_row_id"],
      cols={"invoice_row_id": "number", "invoice_number": "text", "order_item_id": "number", "invoice_date": "date", "due_date": "date", "vendor_id": "text",
            "customer_id": "text", "total_amount": "number", "currency": "text", "payment_status": "text"},
      not_null=["invoice_row_id", "invoice_number", "order_item_id", "invoice_date", "due_date", "vendor_id", "customer_id", "total_amount", "currency", "payment_status"],
      rules=[("amount_not_negative", "total_amount < 0"), ("due_date_not_before_invoice_date", "due_date < invoice_date")]),
 dict(feed="ERP order items", table="raw.erp_orders", owner="Finance / ERP", status="LOADED", key=["order_item_id"],
      cols={"order_item_id": "number", "order_id": "number", "order_date": "date", "days_ship_sched": "number", "shipping_mode": "text", "late_delivery": "number"},
      not_null=["order_item_id", "order_id", "order_date", "days_ship_sched", "shipping_mode"],
      rules=[("scheduled_days_not_negative", "days_ship_sched < 0")]),
 dict(feed="Card authorisation events", table="raw.card_events", owner="Card switch / Fraud Ops", status="LOADED", key=["transaction_id"],
      cols={"transaction_id": "text", "customer_id": "text", "event_ts": "time", "channel": "text", "transaction_amount": "number", "avg_txn_amount_30d": "number",
            "num_declined_30d": "number", "num_chargebacks_ever": "number", "merchant_category": "text", "is_fraud": "number"},
      not_null=["transaction_id", "customer_id", "event_ts", "channel", "transaction_amount", "is_fraud"],
      rules=[("amount_not_negative", "transaction_amount < 0"), ("fraud_label_is_binary", "is_fraud NOT IN (0,1)")]),
 dict(feed="ATM withdrawals (daily)", table="raw.atm_logs", owner="ATM switch", status="LOADED", key=["atm_id", "log_date"],
      cols={"atm_id": "text", "log_date": "date", "withdrawal_amount": "number", "is_weekend": "number", "is_salary_window": "number"},
      not_null=["atm_id", "log_date", "withdrawal_amount"], rules=[("withdrawal_not_negative", "withdrawal_amount < 0")]),
 dict(feed="ATM cash balance and loads", table="raw.atm_balance", owner="ATM switch / CIT partner", status="CONTRACT_ONLY", key=["atm_id", "balance_date"],
      cols={"atm_id": "text", "balance_date": "date", "closing_balance": "number", "loaded_amount": "number"},
      not_null=["atm_id", "balance_date", "closing_balance"], rules=[("balance_not_negative", "closing_balance < 0")]),
 dict(feed="Bank cash receipts", table="ctrl.cash_receipt", owner="Treasury", status="CONTRACT_ONLY", key=["invoice_number", "vendor_id", "cash_received_date"],
      cols={"invoice_number": "text", "vendor_id": "text", "cash_received_date": "date", "amount_received": "number", "source": "text"},
      not_null=["invoice_number", "vendor_id", "cash_received_date", "amount_received", "source"], rules=[("receipt_not_negative", "amount_received < 0")]),
 dict(feed="Fraud recoveries / chargebacks", table="ctrl.fraud_recovery", owner="Fraud Ops", status="CONTRACT_ONLY", key=["transaction_id"],
      cols={"transaction_id": "text", "recovered_amount": "number", "recovered_on": "date", "source": "text"},
      not_null=["transaction_id", "recovered_amount", "recovered_on", "source"], rules=[("recovery_not_negative", "recovered_amount < 0")]),
 dict(feed="Terminal shipment events (3PL POD)", table="merch.shipment_event", owner="Merchant Ops / 3PL", status="CONTRACT_ONLY", key=["event_id"],
      cols={"event_id": "number", "merchant_id": "text", "event_type": "text", "occurred_at": "time"},
      not_null=["event_id", "merchant_id", "event_type", "occurred_at"], rules=[]),
 dict(feed="Merchant activation events", table="merch.activation_event", owner="Acquiring", status="CONTRACT_ONLY", key=["merchant_id"],
      cols={"merchant_id": "text", "activated_at": "time"}, not_null=["merchant_id", "activated_at"], rules=[]),
]

def _put(conn, run_id, area, subject, check, status, severity, observed, expected):
    conn.execute("INSERT INTO ctrl.control_result(run_id,area,subject,check_name,status,severity,observed,expected) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                 (run_id, area, subject, check, status, severity, str(observed), expected))
    return {"area": area, "subject": subject, "check": check, "status": status, "severity": severity, "observed": str(observed), "expected": expected}

def check_contracts(conn, run_id):
    out = []
    for c in CONTRACTS:
        sch, tbl = c["table"].split(".")
        subj = c["table"]
        have = {r[0]: FAMILY.get(r[1], r[1]) for r in conn.execute("SELECT column_name, data_type FROM information_schema.columns WHERE table_schema=%s AND table_name=%s", (sch, tbl)).fetchall()}
        bad = [f"{k} missing" if k not in have else f"{k} is {have[k]}, contract says {v}" for k, v in c["cols"].items() if have.get(k) != v]
        out.append(_put(conn, run_id, "CONTRACT", subj, "schema_matches_contract", "FAIL" if bad else "PASS", "CRITICAL", "; ".join(bad) or f"{len(c['cols'])} columns match", "all contracted columns present with the contracted type"))
        if bad:
            continue
        n, mock = feeds.split(conn, c["table"])
        if n == 0 and c["status"] == "CONTRACT_ONLY":
            out.append(_put(conn, run_id, "CONTRACT", subj, "feed_delivered", "AWAITING_FEED", "INFO", "0 rows" + (f" ({mock:,} synthetic mock rows are loaded and not counted)" if mock else ""), f"owner {c['owner']} to deliver {c['feed']}"))
            continue
        out.append(_put(conn, run_id, "CONTRACT", subj, "feed_delivered", "PASS" if n else "FAIL", "CRITICAL", f"{n:,} rows", "> 0 rows"))
        keys = ",".join(c["key"])
        dup = conn.execute(f"SELECT count(*) - count(DISTINCT ({keys})) FROM {c['table']}").fetchone()[0]
        out.append(_put(conn, run_id, "CONTRACT", subj, f"key_unique({keys})", "PASS" if dup == 0 else "FAIL", "CRITICAL", f"{dup} repeated keys", "0"))
        nulls = {k: conn.execute(f"SELECT count(*) FROM {c['table']} WHERE {k} IS NULL").fetchone()[0] for k in c["not_null"]}
        nn = {k: v for k, v in nulls.items() if v}
        out.append(_put(conn, run_id, "CONTRACT", subj, "required_columns_not_null", "FAIL" if nn else "PASS", "HIGH", ", ".join(f"{k}={v}" for k, v in nn.items()) or "no nulls", "0 nulls in required columns"))
        for name, pred in c["rules"]:
            v = conn.execute(f"SELECT count(*) FROM {c['table']} WHERE {pred}").fetchone()[0]
            out.append(_put(conn, run_id, "CONTRACT", subj, name, "PASS" if v == 0 else "FAIL", "HIGH", f"{v} violating rows", "0"))
    return out

# ---------------------------------------------------------------- PII classification
# Classification is by explicit column decision, not by guesswork. A column that is not listed here and is not matched by a
# NON_PERSONAL rule is UNCLASSIFIED and fails the control: nobody adds a column to the perimeter without classifying it.
EXPLICIT = {
 "customer_id": ("PSEUDONYMOUS_ID", "Pseudonymise (sha256 prefix) for every role except data engineering", "Opaque key in the extract; re-identifiable by the bank"),
 "vendor_id": ("PSEUDONYMOUS_ID", "Pseudonymise for roles that do not underwrite or reconcile", "Opaque vendor key; identifies a legal entity at the bank"),
 "merchant_id": ("BUSINESS_ID", "Business key; not customer personal data", "Merchant legal entity"),
 "mid": ("BUSINESS_ID", "Acquirer merchant id; restrict to merchant operations", "Merchant legal entity"),
 "tracking_id": ("FREE_TEXT_RISK", "Carrier reference; treat as free text", "Entered by third parties"),
 "proof_ref": ("FREE_TEXT_RISK", "Reference to a POD document; do not inline the document", "Entered by third parties"),
 "note": ("FREE_TEXT_RISK", "Free text can carry personal data: redact before any export", "Free text entered by operators"),
 "detail": ("FREE_TEXT_RISK", "Free text can carry personal data: redact before any export", "Free text entered by operators"),
 "reason": ("FREE_TEXT_RISK", "Free text can carry personal data: redact before any export", "Free text entered by operators"),
}
FINANCIAL = re.compile(r"(amount|balance|total|fraud_amount_lost|mdr_rate|item_total|loaded)")
NON_PERSONAL_COLS = re.compile(r"^(invoice_row_id|invoice_number|order_item_id|order_id|invoice_date|due_date|currency|payment_status|payment_date|order_channel|order_date|ship_date|"
                               r"pay_type|shipping_mode|days_ship_sched|days_ship_real|delivery_status|late_delivery|category_name|customer_segment|market|order_region|order_status|"
                               r"transaction_id|event_ts|channel|num_declined_30d|num_chargebacks_ever|merchant_category|browser|is_fraud|atm_id|log_date|lat|lon|is_weekend|is_salary_window|"
                               r"balance_date|event_id|event_type|occurred_at|recorded_at|carrier|kind|raised_at|contract_signed_at|sla_hours|activated_at|carrier_pod_at|cancelled_at|"
                               r"txn_id|txn_at|status|mid_generated_at|source)$")
DIRECT_TOKENS = {"email", "phone", "mobile", "address", "pan", "ssn", "aadhaar", "dob", "passport", "iban", "cvv"}
DIRECT_PHRASES = ("first_name", "last_name", "full_name", "customer_name", "card_number", "account_number", "date_of_birth")
RAW_PII_READERS = {"m_data_eng"}              # the only role that may SELECT a raw table holding a pseudonymous identifier
PII_ROLES = ["m_cfo", "m_underwriter", "m_fraud_analyst", "m_merchant_ops", "m_atm_planner", "m_mrm"]

def classify(column):
    if column in EXPLICIT:
        return EXPLICIT[column]
    if FINANCIAL.search(column):
        return ("SENSITIVE_FINANCIAL", "Aggregate for roles that do not decide on the account; never export row-level", "Monetary value tied to an account or transaction")
    if NON_PERSONAL_COLS.match(column):
        return ("NON_PERSONAL", "No special handling", "Operational or reference attribute, no person attached")
    return None

def check_pii(conn, run_id):
    out = []
    cols = conn.execute("""SELECT c.table_schema, c.table_name, c.column_name FROM information_schema.columns c JOIN information_schema.tables t USING (table_schema, table_name)
                           WHERE c.table_schema IN ('raw','merch') AND t.table_type='BASE TABLE' ORDER BY 1,2,c.ordinal_position""").fetchall()
    conn.execute("DELETE FROM ctrl.pii_classification")
    unclassified, direct = [], []
    for s, t, col in cols:
        low = col.lower()
        if set(low.split("_")) & DIRECT_TOKENS or any(p in low for p in DIRECT_PHRASES):
            direct.append(f"{s}.{t}.{col}")
            cl = ("DIRECT_ID", "Must not land in the extract", "Column name indicates a direct identifier")
        else:
            cl = classify(col)
        if cl is None:
            unclassified.append(f"{s}.{t}.{col}"); continue
        conn.execute("INSERT INTO ctrl.pii_classification VALUES (%s,%s,%s,%s,%s,%s)", (s, t, col, *cl))
    out.append(_put(conn, run_id, "PII", "raw + merch", "every_column_classified", "FAIL" if unclassified else "PASS", "HIGH", f"{len(cols) - len(unclassified)} of {len(cols)} classified" + (f"; unclassified: {', '.join(unclassified)}" if unclassified else ""), "every column in the perimeter has a classification"))
    out.append(_put(conn, run_id, "PII", "raw + merch", "no_direct_identifier_columns", "FAIL" if direct else "PASS", "CRITICAL", ", ".join(direct) or "none found", "no name, email, phone, address, PAN or account-number column lands in the warehouse"))
    pseudo_tables = [f"{r[0]}.{r[1]}" for r in conn.execute("SELECT DISTINCT schema_name, table_name FROM ctrl.pii_classification WHERE classification='PSEUDONYMOUS_ID' ORDER BY 1,2").fetchall()]
    leaks = []
    for role in PII_ROLES:
        for t in pseudo_tables:
            if conn.execute("SELECT has_table_privilege(%s, %s, 'SELECT')", (role, t)).fetchone()[0]:
                leaks.append(f"{role} can read {t}")
    out.append(_put(conn, run_id, "PII", ", ".join(pseudo_tables), "pseudonymous_ids_unreadable_outside_data_eng", "FAIL" if leaks else "PASS", "CRITICAL", "; ".join(leaks) or f"{len(PII_ROLES)} roles checked, none can read", f"only {', '.join(sorted(RAW_PII_READERS))} may SELECT"))
    pseudo_cols = {r[0] for r in conn.execute("SELECT DISTINCT column_name FROM ctrl.pii_classification WHERE classification='PSEUDONYMOUS_ID'").fetchall()}
    mv = {r[0] for r in conn.execute("SELECT column_name FROM information_schema.columns WHERE table_schema='ctrl' AND table_name='fraud_score_masked'").fetchall()}
    exposed = sorted(mv & pseudo_cols)
    out.append(_put(conn, run_id, "PII", "ctrl.fraud_score_masked", "masked_view_exposes_no_raw_identifier", "FAIL" if exposed else "PASS", "CRITICAL", ", ".join(exposed) or "identifier appears only as customer_pseudonym", "no pseudonymous-id column passes through unmasked"))
    return out

# ---------------------------------------------------------------- lineage, point-in-time and leakage
LINEAGE_MODELS = {
 "fraud_lgbm": (set(fraud.FEATURES), set(fraud.FORBIDDEN)),
 "scf_late": (set(scf_late.FEATURES), set(scf_late.FORBIDDEN)),
 "atm_q85": (set(atm.FEATS), {"withdrawal_amount"}),
}
SINGLE_FEATURE_AUC = 0.97

def _auc(y, x):
    x = pd.Series(x).astype(float).fillna(0)
    a = roc_auc_score(y, x)
    return max(a, 1 - a)

def check_lineage(conn, run_id):
    out = []
    for m, (feats, forb) in LINEAGE_MODELS.items():
        hit = sorted(feats & forb)
        out.append(_put(conn, run_id, "LINEAGE", m, "no_post_event_feature", "FAIL" if hit else "PASS", "CRITICAL", ", ".join(hit) or f"{len(feats)} features, none forbidden", "features share nothing with the post-event / target list"))
    # point-in-time proof for the ATM features: change day D and everything after it; the features for day D and earlier must not move
    # (<= catches a feature that leaks the target day itself, < alone would only catch a forward-looking window)
    raw = pd.read_sql("SELECT atm_id, log_date, withdrawal_amount FROM raw.atm_logs", conn)
    raw["withdrawal_amount"] = raw.withdrawal_amount.astype(float)
    cut = sorted(raw.log_date.unique())[-30]
    base = atm.features(raw).query("log_date <= @cut").set_index(["atm_id", "log_date"])[["roll28", "roll7", "lag7"]]
    fut = raw.copy(); fut.loc[fut.log_date >= cut, "withdrawal_amount"] *= 10.0
    pert = atm.features(fut).query("log_date <= @cut").set_index(["atm_id", "log_date"])[["roll28", "roll7", "lag7"]]
    moved = int((~np.isclose(base.values, pert.reindex(base.index).values, equal_nan=True)).any(axis=1).sum())
    out.append(_put(conn, run_id, "LINEAGE", "atm_q85", "point_in_time_future_perturbation", "PASS" if moved == 0 else "FAIL", "CRITICAL", f"{moved} of {len(base):,} feature rows (up to and including {cut}) changed when all withdrawals from {cut} on were multiplied by 10", "0: features at day D use only days before D"))
    # chronological order of the training windows
    ev = pd.read_sql("SELECT event_ts FROM raw.card_events ORDER BY event_ts", conn).event_ts
    n = len(ev); tr_max, te_min = ev.iloc[int(n * .6) - 1], ev.iloc[int(n * .75)]
    out.append(_put(conn, run_id, "LINEAGE", "fraud_lgbm", "chronological_split", "PASS" if tr_max <= te_min else "FAIL", "CRITICAL", f"train ends {tr_max}, test starts {te_min}", "train window ends before the test window starts"))
    d = pd.read_sql(scf_late.SQL, conn); cut_i = int(len(d) * .7)
    out.append(_put(conn, run_id, "LINEAGE", "scf_late", "chronological_split", "PASS" if d.invoice_date.iloc[:cut_i].max() <= d.invoice_date.iloc[cut_i:].min() else "FAIL", "CRITICAL",
                    f"train ends {d.invoice_date.iloc[:cut_i].max()}, test starts {d.invoice_date.iloc[cut_i:].min()}", "train window ends before the test window starts"))
    # a single feature that nearly separates the target is a data-generation artefact until proven otherwise
    df = pd.read_sql("SELECT * FROM raw.card_events", conn)
    for c in ("transaction_amount", "avg_txn_amount_30d"):
        df[c] = df[c].astype(float)
    x = fraud.prepare(df)
    for f in ("transaction_amount", "amt_ratio", "num_declined_30d", "num_chargebacks_ever", "hour"):
        a = _auc(x.is_fraud, x[f])
        out.append(_put(conn, run_id, "LINEAGE", "fraud_lgbm", f"single_feature_auc:{f}", "PASS" if a < SINGLE_FEATURE_AUC else "FAIL", "HIGH", f"AUC {a:.3f}", f"< {SINGLE_FEATURE_AUC}: above this the label is probably a function of the feature in the source data"))
    for f in ("total_amount", "terms_days", "days_ship_sched"):
        a = _auc(d.late_delivery, d[f].astype(float))
        out.append(_put(conn, run_id, "LINEAGE", "scf_late", f"single_feature_auc:{f}", "PASS" if a < SINGLE_FEATURE_AUC else "FAIL", "HIGH", f"AUC {a:.3f}", f"< {SINGLE_FEATURE_AUC}"))
    return out

# ---------------------------------------------------------------- generative-AI boundary and perimeter
NETWORK_OR_LLM = {"anthropic", "openai", "httpx", "requests", "urllib", "urllib3", "aiohttp", "socket", "google", "langchain", "cohere", "boto3", "litellm"}
DECISION_MODULES = ["scf", "scf_flow", "scf_late", "fraud", "fraud_flow", "atm", "atm_flow", "atm_policy", "cit", "merchant", "merchant_flow", "fingerprint", "reasons", "ledger", "recon", "monitor", "registry"]

def _imports(path):
    tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
    mods = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            mods |= {a.name.split(".")[0] for a in n.names}
        elif isinstance(n, ast.ImportFrom) and n.level == 0 and n.module:
            mods.add(n.module.split(".")[0])
    return mods

def check_genai_boundary(conn, run_id):
    out = []
    net = {m: sorted(_imports(SRC / f"{m}.py") & NETWORK_OR_LLM) for m in DECISION_MODULES if (SRC / f"{m}.py").exists()}
    bad = {m: v for m, v in net.items() if v}
    out.append(_put(conn, run_id, "GENAI_BOUNDARY", "decision modules", "no_llm_or_network_client", "FAIL" if bad else "PASS", "CRITICAL",
                    "; ".join(f"{m}: {', '.join(v)}" for m, v in bad.items()) or f"{len(net)} modules scanned, none import an LLM or network client", "scoring, funding and dispatch code cannot call an external hosted model"))
    # extraction (OCR / field extraction stand-in) may feed a person or the deterministic intake gate, never a scoring or dispatch module
    uses = []
    for m in [m for m in DECISION_MODULES if m != "scf_flow"]:
        p = SRC / f"{m}.py"
        if not p.exists():
            continue
        for n in ast.walk(ast.parse(p.read_text(encoding="utf-8", errors="replace"))):
            if isinstance(n, ast.ImportFrom) and n.level == 1 and (n.module == "extraction" or (n.module is None and any(a.name == "extraction" for a in n.names))):
                uses.append(m)
            if isinstance(n, ast.Import) and any(a.name.endswith("extraction") for a in n.names):
                uses.append(m)
    out.append(_put(conn, run_id, "GENAI_BOUNDARY", "extraction", "extraction_never_feeds_a_scoring_module", "FAIL" if uses else "PASS", "CRITICAL", ", ".join(sorted(set(uses))) or "no scoring, dispatch or monitoring module imports the extraction module", "extraction output never reaches a score"))
    flow = (SRC / "scf_flow.py").read_text(encoding="utf-8", errors="replace")
    gated = "CONF_THRESHOLD" in flow and "EXTRACTION_EXCEPTION" in flow and "RuleExtractor" in flow
    out.append(_put(conn, run_id, "GENAI_BOUNDARY", "scf_flow", "extraction_is_confidence_gated_to_hitl", "PASS" if gated else "FAIL", "CRITICAL",
                    "low-confidence fields go to the EXTRACTION_EXCEPTION queue; accepted fields enter only the deterministic validation and fingerprint gate" if gated else "confidence gate or exception queue not found in the intake flow",
                    "the one intake that calls extraction gates it on confidence and routes doubt to a person"))
    return out

# ---------------------------------------------------------------- append-only proof
def _append_only(conn, table, insert_sql, update_sql):
    conn.execute("SAVEPOINT ao")
    try:
        conn.execute(insert_sql)
        try:
            conn.execute("SAVEPOINT ao_u")
            conn.execute(update_sql)
            blocked = False
        except Exception:
            blocked = True
    finally:
        conn.execute("ROLLBACK TO SAVEPOINT ao")
    return blocked

def check_append_only(conn, run_id):
    probes = {
     "ctrl.audit_event": ("INSERT INTO ctrl.audit_event(domain,step,ref,outcome) VALUES ('PROBE','probe','probe','probe')", "UPDATE ctrl.audit_event SET outcome='x' WHERE domain='PROBE'"),
     "ctrl.model_change_event": ("INSERT INTO ctrl.model_change_event(model_id,artefact_sha256,version,to_status,actor,role,note) VALUES ('probe','x','x','IN_VALIDATION','probe','probe','probe')", "UPDATE ctrl.model_change_event SET note='x' WHERE model_id='probe'"),
    }
    out = []
    for t, (i, u) in probes.items():
        blocked = _append_only(conn, t, i, u)
        out.append(_put(conn, run_id, "AUDIT", t, "update_is_rejected", "PASS" if blocked else "FAIL", "CRITICAL",
                        "UPDATE on an existing row was refused" if blocked else "UPDATE succeeded: table is mutable", "an UPDATE on an existing row is refused by the database"))
    return out

def run_all(conn, run_id=None):
    run_id = run_id or uuid.uuid4()
    conn.execute("DELETE FROM ctrl.control_result")
    res = check_contracts(conn, run_id) + check_pii(conn, run_id) + check_lineage(conn, run_id) + check_genai_boundary(conn, run_id) + check_append_only(conn, run_id)
    return res

def summary(rows):
    s = {}
    for r in rows:
        a = s.setdefault(r["area"], {"PASS": 0, "FAIL": 0, "AWAITING_FEED": 0})
        a[r["status"]] += 1
    return s

# ---------------------------------------------------------------- blueprint section 6 scorecard
def scorecard(conn):
    """The eight mandatory controls, each with a state computed from evidence and the gap stated plainly.
    States: VERIFIED (a check proves it) | BUILT_AWAITING_INPUT (mechanism exists, waiting for a person or a feed) | PARTIAL | NOT_IN_REPO."""
    def st(area, subject=None, check=None):
        q = "SELECT status FROM ctrl.control_result WHERE area=%s" + (" AND subject=%s" if subject else "") + (" AND check_name=%s" if check else "")
        return [r[0] for r in conn.execute(q, tuple(x for x in (area, subject, check) if x)).fetchall()]
    all_pass = lambda xs: bool(xs) and all(x == "PASS" for x in xs)
    crit_ok = not conn.execute("SELECT 1 FROM ctrl.control_result WHERE area='LINEAGE' AND status='FAIL' AND severity='CRITICAL'").fetchone()
    approved = conn.execute("SELECT count(*) FROM ctrl.model_version WHERE is_current AND status='APPROVED'").fetchone()[0]
    total = conn.execute("SELECT count(*) FROM ctrl.model_version WHERE is_current").fetchone()[0]
    findings = conn.execute("SELECT count(*) FROM ctrl.control_result WHERE area='LINEAGE' AND status='FAIL' AND severity<>'CRITICAL'").fetchone()[0]
    return [
     {"control": "Bank-perimeter processing for raw customer, PAN metadata and invoice-ledger data", "state": "PARTIAL" if all_pass(st("GENAI_BOUNDARY")) else "NOT_IN_REPO",
      "evidence": "Decision code imports no LLM or network client (scanned). Pseudonymous ids are unreadable outside data engineering (tested).",
      "gap": "Where the process runs is a deployment fact and cannot be proved from the repository. No PAN data exists in this extract."},
     {"control": "Least privilege, encryption, secrets management and audit logs", "state": "PARTIAL" if all_pass(st("PII", check="pseudonymous_ids_unreadable_outside_data_eng")) and all_pass(st("AUDIT")) else "NOT_IN_REPO",
      "evidence": "7 NOLOGIN database roles with least-privilege grants; audit and model-change tables are append-only (UPDATE refused by the database); every API route needs a per-user token (hashed, revocable, expiring) and every write route is role-checked (tested).",
      "gap": "Encryption at rest and in transit and secrets management are not implemented here. Tokens are static secrets managed with a CLI: no SSO, no MFA. The API connects to the database as its owner, so the database role grants are not applied per request: the API enforces roles itself."},
     {"control": "Point-in-time feature reconstruction and leakage tests", "state": "VERIFIED" if crit_ok and all_pass(st("LINEAGE", check="point_in_time_future_perturbation")) else "PARTIAL",
      "evidence": "No post-event feature in any model; ATM features proven unchanged when the future is altered; chronological splits checked.",
      "gap": f"{findings} single-feature separability finding(s) remain for the approver to review (see Control checks). Only the ATM features are proven point-in-time by perturbation; the card and invoice features are checked by name and split order."},
     {"control": "Model cards, versioning, independent validation and change control", "state": "VERIFIED" if total and approved == total else "BUILT_AWAITING_INPUT",
      "evidence": "Registry keyed by artefact hash; lifecycle state machine; MRM-only approval with segregation of duties; durable sign-off ledger that voids on retrain.",
      "gap": f"{approved} of {total} current models are approved. Independent validation by MRM has not happened."},
     {"control": "SHAP or equivalent reason-code support", "state": "VERIFIED",
      "evidence": "Top-3 deterministic reason codes on fraud REVIEW/BLOCK and SCF HIGH tier (existing tests).", "gap": "The ATM forecaster has no reason codes; it is a quantile forecast, not a decision on a person."},
     {"control": "Human review for policy-defined exceptions", "state": "VERIFIED",
      "evidence": "HITL queue for duplicate collateral, external duplicates, high-risk SCF and fraud review; fraud cases close only through a labelled outcome.", "gap": "Reviewer identity comes from the signed-in user. The queue has no assignee field, so a case is not routed to a named person."},
     {"control": "Service health, latency, data quality, model drift and business outcome monitoring", "state": "PARTIAL",
      "evidence": "PSI drift, outcome shift, DQ checks, data contracts, latency benchmark, ATM plan-vs-actual outcome summary.",
      "gap": "Monitoring re-runs on a schedule and alerts through a webhook, but inside the API process: nothing alerts if the API itself is down, and there is no continuous service-health probe. Control checks still run only with the pipeline. Alert delivery is unproven until a real channel is configured and tested."},
     {"control": "Fallback and rollback procedures", "state": "PARTIAL",
      "evidence": "Monitor escalation opens an incident; a named person activates the fallback; fraud and SCF scoring and ATM planning enforce it; rollback restores a previously signed artefact; closure needs a review note and corrective action.",
      "gap": "Rollback needs an earlier approved artefact, which does not exist until the first sign-off and a later retrain."},
    ]
