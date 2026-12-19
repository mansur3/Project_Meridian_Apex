"""Meridian API: reads the live Postgres control plane and exposes real-time scoring, gate checks, extraction and HITL actions."""
import ast, json, os, time, threading, datetime as dt
from contextlib import asynccontextmanager
import joblib, numpy as np, pandas as pd, psycopg
from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from . import alerts, scheduler, assumptions, atm_flow, audit, auth, cit, controls, incidents, mrm, roadmap, fraud_flow, merchant_flow, registry, scf_flow, db, fraud, scf_late, extraction, merchant, ledger
from .fingerprint import invoice_fingerprint

S = {}
LOCK = threading.Lock()

def _open_conn():
    c = db.connect(S["srv"]); c.autocommit = True
    return c

def _ensure_conn():
    """A hosted database drops idle connections (Neon scales to zero when unused) and a serverless instance can sit idle between requests.
    A connection unused for 30 seconds is checked, and replaced if it is gone."""
    if time.monotonic() - S.get("used", 0) < 30 and not S["conn"].closed and not S["conn"].broken:
        S["used"] = time.monotonic(); return
    with LOCK:
        try:
            if S["conn"].closed or S["conn"].broken: raise psycopg.OperationalError("connection is closed")
            S["conn"].execute("SELECT 1")
        except psycopg.Error:
            try: S["conn"].close()
            except Exception: pass
            S["conn"] = _open_conn()
        S["used"] = time.monotonic()

@asynccontextmanager
async def lifespan(app):
    S["srv"] = db.server()
    S["conn"] = _open_conn(); S["used"] = time.monotonic()
    S["fraud"] = joblib.load(fraud.BUNDLE); S["scf"] = joblib.load(scf_late.BUNDLE)
    # warm the SHAP explainers so the first real request is not a cold start
    fraud.score_one(S["fraud"], dict(amount=500, avg_30d=100, declines=0, chargebacks=0, hour=12, dow=2, merchant_category=S["fraud"]["cats"]["merchant_category"][0], channel="Online", browser="Chrome"))
    c = S["scf"]["cats"]; scf_late.score_one(S["scf"], dict(total_amount=1000, terms_days=30, days_ship_sched=2, shipping_mode=c["shipping_mode"][0], category_name=c["category_name"][0], customer_segment=c["customer_segment"][0], market=c["market"][0], order_region=c["order_region"][0], pay_type=c["pay_type"][0], order_channel=c["order_channel"][0]))
    S["res"] = json.loads((db.ROOT / "reports" / "run_results.json").read_text())
    S["sched"] = scheduler.Scheduler(lambda kind: scheduler.run_cycle(S["conn"], S["res"]["atm"], LOCK, kind), scheduler._interval())
    S["sched"].start()
    yield
    S["sched"].stop()
    S["conn"].close()

TRUSTED_PROXIES = set((os.environ.get("MERIDIAN_TRUSTED_PROXIES") or "127.0.0.1,::1").split(","))

def _client_key(request: Request):
    host = request.client.host if request.client else "unknown"
    xff = request.headers.get("x-forwarded-for")
    # On Vercel the platform sets x-forwarded-for to the real client address (it overwrites anything the client sent), and the connecting
    # host is a platform address that is not fixed, so the header is believed there. Elsewhere only a configured proxy is believed.
    trusted = host in TRUSTED_PROXIES or bool(os.environ.get("VERCEL"))
    return xff.split(",")[0].strip() if xff and trusted else host     # the dashboard proxy is the only caller we believe about X-Forwarded-For

def _audit_auth(request, step, outcome, detail=None):
    try:
        with LOCK:
            audit.write(S["conn"], "AUTH", _client_key(request), [{"step": step, "outcome": outcome, "detail": {"method": request.method, "path": request.url.path, **(detail or {})}}])
    except Exception:
        pass                                      # never let audit trouble turn a denial into an allow or a 500

def _deny(status, code, message, headers=None):
    return HTTPException(status, {"code": code, "message": message}, headers=headers)

def guard(request: Request):
    """Runs before every route. Authenticates the caller, then authorises the route. Fails closed."""
    _ensure_conn()
    route = request.scope.get("route"); path = getattr(route, "path", request.url.path)
    if request.method == "OPTIONS" or (request.method, path) in auth.PUBLIC:
        return
    key = _client_key(request)
    if auth.THROTTLE.blocked(key):
        raise _deny(429, "TOO_MANY_FAILURES", "Too many failed sign-in attempts from this address; wait a minute", {"Retry-After": str(auth.WINDOW_S)})
    token = auth.bearer(request.headers.get("authorization"))
    try:
        if not token:
            raise auth.AuthError(401, "AUTH_REQUIRED", "Sign in: send 'Authorization: Bearer <token>'")
        ident = auth.verify(token)
    except auth.AuthError as e:
        if token:                                 # a missing token is a client that has not signed in; a wrong one is a failed attempt
            auth.THROTTLE.fail(key); _audit_auth(request, "AUTH_FAILED", getattr(e, "reason", e.code))
            if auth.THROTTLE.blocked(key): _audit_auth(request, "THROTTLED", "BLOCKED", {"window_s": auth.WINDOW_S})
        raise _deny(e.status, e.code, e.message, {"WWW-Authenticate": "Bearer"})
    allowed = auth.required_roles(request.method, path)
    if allowed is None:
        _audit_auth(request, "NO_POLICY", "DENIED", {"user": ident.user_id}); raise _deny(403, "NO_POLICY", "This write route has no authorisation policy, so it is denied")
    try:
        role = auth.check_roles(ident, allowed, request.path_params)
    except auth.AuthError as e:
        _audit_auth(request, "FORBIDDEN", "DENIED", {"user": ident.user_id, "roles": list(ident.roles)}); raise _deny(e.status, e.code, e.message)
    request.state.identity, request.state.acting_role = ident, role

def _who(request: Request, claimed=None):
    """The signed-in user. A name in the request body is optional, and must match."""
    ident = request.state.identity
    if not auth.claim_ok(ident, claimed):
        raise _deny(400, "IDENTITY_MISMATCH", "The name in the request does not match the signed-in user; identity comes from the token")
    return ident

