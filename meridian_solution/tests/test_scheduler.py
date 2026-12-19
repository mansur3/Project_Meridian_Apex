"""Monitoring scheduler and alert channel. Run inside a rolled-back savepoint with a fake sender, so nothing leaves the machine."""
import time, pytest
from meridian import alerts, atm, incidents, monitor, scheduler
from meridian.mrm import GovernanceError

@pytest.fixture()
def ok_send():
    sent = []
    return sent, (lambda ch, body: (sent.append(body) or (True, None)))

@pytest.fixture()
def hook(monkeypatch):
    monkeypatch.setenv("MERIDIAN_ALERT_WEBHOOK_URL", "https://hooks.example.test/secret-path-123")
    monkeypatch.delenv("MERIDIAN_ALERT_WEBHOOK_SECRET", raising=False)

@pytest.fixture(scope="module")
def atm_res(conn):
    return {"model": {"stockout_rate": 0.15, "weekend_stockout_rate": 0.10}}

def _force_status(monkeypatch, status):
    """Make one metric report the given status so the alert logic is exercised without depending on the extract."""
    real = monitor.run
    def fake(conn, run_id, a):
        out = real(conn, run_id, a)
        conn.execute("UPDATE ctrl.monitor_result SET status=%s, value=0.9 WHERE run_id=%s AND model='atm_q85' AND metric='service_level_gap_abs'", (status, run_id))
        return out
    monkeypatch.setattr(monitor, "run", fake)

def test_a_cycle_records_itself_and_reports_what_it_found(sp, atm_res):
    r = scheduler.run_cycle(sp, atm_res, interval_s=900)
    assert r["status"] == "OK" and set(r["monitor"]) == {"OK", "WARN", "ESCALATE"} and "alerts" in r
    assert scheduler.history(sp, 1)[0]["status"] == "OK"

def test_an_escalation_raises_one_alert_and_does_not_repeat_it_next_cycle(sp, atm_res, monkeypatch):
    _force_status(monkeypatch, "ESCALATE")
    scheduler.run_cycle(sp, atm_res, interval_s=900); first = alerts.listing(sp, "OPEN")
    scheduler.run_cycle(sp, atm_res, interval_s=900); second = alerts.listing(sp, "OPEN")
    mine = [a for a in second if a["dedupe_key"] == "monitor:atm_q85:service_level_gap_abs:-:ESCALATE"]
    assert len(mine) == 1 and mine[0]["severity"] == "HIGH" and len(second) == len(first)

def test_a_metric_that_drifts_while_escalated_is_one_incident(sp, atm_res, monkeypatch):
    _force_status(monkeypatch, "ESCALATE")
    scheduler.run_cycle(sp, atm_res, interval_s=900)
    n = sp.execute("SELECT count(*) FROM ctrl.incident WHERE model_id='atm_q85' AND status='OPEN'").fetchone()[0]
    real = monitor.run
    monkeypatch.setattr(monitor, "run", lambda c, rid, a: (real(c, rid, a), c.execute("UPDATE ctrl.monitor_result SET status='ESCALATE', value=0.77 WHERE run_id=%s AND model='atm_q85' AND metric='service_level_gap_abs'", (rid,)))[0])
    scheduler.run_cycle(sp, atm_res, interval_s=900)
    assert sp.execute("SELECT count(*) FROM ctrl.incident WHERE model_id='atm_q85' AND status='OPEN'").fetchone()[0] == n == 1

def test_an_open_incident_raises_a_decision_alert_that_clears_when_a_person_acts(sp, atm_res, monkeypatch):
    _force_status(monkeypatch, "ESCALATE")
    scheduler.run_cycle(sp, atm_res, interval_s=900)
    iid = sp.execute("SELECT incident_id FROM ctrl.incident WHERE model_id='atm_q85' AND status='OPEN'").fetchone()[0]
    assert any(a["dedupe_key"] == f"incident:{iid}" for a in alerts.listing(sp, "OPEN"))
    incidents.activate_fallback(sp, iid, "Ops lead", "Forecast under-covers; switching to legacy")
    scheduler.run_cycle(sp, atm_res, interval_s=900)
    assert not any(a["dedupe_key"] == f"incident:{iid}" for a in alerts.listing(sp, "OPEN"))

def test_a_metric_that_recovers_clears_its_alert(sp, atm_res, monkeypatch):
    _force_status(monkeypatch, "ESCALATE"); scheduler.run_cycle(sp, atm_res, interval_s=900)
    monkeypatch.undo(); _force_status(monkeypatch, "OK"); scheduler.run_cycle(sp, atm_res, interval_s=900)
    assert not any(a["dedupe_key"].startswith("monitor:atm_q85:service_level_gap_abs") for a in alerts.listing(sp, "OPEN"))

