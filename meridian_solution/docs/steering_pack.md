# Project Meridian: steering committee pack

*Generated 2026-12-19 from the live control plane. Every figure is computed from the run; states a person must grant are marked as such.*

## Where we stand

- **Pilot gate: NOT READY.** 4 blocker(s), 8 signature(s) outstanding.
- Dependencies: 19 registered, 19 undated, 4 feeds awaiting data.

## Decisions requested

| # | Decision | FDE recommendation | Evidence | Conditions |
|---|---|---|---|---|
| 1 | Reject RFC-042 as the quantitative scoring architecture | **APPROVE** | Scoring, funding and dispatch code contains no LLM or network client (scanned); models are in-perimeter gradient-boosted trees with deterministic reasons; generative AI is limited to bounded extraction behind a confidence gate. | Per blueprint section 6; the RFC text itself is not part of this pack's data and was not re-tested here |
| 2 | Approve Verify-Then-Fund as the target architecture | **APPROVE** | 223 fingerprints repeat across different order items; the gate blocks them and the registry rejects a second claim even from raw SQL. | Duplicate fingerprints prove key reuse, not confirmed cross-lender fraud; Cross-lender check is a sandbox until DEP-06 is delivered |
| 3 | Prioritise deterministic SCF collateral and settlement controls first | **APPROVE** | The legacy dashboard reports 100% paid; payment status says 65.4%. 5,183 unpaid invoices carry a payment date. | True on-time settlement needs bank receipts (DEP-01); today's figure is status-based |
| 4 | Re-anchor merchant activation to carrier proof of delivery | **APPROVE WITH CONDITIONS** | Kits spend 3.5 days in transit on average (11.7% of the 30-day SLA) before delivery; 586 kits are flagged in transit. | Needs the approved SLA definition (DEP-14); POD events are seeded from ERP; live 3PL events are DEP-05; Activation feed not loaded (0 events) |
| 5 | Develop cost-sensitive fraud decisioning inside the bank perimeter | **APPROVE DEVELOPMENT, NOT DEPLOYMENT** | Reason-coded model on a time-ordered split: gross benefit $64,094 on the test window after $2,556 of review cost. | The extract is separable by one feature (AUC 1.000), so real performance is unknown; Benefit is gross of recovery: recoveries not loaded (DEP-02); 0 of 3 models approved by MRM |
| 6 | Replace flat ATM cash buffers with a validated quantile forecast and constrained CIT planning | **APPROVE WITH CONDITIONS** | Backtest on the last 28 days: excess cash 30.7% -> 10.4%, capital cost per ATM-day $3.62 -> $0.95. Plan for 120 ATMs: 613.8 km, $2,183 truck cost, no constraint violations. | Stockouts rise from 4.0% to 12.2% (the 85th-percentile target tolerates 15%): the business must choose this trade-off (DEP-15); 120 of 1,200 ATMs; no balance history (DEP-04, DEP-08); Routing is per cluster, not a full vehicle-routing solution; no service windows or vault limits (DEP-09) |
| 7 | Assign owners and deadlines for all missing data dependencies | **ACTION REQUIRED** | 19 dependencies are registered, all with an owner and a proposed needed-by day. 19 still have no delivery date. | Dates must come from the owners; the system will not fill them in |
| 8 | Fund a 90-day controlled pilot with MRM, Security and business sign-off gates | **APPROVE, GATED** | Pilot gate today: NOT READY with 4 blocker(s) and 8 signature(s) outstanding. | Start with the SCF verify-then-fund slice; keep the predictive model out of the funding path until MRM approves it; Gate is mechanical: see the blockers list |

## Blockers to a controlled pilot

- 1.4 Missing data owners and delivery dates are assigned: 19 of 19 dependencies have an owner; 0 have a delivery date or are already delivered
- 2.2 Payment reporting matches reconciled source-of-truth status: Status-based paid rate 65.4% replaces the naive 100%; true on-time settlement needs bank receipts (0 loaded)
- 4.1 MRM approval for in-scope quantitative models: 0 of 3 current models approved
- 19 dependencies have no delivery date

## 90-day phases: exit criteria

### Phase 1: Discovery and forensic audit (days 1-15)

| Criterion | State | Evidence | Owner |
|---|---|---|---|
| 1.1 Business owners agree on the problem definitions | HUMAN_ONLY | KPI baselines and 10 reported-vs-verified claims are assembled; agreement is a person's act | CFO / FDE |
| 1.2 Data Engineering certifies source extracts | EVIDENCE_READY | 30 contract checks pass; 4 feeds have a contract but no data; DQ findings are listed under Data quality | Data Engineering |
| 1.3 MRM confirms model scope and validation requirements | EVIDENCE_READY | 3 model cards state intended use, not-for, target, validation and limitations | Model Risk Management |
| 1.4 Missing data owners and delivery dates are assigned | NOT_MET | 19 of 19 dependencies have an owner; 0 have a delivery date or are already delivered | Programme lead |