def _role(request: Request, requested, allowed):
    ident = request.state.identity
    if requested:
        if requested not in ident.roles or requested not in allowed:
            raise _deny(403, "ROLE_NOT_PERMITTED", f"You cannot act as {requested} here")
        return requested
    return next(r for r in allowed if r in ident.roles)

app = FastAPI(title="Project Meridian API", lifespan=lifespan, dependencies=[Depends(guard)], docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(CORSMiddleware, allow_origins=(os.environ.get("MERIDIAN_CORS_ORIGINS") or "http://localhost:3000,http://127.0.0.1:3000").split(","),
                   allow_methods=["GET", "POST"], allow_headers=["authorization", "content-type"])

def q(sql, params=None):
    with LOCK:
        cur = S["conn"].execute(sql, params)
        if cur.description is None:
            return []
        cols = [c.name for c in cur.description]
        return [{k: (float(v) if hasattr(v, "as_tuple") else v.isoformat() if isinstance(v, (dt.date, dt.datetime)) else v) for k, v in zip(cols, r)} for r in cur.fetchall()]

def one(sql, params=None):
    r = q(sql, params); return r[0] if r else None

@app.get("/api/health")
def health():
    """Public. Says only whether the service and its database answer: no versions, counts or paths."""
    return {"ok": one("SELECT 1 AS ok")["ok"] == 1}

@app.get("/api/auth/status")
def auth_status():
    """Public. Lets the sign-in screen say what to do when nobody has been provisioned yet."""
    return {"users_configured": bool(auth.load_users())}

@app.get("/api/auth/me")
def auth_me(request: Request):
    return request.state.identity.public()

@app.get("/api/overview")
def overview():
    r = S["res"]
    gate = {x["decision"]: x["n"] for x in q("SELECT decision, count(*) n FROM ctrl.funding_decision GROUP BY 1")}
    rec = {x["status"]: x["n"] for x in q("SELECT status, count(*) n FROM ctrl.reconciliation GROUP BY 1")}
    hitl = {x["status"]: x["n"] for x in q("SELECT status, count(*) n FROM ctrl.hitl_queue GROUP BY 1")}
    fl = {f["service_level"]: f for f in r["atm"]["frontier"]}
    return {"gate": gate, "scf": r["scf"], "fraud": r["fraud"], "atm": {"legacy": r["atm"]["legacy"], "q85": fl[0.85], "q95": fl[0.95], "n_atms": r["atm"]["n_atms"], "network_size": int(A()["atm_network_size"]), "test_days": one("SELECT count(DISTINCT log_date) n FROM ctrl.atm_forecast")["n"]},
            "merchant": r["merchant"], "reconciliation": rec, "hitl": hitl, "settlement": r["settlement_true"], "recovery": r["recovery"],
            "cit": {k: r["cit"][k] for k in ("plan_date", "atms_planned", "total_km", "total_truck_cost", "max_stops", "cash_to_load_model", "cash_to_load_legacy")},
            "monitor": {s: sum(m["status"] == s for m in r["monitor"]) for s in ("OK", "WARN", "ESCALATE")}, "tests": test_count(), "assumptions": A()}

def A():
    return assumptions.load(S["conn"])

def test_count():
    """Counted from the test files on disk, so the number moves when tests are added."""
    n = 0
    for f in (db.ROOT / "tests").glob("test_*.py"):
        n += sum(isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef)) and x.name.startswith("test_") for x in ast.walk(ast.parse(f.read_text(encoding="utf-8"))))
    return n

@app.get("/api/assumptions")
def assumptions_view():
    return q("SELECT key, value, unit, label, owner, source, kind FROM ctrl.assumption ORDER BY kind, key")

# ---------------- SCF ----------------
@app.get("/api/scf")
def scf_view():
    r = S["res"]
    return {"kpi": r["scf"], "late": r["scf_late"], "overdue_model": r["scf_overdue"], "settlement": r["settlement_true"], "registry": r["registry"],
            "gate": q("SELECT decision, count(*) n FROM ctrl.funding_decision GROUP BY 1 ORDER BY 2 DESC"),
            "exposure": q("SELECT * FROM mart.duplicate_exposure ORDER BY blocked_amount DESC"),
            "adverse_action": q("""SELECT a.invoice_number, a.vendor_id, a.decision, a.reason_code, a.reason, i.total_amount AS amount, i.currency
                                   FROM mart.adverse_action a JOIN raw.ar_invoices i USING(invoice_row_id) WHERE a.decision='BLOCK_DUPLICATE_COLLATERAL'
                                   ORDER BY i.total_amount DESC LIMIT 12"""),
            "tiers": q("SELECT tier, count(*) n FROM ctrl.scf_late_score GROUP BY 1"),
            "late_by_mode": q("SELECT shipping_mode, round(100.0*avg(late_delivery),1)::float AS late_pct, count(*) n FROM raw.erp_orders GROUP BY 1 ORDER BY 2 DESC"),
            "by_mode_tier": q("""SELECT e.shipping_mode, s.tier, count(*) n FROM ctrl.scf_late_score s JOIN raw.ar_invoices i USING(invoice_row_id)
                                 JOIN raw.erp_orders e USING(order_item_id) GROUP BY 1,2 ORDER BY 1,2""")}

class GateIn(BaseModel):
    vendor_id: str; customer_id: str; invoice_number: str; amount: float

@app.get("/api/scf/examples")
def scf_examples():
    cols = "i.vendor_id, i.customer_id, i.invoice_number, i.total_amount AS amount, i.currency, i.order_item_id"
    dup = one(f"SELECT {cols} FROM ctrl.funding_decision d JOIN raw.ar_invoices i USING(invoice_row_id) WHERE d.decision='BLOCK_DUPLICATE_COLLATERAL' ORDER BY i.total_amount DESC LIMIT 1")
    ext = one(f"SELECT {cols} FROM ctrl.external_registry_check x JOIN raw.ar_invoices i USING(invoice_row_id) ORDER BY i.total_amount DESC LIMIT 1")
    ok = one(f"SELECT {cols} FROM ctrl.funding_decision d JOIN raw.ar_invoices i USING(invoice_row_id) WHERE d.decision='ELIGIBLE' AND i.invoice_row_id NOT IN (SELECT invoice_row_id FROM ctrl.external_registry_check) ORDER BY i.invoice_row_id OFFSET 777 LIMIT 1")
    return {"duplicate": dup, "external": ext, "clean": ok}

