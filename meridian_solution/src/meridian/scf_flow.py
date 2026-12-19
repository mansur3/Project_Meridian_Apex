"""SCF Verify-Then-Fund flow, blueprint section 2, one invoice at a time.

Order matters: deterministic controls (validate, fingerprint, reserve collateral, external registry, payment truth) run before the
model, and the model only advises unless policy `scf_model_in_funding_path` is switched on after MRM approval.
Releasing money is out of scope here (no core-banking connection): APPROVED_FOR_FUNDING means collateral is reserved and eligible."""
import hashlib, json, datetime as dt
import psycopg
from . import audit, extraction, incidents, mrm, scf_late
from .fingerprint import invoice_fingerprint

CURRENCIES = {"USD", "EUR", "GBP", "INR"}
MANDATORY = ["invoice_number", "vendor_id", "customer_id", "amount", "currency", "order_item_id"]

class Trace(list):
    def add(self, step, outcome, **detail):
        self.append({"step": step, "outcome": outcome, "detail": detail})

def _hitl(conn, kind, ref, priority, evidence):
    conn.execute("INSERT INTO ctrl.hitl_queue(kind,ref,priority,evidence) VALUES (%s,%s,%s,%s::jsonb)", (kind, str(ref), priority, json.dumps(evidence, default=str)))

def submit(conn, scorer, registry_client, req: dict, assumptions: dict, dry_run=False):
    """req: text (invoice document text) and/or fields {invoice_number, vendor_id, customer_id, amount, currency}, plus order_item_id,
    terms_days (default 30), payment_status (default Pending), order_channel. Returns outcome + step trace."""
    tr = Trace()
    doc = req.get("text") or json.dumps(req.get("fields") or {}, sort_keys=True)
    checksum = hashlib.sha256(doc.encode()).hexdigest()
    tr.add("RECEIVED", "PASS", doc_checksum=checksum)
    out = {"outcome": None, "fingerprint": None, "invoice_row_id": None}
    try:
        with conn.transaction():
            _flow(conn, scorer, registry_client, req, assumptions, tr, out, checksum)
            if dry_run:
                raise psycopg.Rollback()
    except psycopg.Rollback:
        pass
    return {**out, "dry_run": dry_run, "trace": list(tr), "doc_checksum": checksum}

def _finish(conn, tr, out, outcome, checksum, ref, dry_run_note=None):
    out["outcome"] = outcome
    tr.add("DECISION", outcome, **({"note": dry_run_note} if dry_run_note else {}))
    sid = conn.execute("INSERT INTO ctrl.scf_submission(doc_checksum,outcome,fingerprint,invoice_row_id,trace) VALUES (%s,%s,%s,%s,%s::jsonb) RETURNING submission_id",
                       (checksum, outcome, out["fingerprint"], out["invoice_row_id"], json.dumps(list(tr), default=str))).fetchone()[0]
    out["submission_id"] = sid
    audit.write(conn, "SCF", ref or checksum[:12], tr)

