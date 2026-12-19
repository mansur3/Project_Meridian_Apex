"""Pipeline 7: authentication and authorisation. Written to find the usual failures: an unprotected route, a write route with no policy,
identity claimed in a request body, a revoked or expired token that still works, error text that says which case you hit, a token in a log."""
import datetime as dt, json, pytest
from fastapi.routing import APIRoute
from fastapi.testclient import TestClient
from meridian import auth, roadmap

# ------------------------------------------------------------------ the user store and tokens
@pytest.fixture()
def users(tmp_path, monkeypatch):
    f = tmp_path / "users.json"
    monkeypatch.setenv("MERIDIAN_USERS_FILE", str(f)); auth._cache.update(key=None, users=[])
    yield f
    auth._cache.update(key=None, users=[])

def test_a_token_is_shown_once_and_only_its_hash_is_stored(users):
    tok = auth.add_user("u-rao", "Dr Rao", ["MRM"])
    assert tok.startswith("mer_") and len(tok) > 40
    raw = users.read_text()
    assert tok not in raw and auth._hash(tok) in raw
    assert auth.verify(tok).label == "Dr Rao (u-rao)"

def test_tokens_are_unique_and_unguessable_in_form(users):
    a, b = auth.add_user("user-a", "A", ["CFO"]), auth.add_user("user-b", "B", ["CFO"])
    assert a != b and auth.verify(a).user_id == "user-a" and auth.verify(b).user_id == "user-b"

@pytest.mark.parametrize("tok", [None, "", "mer_nope", "x" * 80])
def test_unknown_tokens_are_rejected(users, tok):
    auth.add_user("u-rao", "Dr Rao", ["MRM"])
    with pytest.raises(auth.AuthError) as e: auth.verify(tok)
    assert e.value.status == 401

def test_revoked_expired_and_unknown_tokens_look_identical_to_the_caller(users):
    good, old = auth.add_user("user-a", "A", ["CFO"]), auth.add_user("user-b", "B", ["CFO"], expires_days=1)
    auth.revoke("user-a")
    msgs = set()
    for t, now in ((good, None), (old, dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=2)), ("mer_unknown", None)):
        with pytest.raises(auth.AuthError) as e: auth.verify(t, now)
        msgs.add((e.value.status, e.value.code, e.value.message))
    assert len(msgs) == 1

def test_the_reason_is_kept_for_the_audit_log_not_the_response(users):
    t = auth.add_user("user-a", "A", ["CFO"]); auth.revoke("user-a")
    with pytest.raises(auth.AuthError) as e: auth.verify(t)
    assert e.value.reason == "REVOKED"

def test_rotation_kills_the_old_token_and_revives_the_account(users):
    old = auth.add_user("user-a", "A", ["CFO"]); auth.revoke("user-a")
    new = auth.rotate("user-a")
    assert auth.verify(new).user_id == "user-a"
    with pytest.raises(auth.AuthError): auth.verify(old)

def test_changes_to_the_file_take_effect_without_a_restart(users):
    t = auth.add_user("user-a", "A", ["CFO"]); assert auth.verify(t)
    auth.revoke("user-a")
    with pytest.raises(auth.AuthError): auth.verify(t)

@pytest.mark.parametrize("kw,why", [
    (dict(user_id="X", name="n", roles=["MRM"]), "id"), (dict(user_id="ab", name="n", roles=["MRM"]), "id"), (dict(user_id="u-ok", name=" ", roles=["MRM"]), "name"),
    (dict(user_id="u-ok", name="n", roles=[]), "roles"), (dict(user_id="u-ok", name="n", roles=["ROOT"]), "roles"),
    (dict(user_id="u-ok", name="n", roles=["MRM", "DEVELOPER"]), "independent"), (dict(user_id="u-ok", name="n", roles=["SERVICE", "CFO"]), "SERVICE"),
    (dict(user_id="u-ok", name="n", roles=["CFO"], owns=["dep-1"]), "owns")])
def test_bad_users_are_refused(users, kw, why):
    with pytest.raises(ValueError, match=why): auth.add_user(**kw)
    assert not users.exists()

def test_duplicate_ids_are_refused(users):
    auth.add_user("user-a", "A", ["CFO"])
    with pytest.raises(ValueError, match="already exists"): auth.add_user("user-a", "Other", ["MRM"])

def test_a_missing_users_file_means_nobody_can_sign_in(users):
    with pytest.raises(auth.AuthError): auth.verify("mer_anything")

