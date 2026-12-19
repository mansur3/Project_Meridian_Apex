"""E1.6 cross-lender duplicate verification behind an adapter. The bundled client is a SANDBOX stand-in; production plugs a real
registry/partner client with the same interface (calls are fingerprint-only: no invoice ledger or PII leaves the VPC)."""
from dataclasses import dataclass
from typing import Protocol, Optional
import hashlib

@dataclass
class RegistryHit:
    registry: str
    other_lender: str
    other_amount: float

class RegistryClient(Protocol):
    name: str
    def lookup(self, fingerprint: str) -> Optional[RegistryHit]: ...

class SandboxPartnerRegistry:
    name = "SANDBOX-PARTNER-REGISTRY"
    def __init__(self, entries: dict):
        self._e = entries
    def lookup(self, fingerprint):
        e = self._e.get(fingerprint)
        return RegistryHit(self.name, e[0], e[1]) if e else None

def build_sandbox(conn, n=6):
    """Seed deterministic sandbox hits from the largest eligible invoices so the control path can be exercised end to end."""
    rows = conn.execute("""SELECT d.fingerprint, i.total_amount FROM ctrl.funding_decision d JOIN raw.ar_invoices i USING(invoice_row_id)
                           WHERE d.decision='ELIGIBLE' ORDER BY i.total_amount DESC, i.invoice_row_id LIMIT %s""", (n,)).fetchall()
    return SandboxPartnerRegistry({fp: (f"Sandbox Lender {chr(65 + k)}", float(a)) for k, (fp, a) in enumerate(rows)})

def run_checks(conn, client: RegistryClient):
    conn.execute("DELETE FROM ctrl.external_registry_check")
    rows = conn.execute("SELECT invoice_row_id, fingerprint FROM ctrl.funding_decision WHERE decision='ELIGIBLE'").fetchall()
    hits = 0
    for rid, fp in rows:
        h = client.lookup(fp)
        if h:
            hits += 1
            conn.execute("INSERT INTO ctrl.external_registry_check VALUES (%s,%s,%s,true,%s,%s)", (rid, fp, h.registry, h.other_lender, h.other_amount))
            conn.execute("INSERT INTO ctrl.hitl_queue(kind,ref,priority,evidence) VALUES ('EXTERNAL_DUPLICATE',%s,'URGENT',%s::jsonb)",
                         (str(rid), '{"registry":"%s","other_lender":"%s","other_amount":%s,"fingerprint":"%s","note":"SANDBOX hit"}' % (h.registry, h.other_lender, h.other_amount, fp)))
    return {"checked": len(rows), "hits": hits, "registry": client.name}