### Phase 2: Foundational controls (days 16-35)

| Criterion | State | Evidence | Owner |
|---|---|---|---|
| 2.1 Duplicate invoice test cases are blocked deterministically | MET | 223 duplicate-collateral invoices blocked; 0 duplicate fingerprints among ELIGIBLE invoices; the registry rejects a second claim even from raw SQL (tested) | SCF Operations |
| 2.2 Payment reporting matches reconciled source-of-truth status | BLOCKED_ON_FEED | Status-based paid rate 65.4% replaces the naive 100%; true on-time settlement needs bank receipts (0 loaded) | Treasury |
| 2.3 Event schemas are approved | EVIDENCE_READY | 9 of 9 data contracts match their live schema; approval of the merchant event schema is outstanding | Merchant Operations / Engineering |
| 2.4 Feature timing and leakage rules are documented | MET | 0 critical lineage failures; ATM features proven point-in-time by perturbation; 1 non-critical finding(s) for the approver (fraud amt_ratio separates the extract perfectly) | FDE / MRM |

### Phase 3: Intelligence and workflow build (days 36-65)

| Criterion | State | Evidence | Owner |
|---|---|---|---|
| 3.1 Models pass initial out-of-time validation | PARTIAL | Chronological splits: SCF late-delivery ROC-AUC 0.75; ATM model vs legacy backtest on the last 28 days. Fraud PR-AUC 0.999 is not informative: the synthetic extract is separable by one feature | FDE / MRM |
| 3.2 SHAP / reason-code outputs are reproducible | MET | Deterministic across repeated runs on 420 fraud reason rows; SCF HIGH tier carries reasons | FDE |
| 3.3 Business users complete workflow UAT | HUMAN_ONLY | Operations consoles for SCF, fraud, merchant and ATM exist; no UAT session is recorded | CFO and domain owners |
| 3.4 Security and MRM reviews have no unresolved critical blockers | HUMAN_ONLY | 0 critical control failures in the automated checks; no security or MRM review is recorded | Security / MRM |

### Phase 4: Pilot, validation and handover (days 66-90)

| Criterion | State | Evidence | Owner |
|---|---|---|---|
| 4.1 MRM approval for in-scope quantitative models | NOT_MET | 0 of 3 current models approved | Model Risk Management |
| 4.2 Incident, fallback and rollback processes validated | PARTIAL | Incident, fallback (fraud, SCF and ATM enforced) and review are tested. Rollback has only been exercised in tests, never on a signed production artefact | CTO / MRM |
| 4.3 Shadow-mode comparison with legacy decisions | PARTIAL | ATM model vs legacy policy is backtested. No legacy fraud or SCF decision log is in the pack to compare against | Domain owners |
| 4.4 Formal business-owner approval | HUMAN_ONLY | No business-owner approval is recorded; acceptance criteria are unsigned | CFO |
| 4.5 Runbooks, training and handover | EVIDENCE_READY | Fallback and rollback procedures are written into the steering pack appendix; no training is recorded | FDE / Operations |

## Board review checklist (blueprint section 9)

| # | Item | State | Evidence |
|---|---|---|---|
| 1 | Every business symptom maps to a verified or explicitly unverified root cause | MET | 10 claims checked: 1 confirmed, 5 contradicted, 4 explicitly not verifiable from the pack |
| 2 | Every root cause maps to a control, workflow or data remediation | EVIDENCE_READY | Architecture page and decision log map each; a reviewer must agree |
| 3 | Every data gap has an owner and delivery date | NOT_MET | 19 dependencies, all with an owner; 19 have no delivery date: DEP-01, DEP-02, DEP-03, DEP-04, DEP-05, DEP-06 ... |
| 4 | Every model has a defined target, decision timestamp and validation plan | PARTIAL | Target and validation plan are on all 3 model cards; the decision timestamp is not a recorded card field |
| 5 | Every high-impact action has a deterministic policy gate | EVIDENCE_READY | Funding gate (registry constraint), fraud thresholds from policy, dispatch constraints; a reviewer must agree the list is complete |
| 6 | Every exception has a human owner and evidence packet | PARTIAL | 0 queue cases lack an evidence packet; the queue records who resolved a case but has no assignee field |
| 7 | Every business outcome is measured from reconciled source data | PARTIAL | Fraud benefit is gross of recovery (AWAITING_RECOVERY_FEED); settlement is status-based until receipts load (0 loaded); ATM outcome feeds are contracts only |
| 8 | Security, privacy, MRM and operational resilience are represented | PARTIAL | 0 critical control failures; the control-plane scorecard lists the gaps (encryption, secrets, SSO and MFA, scheduler) |
| 9 | The first pilot slice is achievable with available data and integrations | MET | SCF verify-then-fund slice: invoice intake, fingerprint, atomic reservation, payment reconciliation, underwriter queue, audit and CFO dashboard all exist and run on the supplied data |
| 10 | CFO and domain owners approve acceptance criteria | HUMAN_ONLY | No acceptance is recorded |