def test_the_throttle_blocks_after_repeated_failures_and_expires():
    t = auth.Throttle()
    for i in range(auth.MAX_FAILS): t.fail("k", now=100 + i)
    assert t.blocked("k", now=110) and not t.blocked("other", now=110)
    assert not t.blocked("k", now=100 + auth.WINDOW_S + auth.MAX_FAILS + 1)

def test_authorisation_logic(users):
    cfo = auth.Identity("c", "C", ("CFO",)); mrm = auth.Identity("m", "M", ("MRM",)); own = auth.Identity("o", "O", ("DATA_ENG",), ("DEP-01",))
    assert auth.check_roles(cfo, auth.ANY) == "CFO"
    with pytest.raises(auth.AuthError) as e: auth.check_roles(cfo, ("MRM",))
    assert e.value.status == 403
    assert auth.check_roles(mrm, ("MRM", "DEVELOPER")) == "MRM"
    assert auth.check_roles(own, auth.OWNER, {"dep_id": "DEP-01"}) == "OWNER"
    with pytest.raises(auth.AuthError): auth.check_roles(own, auth.OWNER, {"dep_id": "DEP-02"})
    assert auth.claim_ok(mrm, None) and auth.claim_ok(mrm, "M") and auth.claim_ok(mrm, "m") and not auth.claim_ok(mrm, "Someone Else")

def test_get_is_open_to_any_signed_in_user_but_writes_need_a_policy():
    assert auth.required_roles("GET", "/api/anything") == auth.ANY
    assert auth.required_roles("POST", "/api/not-in-policy") is None and auth.required_roles("DELETE", "/api/x") is None

# ------------------------------------------------------------------ policy covers the real routes
def _routes():
    from meridian.api import app
    return [r for r in app.routes if isinstance(r, APIRoute)]

def test_every_write_route_has_a_policy_and_no_policy_is_stale():
    writes = {(m, r.path) for r in _routes() for m in r.methods if m not in ("GET", "HEAD", "OPTIONS")}
    assert writes - set(auth.POLICY) == set(), "write routes without a role policy would be denied"
    assert set(auth.POLICY) - writes == set(), "policy entries for routes that no longer exist"

def test_the_guard_is_attached_to_the_app_and_docs_are_off():
    from meridian.api import app, guard
    assert any(d.dependency is guard for d in app.router.dependencies)
    assert app.docs_url is None and app.openapi_url is None and app.redoc_url is None

def test_roles_in_policy_are_real_roles():
    for k, v in auth.POLICY.items():
        assert set(v) - {"*", "@OWNER"} <= auth.ROLES, k

# ------------------------------------------------------------------ through the real API
@pytest.fixture(scope="module")
def api(conn, tmp_path_factory):
    d = tmp_path_factory.mktemp("auth"); mp = pytest.MonkeyPatch()
    mp.setenv("MERIDIAN_USERS_FILE", str(d / "users.json")); auth._cache.update(key=None, users=[])
    tok = {}
    for uid, roles, owns in (("rao", ["MRM"], []), ("dev", ["DEVELOPER"], []), ("uw", ["UNDERWRITER"], []), ("ops", ["OPS_LEAD"], []), ("cfo", ["CFO"], []),
                             ("pl", ["PROGRAMME_LEAD"], []), ("own1", ["DATA_ENG"], ["DEP-01"]), ("svc", ["SERVICE"], [])):
        tok[uid] = auth.add_user(f"user-{uid}", uid.title(), roles, owns)
    conn.execute("TRUNCATE ctrl.dependency"); roadmap.seed(conn, d / "rm.jsonl")
    conn.execute("TRUNCATE ctrl.model_version, ctrl.model_change_event")
    conn.execute("INSERT INTO ctrl.model_version(model_id,artefact_sha256,version,developer,status) VALUES ('scf_late','sha-test','v1','Senior FDE','IN_VALIDATION')"); conn.commit()
    from meridian.api import app
    with TestClient(app) as c:
        yield c, {k: {"authorization": f"Bearer {v}"} for k, v in tok.items()}, tok
    conn.execute("TRUNCATE ctrl.dependency, ctrl.model_version, ctrl.model_change_event"); conn.execute("DELETE FROM ctrl.incident"); conn.commit()
    mp.undo(); auth._cache.update(key=None, users=[]); auth.THROTTLE.reset()

@pytest.fixture(autouse=True)
def _throttle_reset():
    auth.THROTTLE.reset(); yield; auth.THROTTLE.reset()

