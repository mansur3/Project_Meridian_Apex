"""Cash policy engine, blueprint section 5 (nodes G-I):  need = forecast + safety stock - available cash, then priority.

Available cash is the real closing balance when the Vault/CIT balance feed has one for the ATM, otherwise an estimate carried over
from yesterday's position (the 'twin'). Each ATM says which one was used, so nobody mistakes an estimate for a measurement."""
import numpy as np, pandas as pd

SAFETY_PCT, URGENT_COVER, MIN_LOAD = 0.0, 0.5, 0.0      # overwritten from ctrl.assumption by assumptions.apply()

def latest_balances(conn, as_of):
    """Closing balance for each ATM on the last day we have withdrawals for. Only an exact-day balance counts; stale balances are not guessed forward."""
    rows = conn.execute("SELECT atm_id, closing_balance FROM raw.atm_balance WHERE balance_date=%s", (as_of,)).fetchall()
    return {a: float(b) for a, b in rows}

def needs(f: pd.DataFrame, balances: dict) -> pd.DataFrame:
    """f needs: atm_id, target (forecast at the policy service level), carry_model (estimated cash left). Returns f plus
    available, cash_source, safety, need, priority (URGENT only from a real balance / ROUTINE / SKIP)."""
    f = f.copy()
    f["cash_source"] = np.where(f.atm_id.isin(balances), "BALANCE_FEED", "ESTIMATE")
    f["available"] = [balances.get(a, c) for a, c in zip(f.atm_id, f.carry_model)]
    f["safety"] = f.target * SAFETY_PCT
    f["need"] = (f.target + f.safety - f.available).clip(lower=0)
    # URGENT is a claim that a machine is nearly empty. An estimate cannot support that (it rates every ATM as nearly empty), so only a measured balance can.
    low = (f.available < URGENT_COVER * f.target) & (f.cash_source == "BALANCE_FEED")
    f["priority"] = np.where(f.need <= MIN_LOAD, "SKIP", np.where(low, "URGENT", "ROUTINE"))
    return f
