# Authentication and authorisation

Every `/api` route needs a token. The only exceptions are `GET /api/health` (returns `{"ok": true}`) and `GET /api/auth/status`
(says whether any user exists). Reads need a token too: the audit trail and case evidence are not public.

## First-time setup (you must do this: the dashboard shows a sign-in screen until you do)

```
cd meridian_solution
.venv\Scripts\python -m meridian.auth add --id u-yourname --name "Your Name" --roles PROGRAMME_LEAD
```

The token is printed once and cannot be recovered. Paste it into the dashboard's sign-in screen.
For a throwaway local demo only: `python -m meridian.auth seed-demo` creates one 7-day account per role (it refuses if users already exist).

## Managing users

| Command | Effect |
|---|---|
| `add --id --name --roles R1,R2 [--owns DEP-01,DEP-04] [--expires-days N]` | create a user, print the token once |
| `list` | users, roles, expiry, revoked flag (never tokens) |
| `revoke --id` | the token stops working on the next request |
| `rotate --id [--expires-days N]` | new token, old one dead, account re-enabled |

There is no endpoint that creates or changes users. Only someone with access to the server's files can.
Users are stored in `governance/users.json` (SHA-256 of each token, never the token). Keep that file out of source control and backups that others can read.

## Who can do what

Any signed-in user can read. Writes are limited:

| Action | Roles |
|---|---|
| MRM decision on a model (approve, restrict, reject, retire) | `MRM`. `DEVELOPER` may only resubmit for validation |
| Rollback a model | `MRM` |
| Open an incident | `MRM`, `OPS_LEAD`, `FRAUD_ANALYST`, `UNDERWRITER`, `ATM_PLANNER` |
| Activate a fallback / close an incident | `OPS_LEAD`, `MRM` |
| Set a delivery date / close a dependency | `PROGRAMME_LEAD`, or the user who `--owns` that dependency |
| Resolve a case in the exception queue, submit an invoice | `UNDERWRITER` (`SERVICE` may submit) |
| Fraud authorisation / label an outcome | `FRAUD_ANALYST` (`SERVICE` may authorise) |
| Merchant contracts, events, cancellations | `MERCHANT_OPS`, `SERVICE` |
| ATM balances, executions, route actuals, stockouts | `ATM_PLANNER`, `DATA_ENG`, `SERVICE` (replan: `ATM_PLANNER`) |

Rules the CLI enforces when a user is created:
* `MRM` and `DEVELOPER` cannot be held by the same user: the validator must be independent of the developer.
* A `SERVICE` account holds only `SERVICE`: machines feed data, they do not make human decisions.

## How identity works

* Identity comes only from the token. `by`, `actor` and `role` in a request body are optional; if present, `by`/`actor` must match the signed-in user (else 400 `IDENTITY_MISMATCH`) and `role` must be one the user holds.
* A write route with no entry in `auth.POLICY` is denied (403 `NO_POLICY`). A test fails the build if one is added without a policy.
* Failed attempts are written to the audit log (`domain = AUTH`) with the reason, never the token. Ten failures in 60 seconds from one address blocks that address for the rest of the window (429).
* The caller's address is taken from `X-Forwarded-For` only when the request comes from the dashboard's own proxy (`MERIDIAN_TRUSTED_PROXIES`, default `127.0.0.1,::1`).
* API docs (`/docs`, `/openapi.json`) are switched off. CORS allows only `MERIDIAN_CORS_ORIGINS` (default `http://localhost:3000,http://127.0.0.1:3000`).

## What this does not do

* **No SSO and no MFA.** A token is a static secret: whoever holds it is that user. Federating identity (SSO / OIDC, MFA, joiner-mover-leaver) is dependency DEP-10.
* **No TLS.** Run behind a TLS-terminating proxy; a bearer token over plain HTTP can be read off the network.
* **The API connects to the database as its owner.** The database roles (`m_cfo`, `m_mrm`, ...) are not applied per request, so row-level restriction is the API's own role checks, not Postgres.
* **Reads are not role-restricted.** Any signed-in user can read any screen.
* **The dashboard keeps the token in `sessionStorage`.** It is gone when the tab closes, but script injected into the page could read it.
* **Rate limiting is in memory** and resets when the API restarts.

## Settings

| Variable | Default | Meaning |
|---|---|---|
| `MERIDIAN_USERS_FILE` | `governance/users.json` | where users are stored |
| `MERIDIAN_TRUSTED_PROXIES` | `127.0.0.1,::1` | addresses whose `X-Forwarded-For` is believed |
| `MERIDIAN_CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000` | allowed browser origins |