@app.post("/api/scf/gate-check")
def gate_check(b: GateIn):
    fp = invoice_fingerprint(b.vendor_id, b.customer_id, b.invoice_number, b.amount)
    own = one("""SELECT r.first_invoice_row_id, i.invoice_number, i.total_amount, i.currency, i.invoice_date, i.order_item_id FROM ctrl.collateral_registry r
                 JOIN raw.ar_invoices i ON i.invoice_row_id=r.first_invoice_row_id WHERE r.fingerprint=%s""", (fp,))
    ext = one("SELECT registry, other_lender, other_amount FROM ctrl.external_registry_check WHERE fingerprint=%s", (fp,))
    verdict = "BLOCK_DUPLICATE_COLLATERAL" if own else "HOLD_EXTERNAL_DUPLICATE" if ext else "ELIGIBLE"
    return {"fingerprint": fp, "verdict": verdict, "internal_owner": own, "external_hit": ext,
            "note": "Read-only check. Funding writes go through ctrl.run_funding_gate / registry constraint."}

class ScfIn(BaseModel):
    total_amount: float; terms_days: int; days_ship_sched: int; shipping_mode: str; category_name: str; customer_segment: str
    market: str; order_region: str; pay_type: str; order_channel: str

@app.post("/api/scf/score")
def scf_score(b: ScfIn):
    t = time.perf_counter()
    with LOCK:
        fb = incidents.active_fallback(S["conn"], "scf_late"); gmode = mrm.mode(S["conn"], "scf_late", fb)
    if fb:
        return {"late_probability": None, "tier": "UNSCORED", "policy_override": None, "model_version": "fallback", "reasons": [], "latency_ms": 0.0, "governance_mode": gmode,
                "note": "Late-delivery model is in fallback: every invoice goes to an underwriter."}
    out = scf_late.score_one(S["scf"], b.model_dump()); out["latency_ms"] = (time.perf_counter() - t) * 1000; out["governance_mode"] = gmode
    return out

@app.get("/api/scf/options")
def scf_options():
    c = S["scf"]["cats"]; return {k: c[k] for k in c}

class ExtractIn(BaseModel):
    text: str; enqueue: bool = False

@app.post("/api/extract")
def extract(b: ExtractIn):
    ex = extraction.RuleExtractor().extract(b.text)
    with LOCK:
        decision, why, fp = extraction.route(S["conn"], ex)
        if b.enqueue and decision == "HITL":
            extraction.enqueue(S["conn"], ex.fields.get("invoice_number") or "UNKNOWN", ex, why)
    return {"fields": ex.fields, "confidence": ex.confidence, "decision": decision, "reasons": why, "fingerprint": fp, "extractor": "RuleExtractor (stand-in; VLM must pass golden harness)"}

@app.get("/api/extract/golden")
def golden():
    with LOCK:
        r = extraction.golden_eval(S["conn"])
        r["samples"] = [{"kind": c["kind"], "text": c["text"]} for c in extraction.golden_cases(S["conn"])][:25]
    return r

class SubmitIn(BaseModel):
    text: str | None = None; fields: dict | None = None; order_item_id: int | None = None
    terms_days: int = 30; payment_status: str = "Pending"; order_channel: str | None = None
    dry_run: bool = True
    simulate_new_order_like: int | None = None     # dry-run only: clone this ERP order under a fresh id so the happy path can be shown

@app.post("/api/scf/submit")
def scf_submit(b: SubmitIn):
    """Blueprint section 2: one invoice through every control, in order, with a step trace. dry_run (default) saves nothing."""
    req = b.model_dump(exclude={"dry_run", "simulate_new_order_like"})
    if b.simulate_new_order_like is not None and not b.dry_run:
        raise HTTPException(400, "simulate_new_order_like is only allowed with dry_run")
    with LOCK:
        if not S.get("registry"):
            S["registry"] = registry.build_sandbox(S["conn"])
        if b.simulate_new_order_like is None:
            return scf_flow.submit(S["conn"], S["scf"], S["registry"], req, A(), dry_run=b.dry_run)
        out = {}
        with S["conn"].transaction():
            nid = S["conn"].execute("SELECT max(order_item_id)+1 FROM raw.erp_orders").fetchone()[0]
            S["conn"].execute("""INSERT INTO raw.erp_orders(order_item_id, order_id, shipping_mode, days_ship_sched, category_name, customer_segment, market, order_region, pay_type, order_status)
                                 SELECT %s, order_id, shipping_mode, days_ship_sched, category_name, customer_segment, market, order_region, pay_type, order_status
                                 FROM raw.erp_orders WHERE order_item_id=%s""", (nid, b.simulate_new_order_like))
            req["order_item_id"] = nid
            out = scf_flow.submit(S["conn"], S["scf"], S["registry"], req, A(), dry_run=True)
            raise psycopg.Rollback()
        return out

@app.get("/api/scf/submissions")
def scf_submissions():
    return q("SELECT submission_id, received_at, outcome, fingerprint, invoice_row_id FROM ctrl.scf_submission ORDER BY submission_id DESC LIMIT 20")

@app.get("/api/audit")
def audit_view(domain: str | None = None, ref: str | None = None, limit: int = 100):
    return q("SELECT event_id, at, domain, step, ref, outcome, detail FROM ctrl.audit_event WHERE (%s::text IS NULL OR domain=%s) AND (%s::text IS NULL OR ref=%s) ORDER BY event_id DESC LIMIT %s",
             (domain, domain, ref, ref, min(limit, 500)))