## Dependency register

| ID | Dependency | Kind | Owner | Needed by day (proposed) | Delivery date | Status |
|---|---|---|---|---|---|---|
| DEP-01 | Bank cash receipts | FEED | Treasury | 35 | not set | AWAITING_FEED |
| DEP-02 | Fraud recoveries and chargeback outcomes | FEED | Fraud Operations | 65 | not set | AWAITING_FEED |
| DEP-03 | Merchant activation events | FEED | Acquiring | 65 | not set | AWAITING_FEED |
| DEP-04 | ATM cash balance and loaded amounts | FEED | ATM switch / CIT partner | 35 | not set | AWAITING_FEED |
| DEP-05 | Live 3PL proof-of-delivery events | INTEGRATION | Merchant Operations / 3PL | 35 | not set | OPEN |
| DEP-06 | Real cross-lender duplicate registry | INTEGRATION | Risk / partner lenders | 65 | not set | OPEN |
| DEP-07 | Perimeter OCR / vision extractor | INTEGRATION | CTO / Security | 65 | not set | OPEN |
| DEP-08 | Full 1,200-ATM network extract | INTEGRATION | ATM switch | 65 | not set | OPEN |
| DEP-09 | CIT service windows, vault limits and staffing | INTEGRATION | CIT partner | 65 | not set | OPEN |
| DEP-10 | Enterprise identity for API callers (SSO / OIDC and MFA) | INTEGRATION | CTO / Security | 65 | not set | OPEN |
| DEP-11 | Scheduler and alert delivery for monitoring | INTEGRATION | CTO / FDE | 75 | not set | OPEN |
| DEP-12 | Confirm KPI definitions and financial baselines | DECISION | CFO / FDE | 15 | not set | OPEN |
| DEP-13 | Confirm business assumptions with accountable owners (15 inputs are assumptions) | DECISION | Each domain owner (see Assumptions) | 15 | not set | OPEN |
| DEP-14 | Approve the POD-anchored activation SLA definition | DECISION | Merchant Operations / Policy | 35 | not set | OPEN |
| DEP-15 | Choose the ATM service-level trade-off | DECISION | Head of Retail Cash & CIT | 35 | not set | OPEN |
| DEP-16 | Data Engineering certification of source extracts | SIGNOFF | Data Engineering | 15 | not set | OPEN |
| DEP-17 | Security review of the in-perimeter design | SIGNOFF | Security | 65 | not set | OPEN |
| DEP-18 | Business workflow UAT and acceptance criteria | SIGNOFF | CFO and domain owners | 65 | not set | OPEN |
| DEP-19 | MRM independent validation of the three models | SIGNOFF | Model Risk Management | 80 | not set | OPEN |

## Appendix: runbooks

**When a monitor escalates:** an incident opens and a fallback is *proposed*. A named person activates it (`POST /api/governance/incidents/{id}/fallback`); scoring switches immediately. Close it with a review note and a corrective action.

- `fraud_lgbm` -> **RULES_REVIEW**: Model scores suspended. A transaction goes to REVIEW when amount is at least fraud_fallback_amt_ratio times its 30-day average, otherwise ALLOW. Nothing is auto-blocked.
- `scf_late` -> **MANUAL_UNDERWRITING**: Late-delivery tier suspended: every invoice is UNSCORED and goes to an underwriter. The deterministic collateral gate is not affected.
- `atm_q85` -> **LEGACY_POLICY**: Planner uses the legacy position (30-day mean x buffer) until the forecast is revalidated.

**Rollback:** `POST /api/governance/models/{id}/rollback` by the MRM role restores a previously signed artefact from the archive after verifying its hash. It refuses when no earlier signed artefact exists; use the fallback then. The pipeline retrains on every run, so a rollback holds until the next run.

## What this pack does not prove

- Performance on real data: the extracts are synthetic and one fraud feature separates the classes perfectly.
- That any person has agreed, certified or approved anything. No sign-off has been recorded.
- Behaviour at the 1,200-ATM scale, with real balances, or with live 3PL, Treasury or recovery feeds.
- That a token holder is the person it was issued to: tokens are static secrets with no SSO or MFA, and the API connects to the database as its owner.
