"""Hosted mode (Vercel + a remote Postgres): configuration comes from the environment, nothing assumes a writable disk, and a dropped
database connection is replaced. None of these tests touches a real remote database."""
import json, time, types, pytest
from meridian import api, auth, db, mrm, roadmap, scheduler

HOSTED_VARS = ("MERIDIAN_DATABASE_URL", "DATABASE_URL_UNPOOLED", "POSTGRES_URL_NON_POOLING", "DATABASE_URL", "POSTGRES_URL", "MERIDIAN_CONFIRM_RESET", "VERCEL", "MERIDIAN_USERS_JSON")

@pytest.fixture()
def clean_env(monkeypatch):
    for k in HOSTED_VARS: monkeypatch.delenv(k, raising=False)
    return monkeypatch

def test_no_url_means_local_mode(clean_env):
    assert db.database_url() is None and db.hosted() is False and db.files_writable() is True

def test_the_url_is_read_from_the_environment_in_priority_order(clean_env):
    clean_env.setenv("DATABASE_URL", "postgres://pooled"); clean_env.setenv("DATABASE_URL_UNPOOLED", "postgres://direct")
    assert db.database_url() == "postgres://direct" and db.hosted()
    clean_env.setenv("MERIDIAN_DATABASE_URL", "postgres://explicit"); assert db.database_url() == "postgres://explicit"

def test_a_blank_url_is_not_hosted(clean_env):
    clean_env.setenv("DATABASE_URL", "   "); assert db.hosted() is False

def test_hosted_mode_does_not_start_a_local_postgres(clean_env):
    clean_env.setenv("MERIDIAN_DATABASE_URL", "postgres://x"); assert db.server() is None

def test_a_hosted_database_is_not_wiped_without_a_second_confirmation(clean_env):
    db.refuse_unconfirmed_reset("rebuild")                                  # local: fine
    clean_env.setenv("MERIDIAN_DATABASE_URL", "postgres://x")
    with pytest.raises(SystemExit, match="MERIDIAN_CONFIRM_RESET"): db.refuse_unconfirmed_reset("rebuild")
    clean_env.setenv("MERIDIAN_CONFIRM_RESET", "yes"); db.refuse_unconfirmed_reset("rebuild")

def test_vercel_means_a_read_only_code_directory(clean_env):
    clean_env.setenv("VERCEL", "1"); assert db.files_writable() is False

def test_file_ledgers_are_skipped_on_vercel_but_written_locally(clean_env, tmp_path):
    led = tmp_path / "l.jsonl"
    mrm._ledger_append(led, {"a": 1}); assert led.exists()
    led2 = tmp_path / "sub" / "r.jsonl"; roadmap._append(led2, {"b": 2}); assert led2.exists()
    clean_env.setenv("VERCEL", "1")
    led3, led4 = tmp_path / "x.jsonl", tmp_path / "y.jsonl"
    mrm._ledger_append(led3, {"a": 1}); roadmap._append(led4, {"b": 2}); assert not led3.exists() and not led4.exists()

def test_rollback_is_refused_where_it_cannot_restore_files(clean_env):
    clean_env.setenv("VERCEL", "1")
    with pytest.raises(mrm.GovernanceError) as e: mrm.rollback(None, "fraud_lgbm", "x", "MRM", "a long enough rollback note here")
    assert e.value.code == "NOT_AVAILABLE_HOSTED" and e.value.http == 409

def test_the_scheduler_is_off_on_vercel_unless_asked(clean_env):
    assert scheduler._interval() == 900
    clean_env.setenv("VERCEL", "1"); assert scheduler._interval() == 0
    clean_env.setenv("MERIDIAN_MONITOR_INTERVAL_S", "600"); assert scheduler._interval() == 600

# ------------------------------------------------------------------ users from the environment
USER = {"user_id": "u-env", "name": "Env User", "roles": ["OPS_LEAD"], "owns": [], "token_sha256": "0" * 64, "created_at": "2026-01-01T00:00:00+00:00", "expires_at": None, "revoked": False}

def test_users_can_come_from_the_environment(clean_env, tmp_path):
    clean_env.setenv("MERIDIAN_USERS_FILE", str(tmp_path / "missing.json"))
    assert auth.load_users() == []
    clean_env.setenv("MERIDIAN_USERS_JSON", json.dumps({"users": [USER]}))
    assert [u["user_id"] for u in auth.load_users()] == ["u-env"]

def test_the_environment_wins_over_the_file(clean_env, tmp_path):
    f = tmp_path / "u.json"; f.write_text(json.dumps({"users": [{**USER, "user_id": "u-file"}]}))
    clean_env.setenv("MERIDIAN_USERS_FILE", str(f)); assert [u["user_id"] for u in auth.load_users()] == ["u-file"]
    clean_env.setenv("MERIDIAN_USERS_JSON", json.dumps({"users": [USER]})); assert [u["user_id"] for u in auth.load_users()] == ["u-env"]

@pytest.mark.parametrize("bad", ["not json", "[]", "null", '"x"'])
def test_malformed_users_in_the_environment_mean_nobody_can_sign_in(clean_env, bad, tmp_path):
    clean_env.setenv("MERIDIAN_USERS_FILE", str(tmp_path / "missing.json")); clean_env.setenv("MERIDIAN_USERS_JSON", bad)
    assert auth.load_users() == []

def test_a_token_still_verifies_against_users_from_the_environment(clean_env, tmp_path):
    import hashlib
    tok = auth.TOKEN_PREFIX + "a" * 43
    clean_env.setenv("MERIDIAN_USERS_JSON", json.dumps({"users": [{**USER, "token_sha256": hashlib.sha256(tok.encode()).hexdigest()}]}))
    assert auth.verify(tok).user_id == "u-env"
    with pytest.raises(auth.AuthError): auth.verify(auth.TOKEN_PREFIX + "b" * 43)

# ------------------------------------------------------------------ connection and client address
def test_a_dropped_connection_is_replaced(conn, clean_env):
    srv = db.server(); dead = db.connect(srv); dead.close()
    api.S.update(srv=srv, conn=dead, used=0)
    api._ensure_conn()
    try:
        assert not api.S["conn"].closed and api.S["conn"].execute("SELECT 1").fetchone()[0] == 1
    finally:
        api.S["conn"].close(); api.S.clear()

def test_a_healthy_recent_connection_is_left_alone(conn, clean_env):
    srv = db.server(); live = db.connect(srv); api.S.update(srv=srv, conn=live, used=time.monotonic())
    try:
        api._ensure_conn(); assert api.S["conn"] is live
    finally:
        live.close(); api.S.clear()

def _req(host, xff=None):
    return types.SimpleNamespace(client=types.SimpleNamespace(host=host), headers={"x-forwarded-for": xff} if xff else {})

def test_forwarded_for_is_ignored_from_an_untrusted_caller_locally(clean_env):
    assert api._client_key(_req("203.0.113.9", "1.2.3.4")) == "203.0.113.9"
    assert api._client_key(_req("127.0.0.1", "1.2.3.4, 5.6.7.8")) == "1.2.3.4"

def test_forwarded_for_is_believed_on_vercel(clean_env):
    clean_env.setenv("VERCEL", "1"); assert api._client_key(_req("76.76.21.1", "198.51.100.7")) == "198.51.100.7"
    assert api._client_key(_req("76.76.21.1")) == "76.76.21.1"