# ---------------- Fraud ----------------
@app.get("/api/fraud")
def fraud_view():
    r = S["res"]
    sep = one("""SELECT min(transaction_amount/avg_txn_amount_30d) FILTER (WHERE is_fraud=1) AS fraud_min_ratio, max(transaction_amount/avg_txn_amount_30d) FILTER (WHERE is_fraud=0) AS legit_max_ratio
                 FROM raw.card_events WHERE avg_txn_amount_30d > 0""")
    return {"metrics": r["fraud"], "recovery": r["recovery"], "review_cost_each": A()["fraud_review_cost"], "separation": sep,
            "alerts": q("""SELECT s.transaction_id, s.score, s.action, e.channel, e.transaction_amount AS amount, e.merchant_category, e.is_fraud,
                           (SELECT jsonb_agg(jsonb_build_object('code',c.reason_code,'text',c.reason_text,'shap',round(c.shap_value::numeric,3)) ORDER BY c.rank)
                            FROM ctrl.reason_code c WHERE c.decision_ref=s.transaction_id AND c.domain='FRAUD') AS reasons
                           FROM ctrl.fraud_score s JOIN raw.card_events e USING(transaction_id) WHERE s.action<>'ALLOW' ORDER BY s.score DESC, e.transaction_amount DESC LIMIT 25"""),
            "by_channel": q("SELECT channel, count(*) n, sum(is_fraud) frauds, round(100.0*avg(is_fraud),2) rate_pct, round(100.0*avg((browser IS NULL)::int),1) browser_null_pct FROM raw.card_events GROUP BY 1 ORDER BY 1"),
            "reason_mix": q("SELECT reason_code, min(reason_text) example, count(*) n FROM ctrl.reason_code WHERE domain='FRAUD' GROUP BY 1 ORDER BY 3 DESC")}

class TxnIn(BaseModel):
    amount: float; avg_30d: float; declines: int = 0; chargebacks: int = 0; hour: int = 12; dow: int = 2
    merchant_category: str = "Electronics"; channel: str = "Online"; browser: str | None = None

@app.post("/api/fraud/score")
def fraud_score(b: TxnIn):
    t = time.perf_counter()
    with LOCK:
        fb = incidents.active_fallback(S["conn"], "fraud_lgbm"); gmode = mrm.mode(S["conn"], "fraud_lgbm", fb)
    out = incidents.fraud_fallback_score(b.model_dump(), float(A().get("fraud_fallback_amt_ratio", 3.0))) if fb else fraud.score_one(S["fraud"], b.model_dump())
    out["latency_ms"] = (time.perf_counter() - t) * 1000; out["governance_mode"] = gmode
    return out

@app.get("/api/fraud/options")
def fraud_options():
    c = S["fraud"]["cats"]; return {"merchant_category": c["merchant_category"], "channel": c["channel"], "browser": [x for x in c["browser"] if x not in ("NOT_APPLICABLE", "MISSING_ONLINE")]}

@app.get("/api/fraud/benchmark")
def fraud_bench(n: int = 200):
    rng = np.random.default_rng(0); cats = S["fraud"]["cats"]; lat = []; mdl = []; exp = []
    fraud.score_one(S["fraud"], dict(amount=500, avg_30d=100, declines=0, chargebacks=0, hour=12, dow=2, channel="Online", merchant_category=cats["merchant_category"][0], browser="Chrome"))  # warm-up
    for _ in range(n):
        amt = float(rng.uniform(20, 900)); ch = str(rng.choice(["Online", "In-Store", "ATM"]))
        t = time.perf_counter()
        r_ = fraud.score_one(S["fraud"], dict(amount=amt, avg_30d=float(rng.uniform(40, 300)), declines=int(rng.integers(0, 4)), chargebacks=int(rng.integers(0, 3)), hour=int(rng.integers(0, 24)), dow=int(rng.integers(0, 7)),
                                         merchant_category=str(rng.choice(cats["merchant_category"])), channel=ch, browser=str(rng.choice(["Chrome", "Safari"])) if ch == "Online" else None))
        lat.append((time.perf_counter() - t) * 1000); mdl.append(r_["model_ms"]); exp.append(r_["explain_ms"])
    a, m_, e_ = np.array(lat), np.array(mdl), np.array(exp)
    return {"n": n, "p50_ms": float(np.percentile(a, 50)), "p95_ms": float(np.percentile(a, 95)), "p99_ms": float(np.percentile(a, 99)),
            "model_p50_ms": float(np.percentile(m_, 50)), "model_p99_ms": float(np.percentile(m_, 99)), "explain_p50_ms": float(np.percentile(e_, 50)),
                               "note": "Single-process, includes SHAP explanation. Policy RFC-042 envelope for in-VPC GBDT: 1-50 ms."}

class AuthIn(BaseModel):
    amount: float; avg_30d: float; merchant_category: str; channel: str
    transaction_id: str | None = None; declines: int = 0; chargebacks: int = 0; hour: int | None = None; dow: int | None = None
    browser: str | None = None; event_ts: str | None = None; dry_run: bool = False

@app.post("/api/fraud/authorize")
def fraud_authorize(b: AuthIn):
    """Blueprint section 3: one payment authorization. Persists the decision, case and audit trail unless dry_run."""
    ev = b.model_dump(exclude={"dry_run"}, exclude_none=True)
    with LOCK:
        return fraud_flow.authorize(S["conn"], S["fraud"], ev, A(), dry_run=b.dry_run)

class OutcomeIn(BaseModel):
    transaction_id: str; outcome: str; by: str | None = None; amount_lost: float = 0; recovered: float = 0; source: str = "INVESTIGATOR"; note: str | None = None

@app.post("/api/fraud/outcome")
def fraud_outcome(b: OutcomeIn, request: Request):
    who = _who(request, b.by)
    try:
        with LOCK:
            return fraud_flow.record_outcome(S["conn"], b.transaction_id, b.outcome, who.label, b.amount_lost, b.recovered, b.source, b.note)
    except LookupError as e:
        raise HTTPException(404, str(e))
    except ValueError as e:
        raise HTTPException(400, str(e))

@app.get("/api/fraud/economics")
def fraud_economics():
    return {"live": one("SELECT * FROM mart.fraud_live_economics"), "batch": one("SELECT * FROM mart.fraud_net_savings"),
            "recent": q("""SELECT d.transaction_id, d.decided_at, d.channel, d.amount, d.probability, d.action, l.label FROM ctrl.fraud_decision d
                           LEFT JOIN ctrl.fraud_label l USING (transaction_id) ORDER BY d.decided_at DESC LIMIT 10""")}

