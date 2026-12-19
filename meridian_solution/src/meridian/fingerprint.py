"""Python twin of ctrl.invoice_fingerprint() (policy SCF-2.1: vendor, customer, invoice number, amount). Parity-tested."""
import hashlib
from decimal import Decimal, ROUND_HALF_UP

def canonical_amount(amount) -> str:
    return format(Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP), "f")

def invoice_fingerprint(vendor_id, customer_id, invoice_number, amount) -> str:
    canonical = "|".join([str(vendor_id).strip().upper(), str(customer_id).strip().upper(),
                          str(invoice_number).strip().upper(), canonical_amount(amount)])
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
