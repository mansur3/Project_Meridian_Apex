"""E1.7 bounded document extraction. The extractor may ONLY turn invoice text into fields; it never scores or decides credit.
Anything uncertain or inconsistent with the ledger goes to the HITL queue. The rule-based extractor below is a deterministic stand-in:
a perimeter-hosted OCR/Vision-LLM implements the same `Extractor` protocol and must clear the same 25-case golden harness."""
import re, json, random
from dataclasses import dataclass, field
from typing import Protocol
from .fingerprint import invoice_fingerprint

FIELDS = ["invoice_number", "vendor_id", "customer_id", "amount", "currency"]
CONF_THRESHOLD = 0.90

@dataclass
class Extraction:
    fields: dict
    confidence: dict = field(default_factory=dict)

class Extractor(Protocol):
    def extract(self, text: str) -> Extraction: ...

SYM = {"$": "USD", "€": "EUR", "£": "GBP", "₹": "INR"}

class RuleExtractor:
    def extract(self, text):
        f, c = {}, {}
        for key, pat in (("invoice_number", r"\bINV-\d{9}\b"), ("vendor_id", r"\bVEND-\d{4}\b"), ("customer_id", r"\bCUST-\d{5}\b")):
            m = re.search(pat, text); f[key] = m.group(0) if m else None; c[key] = 1.0 if m else 0.0
        cur = re.search(r"\b(USD|EUR|GBP|INR)\b", text) or re.search(r"([$€£₹])", text)
        f["currency"] = (SYM.get(cur.group(1), cur.group(1)) if cur else None); c["currency"] = 1.0 if cur and cur.group(1) in ("USD", "EUR", "GBP", "INR") else 0.8 if cur else 0.0
        m = re.search(r"(?:total|amount due|amount)[^\d\-]{0,20}([\d.,OoIl]+)", text, re.I)
        f["amount"], c["amount"] = None, 0.0
        if m:
            raw = m.group(1).strip(".,")
            if re.fullmatch(r"\d{1,3}(,\d{3})*\.\d{2}|\d+\.\d{2}", raw):            # unambiguous US-style
                f["amount"], c["amount"] = raw.replace(",", ""), 0.98
            elif re.fullmatch(r"\d{1,3}(\.\d{3})*,\d{2}", raw):                       # European style: flag as lower confidence
                f["amount"], c["amount"] = raw.replace(".", "").replace(",", "."), 0.70
            else:                                                                      # OCR-noisy digits etc.
                f["amount"], c["amount"] = None, 0.20
        return Extraction(f, c)

def route(conn, ex: Extraction):
    """Deterministic routing after extraction. Returns (decision, reasons, fingerprint)."""
    why = [f"LOW_CONFIDENCE:{k}" for k in FIELDS if ex.confidence.get(k, 0) < CONF_THRESHOLD]
    fp = None
    if not why:
        fp = invoice_fingerprint(ex.fields["vendor_id"], ex.fields["customer_id"], ex.fields["invoice_number"], ex.fields["amount"])
        row = conn.execute("SELECT total_amount FROM raw.ar_invoices WHERE invoice_number=%s AND vendor_id=%s LIMIT 1",
                           (ex.fields["invoice_number"], ex.fields["vendor_id"])).fetchone() if conn else None
        if conn is not None and row is None:
            why.append("NOT_IN_LEDGER")
        elif conn is not None and abs(float(row[0]) - float(ex.fields["amount"])) > 0.005:
            why.append("LEDGER_AMOUNT_MISMATCH")
    return ("HITL" if why else "AUTO_PASS_TO_GATE"), why, fp

def enqueue(conn, ref, ex, why):
    conn.execute("INSERT INTO ctrl.hitl_queue(kind,ref,priority,evidence) VALUES ('EXTRACTION_EXCEPTION',%s,'NORMAL',%s::jsonb)",
                 (ref, json.dumps({"fields": ex.fields, "confidence": ex.confidence, "reasons": why})))

# ---------- 25-case golden harness ----------
def golden_cases(conn):
    rows = conn.execute("""SELECT invoice_number, vendor_id, customer_id, total_amount, currency FROM raw.ar_invoices
                           ORDER BY invoice_row_id LIMIT 25 OFFSET 500""").fetchall()
    rnd = random.Random(7); cases = []
    kinds = ["clean"] * 12 + ["lower"] * 3 + ["european"] * 4 + ["ocr_noise"] * 3 + ["symbol"] * 3
    for (inv, v, c, a, cur), kind in zip(rows, kinds):
        a = float(a); us = f"{a:,.2f}"
        if kind == "clean":   t = f"INVOICE {inv}\nVendor: {v}\nBill to: {c}\nTotal: {us} {cur}\nDue in 30 days"
        elif kind == "lower": t = f"invoice no {inv} | {v} | {c} | amount due {us} {cur.lower().upper()}"
        elif kind == "european": t = f"INVOICE {inv}\nVendor {v} Customer {c}\nTotal {us.replace(',', 'X').replace('.', ',').replace('X', '.')} {cur}"
        elif kind == "ocr_noise": t = f"INVOICE {inv}\nVendor {v} Customer {c}\nTotal {us.replace('0', 'O', 1)} {cur}"
        else: t = f"INVOICE {inv}\nVendor {v} Customer {c}\nTotal {({'USD':'$','EUR':'€','GBP':'£','INR':'₹'}[cur])}{us}"
        cases.append({"kind": kind, "text": t, "truth": {"invoice_number": inv, "vendor_id": v, "customer_id": c, "amount": f"{a:.2f}", "currency": cur}})
    return cases

def golden_eval(conn, extractor: Extractor = None):
    extractor = extractor or RuleExtractor()
    cases = golden_cases(conn); auto = wrong_auto = hitl = 0; per_kind = {}
    for cs in cases:
        ex = extractor.extract(cs["text"]); decision, why, _ = route(conn, ex)
        correct = all(ex.fields.get(k) == cs["truth"][k] for k in FIELDS)
        d = per_kind.setdefault(cs["kind"], {"n": 0, "auto": 0, "hitl": 0})
        d["n"] += 1
        if decision == "HITL": hitl += 1; d["hitl"] += 1
        else:
            auto += 1; d["auto"] += 1
            if not correct: wrong_auto += 1
    return {"cases": len(cases), "auto_pass": auto, "to_hitl": hitl, "wrong_auto_accepts": wrong_auto,
            "gate": "PASS" if wrong_auto == 0 else "FAIL", "per_kind": per_kind, "extractor": type(extractor).__name__,
            "note": "Gate = zero wrong auto-accepts. Replace RuleExtractor with a perimeter OCR/VLM and re-run before use."}