@app.get("/api/fraud/examples")
def fraud_examples():
    """Real transactions from the extract, so a person can see what the flow does with them and what really happened."""
    cols = """e.transaction_id, e.transaction_amount AS amount, e.avg_txn_amount_30d AS avg_30d, e.num_declined_30d AS declines, e.num_chargebacks_ever AS chargebacks,
              extract(hour FROM e.event_ts)::int AS hour, extract(dow FROM e.event_ts)::int AS dow, e.merchant_category, e.channel, e.browser, e.is_fraud, s.action AS batch_action"""
    base = f"SELECT {cols} FROM ctrl.fraud_score s JOIN raw.card_events e USING(transaction_id) WHERE "
    return {"everyday": one(base + "s.action='ALLOW' AND e.is_fraud=0 AND e.channel='In-Store' ORDER BY e.transaction_id OFFSET 100 LIMIT 1"),
            "caught_online": one(base + "s.action<>'ALLOW' AND e.is_fraud=1 AND e.channel='Online' ORDER BY s.score DESC LIMIT 1"),
            "caught_offline": one(base + "s.action<>'ALLOW' AND e.is_fraud=1 AND e.channel<>'Online' ORDER BY s.score DESC LIMIT 1"),
            "false_alarm": one(base + "s.action<>'ALLOW' AND e.is_fraud=0 ORDER BY s.score DESC LIMIT 1")}

# ---------------- Merchant ----------------
@app.get("/api/merchant")
def merchant_view():
    with LOCK:
        m = merchant.clock_stolen(S["conn"]); k = merchant_flow.kpis(S["conn"])
    a = A()
    return {"clock": m, "policy": {"sla_days": int(a["merchant_sla_days"]), "alert_transit_days": int(a["merchant_alert_transit_days"])}, "kpis": k,
            "attention": q("SELECT merchant_id, kind, since, detail FROM merch.attention ORDER BY since LIMIT 50"),
            "alerts": q("""SELECT a.merchant_id, a.detail, c.contract_signed_at, s.carrier_pod_at FROM merch.alert a JOIN merch.merchant_contract c USING(merchant_id)
                           JOIN merch.terminal_shipment s USING(merchant_id) ORDER BY (s.carrier_pod_at-c.contract_signed_at) DESC, a.merchant_id LIMIT 20"""),
            "states": q("SELECT sla_state, count(*) n FROM merch.activation_sla GROUP BY 1")}

@app.get("/api/merchant/{merchant_id}")
def merchant_detail(merchant_id: str):
    with LOCK:
        t = merchant_flow.timeline(S["conn"], merchant_id)
    if not t: raise HTTPException(404, "unknown merchant")
    return t

def _mres(r):
    if not r.get("ok", True): raise HTTPException(422, {"code": r["code"], "reason": r["reason"]})
    return r

class ContractIn(BaseModel):
    signed_at: str | None = None; merchant_id: str | None = None

@app.post("/api/merchant/contract")
def merchant_contract(b: ContractIn):
    with LOCK: return _mres(merchant_flow.register_contract(S["conn"], A(), b.signed_at, b.merchant_id))

class ShipIn(BaseModel):
    merchant_id: str; event_type: str; at: str; carrier: str | None = None; tracking_id: str | None = None; proof_ref: str | None = None; note: str | None = None

@app.post("/api/merchant/event")
def merchant_event(b: ShipIn):
    """Dispatch, customs and proof-of-delivery events. A POD needs evidence; the first valid one starts the SLA clock."""
    with LOCK: return _mres(merchant_flow.record_event(S["conn"], A(), b.merchant_id, b.event_type, b.at, b.carrier, b.tracking_id, b.proof_ref, b.note))

class TxnIn(BaseModel):
    merchant_id: str; txn_id: str; at: str; amount: float; status: str = "APPROVED"

@app.post("/api/merchant/transaction")
def merchant_txn(b: TxnIn):
    """The first approved transaction after delivery completes activation."""
    with LOCK: return _mres(merchant_flow.record_transaction(S["conn"], A(), b.merchant_id, b.txn_id, b.at, b.amount, b.status))

class CancelIn(BaseModel):
    merchant_id: str; reason: str

@app.post("/api/merchant/cancel")
def merchant_cancel(b: CancelIn):
    with LOCK: return _mres(merchant_flow.cancel(S["conn"], b.merchant_id, b.reason))

# ---------------- ATM / CIT ----------------
@app.get("/api/atm")
def atm_view():
    r = S["res"]; a = A()
    series = q("""SELECT log_date, sum(actual) actual, sum(legacy_position) legacy, sum(model_position) model FROM ctrl.atm_forecast GROUP BY 1 ORDER BY 1""")
    dry = one("""SELECT count(DISTINCT f.atm_id) FILTER (WHERE actual > legacy_position) AS legacy_atms, count(DISTINCT f.atm_id) FILTER (WHERE actual > model_position) AS model_atms,
                        count(DISTINCT f.atm_id) AS tested
                 FROM ctrl.atm_forecast f JOIN raw.atm_logs l ON l.atm_id=f.atm_id AND l.log_date=f.log_date WHERE l.is_weekend=1""")
    return {"legacy": r["atm"]["legacy"], "model": r["atm"]["model"], "frontier": r["atm"]["frontier"], "series": series, "cit": r["cit"], "test_window": r["atm"]["test_window"],
            "n_atms": r["atm"]["n_atms"], "network_size": int(a["atm_network_size"]), "test_days": len(series), "assumptions": a, "weekend_dry": dry,
            "policy_mode": "FALLBACK" if incidents.active_fallback(S["conn"], "atm_q85") == "LEGACY_POLICY" else "MODEL", "plan_policy_mode": r["cit"].get("policy_mode", "MODEL"), "priorities": r["cit"].get("priority_counts", {}), "cash_sources": r["cit"].get("cash_source_counts", {}), "feeds": atm_flow.feed_status(S["conn"]),
            "urgent": q("""SELECT atm_id, cluster_id, stop_seq, cash_to_load, available, target, cash_source FROM ctrl.dispatch_plan WHERE priority='URGENT'
                           ORDER BY available/NULLIF(target,0), atm_id LIMIT 15"""),
            "outcomes": q("SELECT * FROM mart.atm_outcomes ORDER BY plan_date DESC LIMIT 7")}

