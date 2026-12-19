# Monitoring scheduler and alert channel

## What runs
Inside the API process, every `MERIDIAN_MONITOR_INTERVAL_S` seconds (default 900; `0` turns it off; first run 30 s after start):
1. Notes a **monitoring gap** if the last good cycle finished more than 3 intervals ago (the service was down).
2. Re-runs the monitoring checks on the data in the database (PSI drift, outcome shift, ATM service level).
3. Opens an incident for each escalated metric that has none. A metric that stays escalated while its value drifts is one incident.
4. Raises one alert per condition and clears it when the condition stops holding (see below).
5. Pushes undelivered MEDIUM and HIGH alerts to the webhook. LOW stays in the app.

It never retrains, never activates a fallback and never changes a live control. Those stay human decisions.

## Alerts
| Kind | Severity | Raised when | Clears when |
|---|---|---|---|
| MONITOR_ESCALATE | HIGH | a metric is at or past its escalation threshold | it is no longer escalated |
| MONITOR_WARN | MEDIUM | a metric is at or past its warning threshold | it is no longer in warning |
| INCIDENT_NEEDS_DECISION | the incident's | an incident is OPEN (fallback proposed, not decided) | someone activates the fallback or closes it |
| SCHEDULER_FAILURE | HIGH | a cycle fails | the next cycle succeeds |
| MONITORING_GAP | MEDIUM | the service was down for 3+ intervals | stays until acknowledged or cleared by hand |

A live alert is unique per condition, so a problem that persists does not message you every cycle. A warning that becomes an escalation raises the escalation.

## Configure the channel
Set in the API's environment (never in a file the dashboard serves):

| Variable | Meaning |
|---|---|
| `MERIDIAN_ALERT_WEBHOOK_URL` | https URL of a Slack or Teams incoming webhook, or your own receiver. JSON body with a `text` field plus `alert_id`, `severity`, `kind`, `subject`, `message`. |
| `MERIDIAN_ALERT_WEBHOOK_SECRET` | optional. Adds `X-Meridian-Signature: sha256=<HMAC-SHA256 of the body>`. |
| `MERIDIAN_ALERT_ALLOW_HTTP=1` | allow `http://` for a local test sink only. |
| `MERIDIAN_MONITOR_INTERVAL_S` | cycle interval in seconds. |

The URL and secret are read from the environment and never stored, logged or returned by the API. A failed send is retried each cycle, up to 5 attempts, then stays visible as `FAILED`.
Use **Send test message** (Governance > Incidents) to prove the channel before relying on it.

## Who can do what
Run monitoring now, acknowledge an alert and send a test message need `OPS_LEAD`, `MRM` or `PROGRAMME_LEAD`. Any signed-in user can read status and alerts.

API: `GET /api/ops/status`, `GET /api/ops/alerts?status=`, `POST /api/ops/run-now`, `POST /api/ops/alerts/{id}/ack`, `POST /api/ops/channel-test`. Every step is in the audit trail under domain `OPS`.

## Limits
- It runs inside the API process. If the API is down nothing runs and nothing alerts. Keep an external uptime check on `/api/health`.
- The extract is static, so repeated cycles return the same numbers until new data is loaded. The scheduler is proven by tests, not by drift in this dataset.
- Control checks (`controls.run_all`) still run only with the pipeline.
- Rebuilding the database with the pipeline wipes alert and run history (it also wipes incidents).
- Delivery has been tested against a local receiver, not against Slack, Teams or a production endpoint.
- DEP-11 stays OPEN in the roadmap register: closing it is its owner's decision once a real channel is live.