def test_health_and_status_are_public_and_say_almost_nothing(api):
    c, *_ = api
    assert c.get("/api/health").json() == {"ok": True}
    assert c.get("/api/auth/status").json() == {"users_configured": True}

def test_every_other_route_refuses_an_anonymous_caller(api):
    c, *_ = api
    n = 0
    for r in _routes():
        for m in r.methods - {"HEAD", "OPTIONS"}:
            if (m, r.path) in auth.PUBLIC: continue
            path = r.path.replace("{case_id}", "1").replace("{incident_id}", "1").replace("{model_id}", "scf_late").replace("{dep_id}", "DEP-01").replace("{merchant_id}", "M1")
            resp = c.request(m, path, json={} if m == "POST" else None); n += 1
            assert resp.status_code == 401, (m, r.path, resp.status_code)
    assert n > 40

def test_docs_and_schema_are_not_served(api):
    c, *_ = api
    assert c.get("/docs").status_code == 404 and c.get("/openapi.json").status_code == 404

def test_any_signed_in_user_can_read_and_sees_who_they_are(api):
    c, h, _ = api
    assert c.get("/api/governance/control-plane", headers=h["cfo"]).status_code == 200
    me = c.get("/api/auth/me", headers=h["rao"]).json()
    assert me["user_id"] == "user-rao" and me["roles"] == ["MRM"] and "token" not in json.dumps(me).lower()

def test_a_bad_token_is_refused_and_looks_like_a_revoked_one(api):
    c, h, tok = api
    bad = c.get("/api/audit", headers={"authorization": "Bearer mer_wrong"})
    gone = auth.add_user("user-gone", "Gone", ["CFO"]); auth.revoke("user-gone")
    revoked = c.get("/api/audit", headers={"authorization": f"Bearer {gone}"})
    assert bad.status_code == revoked.status_code == 401 and bad.json() == revoked.json()
    assert bad.headers["www-authenticate"] == "Bearer"
    assert c.get("/api/audit", headers={"authorization": "Basic abc"}).status_code == 401

def test_failed_attempts_are_audited_without_the_token(api, conn):
    c, *_ = api
    secret = "mer_THIS_SECRET_MUST_NOT_BE_LOGGED"
    c.get("/api/audit", headers={"authorization": f"Bearer {secret}"})
    rows = conn.execute("SELECT detail::text, outcome FROM ctrl.audit_event WHERE domain='AUTH' AND step='AUTH_FAILED' ORDER BY event_id DESC LIMIT 5").fetchall()
    assert rows and rows[0][1] == "UNKNOWN_TOKEN"
    assert not any(secret in r[0] for r in rows)

def test_repeated_failures_lock_the_source_out_even_for_a_valid_token(api):
    c, h, _ = api
    for _ in range(auth.MAX_FAILS): assert c.get("/api/audit", headers={"authorization": "Bearer mer_guess"}).status_code == 401
    r = c.get("/api/audit", headers=h["cfo"])
    assert r.status_code == 429 and r.json()["detail"]["code"] == "TOO_MANY_FAILURES" and "retry-after" in r.headers

def test_a_missing_token_is_not_counted_as_an_attack(api):
    c, h, _ = api
    for _ in range(auth.MAX_FAILS + 3): c.get("/api/audit")
    assert c.get("/api/audit", headers=h["cfo"]).status_code == 200

def test_writes_are_limited_to_the_roles_in_the_policy(api):
    c, h, _ = api
    inc = {"model_id": "fraud_lgbm", "trigger": "t"}
    assert c.post("/api/governance/incidents", json=inc, headers=h["cfo"]).status_code == 403
    assert c.post("/api/governance/incidents", json=inc, headers=h["svc"]).status_code == 403
    for who in ("uw", "ops", "cfo", "svc"):
        r = c.post("/api/governance/models/scf_late/rollback", json={"note": "Restoring the last good model after drift."}, headers=h[who])
        assert r.status_code == 403 and r.json()["detail"]["code"] == "ROLE_NOT_PERMITTED", who
    assert c.post("/api/hitl/1/resolve", json={"status": "APPROVED"}, headers=h["cfo"]).status_code == 403
    assert c.post("/api/fraud/outcome", json={"transaction_id": "T", "outcome": "CONFIRMED_FRAUD"}, headers=h["uw"]).status_code == 403