class BalanceRows(BaseModel):
    rows: list[dict]; source: str = "VAULT_FEED"

@app.post("/api/atm/balances")
def atm_balances(b: BalanceRows):
    try:
        with LOCK: return atm_flow.ingest_balances(S["conn"], pd.DataFrame(b.rows), b.source)
    except ValueError as e:
        raise HTTPException(422, str(e))

@app.post("/api/atm/replan")
def atm_replan():
    """Rebuild tomorrow's plan from the latest balances. Refused once trucks have been recorded against the plan."""
    try:
        with LOCK:
            S["res"]["cit"] = cit.plan(S["conn"])       # in-memory snapshot only; the pipeline rewrites run_results.json
            c = S["res"]["cit"]
        return {"plan_date": c["plan_date"], "atms_planned": c["atms_planned"], "priorities": c["priority_counts"], "cash_sources": c["cash_source_counts"],
                "total_km": c["total_km"], "total_truck_cost": c["total_truck_cost"], "violations": len(c["violations"])}
    except RuntimeError as e:
        raise HTTPException(409, str(e))

class ExecIn(BaseModel):
    plan_date: str; atm_id: str; loaded_amount: float; loaded_at: str; by: str | None = None

def _ares(r):
    if not r.get("ok", True): raise HTTPException(422, {"code": r["code"], "reason": r["reason"]})
    return r

@app.post("/api/atm/execution")
def atm_execution(b: ExecIn, request: Request):
    who = _who(request, b.by)
    with LOCK: return _ares(atm_flow.record_execution(S["conn"], b.plan_date, b.atm_id, b.loaded_amount, b.loaded_at, who.label))

class RouteActIn(BaseModel):
    plan_date: str; cluster_id: int; actual_km: float; actual_cost: float

@app.post("/api/atm/route-actual")
def atm_route_actual(b: RouteActIn):
    with LOCK: return _ares(atm_flow.record_route_actual(S["conn"], b.plan_date, b.cluster_id, b.actual_km, b.actual_cost))

class StockIn(BaseModel):
    atm_id: str; started_at: str; ended_at: str | None = None; source: str = "CIT_OPS"

@app.post("/api/atm/stockout")
def atm_stockout(b: StockIn):
    with LOCK: return _ares(atm_flow.record_stockout(S["conn"], b.atm_id, b.started_at, b.ended_at, b.source))

# ---------------- Operations: monitoring scheduler and alerts ----------------
@app.get("/api/ops/status")
def ops_status():
    s = S["sched"]
    with LOCK:
        runs = scheduler.history(S["conn"], 8); cnt = alerts.counts(S["conn"])
    ok = [r for r in runs if r["status"] in ("OK", "DEGRADED") and r["finished_at"]]
    last_ok = dt.datetime.fromisoformat(ok[0]["finished_at"]) if ok else None
    overdue = bool(s.enabled and last_ok and (dt.datetime.now(dt.timezone.utc) - last_ok).total_seconds() > 2 * s.interval_s)
    return {"scheduler": {"enabled": s.enabled, "interval_s": s.interval_s, "next_due": dt.datetime.fromtimestamp(s.next_due, dt.timezone.utc).isoformat() if s.next_due else None,
                          "last_ok_at": last_ok.isoformat() if last_ok else None, "overdue": overdue},
            "channel": alerts.public_channel(), "alerts": cnt, "runs": runs,
            "limits": ["The scheduler runs inside the API process: if the API is down, nothing runs and nothing alerts. Keep an external uptime check on /api/health.",
                       "A cycle re-runs monitoring on the data in the database. It does not retrain a model or activate a fallback; those stay human decisions.",
                       "Without MERIDIAN_ALERT_WEBHOOK_URL, alerts are visible in the app only."]}

@app.get("/api/ops/alerts")
def ops_alerts(status: str | None = None):
    if status not in (None, "OPEN", "ACKNOWLEDGED", "CLEARED"): raise HTTPException(422, "status must be OPEN, ACKNOWLEDGED or CLEARED")
    with LOCK: return alerts.listing(S["conn"], status)

@app.post("/api/ops/run-now")
def ops_run_now(request: Request):
    who = _who(request)
    r = S["sched"].trigger("MANUAL")
    if r.get("status") == "SKIPPED": raise HTTPException(409, r["reason"])
    return {**r, "requested_by": who.label}

class AckIn(BaseModel):
    actor: str | None = None

@app.post("/api/ops/alerts/{alert_id}/ack")
def ops_ack(alert_id: int, b: AckIn, request: Request):
    who = _who(request, b.actor)
    return _gov(lambda c: alerts.ack(c, alert_id, who.label))

@app.post("/api/ops/channel-test")
def ops_channel_test(request: Request):
    who = _who(request)
    try:
        return alerts.send_test(S["conn"], who.label, LOCK)
    except mrm.GovernanceError as e:
        raise HTTPException(e.http, {"code": e.code, "message": e.message})

# ---------------- HITL ----------------
@app.get("/api/hitl")
def hitl(status: str = "OPEN", kind: str | None = None):
    """Fraud cases are listed separately (kind=FRAUD_REVIEW) because closing one must also write a fraud label."""
    return q("""SELECT case_id, kind, ref, priority, evidence, status, created_at FROM ctrl.hitl_queue
                WHERE status=%s AND ((%s::text IS NULL AND kind<>'FRAUD_REVIEW') OR kind=%s) ORDER BY (priority='URGENT') DESC, (priority='HIGH') DESC, case_id LIMIT 60""", (status, kind, kind))

class ResolveIn(BaseModel):
    status: str; by: str | None = None; note: str = ""

@app.post("/api/hitl/{case_id}/resolve")
def resolve(case_id: int, b: ResolveIn, request: Request):
    who = _who(request, b.by)
    if b.status not in ("APPROVED", "REJECTED"): raise HTTPException(400, "status must be APPROVED or REJECTED")
    if (one("SELECT kind FROM ctrl.hitl_queue WHERE case_id=%s", (case_id,)) or {}).get("kind") == "FRAUD_REVIEW":
        raise HTTPException(400, "Fraud cases are closed through /api/fraud/outcome so the decision is labelled")
    q("UPDATE ctrl.hitl_queue SET status=%s, resolved_by=%s, resolved_at=now(), resolution_note=%s WHERE case_id=%s", (b.status, who.label, b.note, case_id))
    return {"ok": True}