def test_a_warning_becoming_an_escalation_is_not_swallowed(sp, atm_res, monkeypatch):
    _force_status(monkeypatch, "WARN"); scheduler.run_cycle(sp, atm_res, interval_s=900)
    monkeypatch.undo(); _force_status(monkeypatch, "ESCALATE"); scheduler.run_cycle(sp, atm_res, interval_s=900)
    keys = {a["dedupe_key"]: a for a in alerts.listing(sp, "OPEN")}
    assert "monitor:atm_q85:service_level_gap_abs:-:ESCALATE" in keys and "monitor:atm_q85:service_level_gap_abs:-:WARN" not in keys

def test_a_failed_cycle_is_recorded_alerted_and_does_not_raise(sp, atm_res, monkeypatch):
    monkeypatch.setattr(monitor, "run", lambda *a: (_ for _ in ()).throw(RuntimeError("db went away")))
    sp.execute("SAVEPOINT cyc")
    r = scheduler.run_cycle(sp, atm_res, interval_s=900)
    assert r["status"] == "FAILED" and "db went away" in r["error"]
    assert scheduler.history(sp, 1)[0]["status"] == "FAILED"
    assert any(a["kind"] == "SCHEDULER_FAILURE" and a["severity"] == "HIGH" for a in alerts.listing(sp, "OPEN"))

def test_a_long_gap_since_the_last_good_cycle_is_flagged(sp, atm_res):
    scheduler.run_cycle(sp, atm_res, interval_s=900)
    sp.execute("UPDATE ctrl.scheduler_run SET finished_at = now() - interval '5 hours'")
    scheduler.run_cycle(sp, atm_res, interval_s=900)
    assert any(a["kind"] == "MONITORING_GAP" for a in alerts.listing(sp, "OPEN"))

# ------------------------------------------------------------------ alert channel
def test_without_a_channel_alerts_stay_pending_and_nothing_is_sent(sp, monkeypatch):
    monkeypatch.delenv("MERIDIAN_ALERT_WEBHOOK_URL", raising=False)
    alerts.raise_alert(sp, "HIGH", "T", "s", "m", "k1")
    sent = []
    r = alerts.deliver_pending(sp, send=lambda *a: sent.append(a) or (True, None))
    assert sent == [] and r["waiting_for_channel"] >= 1 and alerts.listing(sp)[0]["delivery_status"] == "PENDING"

def test_a_configured_channel_delivers_once_and_marks_it(sp, hook, ok_send):
    sent, send = ok_send
    aid = alerts.raise_alert(sp, "HIGH", "T", "subject", "message", "k2")
    alerts.deliver_pending(sp, send=send); alerts.deliver_pending(sp, send=send)
    assert [b["alert_id"] for b in sent].count(aid) == 1 and alerts.get(sp, aid)["delivery_status"] == "DELIVERED"
    assert "subject" in [b for b in sent if b["alert_id"] == aid][0]["text"]

def test_low_severity_stays_in_the_app(sp, hook, ok_send):
    sent, send = ok_send
    aid = alerts.raise_alert(sp, "LOW", "T", "s", "m", "k3"); alerts.deliver_pending(sp, send=send)
    assert aid not in [b["alert_id"] for b in sent] and alerts.get(sp, aid)["delivery_status"] == "IN_APP_ONLY"

def test_failed_delivery_is_retried_then_given_up_visibly(sp, hook):
    aid = alerts.raise_alert(sp, "HIGH", "T", "s", "m", "k4")
    for _ in range(alerts.MAX_ATTEMPTS + 2): alerts.deliver_pending(sp, send=lambda ch, b: (False, "HTTP 500"))
    a = alerts.get(sp, aid)
    assert a["delivery_status"] == "FAILED" and a["delivery_attempts"] == alerts.MAX_ATTEMPTS and a["last_error"] == "HTTP 500"

def test_a_retry_succeeds_after_a_failure(sp, hook, ok_send):
    aid = alerts.raise_alert(sp, "HIGH", "T", "s", "m", "k5")
    alerts.deliver_pending(sp, send=lambda ch, b: (False, "timeout")); alerts.deliver_pending(sp, send=ok_send[1])
    assert alerts.get(sp, aid)["delivery_status"] == "DELIVERED"

def test_the_webhook_url_is_never_exposed(hook):
    assert "url" not in alerts.public_channel() and alerts.public_channel()["target"] == "hooks.example.test"
    assert "secret-path" not in str(alerts.public_channel())

