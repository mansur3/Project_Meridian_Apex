"""Which rows of a feed table are real deliveries and which are synthetic rows from meridian.mockpack.
A feed counts as delivered only when real rows exist. Mock rows (source starting 'MOCK') exercise the downstream flows and never close a data gap."""
FEED_TABLES = ("ctrl.cash_receipt", "ctrl.fraud_recovery", "merch.activation_event", "raw.atm_balance", "ctrl.dispatch_execution", "ctrl.dispatch_route_actual", "ctrl.stockout_event")

def split(conn, table):
    """(real_rows, mock_rows). A table with no source column has no mock rows."""
    if table not in FEED_TABLES:
        return conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0
    r, m = conn.execute(f"SELECT count(*) FILTER (WHERE source NOT LIKE 'MOCK%'), count(*) FILTER (WHERE source LIKE 'MOCK%') FROM {table}").fetchone()
    return r, m

def refuse_if_mock(conn, table, source):
    """Real data must not be mixed into a table that holds synthetic rows: the two could not be told apart in any total."""
    if str(source).startswith("MOCK"):
        return
    if split(conn, table)[1]:
        raise ValueError(f"{table} holds synthetic mock rows; run 'python -m meridian.mockpack unload' before loading real data")