# ---------------- Governance ----------------
@app.get("/api/governance")
def governance():
    r = S["res"]
    rbac = q("SELECT grantee, table_schema||'.'||table_name AS obj, string_agg(privilege_type, ',' ORDER BY privilege_type) AS priv FROM information_schema.role_table_grants WHERE grantee LIKE 'm\\_%' GROUP BY 1,2 ORDER BY 1,2")
    cards = {k: dict(c) for k, c in r["model_cards"].items()}
    for k, c in cards.items():
        cur = mrm.current(S["conn"], k)
        if cur:
            c["approval"] = cur["status"]
    return {"cards": cards, "monitor": r["monitor"], "dq": r["dq"], "reconciliation": r["reconciliation"], "rbac": rbac,
            "decisions": q("SELECT decision_id, decided_on, context, evidence, decision, risks FROM ctrl.decision_log ORDER BY decision_id")}

@app.get("/api/open-items")
def open_items():
    r = S["res"]; a = A(); f = {"kits": r["merchant_seed"]["kits"], "hits": r["registry"]["hits"], "ex": r["extraction"], "claims": len(r["reconciliation"])}
    roles = one("SELECT count(*) n FROM pg_roles WHERE rolname LIKE 'm\\_%' AND NOT rolcanlogin")["n"]
    n_atm, size = r["atm"]["n_atms"], int(a["atm_network_size"])
    return [
 {"id": "1.5", "epic": "SCF", "item": "Bank cash-ledger feed -> true on-time settlement & DSO", "state": "BUILT_AWAITING_FEED" if r["settlement_true"]["receipts_loaded"] == 0 else "BUILT", "detail": f"{r['settlement_true']['receipts_loaded']:,} cash receipts loaded. True on-time rate and DSO need Treasury data; none invented."},
 {"id": "1.6", "epic": "SCF", "item": "Cross-lender duplicate verification", "state": "SANDBOX", "detail": f"Adapter + HITL routing live; checked {r['registry']['checked']:,} invoices against a sandbox with {f['hits']} seeded hits. Needs a real registry/partner."},
 {"id": "1.7", "epic": "SCF", "item": "Bounded OCR/VLM extraction with HITL", "state": "STAND_IN", "detail": f"Rule-based extractor; {f['ex']['cases']}-case golden gate = {f['ex']['wrong_auto_accepts']} wrong auto-accepts ({f['ex']['gate']}). A VLM must pass the same gate."},
 {"id": "2.2", "epic": "Fraud", "item": "SHAP reason codes per decision", "state": "BUILT", "detail": "LightGBM + TreeExplainer, deterministic, catalogue F01-F09 / S01-S10; adverse-action codes AA-01/02."},
 {"id": "2.3", "epic": "Fraud", "item": "Real-time scoring API", "state": "BUILT", "detail": "POST /api/fraud/score with SHAP; latency benchmark endpoint. Not load-tested beyond a single process."},
 {"id": "2.4", "epic": "Fraud", "item": "Recoveries / chargeback feed -> net savings", "state": "BUILT_AWAITING_FEED" if r["recovery"]["status"] != "LOADED" else "BUILT", "detail": f"mart.fraud_net_savings per policy 3.1 (${a['fraud_review_cost']:.0f}/review). Benefit is gross until recoveries load ({r['recovery']['alerts']} alerts waiting)."},
 {"id": "2.5", "epic": "Fraud", "item": "Reconcile reported vs verified figures", "state": "BUILT", "detail": f"{f['claims']} claims checked: see Reconciliation."},
 {"id": "3.2", "epic": "Merchant", "item": "POD event ingestion", "state": "BUILT", "detail": f"{f['kits']:,} real POS kit orders seeded from ERP; POST /api/merchant/pod for live events."},
 {"id": "3.3", "epic": "Merchant", "item": "Activation workflow + breach alerts", "state": "BUILT_AWAITING_FEED", "detail": f"{int(a['merchant_sla_days'])}-day POD clock, SLA states, transit alerts; activation events not in pack."},
 {"id": "4.3", "epic": "ATM/CIT", "item": "Constrained dispatch optimiser", "state": "BUILT", "detail": f"Balanced <={int(a['cit_max_stops'])} stops, 2-opt, ${a['cit_truck_day']:.0f}/day + ${a['cit_per_mile']:.2f}/mile, capacity/shift checks. Road factor/speed/capacity are assumptions (see Assumptions)."},
 {"id": "4.4", "epic": "ATM/CIT", "item": f"Full {size:,}-ATM network + balance/dispatch history", "state": "CONTRACT_ONLY", "detail": f"raw.atm_balance schema defined. Data not in pack ({n_atm} of {size:,} ATMs): dispatch uses a carry-over twin."},
 {"id": "5.2", "epic": "Governance", "item": "MRM model cards", "state": "BUILT", "detail": "Generated per run; approval stays PENDING_MRM until signed."},
 {"id": "5.3", "epic": "Governance", "item": "Drift & performance monitoring", "state": "BUILT", "detail": "PSI + outcome shift + service-level gap with warn/escalate thresholds."},
 {"id": "5.4", "epic": "Governance", "item": "RBAC / data masking", "state": "BUILT", "detail": f"{roles} NOLOGIN roles, least-privilege grants, masked fraud view; permission tests."},
]


# ---------------- Pipeline 5: governance and operational control plane ----------------
class DecisionIn(BaseModel):
    to_status: str; note: str; actor: str | None = None; role: str | None = None

class RollbackIn(BaseModel):
    note: str; actor: str | None = None; role: str | None = None; to_sha: str | None = None

class IncidentIn(BaseModel):
    model_id: str; trigger: str; severity: str = "HIGH"; actor: str | None = None

class FallbackIn(BaseModel):
    note: str; actor: str | None = None

class ReviewIn(BaseModel):
    review_note: str; corrective_action: str; actor: str | None = None

