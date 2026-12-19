# Project Meridian: Verify-Then-Fund (Python + PostgreSQL + Next.js)

```
uv sync
uv run python -m meridian.pipeline                      # rebuild DB, gate, DQ, models + SHAP, dispatch, monitors -> reports/run_results.json
uv run pytest -q                                        # 33 tests
uv run uvicorn meridian.api:app --port 8000             # API (live Postgres + real-time scoring)
cd dashboard && npm install && npm run build && npx next start -p 3000   # dashboard at http://localhost:3000
```

PostgreSQL 16 runs privately via `pgserver` (data in `.pgdata/`); it does not touch other local databases.

- `docs/bmad/` BMAD artefacts (brief, PRD, architecture, epics) and `docs/model_cards/` (generated each run)
- `sql/` schema, extensions, RBAC · `src/meridian/` code · `tests/` · `reports/run_report.md`
- Dashboard personas: CFO, SCF underwriter, Fraud ops, Merchant ops, ATM/CIT, MRM/Risk/Security, Architecture (4 lenses)

## Source-document corrections applied

Review cost $18 (policy 3.1), 85th-percentile ATM service level (3.2), 30-day merchant SLA from POD (SCF-2.4),
fingerprint over vendor/customer/invoice#/amount without currency (SCF-2.1), truck cost $290/day + $0.40/mile.

## Authentication
Every API route needs a per-user token; see `docs/authentication.md` (first-time setup: `python -m meridian.auth add ...`).
