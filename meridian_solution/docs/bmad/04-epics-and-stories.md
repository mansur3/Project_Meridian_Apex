# Epics & Stories
*BMAD phase: Planning → Implementation (PO/Dev). Status: ✅ built & tested in `meridian_solution` · 🔲 open*

## E1 — SCF Verify-Then-Fund
| ID | Story | Acceptance criteria | Status |
|---|---|---|---|
| 1.1 | Collateral uniqueness gate | Given two invoices with equal fingerprint, the later is `BLOCK_DUPLICATE_COLLATERAL` and a raw INSERT of the same fingerprint into the registry fails | ✅ |
| 1.2 | Settlement truth KPI | Naive and correct paid-% shown; unpaid-with-date count reported | ✅ |
| 1.3 | Item-grain join + DQ | 15,000 joined rows for 15,000 invoices | ✅ |
| 1.4 | Shadow overdue-risk model | Origination-time features only; chronological split; ROC-AUC reported | ✅ (AUC 0.63, weak) |
| 1.5 | Bank cash-ledger integration → true on-time settlement & DSO | Actual receipt date per invoice | 🔲 owner: Treasury |
| 1.6 | Cross-lender duplicate verification | External registry/partner | 🔲 |
| 1.7 | Bounded OCR/VLM extraction with HITL | Extraction only, never scoring | 🔲 |

## E2 — Fraud decisioning
| 2.1 | Cost-sensitive scoring | PR-AUC + cost reported, never accuracy; threshold from validation | ✅ |
| 2.2 | SHAP per-decision reason codes | Top-3 reasons per REVIEW/BLOCK | 🔲 |
| 2.3 | Real-time scoring API + SLA | p99 latency target set with CTO | 🔲 |
| 2.4 | Recoveries/chargeback feed | Net-of-recovery benefit | 🔲 |
| 2.5 | Reconcile fraud rate across policy, briefing and warehouse | Single label definition | 🔲 |

## E3 — Merchant activation
| 3.1 | POD-anchored SLA model | `AWAITING_POD/IN_SLA/MET/SLA_BREACH` states | ✅ (fixtures only) |
| 3.2 | 3PL POD event ingestion | Webhook/batch into `merch.terminal_shipment` | 🔲 |
| 3.3 | Activation workflow + breach alerts | Ops queue | 🔲 |

## E4 — ATM / CIT
| 4.1 | Quantile forecast + conformal calibration | Backtest vs legacy on last 28 days | ✅ |
| 4.2 | CIT clustering (~18/cluster) | Cluster table | ✅ (sizes 10–27: balance constraint open) |
| 4.3 | Constrained dispatch optimiser | Truck, cash, service constraints | 🔲 |
| 4.4 | Full network + balance/dispatch history | 1,200 ATMs | 🔲 |

## E5 — Governance
| 5.1 | Persisted DQ checks & decision log | Queryable in `ctrl` | ✅ |
| 5.2 | MRM model cards & sign-off | Per model | 🔲 |
| 5.3 | Drift/performance monitoring & escalation | Thresholds from §15.3 | 🔲 |
| 5.4 | RBAC / row-level security | Role matrix | 🔲 |
| 5.5 | Data contracts per feed | Schema, key, null and value rules; undelivered feeds show AWAITING_FEED, not pass or fail | ✅ (4 feeds awaiting owners) |
| 5.6 | PII classification + perimeter checks | Every column classified; no direct identifiers; pseudonymous ids unreadable outside data engineering; masked view stays masked | ✅ |
| 5.7 | Lineage, point-in-time and leakage tests | No post-event feature; ATM features unchanged when the future changes; chronological splits; single-feature separability scan | ✅ (1 open finding: fraud `amt_ratio` AUC 1.000) |
| 5.8 | MRM lifecycle + change control | Approval needs role MRM, not the developer, passing gates and a note; sign-off binds to the artefact hash; durable ledger | ✅ built, 🔲 no model signed |
| 5.9 | Incident, fallback, rollback, review | Escalation opens an incident; a person activates the fallback (fraud, SCF, ATM enforced); closure needs review + corrective action; rollback restores a signed artefact | ✅ |
| 5.10 | Generative-AI boundary | No LLM or network client in decision code; extraction never feeds a score; intake gated to HITL | ✅ |
| 5.11 | Authenticated callers | Every route needs a per-user token; write routes are role-checked; identity comes only from the token; failed attempts are audited and throttled | ✅ |
| 5.13 | Enterprise identity | SSO / OIDC and MFA instead of static tokens (DEP-10) | 🔲 |
| 5.12 | Scheduled monitoring + alert delivery | Monitoring re-runs on an interval, opens incidents, raises deduplicated alerts and pushes them to a webhook with retry; see docs/monitoring.md | ✅ (runs in the API process; needs an external uptime check and a real channel) |

## Suggested 90-day sequence
Days 0–15 E1.2/1.3, 1.5 kickoff · 15–45 E1.1 shadow · 45–75 E2.1–2.2, E4.1, E3.2 · 75–90 controlled go-live + steering gate.

## Status update (second build)
Built and tested: 1.4 (late-delivery scorer, SHAP + adverse-action codes), 1.5 (ledger contract), 1.6 (registry adapter, sandbox client), 1.7 (extractor stand-in + 25-case golden gate + HITL), 2.2, 2.3 (p99 12.8 ms), 2.4 (recovery contract), 2.5 (10-claim reconciliation), 3.2, 3.3, 4.3, 5.2, 5.3, 5.4.
Still blocked on data or owners: Treasury cash receipts, fraud recoveries, merchant activation events, 1,200-ATM network with balances, a real cross-lender registry, a perimeter VLM, MRM sign-off.
Corrections from the source PDFs: $18 review cost, 85th-percentile ATM service level, 30-day SLA from POD, 4-field fingerprint.

## E6 — Delivery control (blueprint sections 8-9, case study sections 10 and 16)
| ID | Story | Acceptance criteria | Status |
|---|---|---|---|
| 6.1 | Dependency register | Every missing feed, integration, decision and sign-off has an owner and a proposed needed-by day; delivery dates are set only by named owners; feeds close on data | ✅ (19 registered, 0 dated) |
| 6.2 | Phase exit criteria | 4 phases evaluated; MET only where a query proves it, human gates stay HUMAN_ONLY until the owner closes them with evidence | ✅ |
| 6.3 | Board checklist (section 9) | 10 items scored from evidence | ✅ (2 met, 1 not met, 4 partial, 2 evidence ready, 1 human) |
| 6.4 | Pilot gate | Mechanical verdict with named blockers | ✅ NOT_READY (4 blockers) |
| 6.5 | Steering pack | 8 decisions with computed evidence and conditions, runbooks, what it does not prove; written to docs/steering_pack.md | ✅ |
| 6.6 | Owner dates and acknowledgements | Owners supply 19 delivery dates | 🔲 owners |