def _gov(fn):
    """Run a governance action in one transaction and translate rule violations into HTTP errors with a stable code."""
    try:
        with LOCK, S["conn"].transaction():
            return fn(S["conn"])
    except mrm.GovernanceError as e:
        raise HTTPException(e.http, {"code": e.code, "message": e.message})

@app.get("/api/governance/control-plane")
def control_plane():
    with LOCK:
        c = S["conn"]
        rows = [dict(zip(("area", "subject", "check", "status", "severity", "observed", "expected"), r)) for r in c.execute(
            "SELECT area, subject, check_name, status, severity, observed, expected FROM ctrl.control_result ORDER BY area, subject, result_id").fetchall()]
        pii = [dict(zip(("schema", "table", "column", "classification", "handling", "basis"), r)) for r in c.execute(
            "SELECT schema_name, table_name, column_name, classification, handling, basis FROM ctrl.pii_classification ORDER BY 1,2,3").fetchall()]
        reg = mrm.registry_view(c)
        gates = {m: mrm.gate_report(c, m) for m in mrm.ARTEFACTS}
        modes = {m: mrm.mode(c, m, incidents.active_fallback(c, m)) for m in mrm.ARTEFACTS}
        inc = incidents.listing(c)
        sc = controls.scorecard(c)
    return {"scorecard": sc, "summary": controls.summary(rows), "results": rows, "pii": pii, "registry": reg, "gates": gates, "modes": modes, "incidents": inc,
            "fallbacks": {k: {"code": v[0], "description": v[1]} for k, v in incidents.FALLBACKS.items()},
            "limits": ["The API authenticates callers with per-user bearer tokens (hashed, revocable, expiring). They are static secrets managed with a CLI: no SSO, no MFA.",
                       "Control checks run when the pipeline runs. Monitoring also re-runs on a schedule inside the API process and alerts through a webhook if one is configured; it does not run when the API is down.",
                       "Sign-offs persist in governance/mrm_signoffs.jsonl and bind to the artefact hash; a retrain voids them.",
                       "The pipeline retrains models on every run, so a rollback holds only until the next run."]}

@app.post("/api/governance/models/{model_id}/decision")
def model_decision(model_id: str, b: DecisionIn, request: Request):
    who = _who(request, b.actor); role = _role(request, b.role, ("MRM", "DEVELOPER"))
    return _gov(lambda c: mrm.decide(c, model_id, b.to_status, who.label, role, b.note))

@app.post("/api/governance/models/{model_id}/rollback")
def model_rollback(model_id: str, b: RollbackIn, request: Request):
    who = _who(request, b.actor); role = _role(request, b.role, ("MRM",))
    out = _gov(lambda c: mrm.rollback(c, model_id, who.label, role, b.note, b.to_sha))
    if model_id == "fraud_lgbm": S["fraud"] = joblib.load(fraud.BUNDLE)
    if model_id == "scf_late": S["scf"] = joblib.load(scf_late.BUNDLE)
    return out

@app.get("/api/governance/incidents")
def incident_list():
    with LOCK: return incidents.listing(S["conn"])

@app.post("/api/governance/incidents")
def incident_open(b: IncidentIn, request: Request):
    who = _who(request, b.actor)
    def f(c):
        r = incidents.open_incident(c, b.model_id, b.trigger, b.severity, f"MANUAL:{who.label}")
        return r
    out = _gov(f)
    _raise_decision_alerts()
    return out

def _raise_decision_alerts():
    """A new OPEN incident needs a decision: raise its alert and push it now, not at the next monitoring cycle.
    The incident is already saved, so a failure here must not turn a successful report into an error."""
    try:
        with LOCK: scheduler._sync_incident_alerts(S["conn"])
        alerts.deliver_pending(S["conn"], LOCK)
    except Exception:
        pass

@app.post("/api/governance/incidents/{incident_id}/fallback")
def incident_fallback(incident_id: int, b: FallbackIn, request: Request):
    who = _who(request, b.actor)
    return _atm_enforce(_sync_alerts(_gov(lambda c: incidents.activate_fallback(c, incident_id, who.label, b.note))))

@app.post("/api/governance/incidents/{incident_id}/resolve")
def incident_resolve(incident_id: int, b: ReviewIn, request: Request):
    who = _who(request, b.actor)
    return _atm_enforce(_sync_alerts(_gov(lambda c: incidents.resolve(c, incident_id, who.label, b.review_note, b.corrective_action))))

def _sync_alerts(inc):
    """A person has acted on the incident, so its 'needs a decision' alert should close now, not at the next monitoring cycle."""
    with LOCK: scheduler._sync_incident_alerts(S["conn"])
    return inc

def _atm_enforce(inc):
    """The ATM fallback is enforced in the planner. When it is switched on or off, rebuild tomorrow's plan so it takes effect now.
    If trucks are already recorded against the plan the replan is refused; the change then applies from the next plan."""
    if inc.get("model_id") != "atm_q85":
        return inc
    try:
        with LOCK: S["res"]["cit"] = cit.plan(S["conn"])
        inc["plan"] = {"replanned": True, "policy_mode": S["res"]["cit"]["policy_mode"]}
    except RuntimeError as e:
        inc["plan"] = {"replanned": False, "reason": str(e)}
    return inc


# ---------------- Pipeline 6: delivery control ----------------
class DueIn(BaseModel):
    due_date: str; note: str; actor: str | None = None

class CloseIn(BaseModel):
    note: str; actor: str | None = None

@app.get("/api/roadmap")
def roadmap_view():
    with LOCK: return roadmap.overview(S["conn"], S["res"])

@app.get("/api/roadmap/steering-pack")
def steering_pack():
    with LOCK: o = roadmap.overview(S["conn"], S["res"])
    return {"markdown": roadmap.steering_markdown(o, S["res"])}

@app.post("/api/roadmap/dependencies/{dep_id}/due")
def dependency_due(dep_id: str, b: DueIn, request: Request):
    who = _who(request, b.actor)
    return _gov(lambda c: roadmap.set_due(c, dep_id, b.due_date, who.label, b.note))

@app.post("/api/roadmap/dependencies/{dep_id}/close")
def dependency_close(dep_id: str, b: CloseIn, request: Request):
    who = _who(request, b.actor)
    return _gov(lambda c: roadmap.close(c, dep_id, who.label, b.note))