def _flow(conn, scorer, reg, req, A, tr, out, checksum):
    f = dict(req.get("fields") or {})
    # 2. extraction (perimeter OCR / rule stand-in) with confidence gate
    if req.get("text"):
        ex = extraction.RuleExtractor().extract(req["text"])
        low = [k for k in extraction.FIELDS if ex.confidence.get(k, 0) < extraction.CONF_THRESHOLD]
        tr.add("EXTRACT", "FAIL" if low else "PASS", low_confidence=low, confidence=ex.confidence)
        if low:
            _hitl(conn, "EXTRACTION_EXCEPTION", checksum[:12], "NORMAL", {"low_confidence": low, "fields": ex.fields, "confidence": ex.confidence})
            return _finish(conn, tr, out, "EXCEPTION_QUEUE", checksum, None)
        f = {**ex.fields, **{k: v for k, v in f.items() if v not in (None, "")}}
    if req.get("order_item_id") is not None:
        f["order_item_id"] = req["order_item_id"]
    # 3. mandatory fields + sanity
    miss = [k for k in MANDATORY if f.get(k) in (None, "")]
    bad = []
    try:
        amount = float(f.get("amount")); bad += ["amount"] if amount <= 0 else []
    except (TypeError, ValueError):
        amount = None; bad += ["amount"] if "amount" not in miss else []
    if f.get("currency") and str(f["currency"]).upper() not in CURRENCIES: bad.append("currency")
    try: oid = int(f.get("order_item_id"))
    except (TypeError, ValueError): oid = None; bad += ["order_item_id"] if "order_item_id" not in miss else []
    tr.add("VALIDATE", "FAIL" if miss or bad else "PASS", missing=miss, invalid=bad)
    if miss or bad:
        _hitl(conn, "EXTRACTION_EXCEPTION", checksum[:12], "NORMAL", {"missing": miss, "invalid": bad, "fields": f})
        return _finish(conn, tr, out, "EXCEPTION_QUEUE", checksum, None)
    # 4. canonical fingerprint
    cur = str(f["currency"]).upper()
    fp = invoice_fingerprint(f["vendor_id"], f["customer_id"], f["invoice_number"], amount); out["fingerprint"] = fp
    tr.add("FINGERPRINT", "PASS", fingerprint=fp)
    ref = f["invoice_number"]
    # 5. has this collateral already been claimed?
    own = conn.execute("""SELECT r.first_invoice_row_id, i.invoice_number, i.total_amount, i.currency, i.order_item_id FROM ctrl.collateral_registry r
                          JOIN raw.ar_invoices i ON i.invoice_row_id=r.first_invoice_row_id WHERE r.fingerprint=%s""", (fp,)).fetchone()
    if own:
        ev = {"original_invoice_row_id": own[0], "original_order_item_id": own[4], "submitted_order_item_id": oid, "amount": amount, "reason_code": "AA-01"}
        tr.add("COLLATERAL_CHECK", "BLOCK", **ev)
        _hitl(conn, "DUPLICATE_COLLATERAL", ref, "HIGH", {**ev, "invoice_number": ref, "vendor_id": f["vendor_id"], "currency": cur})
        return _finish(conn, tr, out, "BLOCKED_DUPLICATE_COLLATERAL", checksum, ref)
    tr.add("COLLATERAL_CHECK", "PASS")
    # 6. order-item linkage
    erp = conn.execute("""SELECT shipping_mode, category_name, customer_segment, market, order_region, pay_type, days_ship_sched
                          FROM raw.erp_orders WHERE order_item_id=%s""", (oid,)).fetchone()
    taken = conn.execute("SELECT invoice_row_id FROM raw.ar_invoices WHERE order_item_id=%s", (oid,)).fetchone()
    link_fail = "ORDER_ITEM_NOT_FOUND" if not erp else "ORDER_ITEM_ALREADY_INVOICED" if taken else None
    tr.add("LINKAGE", "FAIL" if link_fail else "PASS", order_item_id=oid, **({"reason": link_fail} if link_fail else {}))
    if link_fail:
        return _finish(conn, tr, out, "REJECTED_LINKAGE", checksum, ref)
    # 7. atomic reservation: invoice row + registry insert in one savepoint; a lost race is a duplicate
    terms = int(req.get("terms_days") or 30); pstat = req.get("payment_status") or "Pending"
    today = dt.date.today()
    lost, rid = False, None
    with conn.transaction():                       # Rollback raised here is absorbed by this block, so we record the outcome in a flag
        rid = conn.execute("""INSERT INTO raw.ar_invoices(invoice_number,order_item_id,invoice_date,due_date,vendor_id,customer_id,total_amount,currency,payment_status,order_channel)
                              VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING invoice_row_id""",
                           (f["invoice_number"], oid, today, today + dt.timedelta(days=terms), f["vendor_id"], f["customer_id"], amount, cur, pstat, req.get("order_channel"))).fetchone()[0]
        got = conn.execute("INSERT INTO ctrl.collateral_registry(fingerprint, first_invoice_row_id) VALUES (%s,%s) ON CONFLICT (fingerprint) DO NOTHING RETURNING fingerprint", (fp, rid)).fetchone()
        if not got:
            lost = True
            raise psycopg.Rollback()
    if lost:
        tr.add("RESERVE", "BLOCK", note="collateral claimed by a concurrent submission")
        return _finish(conn, tr, out, "BLOCKED_DUPLICATE_COLLATERAL", checksum, ref)
    out["invoice_row_id"] = rid
    tr.add("RESERVE", "PASS", invoice_row_id=rid, due_date=str(today + dt.timedelta(days=terms)))
    # 8. cancelled invoices never fund
    if pstat == "Cancelled":
        conn.execute("INSERT INTO ctrl.funding_decision VALUES (%s,%s,'BLOCK_CANCELLED',NULL,'Invoice cancelled',now())", (rid, fp))
        tr.add("PAYMENT_TRUTH", "BLOCK", payment_status=pstat)
        return _finish(conn, tr, out, "BLOCKED_CANCELLED", checksum, ref)
    # 9. external cross-lender registry
    hit = reg.lookup(fp)
    if hit:
        conn.execute("INSERT INTO ctrl.external_registry_check VALUES (%s,%s,%s,true,%s,%s)", (rid, fp, hit.registry, hit.other_lender, hit.other_amount))
        conn.execute("INSERT INTO ctrl.funding_decision VALUES (%s,%s,'ELIGIBLE',NULL,'First claim on collateral; external registry hit, held',now())", (rid, fp))
        tr.add("EXTERNAL_REGISTRY", "HOLD", registry=hit.registry, other_lender=hit.other_lender, other_amount=hit.other_amount)
        _hitl(conn, "EXTERNAL_DUPLICATE", rid, "URGENT", {"registry": hit.registry, "other_lender": hit.other_lender, "other_amount": hit.other_amount, "fingerprint": fp, "invoice_number": ref})
        return _finish(conn, tr, out, "HOLD_EXTERNAL_DUPLICATE", checksum, ref)
    tr.add("EXTERNAL_REGISTRY", "PASS", registry=reg.name)
    conn.execute("INSERT INTO ctrl.funding_decision VALUES (%s,%s,'ELIGIBLE',NULL,'First claim on collateral',now())", (rid, fp))
    # 10. payment truth: payment_date is never trusted; only a cash receipt is
    receipt = conn.execute("SELECT 1 FROM ctrl.cash_receipt WHERE invoice_number=%s AND vendor_id=%s LIMIT 1", (f["invoice_number"], f["vendor_id"])).fetchone()
    note = None if pstat != "Paid" or receipt else "Status says Paid but no cash receipt is on file (Treasury feed not loaded). Treated as unverified."
    tr.add("PAYMENT_TRUTH", "WARN" if note else "PASS", payment_status=pstat, cash_receipt_on_file=bool(receipt), **({"note": note} if note else {}))
    # 11. late-delivery risk: origination-time features only
    sm, cat, seg, mkt, reg_, pay, dss = erp
    fb = incidents.active_fallback(conn, "scf_late")
    if fb:       # incident fallback: model suspended, every invoice goes to a person
        tr.add("RISK_MODEL", "FALLBACK", tier="UNSCORED", fallback=fb, note="Late-delivery model is in fallback after an incident; an underwriter reviews every invoice.")
        _hitl(conn, "SCF_HIGH_RISK", rid, "NORMAL", {"invoice_number": ref, "amount": amount, "currency": cur, "late_probability": None, "unscored": True, "reasons": []})
        tr.add("POLICY", "HOLD", rule="Model in fallback: underwriter approval required")
        return _finish(conn, tr, out, "HOLD_UNDERWRITER", checksum, ref)
    sc = scf_late.score_one(scorer, dict(total_amount=amount, terms_days=terms, days_ship_sched=dss, shipping_mode=sm, category_name=cat, customer_segment=seg,
                                         market=mkt, order_region=reg_, pay_type=pay, order_channel=req.get("order_channel")))
    approved = mrm.mode(conn, "scf_late") == "LIVE"      # the policy switch alone can never put an unapproved model in the funding path
    in_path = bool(A.get("scf_model_in_funding_path", 0)) and approved
    tr.add("RISK_MODEL", "ADVISORY" if not in_path else "INPUT", tier=sc["tier"], late_probability=round(sc["late_probability"], 3), policy_override=sc["policy_override"],
           model_version=sc["model_version"], reasons=[{"code": r["code"], "text": r["text"]} for r in sc["reasons"]],
           in_funding_path=in_path, **({} if in_path else {"note": "Model is advisory: " + ("MRM has not approved this artefact." if not approved else "policy scf_model_in_funding_path = 0.")}))
    # 12. policy: deterministic controls decide; model only when policy allows
    if sc["tier"] == "HIGH":
        _hitl(conn, "SCF_HIGH_RISK", rid, "NORMAL", {"invoice_number": ref, "amount": amount, "currency": cur, "late_probability": round(sc["late_probability"], 3),
                                                      "reasons": [{"code": r["code"], "text": r["text"]} for r in sc["reasons"]]})
    if sc["tier"] == "HIGH" and in_path:
        tr.add("POLICY", "HOLD", rule="HIGH late-delivery tier requires underwriter approval")
        return _finish(conn, tr, out, "HOLD_UNDERWRITER", checksum, ref)
    tr.add("POLICY", "PASS", rule="All deterministic controls passed", underwriter_review_recommended=sc["tier"] == "HIGH")
    return _finish(conn, tr, out, "APPROVED_FOR_FUNDING", checksum, ref)
