import pytest
from meridian import assumptions, db, load, fraud, scf_late, atm, cit, merchant, registry

@pytest.fixture(scope="session")
def conn():
    assert not db.hosted(), "the tests reset and reload the database: unset MERIDIAN_DATABASE_URL / DATABASE_URL first"
    srv = db.server()
    c = db.connect(srv)
    for f in ("000_reset.sql", "001_schema.sql", "002_extensions.sql"):
        db.run_sql_file(c, f)
    assumptions.seed(c); assumptions.apply(c)
    load.load_all(c)
    c.execute("SELECT ctrl.run_funding_gate()")
    fraud.run(c); scf_late.run(c); atm.run(c); cit.plan(c); merchant.seed_from_erp(c)
    registry.run_checks(c, registry.build_sandbox(c))
    db.run_sql_file(c, "003_rbac.sql")
    c.commit()
    yield c
    c.rollback(); c.close()

@pytest.fixture()
def sp(conn):
    """Savepoint so fixture-writing tests never pollute the loaded data."""
    conn.execute("SAVEPOINT t")
    yield conn
    conn.execute("ROLLBACK TO SAVEPOINT t")