def test_only_mrm_can_decide_and_the_developer_cannot_approve_their_own_model(api):
    c, h, _ = api
    body = {"to_status": "APPROVED", "note": "Approving my own model, it is fine."}
    r = c.post("/api/governance/models/scf_late/decision", json=body, headers=h["dev"])
    assert r.status_code == 403 and r.json()["detail"]["code"] == "ROLE_NOT_PERMITTED"          # passes the route policy, stopped by the lifecycle rule
    for who in ("uw", "cfo", "ops"):
        assert c.post("/api/governance/models/scf_late/decision", json=body, headers=h[who]).status_code == 403
    r = c.post("/api/governance/models/scf_late/decision", json={"to_status": "APPROVED", "note": "short"}, headers=h["rao"])
    assert r.status_code == 422 and r.json()["detail"]["code"] == "NOTE_REQUIRED"               # MRM passes authn and authz, then needs a real note

def test_identity_comes_from_the_token_not_the_body(api):
    c, h, _ = api
    r = c.post("/api/governance/models/nope/decision", json={"to_status": "APPROVED", "note": "x" * 30, "actor": "Dr Somebody Else"}, headers=h["rao"])
    assert r.status_code == 400 and r.json()["detail"]["code"] == "IDENTITY_MISMATCH"
    r = c.post("/api/governance/models/nope/decision", json={"to_status": "APPROVED", "note": "x" * 30, "role": "DEVELOPER"}, headers=h["rao"])
    assert r.status_code == 403                                      # cannot act as a role you do not hold
    r = c.post("/api/governance/models/nope/decision", json={"to_status": "APPROVED", "note": "x" * 30, "actor": "user-rao"}, headers=h["rao"])
    assert r.status_code == 404 and r.json()["detail"]["code"] == "UNKNOWN_MODEL"     # the right name passes authn, authz and identity
    assert c.post("/api/hitl/1/resolve", json={"status": "APPROVED", "by": "someone.else"}, headers=h["uw"]).status_code == 400
    assert c.post("/api/atm/execution", json={"plan_date": "2030-01-01", "atm_id": "A", "loaded_amount": 1, "loaded_at": "2030-01-01T00:00:00", "by": "x"}, headers=h["own1"]).status_code == 400

def test_the_recorded_actor_is_the_authenticated_user(api, conn):
    c, h, _ = api
    r = c.post("/api/governance/incidents", json={"model_id": "fraud_lgbm", "trigger": "auth test: drift on amt_ratio"}, headers=h["ops"])
    assert r.status_code == 200, r.text
    src = conn.execute("SELECT source FROM ctrl.incident WHERE incident_id=%s", (r.json()["incident_id"],)).fetchone()[0]
    assert src == "MANUAL:Ops (user-ops)"
    ev = conn.execute("SELECT count(*) FROM ctrl.audit_event WHERE domain='GOVERNANCE' AND step='INCIDENT_OPENED' AND ref='fraud_lgbm'").fetchone()[0]
    assert ev >= 1

def test_a_dependency_can_only_be_dated_by_the_programme_lead_or_its_owner(api):
    c, h, _ = api
    past = {"due_date": "2020-01-01", "note": "Committed in the steering call"}
    assert c.post("/api/roadmap/dependencies/DEP-02/due", json=past, headers=h["own1"]).status_code == 403          # owns DEP-01 only
    assert c.post("/api/roadmap/dependencies/DEP-01/due", json=past, headers=h["cfo"]).status_code == 403
    for who in ("own1", "pl"):                                                                                    # authorised: reaches the business rule
        r = c.post("/api/roadmap/dependencies/DEP-01/due", json=past, headers=h[who])
        assert r.status_code == 422 and r.json()["detail"]["code"] == "DATE_IN_PAST", who
    assert c.post("/api/roadmap/dependencies/DEP-01/close", json={"note": "x" * 30}, headers=h["own1"]).status_code in (200, 409, 422)

def test_service_accounts_may_feed_data_but_not_decide(api):
    c, h, _ = api
    hs = h["svc"]
    assert c.post("/api/merchant/cancel", json={"merchant_id": "none", "reason": "x"}, headers=hs).status_code != 403
    assert c.post("/api/hitl/1/resolve", json={"status": "APPROVED"}, headers=hs).status_code == 403
    assert c.post("/api/governance/models/scf_late/decision", json={"to_status": "APPROVED", "note": "x" * 30}, headers=hs).status_code == 403

def test_cors_is_not_a_wildcard(api):
    c, *_ = api
    r = c.options("/api/audit", headers={"origin": "https://evil.example", "access-control-request-method": "GET"})
    assert r.headers.get("access-control-allow-origin") != "*" and "evil.example" not in r.headers.get("access-control-allow-origin", "")
