"""Monitoring scheduler. Re-runs the monitoring checks on an interval, opens incidents for escalations, raises alerts and delivers them.

What it does each cycle: (1) records a monitoring gap if the service was down for a while, (2) re-runs monitor.run against the current data,
(3) opens an incident for each escalated metric that has none, (4) raises an alert per warning / escalation / incident that needs a decision
and clears the ones that no longer hold, (5) pushes undelivered alerts to the channel.

What it does not do: it does not retrain, activate a fallback or change any live control. Those stay human decisions.
It lives inside the API process: if the API is down nothing runs, and nothing can alert you that it is down. An external uptime check on
/api/health is still needed for that."""
import threading, time, uuid, datetime as dt
from contextlib import nullcontext
from . import alerts, audit, incidents, monitor

def _interval():
    import os
    # a serverless function cannot hold a background loop, so on Vercel the scheduler is off unless explicitly set
    default = "0" if os.environ.get("VERCEL") else "900"
    try: return max(0, int(os.environ.get("MERIDIAN_MONITOR_INTERVAL_S", default)))
    except ValueError: return int(default)

def _sync_monitor_alerts(conn, run_id):
    raised = cleared = 0
    for model, metric, feature, value, status, warn, esc in conn.execute("SELECT model, metric, feature, value, status, warn_at, escalate_at FROM ctrl.monitor_result WHERE run_id=%s", (run_id,)).fetchall():
        base = f"monitor:{model}:{metric}:{feature or '-'}"
        what = f"{metric}{' on ' + feature if feature else ''}"
        for lvl, sev, limit in (("ESCALATE", "HIGH", esc), ("WARN", "MEDIUM", warn)):
            if status == lvl:
                raised += alerts.raise_alert(conn, sev, "MONITOR_" + lvl, f"{model}: {what} is {lvl}", f"{what} = {value:.3f}, {lvl.lower()} threshold {limit:g}", f"{base}:{lvl}") is not None
            else:
                cleared += alerts.clear(conn, f"{base}:{lvl}") is not None
    return raised, cleared

def _sync_incident_alerts(conn):
    """An OPEN incident is waiting for a person to decide on the fallback: that is what the alert is for."""
    raised = cleared = 0
    for iid, model, trigger, sev, fb in conn.execute("SELECT incident_id, model_id, trigger, severity, proposed_fallback FROM ctrl.incident WHERE status='OPEN'").fetchall():
        raised += alerts.raise_alert(conn, sev, "INCIDENT_NEEDS_DECISION", f"Incident #{iid} on {model} needs a decision",
                                     f"{trigger}. Proposed fallback {fb} has not been activated; an Ops lead or MRM must decide.", f"incident:{iid}") is not None
    for (key,) in conn.execute("""SELECT dedupe_key FROM ctrl.alert WHERE status<>'CLEARED' AND left(dedupe_key, 9)='incident:'
                                  AND substring(dedupe_key from 10)::int NOT IN (SELECT incident_id FROM ctrl.incident WHERE status='OPEN')""").fetchall():
        cleared += alerts.clear(conn, key) is not None
    return raised, cleared

def run_cycle(conn, atm_res, lock=None, trigger="SCHEDULE", send=alerts.post, interval_s=None):
    """One monitoring cycle. Never raises: a failure is recorded and alerted."""
    lock = lock or nullcontext(); interval_s = _interval() if interval_s is None else interval_s
    with lock:
        sr = conn.execute("INSERT INTO ctrl.scheduler_run(trigger) VALUES (%s) RETURNING run_id", (trigger,)).fetchone()[0]
    detail, status = {}, "OK"
    try:
        with lock:
            if interval_s:
                last = conn.execute("SELECT max(finished_at) FROM ctrl.scheduler_run WHERE status IN ('OK','DEGRADED') AND run_id<>%s", (sr,)).fetchone()[0]
                if last and (dt.datetime.now(dt.timezone.utc) - last).total_seconds() > 3 * interval_s:
                    alerts.raise_alert(conn, "MEDIUM", "MONITORING_GAP", "Monitoring did not run for a while",
                                       f"The last successful cycle finished at {last:%Y-%m-%d %H:%M} UTC, more than 3 intervals ago. Drift may have gone unseen.", f"gap:{last:%Y%m%d%H%M}")
            run_id = uuid.uuid4()
            res = monitor.run(conn, run_id, atm_res)
            detail["monitor"] = {s: sum(m["status"] == s for m in res) for s in ("OK", "WARN", "ESCALATE")}
            detail["incidents_opened"] = incidents.open_from_monitor(conn, run_id)
            r1, c1 = _sync_monitor_alerts(conn, run_id); r2, c2 = _sync_incident_alerts(conn)
            detail["alerts"] = {"raised": r1 + r2, "cleared": c1 + c2}
            audit.write(conn, "OPS", f"scheduler:{sr}", [{"step": "MONITOR_CYCLE", "outcome": "PASS", "detail": {"trigger": trigger, **detail}}])
        detail["delivery"] = alerts.deliver_pending(conn, lock, send)
        if detail["delivery"]["failed"]:
            status = "DEGRADED"
    except Exception as e:
        status, detail["error"] = "FAILED", f"{type(e).__name__}: {e}"[:300]
        try:
            with lock:
                alerts.raise_alert(conn, "HIGH", "SCHEDULER_FAILURE", "The monitoring cycle failed", f"{detail['error']}. Monitoring did not complete; drift and incidents may be missed until it is fixed.", "scheduler:failure")
        except Exception:
            pass
    else:
        with lock: alerts.clear(conn, "scheduler:failure")
    with lock:
        conn.execute("UPDATE ctrl.scheduler_run SET finished_at=now(), status=%s, detail=%s::jsonb WHERE run_id=%s", (status, __import__("json").dumps(detail, default=str), sr))
    return {"run_id": sr, "status": status, **detail}

def history(conn, limit=10):
    return [{"run_id": r[0], "started_at": r[1].isoformat(), "finished_at": r[2].isoformat() if r[2] else None, "trigger": r[3], "status": r[4], "detail": r[5]}
            for r in conn.execute("SELECT run_id, started_at, finished_at, trigger, status, detail FROM ctrl.scheduler_run ORDER BY run_id DESC LIMIT %s", (limit,)).fetchall()]

class Scheduler:
    """Background loop. One cycle at a time; a manual run while one is in progress is refused, not queued."""
    def __init__(self, job, interval_s, first_delay_s=30):
        self.job, self.interval_s, self.first_delay_s = job, interval_s, first_delay_s
        self._stop, self._busy, self._thread = threading.Event(), threading.Lock(), None
        self.next_due = None

    @property
    def enabled(self): return self.interval_s > 0

    def start(self):
        if not self.enabled or self._thread: return False
        self.next_due = time.time() + self.first_delay_s
        self._thread = threading.Thread(target=self._loop, name="meridian-scheduler", daemon=True); self._thread.start()
        return True

    def stop(self):
        self._stop.set()
        if self._thread: self._thread.join(timeout=5)

    def _loop(self):
        if self._stop.wait(self.first_delay_s): return
        while True:
            self.trigger("SCHEDULE")
            self.next_due = time.time() + self.interval_s
            if self._stop.wait(self.interval_s): return

    def trigger(self, kind):
        if not self._busy.acquire(blocking=False):
            return {"status": "SKIPPED", "reason": "a monitoring cycle is already running"}
        try:
            return self.job(kind)
        except Exception as e:                         # run_cycle does not raise; this keeps the thread alive whatever the job does
            return {"status": "FAILED", "error": f"{type(e).__name__}: {e}"[:300]}
        finally:
            self._busy.release()