@pytest.mark.parametrize("url", ["http://hooks.example.test/x", "ftp://x/y", "not a url"])
def test_only_https_is_accepted_unless_explicitly_relaxed(monkeypatch, url):
    monkeypatch.setenv("MERIDIAN_ALERT_WEBHOOK_URL", url); monkeypatch.delenv("MERIDIAN_ALERT_ALLOW_HTTP", raising=False)
    c = alerts.channel(); assert c["configured"] is False and c["problem"]

def test_http_is_allowed_for_a_local_sink_when_opted_in(monkeypatch):
    monkeypatch.setenv("MERIDIAN_ALERT_WEBHOOK_URL", "http://127.0.0.1:9/x"); monkeypatch.setenv("MERIDIAN_ALERT_ALLOW_HTTP", "1")
    assert alerts.channel()["configured"] is True

def test_errors_from_the_sender_never_contain_the_url(monkeypatch):
    monkeypatch.setenv("MERIDIAN_ALERT_WEBHOOK_URL", "http://127.0.0.1:9/very-secret"); monkeypatch.setenv("MERIDIAN_ALERT_ALLOW_HTTP", "1")
    ok, err = alerts.post(alerts.channel(), {"text": "x"}, timeout=1)
    assert ok is False and "very-secret" not in err

def test_the_payload_is_signed_when_a_secret_is_set(monkeypatch):
    import http.server, threading, hmac, hashlib, json
    got = {}
    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            got["body"] = self.rfile.read(int(self.headers["Content-Length"])); got["sig"] = self.headers.get("X-Meridian-Signature"); self.send_response(200); self.end_headers()
        def log_message(self, *a): pass
    srv = http.server.HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("MERIDIAN_ALERT_WEBHOOK_URL", f"http://127.0.0.1:{srv.server_port}/h"); monkeypatch.setenv("MERIDIAN_ALERT_ALLOW_HTTP", "1"); monkeypatch.setenv("MERIDIAN_ALERT_WEBHOOK_SECRET", "s3cret")
    ok, err = alerts.post(alerts.channel(), {"text": "hello"}); srv.shutdown()
    assert ok and got["sig"] == "sha256=" + hmac.new(b"s3cret", got["body"], hashlib.sha256).hexdigest()

def test_acknowledging_needs_a_named_person_and_only_works_once(sp):
    aid = alerts.raise_alert(sp, "HIGH", "T", "s", "m", "k6")
    with pytest.raises(GovernanceError) as e: alerts.ack(sp, aid, "")
    assert e.value.code == "ACTOR_REQUIRED"
    assert alerts.ack(sp, aid, "Ops lead")["status"] == "ACKNOWLEDGED"
    with pytest.raises(GovernanceError) as e: alerts.ack(sp, aid, "Ops lead")
    assert e.value.code == "ILLEGAL_TRANSITION"
    with pytest.raises(GovernanceError) as e: alerts.ack(sp, 99999, "Ops lead")
    assert e.value.code == "UNKNOWN_ALERT"

def test_channel_test_refuses_when_nothing_is_configured(sp, monkeypatch):
    monkeypatch.delenv("MERIDIAN_ALERT_WEBHOOK_URL", raising=False)
    with pytest.raises(GovernanceError) as e: alerts.send_test(sp, "Ops lead")
    assert e.value.code == "NO_CHANNEL"

# ------------------------------------------------------------------ the loop
def test_the_loop_runs_a_cycle_and_a_second_one_is_refused_while_busy():
    calls = []; gate = __import__("threading").Event()
    s = scheduler.Scheduler(lambda kind: (calls.append(kind), gate.wait(2))[0] or {"status": "OK"}, interval_s=1, first_delay_s=0)
    import threading; t = threading.Thread(target=s.trigger, args=("MANUAL",)); t.start(); time.sleep(0.2)
    assert s.trigger("MANUAL")["status"] == "SKIPPED"
    gate.set(); t.join(); assert calls == ["MANUAL"]

def test_a_crashing_job_does_not_kill_the_loop():
    n = []
    def job(kind): n.append(1); raise RuntimeError("boom")
    s = scheduler.Scheduler(job, interval_s=1, first_delay_s=0); s.interval_s = 1
    assert s.trigger("SCHEDULE")["status"] == "FAILED" and s.trigger("SCHEDULE")["status"] == "FAILED" and len(n) == 2

def test_interval_zero_disables_the_scheduler(monkeypatch):
    monkeypatch.setenv("MERIDIAN_MONITOR_INTERVAL_S", "0")
    s = scheduler.Scheduler(lambda k: {}, scheduler._interval())
    assert not s.enabled and s.start() is False

def test_a_bad_interval_falls_back_to_the_default(monkeypatch):
    monkeypatch.setenv("MERIDIAN_MONITOR_INTERVAL_S", "soon"); assert scheduler._interval() == 900
