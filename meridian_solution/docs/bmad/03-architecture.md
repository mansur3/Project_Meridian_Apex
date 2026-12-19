# Architecture — Verify-Then-Fund
*BMAD phase: Solutioning (Architect) · Maps to Miro blueprint §1–§8*

## Principle
Deterministic control first, quantitative model second, generative AI last. The control lives where it cannot be bypassed: **the database**.

```mermaid
flowchart LR
  CSV[Source extracts<br/>AR · ERP · Card · ATM] --> L[load.py<br/>PII dropped]
  L --> RAW[(raw.*)]
  RAW --> GATE[ctrl.run_funding_gate<br/>collateral_registry PK]
  RAW --> DQ[dq.py → ctrl.dq_result]
  GATE --> MART[mart.* settlement truth · exposure]
  RAW --> FR[fraud.py HGB + cost threshold] --> FS[ctrl.fraud_score]
  RAW --> AT[atm.py q95 + conformal] --> AF[ctrl.atm_forecast]
  RAW --> CL[KMeans ~18/cluster] --> CC[ctrl.cit_cluster]
  RAW --> SR[scf.py risk model — shadow]
  MC[merch.* POD events] --> SLA[merch.activation_sla]
  DQ & GATE & FS & AF --> LOG[ctrl.decision_log · model_run]
```

## Schemas
| Schema | Role |
|---|---|
| `raw` | Landed data, constraints (PK/CHECK/UNIQUE) encode grain. ERP post-event columns are commented as leakage. |
| `ctrl` | Funding gate, registry, decisions, DQ results, model outputs, decision log. |
| `mart` | KPI views (`scf_kpi`, `invoice_settlement`, `duplicate_exposure`, `invoice_logistics`). |
| `merch` | Contract / POD / activation tables + SLA view (awaiting real events). |

## Key decisions (see `ctrl.decision_log`, D-001…D-007)
1. Gate = `PRIMARY KEY (fingerprint)`; plpgsql orders by (invoice_date, order_item_id) so the earliest claim owns collateral.
2. Fingerprint implemented once in SQL, mirrored in Python, **parity-tested**.
3. PostgreSQL 16 (private `pgserver` instance for the pilot; no change needed to move to managed Postgres).
4. scikit-learn gradient boosting, in-process: no data leaves the perimeter.
5. Chronological validation everywhere; thresholds tuned on a separate window from test.

## Gap → control → proof
| Gap | Control | Test |
|---|---|---|
| Duplicate collateral | registry PK + gate | `test_registry_constraint_rejects…`, `test_no_duplicate_collateral_is_eligible` |
| payment_date semantics | `mart.scf_kpi` | `test_naive_paid_kpi_is_the_defect` |
| Order-id fan-out | item-grain view + DQ | `test_erp_join_is_item_grain…` |
| Leakage | FORBIDDEN sets | `test_models_never_use_post_event_features` |
| PII | selective load + DQ | `test_no_pii_columns_landed` |
| Merchant clock | POD-anchored view | `test_merchant_sla_anchored_at_pod` |

## Production path (not built)
Event ingestion (CDC/webhooks) · real-time scoring API · bank cash ledger feed · SHAP reason codes · MRM model cards · drift monitoring · RBAC/row-level security · OCR/VLM extraction behind human review.
