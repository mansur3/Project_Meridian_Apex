# Project Meridian — Apex Meridian Financial Group
## End-to-End Senior Forward Deployed Engineering (FDE) Engagement

**Document type:** Enterprise BFSI discovery, forensic audit, solution architecture and delivery blueprint  
**Source pack:** `Apex_Meridian_BFSI_Complete_FDE_Pack.zip`  
**Engagement window:** 90-day pilot  
**Classification in source material:** Confidential — fictional FDE training artifact  
**Prepared as:** Consolidated case-study report

---

## Document control and evidence conventions

This document consolidates the company overview, SCF/MRM policy, CTO RFC-042, stakeholder interviews, operations inbox, Q3 finance/MIS pack, four warehouse datasets and four Python notebooks supplied in the case-study pack, together with the findings discussed in this conversation.

The case pack explicitly identifies itself as a fictional FDE training artifact. It should not be represented as evidence about a real financial institution.

### Evidence labels

- **[Source-reported]** — stated in a company document, policy, interview, inbox export or Q3 MIS pack.
- **[Dataset-verified]** — recalculated from the supplied CSV files.
- **[Notebook logic]** — implementation or calculation present in the supplied Python notebooks; not automatically proof of production effectiveness.
- **[FDE assessment]** — root-cause interpretation based on the available evidence.
- **[Proposed]** — recommended future-state design, control or acceptance criterion.
- **[Requires validation]** — cannot be proven with the supplied extracts and needs additional data or business-owner confirmation.

> **Important:** The case pack's own documents contain inconsistencies. This report preserves the source claims, identifies discrepancies and avoids silently substituting one figure for another.

---

# 1. Executive summary

## 1.1 The engagement mandate

Apex Meridian Financial Group's Office of the CFO commissioned Project Meridian to investigate four deteriorating business outcomes:

1. Supply Chain Finance (SCF) net interest margin (NIM) compression of 35 basis points.
2. USD 4.8 million in invoice/payment fraud principal write-offs.
3. Merchant Acquiring organic revenue contraction of 1.4%.
4. Excess ATM cash of 38%, alongside weekend stockouts and cash-in-transit (CIT) inefficiency.

The CFO requested a working fix within 90 days, not a presentation-only engagement.

The enterprise profile in the source pack reports:

| Dimension | Source-reported profile |
|---|---:|
| Consolidated assets | USD 45.0 billion |
| Corporate anchors | 1,420 |
| Tier-1/Tier-2 suppliers | 18,500 |
| Active merchants | 145,000 |
| Retail ATMs | 1,200 |
| Daily risk, invoice, payment and cash-routing decisions | Approximately 10 million |
| Internal cost of capital on trapped vault/ATM currency | 5.50% annualized |
| CIT route clusters | 68 clusters, approximately 18 ATMs each |

## 1.2 Executive diagnosis

**The primary issue is not a lack of AI. It is a failure of business controls, data semantics, event capture, risk decisioning and operational feedback loops.**

The investigation identifies four distinct problem areas:

| Domain | Business symptom | Root-cause direction |
|---|---|---|
| SCF | Write-offs, NIM compression, DSO mismatch and duplicate financing | No enforced collateral uniqueness gate; payment-date semantics wrong; logistics risk not properly represented |
| Merchant Acquiring | Revenue contraction and delayed activation | Activation SLA begins at contract signature rather than carrier proof of delivery |
| Fraud | High reported accuracy but uncertain fraud capture and review economics | Severe class imbalance; raw accuracy is inappropriate; missing browser values are channel-dependent |
| ATM/CIT | Idle cash and weekend stockouts at the same time | Flat moving average and uniform 40% buffer ignore salary-window and weekend demand patterns |

## 1.3 Recommended solution

Adopt **Verify-Then-Fund**, a governed compound-AI and quantitative decisioning architecture:

- Data contracts and field-level quality controls.
- Deterministic SHA-256 collateral uniqueness gate.
- Correct settlement and DSO calculations.
- In-VPC quantitative models for SCF risk, fraud and ATM demand.
- Bounded OCR/Vision-LLM for invoice document extraction only.
- Human-in-the-loop (HITL) exception handling.
- SHAP reason codes, model monitoring and reproducible decision records.
- Event-driven merchant delivery and activation workflow.
- Forecast-led ATM cash planning and route optimization.

Do not implement the CTO's proposed single external zero-shot LLM as the credit, fraud or liquidity scoring engine. The supplied MRM policy explicitly prohibits that design for quantitative decisions and restricts generative models to upstream document parsing and human-reviewed exception preparation behind deterministic controls.

---

# 2. Engagement initiation and business discovery

## 2.1 Stakeholder map

| Stakeholder | Role | Engagement responsibility |
|---|---|---|
| Vikram Sethi | CFO / Sponsor | P&L recovery, working-capital release, benefits sign-off |
| Marcus Vance | CTO | Technology direction and RFC-042 proposal |
| Dr. Elena Rostova | VP Model Risk Management (MRM) | Model governance and veto authority |
| David Chen | Lead Data Engineering | Warehouse extract quality and source certification |
| Ananya Rao | Senior SCF Credit Analyst | Funding workflow, invoice review and underwriting pain points |
| Carlos Mendez | Head of Retail Cash & CIT | Cash dispatch, safety buffers, stockout and route operations |
| Sarah Jenkins | Merchant Onboarding Operations Lead | POS fulfillment, activation SLA and merchant retention |

## 2.2 Discovery questions an FDE should ask

### CFO / Finance
- Which P&L metric is deteriorating?
- What is the approved baseline and target?
- How is the metric calculated?
- Which loss categories are realized versus estimated?
- What is the cost of inaction?
- What does success at day 30, 60 and 90 mean?

### SCF Underwriting
- What event makes an invoice eligible for funding?
- How is duplicate collateral detected?
- Is invoice identity shared across facilities or lenders?
- Which payment status is authoritative?
- Which fields are available at origination versus after delivery or settlement?
- What causes disputes, dilution and overdue balances?

### Merchant Operations
- When is the merchant contract signed?
- When is the MID generated?
- When is the POS kit dispatched?
- What is the authoritative proof-of-delivery event?
- When does the activation SLA begin?
- What event proves the merchant is active and generating MDR?

### Fraud Operations
- What is the confirmed fraud label?
- When does the label mature?
- What is the recovery amount?
- What is the cost of an investigation?
- What are the consequences of false positives and false negatives?
- Are channel-specific features available?

### ATM/CIT Operations
- What is the live cash balance?
- What are the minimum and maximum cash thresholds?
- What is the stockout penalty?
- What does a truck route cost?
- What are truck capacity, service-window and vault constraints?
- Which ATMs experience salary-window and weekend demand spikes?

### Data Engineering / MRM
- What is the grain and primary key of each extract?
- Which fields are populated by default?
- Which fields are post-event and therefore leakage risks?
- Can all features be reconstructed as of decision time?
- What are the data lineage, access, retention and audit requirements?
- What model approval and monitoring gates apply?

## 2.3 Initial business hypotheses

| Hypothesis | Evidence to test | Resulting investigation |
|---|---|---|
| SCF settlement is overstated | `payment_date` population versus `payment_status` | Recalculate paid rate, DSO and on-time settlement |
| Invoice PDFs are financed more than once | Supplier, buyer, invoice number and amount | Build normalized fingerprint and duplicate-group audit |
| Shipping mode is a poor risk proxy | Scheduled/actual delivery, corridor and overdue outcomes | Segment late delivery and disputes by logistics attributes |
| POS delivery delays consume activation window | Contract, dispatch, customs, POD and activation events | Reconstruct merchant lifecycle |
| Fraud model accuracy is misleading | Fraud base rate and confusion matrix | Evaluate PR-AUC and expected net savings |
| ATM cash buffers are inefficient | Salary dates, weekends, withdrawals and replenishment | Backtest quantile forecasts and cash policy |

---

# 3. Source inventory and data understanding

## 3.1 Business and policy documents

| File | Purpose |
|---|---|
| `01_company_and_bfsi_channel_overview.pdf` | Enterprise profile, operational flows, source systems, owners and CFO mandate |
| `02_scf_credit_and_mrm_policy.pdf` | SCF controls, quantitative-model governance, privacy and AI boundaries |
| `03_cto_rfc042_and_infrastructure_benchmarks.pdf` | CTO's unified LLM proposal, MRM veto, cost/latency comparison and target architecture |
| `04_stakeholder_interview_notes.pdf` | Verbatim stakeholder discovery notes and operational pain points |
| `05_operations_inbox_export.pdf` | Operational escalations and audit trail |
| `06_q3_finance_and_mis_pack.pdf` | Q3 financial scorecard and steering committee decisions |

## 3.2 Warehouse datasets

| Dataset | Source system | Rows | Columns | Grain / important trap |
|---|---|---:|---:|---|
| `erp_supply_chain_orders.csv` | SAP TM / WMS | 15,000 | 53 | `Order Id` repeats; `Order Item Id` is unique in the supplied extract |
| `ar_b2b_invoices.csv` | Oracle AR / SCF | 15,000 | 11 | `payment_date` is pre-populated; do not equate non-null with payment |
| `card_payment_events.csv` | Core Switch / Fraud | 20,000 | 12 | Fraud minority class; browser nulls depend on channel |
| `atm_cash_logs.csv` | ATM Switch / CIT | 21,600 | 7 | 120 ATMs × 180 days; only a subset of the 1,200-ATM enterprise profile |

## 3.3 Supplied notebooks

| Notebook | Intended purpose |
|---|---|
| `01_fde_data_verification_and_bfsi_bridge.py` | Grain, payment-date, fraud imbalance, browser null and duplicate-hash checks |
| `02_root_cause_eda_and_leakage_audit.py` | Shipping-mode segmentation, POS delivery and ATM legacy policy audit |
| `03_cto_llm_vs_xgboost_bakeoff_eval.py` | Simulated LLM heuristic versus in-VPC GBDT evaluation |
| `04_production_compound_ai_and_cit_optimizer.py` | Hash gate, ATM quantile forecast and K-Means route clustering prototype |

**Notebook caveat:** These scripts are starter implementations. Their presence does not prove that a production-grade service, validated model or operational control has been deployed.

---

# 4. Forensic data audit — verified findings

## 4.1 ERP supply-chain orders

**[Dataset-verified]**

| Check | Result |
|---|---:|
| Total rows | 15,000 |
| Unique `Order Id` | 7,569 |
| Unique `Order Item Id` | 15,000 |
| Overall `Late_delivery_risk` mean | 49.5267% |
| POS Hardware Kit rows | 2,748 |
| POS Hardware Kit late-delivery rate | 48.1805% |

### Root cause and implication

`Order Id` is not the row-level key because a customer order can contain multiple items. Joining invoice data to the ERP order table at order-header grain risks row multiplication or incorrect aggregation.

**Required control:** use `Order Item Id` as the item-level join key, validate one-to-one or expected relationship cardinality, and document the grain of each downstream metric.

### Leakage warning

`Days for shipping (real)` and delivery outcome fields are known after shipment completion. They may be used for retrospective analysis and target construction, but must not be used as features in a model scoring the invoice at origination unless the event is already known at that decision time.

## 4.2 Accounts receivable / SCF invoices

**[Dataset-verified]**

| Payment status | Rows | Share |
|---|---:|---:|
| Paid | 9,817 | 65.4467% |
| Overdue | 3,413 | 22.7533% |
| Pending | 1,575 | 10.5000% |
| Cancelled | 195 | 1.3000% |
| **Total** | **15,000** | **100%** |

- `payment_date` nulls: **0**.
- Unpaid rows with non-null `payment_date`: **5,183**.
- The supplied interview notes explain that ERP writes a scheduled due date into `payment_date` at record creation and overwrites it only when cash clears.
- Therefore, `payment_date IS NOT NULL` is not a valid paid-cash condition.

### BI settlement calculation defect

The operations inbox confirms the Q3 dashboard calculation:

```sql
COUNT(
  CASE WHEN payment_date IS NOT NULL THEN 1 END
) / COUNT(*)
```

That calculation returns 100% on the supplied CSV because every row has a populated date. The inbox reports that the production dashboard returned 92.1%; the exact production extract/query state that generated 92.1% is not present in the ZIP, so that precise value cannot be reproduced from the supplied CSV.

A basic paid-status proportion on the supplied extract is:

```sql
SELECT
    100.0 * COUNT(*) FILTER (
        WHERE payment_status = 'Paid'
    ) / COUNT(*) AS paid_invoice_percentage
FROM ar_b2b_invoices;
```

**Important distinction:** this is a paid-status proportion, not an on-time settlement rate. On-time settlement requires a verified actual cash receipt date and contractual due date.

### Duplicate collateral fingerprint audit

The supplied notebook constructs a SHA-256 fingerprint from:

```text
vendor_id | customer_id | invoice_number | total_amount (2 decimal places)
```

**[Dataset-verified using the notebook's normalization logic]**

| Measure | Result |
|---|---:|
| Rows belonging to duplicate groups | 450 |
| Distinct duplicate fingerprints / groups | 225 |
| Extra duplicate rows beyond first occurrence | 225 |
| Amount represented by one row per duplicate group | USD 2,183,488.93 |
| Amount represented by the extra duplicate rows | USD 2,183,488.93 |

This is **detected duplicate-key exposure in the supplied file**, not proven realized fraud loss, confirmed cross-lender double financing or recoverable funds. The operations inbox separately documents one confirmed case: USD 92,400 against invoice `INV-000481921` funded by Apex Meridian and a rival factor.

### Required data controls

- Normalize supplier and buyer identifiers.
- Normalize invoice-number whitespace, punctuation and case.
- Normalize amount precision and currency.
- Include currency in the canonical identity or convert to a documented base representation.
- Enforce an atomic, idempotent uniqueness reservation before wire release.
- Store status, owner, timestamps, evidence and release/reversal events.
- Consider fuzzy/document similarity checks for altered invoice identifiers.
- A bank-internal hash registry does not detect another lender's financing unless a trusted cross-lender verification mechanism exists.

## 4.3 Card payment events / fraud

**[Dataset-verified]**

| Check | Result |
|---|---:|
| Total events | 20,000 |
| Fraud-labelled events | 541 |
| Fraud rate | 2.705% |
| Legitimate events | 19,459 |
| Browser nulls | 8,221 |
| Browser null share | 41.105% |

Browser null counts by channel:

| Channel | Null browser rows |
|---|---:|
| ATM | 2,954 |
| In-Store | 5,267 |
| Online | 0 |

The source policy and overview state an expected/base fraud rate of approximately 2.05% (98/2). The supplied CSV produces 2.705%. This discrepancy must be reconciled before the bank adopts a baseline or model threshold.

The stakeholder/DE suggestion to drop all null-browser rows is unsafe: browser is not expected for ATM and in-store transactions. Preserve nulls where structurally valid and model channel-specific availability.

### Fraud feature and leakage controls

Potential predictors include transaction amount, historical average, declines, prior chargebacks, merchant category and channel. The `is_fraud` field is the label. `fraud_amount_lost` is a financial outcome and must not be used as a predictor if it is only known after the event.

Ensure every feature is available at the scoring timestamp. Avoid future chargeback or investigation outcomes leaking into historical training features.

## 4.4 ATM cash logs

**[Dataset-verified]**

| Check | Result |
|---|---:|
| Rows | 21,600 |
| ATMs | 120 |
| Date range | 1 April 2025 – 27 September 2025 |
| Days per ATM | 180 |
| Average withdrawal, non-salary window | USD 48,633.32 |
| Average withdrawal, salary window | USD 68,898.19 |
| Average weekday withdrawal | USD 51,805.20 |
| Average weekend withdrawal | USD 64,451.35 |

Derived comparisons:

- Salary-window mean is approximately **41.7% higher** than non-salary-window mean.
- Weekend mean is approximately **24.4% higher** than weekday mean.

The company overview reports 1,200 ATMs, while the supplied extract contains 120. The 120-ATM extract must be treated as a sample/pilot subset until representativeness is established.

The CSV includes withdrawal amount, date, coordinates and calendar flags. It does **not** include current cash balance, replenishment amount, dispatch time, stockout timestamp, CIT truck capacity, route cost or service-level penalty at ATM level. Forecasting demand is possible; fully optimizing cash replenishment and CIT routes requires those missing operational inputs.

---

# 5. Root-cause analysis by business domain

## 5.1 Problem 1 — Supply Chain Finance (SCF)

### Business problem

The bank advances 85% of invoice face value at origination, then expects the buyer/obligor to settle 100% at maturity (typically 30–60 days). The bank earns its spread after accounting for dilution and disputes.

The reported symptoms are:
- NIM fell from 3.15% in Q1 to 2.63% in Q3.
- Q3 target is 3.00%, a 35 bps gap.
- Reported versus true DSO was 38 versus 62 days in Q3.
- Invoice/payment fraud write-offs reached USD 4.8M.
- Visual PDF checks did not prevent duplicate financing.

### Root causes

1. **No enforced collateral uniqueness control:** visually authentic PDFs can be financed more than once.
2. **Payment-date semantic error:** scheduled due dates are mistaken for cleared cash.
3. **Logistics risk bypass:** shipping class is treated as a simplistic risk indicator instead of assessing courier SLA, corridor congestion and historical buyer disputes.
4. **Data grain and feature timing:** order-header and order-item grain can be confused; post-event shipping attributes can leak into origination models.
5. **Fragmented underwriting workflow:** the stakeholder reports exporting ERP receivables into Excel before using the lending portal.

### Problematic fields and required action

| Field | Defect / risk | Corrective action |
|---|---|---|
| `vendor_id` | No shared uniqueness enforcement | Normalize and include in collateral identity |
| `customer_id` | Buyer identity not validated against pledged collateral | Include in fingerprint and buyer validation |
| `invoice_number` | Same invoice may be financed again | Canonicalize and enforce uniqueness |
| `total_amount` | Currency and precision must be normalized | Include amount and currency safely |
| `currency` | Must not be ignored in identity checks | Include in canonical key or normalize explicitly |
| `order_item_id` | Must link invoice to the correct order item | Validate referential integrity |
| `payment_status` | Authoritative status field in supplied extract | Use for paid/overdue/pending state |
| `payment_date` | Pre-filled scheduled date | Do not use non-null as proof of settlement |
| `Days for shipping (real)` | Post-event | Exclude from origination-time model features |
| `Shipping Mode` | First/Second Class labels used as a crude risk proxy | Combine with SLA, corridor and historical outcome |
| `Market`, `Order Region` | Broad geography | Add specific corridor, customs and carrier attributes where available |

### Proposed SCF solution

**Verify-Then-Fund workflow**

1. Receive invoice through EDI, portal or email PDF.
2. Extract document fields using bank-perimeter OCR/Vision-LLM.
3. Validate mandatory fields, tax identity, amount, currency and order linkage.
4. Normalize identifiers and generate a SHA-256 collateral fingerprint.
5. Atomically reserve the collateral key in a registry before funding.
6. Check buyer, supplier, logistics corridor, disputes and historical performance.
7. Score late-delivery/repayment risk using an approved in-VPC quantitative model.
8. Route exceptions to an underwriter with evidence and deterministic reason codes.
9. Release funding only after all deterministic gates and approvals pass.
10. Reconcile actual cash receipt and settlement status to the ledger.

### Example fingerprint prototype

```python
import hashlib
from decimal import Decimal, ROUND_HALF_UP

def canonical_amount(value):
    return str(
        Decimal(str(value)).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP
        )
    )

def invoice_fingerprint(
    vendor_id,
    customer_id,
    invoice_number,
    amount,
    currency
):
    canonical = "|".join([
        str(vendor_id).strip().upper(),
        str(customer_id).strip().upper(),
        str(invoice_number).strip().upper(),
        canonical_amount(amount),
        str(currency).strip().upper()
    ])

    return hashlib.sha256(
        canonical.encode("utf-8")
    ).hexdigest()
```

**Production caveat:** hashing is not a complete fraud solution. The registry must support atomic reservation, idempotency, concurrency, status transitions, audit logs, reversals and access controls. A cross-lender control requires a trusted external registry, network or verification partner.

## 5.2 Problem 2 — Merchant Acquiring

### Business problem

The merchant signs an acquiring contract and a merchant ID is generated. A 3PL then ships an EMV/POS terminal kit. The current 30-day activation clock starts on contract signature rather than delivery.

The stakeholder reports that kits are delayed in LATAM and Pacific Asia customs/transit. The operations inbox records 420 kits delayed more than six days in Panama and Manila customs.

The supplied ERP extract contains 2,748 POS Hardware Kit rows with a 48.1805% late-delivery rate.

### Root causes

- Contract signature and physical delivery are treated as the same operational milestone.
- There is no reliable carrier Proof-of-Delivery (POD) anchor in the supplied extract.
- Customs and corridor delay events are not represented in a complete merchant lifecycle.
- Merchant activation and first transaction timestamps are missing from the provided CSVs.
- Revenue lost because of late activation cannot be calculated precisely from the supplied data.

### Fields and data required

| Field / event | Purpose |
|---|---|
| Contract signed timestamp | Commercial start event |
| MID generated timestamp | Merchant account provisioning |
| POS kit dispatch timestamp | Fulfillment start |
| Carrier / tracking ID | Logistics identity |
| Customs release timestamp | Customs milestone |
| Carrier POD timestamp | Authoritative delivery event |
| Merchant activation timestamp | Activation completion |
| First successful transaction timestamp | Evidence of live acquiring usage |
| MDR revenue by merchant | Financial outcome |
| Merchant cancellation / competitor loss reason | Churn outcome |

### Proposed solution

Implement an event-driven merchant lifecycle:

`Contract Signed → MID Generated → POS Dispatched → Customs / In Transit → POD Confirmed → Activation Window → First Successful Transaction → MDR Monitoring`

**Policy change:** start the 30-day activation clock from carrier POD, as directed by the Q3 steering committee resolution, subject to formal business-policy approval and operational definition of a valid POD event.

### Deliverables

- Carrier webhook integration.
- Merchant fulfillment event store.
- POD validation service.
- Activation SLA monitor.
- Late-delivery prediction and exception queue.
- Merchant retention workflow.
- MDR and activation performance dashboard.

## 5.3 Problem 3 — Payment fraud

### Business problem

The engineering team reports a 98% accuracy prototype. The dataset has a 2.705% fraud label rate, so raw accuracy can conceal poor fraud detection.

The binding policy defines cost-sensitive evaluation:

`Net Savings = Recovered Fraud Principal − (Alert Count × USD 18 manual review cost)`

### Root causes

- Accuracy is not an appropriate primary model-selection metric for a rare fraud class.
- Browser telemetry is missing by design for ATM and in-store channels.
- Threshold selection is not demonstrably tied to recovery economics.
- Recovery outcomes are not included in the supplied card dataset.
- Fraud labels and post-event outcomes need point-in-time controls.

### Proposed model

Use an in-VPC tabular model such as LightGBM/XGBoost, with:
- Channel-aware features.
- Transaction amount versus customer historical average.
- Decline velocity.
- Prior chargeback history, only when known at decision time.
- Merchant category and channel.
- Time and velocity features where source data supports them.
- Missingness indicators where appropriate.

### Evaluation

| Metric | Business interpretation |
|---|---|
| PR-AUC / Average Precision | Performance on minority fraud class |
| Recall | Share of fraud captured |
| Precision | Alert quality |
| ROC-AUC | Overall discrimination |
| False-positive rate | Legitimate customer friction |
| Calibration | Reliability of predicted risk |
| Alert volume | Investigation workload |
| Net savings | Economic value |
| Recovered principal | Realized recovery outcome |

Do not claim realized recovery based on the supplied CSV: it has `fraud_amount_lost`, not confirmed recovery outcomes. Integrate investigation, chargeback and recovery records.

### Operating workflow

`Payment Event → Feature Service → Fraud Score → Deterministic Threshold / Rules → Approve, Step-up, Hold or Alert → Investigator → Confirmed Outcome → Recovery → Feedback`

Any block/decline action must follow approved policy, audit and customer-treatment requirements.

## 5.4 Problem 4 — ATM cash and CIT optimization

### Business problem

The legacy approach uses a flat 30-day moving average plus a 40% manual safety buffer. The source notes salary-window demand spikes on days 1–5 and 26–31, as well as weekend transit-hub demand.

The operations inbox reports 14 transit-hub ATMs ran dry on a Sunday during a salary window while suburban clusters returned USD 1.4M in unspent cash the following Monday.

The source also reports USD 290 per truck per day plus USD 0.40 per mile for hauling idle cash.

### Root causes

- A flat moving average does not represent salary-window and weekend patterns.
- A uniform buffer is applied to heterogeneous ATM demand profiles.
- Dispatch decisions are not sufficiently linked to current cash balance and forecast demand.
- Route planning does not fully optimize cash needs, truck capacity, distance, service windows and stockout penalties.

### Proposed solution

1. Build ATM-level time-series features: lag 1, lag 7, rolling means, day of week, day of month, salary-window and weekend flags.
2. Train an 85th-percentile demand forecaster.
3. Backtest against the legacy 30-day moving-average-plus-40% policy.
4. Calculate replenishment using forecast demand, current cash balance, lead time, safety stock and service constraints.
5. Cluster geographically proximate ATMs as an initial planning step.
6. Optimize truck routes with vehicle capacity, distance, service windows, vault and staffing constraints.
7. Monitor forecast error, stockout rate, cash returned, route cost and service levels.

**Important:** K-Means clustering is a geographic grouping method, not a complete vehicle-routing optimizer. The full production route optimizer needs road-network travel times, truck capacities, dispatch windows and operational constraints.

---

# 6. Cross-domain field-level data gap register

The following fields are required to close the gaps between the supplied extracts and a deployable business workflow.

| Domain | Missing field / dataset | Likely owner | Why it is needed |
|---|---|---|---|
| SCF | Actual cash receipt timestamp | Finance / Oracle AR | True settlement and on-time metrics |
| SCF | Cross-lender collateral verification result | Credit / external network | Detect external double pledging |
| SCF | Original invoice PDF and document checksum | Document management | Document provenance and extraction |
| SCF | Underwriting decision and reason codes | Credit | Model labels, audit and workflow |
| SCF | Buyer dispute reason and resolution timestamp | SCF Operations | Dispute and dilution analysis |
| Merchant | Contract signed timestamp | Merchant CRM | Commercial lifecycle |
| Merchant | MID generated timestamp | Acquiring platform | Provisioning lifecycle |
| Merchant | Carrier POD timestamp | 3PL | Correct activation SLA anchor |
| Merchant | Customs clearance events | 3PL | Corridor delay analysis |
| Merchant | First successful transaction timestamp | Core Acquiring | Activation completion |
| Merchant | Merchant-level MDR revenue | Finance | Revenue impact |
| Fraud | Investigator disposition | Fraud Operations | Confirmed label quality |
| Fraud | Chargeback and recovery amounts | Recovery / Finance | Net savings |
| Fraud | Decision and action timestamp | Core Switch | Point-in-time evaluation |
| ATM | Live cash balance | ATM Switch | Actual cash requirement |
| ATM | Replenishment amount and timestamp | CIT Operations | Forecast and replenishment evaluation |
| ATM | Stockout event and duration | ATM Monitoring | Service-level measurement |
| ATM | Truck capacity and route | CIT Partner | Route feasibility |
| ATM | Route cost, mileage and travel time | CIT / Finance | Economic optimization |
| ATM | Stockout penalty | Finance / Retail Operations | Objective function |

Each gap should have a named owner, source system, definition, sensitivity classification, due date, quality rule and acceptance test.

---

# 7. CTO RFC-042 assessment and architecture decision

## 7.1 CTO proposal

RFC-042 proposes replacing separate fraud, late-delivery and ATM forecasting pipelines with one hosted frontier LLM. Warehouse rows would be serialized as JSON with RAG SOP context, and the model would return fraud probability, late-delivery probability and ATM replenishment amount.

## 7.2 Why the proposal is rejected for quantitative scoring

The supplied MRM policy states:

- Quantitative credit, fraud and liquidity models are subject to model validation and pipeline controls.
- Generative LLMs and autonomous agents are excluded from quantitative credit/fraud scoring.
- LLMs may perform upstream OCR/document parsing or draft HITL exception packets behind deterministic gates.
- Raw customer PII, PAN metadata and B2B invoice ledgers must not leave the bank VPC for external LLM endpoints.
- Declined advances must emit reproducible adverse-action reason codes.

The source RFC records an MRM veto of the proposed single external zero-shot scoring agent.

## 7.3 Cost and latency evidence from the RFC

The RFC reports the following platform comparison for 10 million daily events:

| Option | Per-call latency / batch | Cost estimate | Policy / operational assessment |
|---|---|---|---|
| Hosted frontier LLM zero-shot JSON | 200–2,000 ms per call | USD 3,000–15,000/month; up to USD 40,000 at high QPS in the RFC | Vetoed for raw data egress, stochastic scoring and auditability |
| Tabular foundation model (TabPFN/TabFM) | 4.3–173.6 seconds per batch in the stated B200 GPU benchmark | Dedicated B200 GPU estimated at USD 5.98/hour plus batch overhead | Specialized benchmark; not the default production choice at this scale |
| Tuned in-VPC LightGBM/XGBoost CPU | 1–50 ms per call; 0.3–0.5 seconds full native fold as stated | USD 30–50/month on a single CPU node in the RFC | Approved direction in the source RFC; validate actual workload and deployment costs |

The operations inbox separately reports an external LLM projection of USD 12,400–38,500/month versus USD 42/month for an in-VPC LightGBM CPU container. These are different estimates in the source pack and should not be blended into one definitive cost claim. FinOps must reproduce cost estimates using actual token volume, concurrency, infrastructure, logging, availability and support assumptions.

---

# 8. Recommended target architecture

## 8.1 Architecture principles

1. Keep raw PII, PAN metadata and invoice ledgers within the approved bank perimeter.
2. Separate document understanding from quantitative risk scoring.
3. Enforce deterministic controls before model scoring and funding/dispatch actions.
4. Preserve point-in-time feature availability and data lineage.
5. Require human review for policy-defined exceptions and high-impact decisions.
6. Make every decision reconstructable.
7. Design for idempotency, retries, audit logs, rollback and operational resilience.
8. Use existing approved enterprise platforms where practical rather than introducing unnecessary technology.

## 8.2 Logical architecture

### Layer 1 — Enterprise data sources

- SAP TM / WMS.
- Oracle AR / SCF.
- Core Switch / Fraud.
- ATM Switch.
- Merchant CRM and acquiring platform.
- 3PL carrier and customs systems.
- CIT dispatch and vault systems.

### Layer 2 — Ingestion and data quality

- Batch ingestion for historical warehouse data.
- Event/webhook ingestion for POD, payment, fraud and dispatch events.
- Schema and contract validation.
- Primary-key and grain checks.
- Referential integrity.
- PII classification and masking.
- Point-in-time feature controls.
- Data lineage and quality monitoring.

### Layer 3 — Deterministic business control services

- Invoice fingerprint registry.
- Payment-status and cash-receipt reconciliation.
- Merchant lifecycle state machine.
- Fraud decision policy and threshold service.
- ATM cash policy and replenishment constraints.

### Layer 4 — Quantitative intelligence inside the VPC

- SCF late-delivery / repayment-risk GBDT.
- Fraud GBDT.
- ATM quantile forecaster.
- CIT route optimizer.
- SHAP explanations and model monitoring.

### Layer 5 — Bounded document AI and HITL

- Perimeter OCR/Vision-LLM for invoice field extraction.
- Extraction confidence and schema validation.
- Deterministic exception routing.
- Evidence packet generation.
- Human underwriter review.
- Golden evaluation set; source RFC proposes a 25-case Golden Eval harness.

### Layer 6 — Business applications and integrations

- SCF Underwriting Console.
- Merchant Activation Control Tower.
- Fraud Operations Console.
- ATM/CIT Control Tower.
- CFO MIS and benefits dashboard.
- Approved APIs to lending, acquiring, fraud and dispatch platforms.

## 8.3 Suggested technology stack

| Capability | Suggested technology | Notes |
|---|---|---|
| Frontend | Next.js / React | Internal role-based operations consoles |
| API services | Python FastAPI | Model and business-control APIs |
| Data engineering | Python, Pandas, Spark where scale requires | Batch and feature pipelines |
| Operational registry | PostgreSQL or approved enterprise relational store | Collateral keys, workflow and audit |
| Streaming | Kafka or existing event bus | POD, payment, fraud and dispatch events |
| Warehouse | Existing bank warehouse | Historical analytics and reporting |
| ML | LightGBM / XGBoost | Tabular models |
| Forecasting | Quantile GBDT | ATM demand forecast |
| Explainability | SHAP | Deterministic reason-code support |
| Document extraction | Bank-perimeter OCR / Vision-LLM | Extraction only; not scoring |
| Orchestration | Airflow or enterprise scheduler | Batch pipeline scheduling |
| Model registry | MLflow or approved platform | Model versions and lineage |
| Monitoring | Prometheus / Grafana or approved equivalent | Service and infrastructure metrics |
| Deployment | Docker / Kubernetes or bank standard | Reproducible deployment |
| CI/CD | Jenkins / GitHub Actions or bank standard | Automated build, test and release |

Technology choices are recommendations, not claims that the bank already owns or has approved each product. Security architecture, vendor review, resilience and supportability must be confirmed.

---

# 9. Solution workstreams and deliverables

## 9.1 Deliverable register

| ID | Deliverable | Contents | Acceptance evidence | Owner |
|---|---|---|---|---|
| D01 | Business discovery and RCA | Business process maps, hypotheses, validated root causes and financial impact tree | CFO and process-owner sign-off | FDE + CFO |
| D02 | Data audit and gap register | Data dictionary, grain, quality rules, field lineage, missing-data register | DE certification | FDE + DE |
| D03 | SCF collateral verification | Canonical fingerprint, atomic registry, duplicate blocking and audit | Duplicate test suite and funding-gate integration test | SCF + Engineering |
| D04 | Settlement truth and DSO | Correct paid/overdue logic and cash receipt reconciliation | Reconciled sample against finance ledger | Finance + DE |
| D05 | Merchant activation workflow | POD integration, lifecycle state machine and SLA monitoring | Event replay and merchant operations UAT | Merchant Ops |
| D06 | Fraud intelligence | Point-in-time features, model, thresholds and investigator workflow | Out-of-time validation and economics review | Fraud Ops + MRM |
| D07 | ATM/CIT optimization | Quantile forecast, replenishment policy and route optimizer | Backtest and controlled pilot | CIT Ops |
| D08 | Governance and production handover | Model cards, SHAP, monitoring, runbooks, security and rollback | MRM, security and operations approval | MRM + CTO |

## 9.2 Deliverable detail

### D01 — Business discovery

Produce:
- Stakeholder map and interview notes.
- Current-state process maps.
- Business KPI definitions.
- Root-cause tree.
- Financial leakage register.
- Prioritized use-case backlog.
- Assumption and dependency register.

### D02 — Data audit

Produce:
- Data dictionary.
- Table-grain documentation.
- Join-key map.
- Data-quality rules.
- Feature availability matrix.
- PII classification.
- Data lineage.
- Data gap register.
- Reproducible audit notebook.

### D03/D04 — SCF services

Produce:
- Invoice extraction schema.
- Canonicalization library.
- SHA-256 fingerprint service.
- Atomic collateral reservation API.
- Duplicate exception workflow.
- Payment-status reconciliation.
- Correct settlement, delinquency and DSO reporting.
- Underwriter dashboard and audit history.

### D05 — Merchant operations

Produce:
- Carrier webhook adapter.
- Merchant lifecycle event store.
- POD validation.
- Activation SLA service.
- Delayed-kit alert queue.
- Merchant retention workflow.
- MDR and activation analytics.

### D06 — Fraud

Produce:
- Point-in-time feature pipeline.
- Model training and evaluation.
- Threshold economics notebook.
- Reason-code generation.
- Investigator queue.
- Outcome and recovery feedback loop.
- Drift and false-positive monitoring.

### D07 — ATM/CIT

Produce:
- ATM feature pipeline.
- Quantile forecasting service.
- Forecast backtesting report.
- Cash replenishment policy service.
- Geospatial clustering.
- Vehicle-routing optimization.
- Dispatch dashboard.
- Stockout and idle-cash reporting.

### D08 — Governance and handover

Produce:
- Model cards.
- Data lineage and model lineage.
- MRM validation package.
- SHAP reason-code documentation.
- Golden evaluation set.
- API and schema documentation.
- Security threat model.
- Deployment manifests.
- Monitoring and alerting.
- Incident and rollback runbooks.
- User training and support model.

---

# 10. Implementation roadmap — 90 days

## Phase 1: Days 1–15 — Discovery and forensic audit

### Activities
- Kick-off and stakeholder interviews.
- Validate CFO KPIs and financial baselines.
- Profile all four datasets.
- Confirm table grain and join cardinality.
- Reproduce payment-date and duplicate-hash defects.
- Audit feature leakage and missing values.
- Identify missing operational events.
- Confirm MRM and security gates.

### Deliverables
- D01: RCA and business leakage report.
- D02: Data audit and gap register.
- Current-state process maps.
- KPI baseline and acceptance criteria.
- Prioritized pilot backlog.

### Exit criteria
- Business owners agree on the problem definitions.
- Data Engineering certifies source extracts.
- MRM confirms model scope and validation requirements.
- Missing data owners and delivery dates are assigned.

## Phase 2: Days 16–35 — Foundational controls

### Activities
- Implement invoice normalization and fingerprinting.
- Build atomic collateral reservation prototype.
- Correct paid-status reporting.
- Design settlement reconciliation with actual cash receipt.
- Define merchant event schema and carrier integration.
- Build point-in-time fraud and ATM feature datasets.
- Establish CI, testing and model experiment tracking.

### Deliverables
- SCF collateral verification API prototype.
- Settlement reporting correction.
- Merchant event integration prototype.
- Model-ready datasets and data contracts.

### Exit criteria
- Duplicate invoice test cases are blocked deterministically.
- Payment reporting matches reconciled source-of-truth status.
- Event schemas are approved.
- Feature timing and leakage rules are documented.

## Phase 3: Days 36–65 — Intelligence and workflow build

### Activities
- Train and validate SCF risk model.
- Train fraud model and optimize decision thresholds.
- Train ATM 85th-percentile quantile model.
- Build initial CIT geographic clusters and route optimization prototype.
- Add bounded document extraction.
- Build exception workflows and Next.js operations dashboards.
- Integrate APIs and audit logging.

### Deliverables
- SCF scoring and exception service.
- Fraud scoring and investigator workflow.
- ATM forecasting service.
- Merchant activation tracker.
- Document extraction and HITL workflow.
- Operational dashboards.

### Exit criteria
- Models pass initial out-of-time validation.
- SHAP/reason-code outputs are reproducible.
- Business users complete workflow UAT.
- Security and MRM reviews have no unresolved critical blockers.

## Phase 4: Days 66–90 — Pilot, validation and production handover

### Activities
- Run shadow-mode comparisons with legacy decisions.
- Conduct MRM validation and approvals.
- Execute controlled pilot with explicit limits and human oversight.
- Compare business and model KPIs.
- Validate incident, fallback and rollback processes.
- Train users and operations teams.
- Complete handover and benefits report.

### Deliverables
- Pilot deployment.
- MRM validation report.
- Model and service monitoring.
- Business KPI dashboard.
- Production runbooks.
- Training and handover package.
- CFO benefits realization report.

### Exit criteria
- Formal business-owner approval.
- MRM approval for in-scope quantitative models.
- Security and privacy sign-off.
- Operational support and rollback readiness.
- Pilot results independently reconciled.

**Dependency:** the 90-day plan depends on timely access to POD, actual cash receipt, fraud investigation/recovery and ATM balance/dispatch data. Without these, the affected workstream can deliver a prototype but cannot fully validate the business outcome.

---

# 11. Model development and validation approach

## 11.1 SCF risk model

### Target design
The supplied notebook creates a composite target from late delivery and overdue payment. This is a prototype label, not a fully validated credit-loss target.

Before production:
- Define the exact decision and prediction horizon.
- Define whether the model predicts late delivery, buyer dispute, overdue payment or credit loss.
- Build labels with maturity windows.
- Ensure only decision-time features are used.
- Exclude post-event delivery and settlement fields.
- Validate by time and, where relevant, supplier/buyer group.

### Metrics
- PR-AUC and ROC-AUC.
- Recall at approved review capacity.
- Precision.
- Calibration.
- Segment stability.
- SHAP reason-code consistency.
- Business loss and dispute outcomes.

## 11.2 Fraud model

### Target design
Use confirmed fraud labels with a clear label-maturity policy. The source CSV has 541 fraud labels among 20,000 events.

### Metrics
- PR-AUC / Average Precision.
- Precision and recall.
- False-positive rate.
- Calibration.
- Alert volume.
- Expected net savings.
- Recovered fraud principal when outcome data is integrated.

### Threshold economics
The policy formula is:

`Net Savings = Recovered Fraud Principal − (Alert Count × USD 18)`

The actual threshold must also consider false declines, customer friction, fraud losses prevented, recovery probability, operational capacity and policy constraints. Do not equate flagged fraud amount with recovered amount.

## 11.3 ATM quantile forecaster

The supplied notebook uses:
- `is_weekend`
- `is_salary_window`
- day of week
- day of month
- lag 1
- lag 7
- rolling 14-day mean

It trains a quantile regression model at the 0.85 quantile and compares against a legacy rolling-average-plus-40% baseline.

Before production:
- Use rolling-origin backtesting.
- Compare against seasonal naïve and existing policy baselines.
- Measure quantile coverage and pinball loss.
- Evaluate stockout and idle-cash trade-offs.
- Add live balance and replenishment lead time.
- Evaluate by ATM type, geography and salary/weekend segment.

## 11.4 CIT routing

K-Means can form geographic clusters of roughly 18 ATMs. It does not guarantee efficient road routes or feasible truck schedules.

The production optimizer should include:
- Road-network travel time and distance.
- Truck capacity.
- Cash capacity and security constraints.
- Service windows.
- Vault opening hours and availability.
- Driver shifts and route limits.
- ATM priority and stockout penalties.
- Replenishment quantities and loading constraints.

## 11.5 Model validation and data leakage

The supplied model bake-off uses a sequential 80/20 row split for the SCF example. This is not sufficient evidence of temporal generalization.

Production validation should use:
- Time-based train/validation/test partitions.
- Rolling-origin or walk-forward backtesting where appropriate.
- Group-aware splits where entities could leak across partitions.
- Point-in-time feature reconstruction.
- Matured labels.
- Reproducible preprocessing and model artifacts.
- Independent MRM review.

The supplied notebook's simulated LLM heuristic is not a real hosted LLM benchmark. Its outputs must not be presented as a measured production comparison.

---

# 12. Business KPI framework and acceptance criteria

The source Q3 MIS pack gives the following reported baselines and targets.

| KPI | Q3 source-reported baseline | Source target / policy | Pilot measurement |
|---|---:|---:|---|
| SCF NIM | 2.63% | 3.00% | Measure approved spread and realized income |
| SCF DSO | 62 days; reported dashboard 38 days | 38 days | Reconcile actual cash receipt and invoice aging |
| Invoice/payment fraud write-offs | USD 4.8M | Below USD 0.8M | Track confirmed loss and recovery by cohort |
| Merchant organic growth | -1.4% | +3.5% | Track activated merchants and MDR |
| ATM excess cash buffer | 38% | Below 12% | Measure actual cash balances and service levels |
| CIT/weekend stockout OPEX index | 111 | 95 | Reconcile truck, mileage, idle cash and penalties |

These are company-reported baselines and targets. They are not guarantees of pilot impact.

## 12.1 Pilot success measures

### SCF
- Duplicate collateral reservation succeeds under concurrent requests.
- No known duplicate fingerprint passes the funding gate.
- Paid/overdue reporting reconciles to actual cash events.
- DSO calculation is reproducible.
- Risk model passes MRM validation before production use.

### Merchant
- POD event completeness and timeliness.
- Activation SLA starts from approved POD event.
- Time from POD to first transaction.
- Delayed-kit exception resolution time.
- Incremental MDR attributable to improved activation.

### Fraud
- Out-of-time PR-AUC and recall at approved alert capacity.
- Net savings after manual review cost.
- False-positive rate and customer friction.
- Confirmed recovery outcomes.

### ATM/CIT
- Forecast pinball loss and quantile coverage.
- Stockout frequency and duration.
- Idle cash and cash returned.
- Truck cost and miles.
- Service-level attainment.
- Route feasibility and operational exceptions.

---

# 13. Governance, privacy, security and operational risk

## 13.1 Model governance

For each in-scope quantitative model, maintain:
- Business purpose and model owner.
- Conceptual soundness.
- Training data lineage.
- Feature definitions and point-in-time rules.
- Model version and parameters.
- Validation results.
- SHAP reason-code mapping.
- Input/output monitoring.
- Drift and performance thresholds.
- Approval history.
- Change control and rollback.

The supplied policy identifies Federal Reserve SR 26-2 as the governing policy requirement for this fictional case. Treat the policy text in the case pack as the engagement constraint; regulatory applicability and legal interpretation should be confirmed by the bank's legal/compliance function.

## 13.2 Generative AI boundary

Permitted by the supplied policy:
- OCR and invoice field extraction within the bank perimeter.
- Drafting exception packets for human review.
- Summarizing evidence already available to an authorized reviewer.

Not permitted by the supplied policy:
- External hosted LLM scoring of raw customer/invoice data.
- Generative LLM as the quantitative credit/fraud scoring engine.
- Autonomous funding, blocking or liquidity decisions without approved deterministic controls.

## 13.3 PII and access controls

The ERP extract includes customer names, email, address and password-like fields. These fields are not required for the proposed tabular risk models and should be excluded from feature pipelines. Password data should be treated as highly sensitive and escalated to security/data owners for handling.

Controls:
- Least-privilege access.
- Role-based access to business consoles.
- Encryption in transit and at rest.
- Secret management.
- Masking/tokenization where appropriate.
- Audit logging.
- Retention and deletion policy.
- No raw PII egress outside approved bank perimeter.
- Secure document storage and access.

## 13.4 Operational resilience

- Idempotent APIs.
- Retry and dead-letter handling.
- Duplicate event detection.
- Service timeouts and circuit breakers.
- Manual fallback workflow.
- Model rollback.
- Database backup and recovery.
- Disaster recovery objectives.
- Monitoring and alert escalation.
- Separation of duties for model release and funding controls.

---

# 14. Key risks, assumptions and dependencies

| Risk / assumption | Impact | Mitigation / action |
|---|---|---|
| 120-ATM extract may not represent all 1,200 ATMs | Model generalization risk | Obtain full network extract and stratified pilot |
| Fraud rate differs from policy/briefing | Wrong baseline and thresholds | Reconcile label definition and source snapshot |
| Production 92.1% dashboard cannot be reproduced from CSV | Misstated settlement baseline | Obtain exact production SQL and source snapshot |
| Duplicate hashes do not prove cross-lender financing | Overstated fraud claim | Distinguish duplicate-key exposure from confirmed loss; pursue network verification |
| No actual cash receipt timestamp | Cannot validate true on-time settlement/DSO | Integrate bank cash ledger |
| No merchant POD/activation events | Cannot quantify lost MDR precisely | Integrate 3PL and acquiring events |
| No fraud recovery outcomes | Cannot compute realized net savings | Integrate chargeback/recovery system |
| No ATM cash balance and dispatch history | Cannot optimize actual replenishment | Integrate ATM and CIT operations |
| Model target mixes late delivery and overdue | Ambiguous SCF risk construct | Define separate targets and business horizons |
| Sequential split in notebook | Optimistic or unstable validation | Use temporal/group-aware validation |
| LLM cost assumptions differ across source docs | Unreliable business case | Re-run FinOps benchmark on real workload |
| Cross-lender registry unavailable | External duplicate claims may remain undetected | Establish trusted verification partnership |

---

# 15. Senior FDE operating model

A Senior FDE should own the connection between business outcomes and engineering delivery, not only model development.

## 15.1 Weekly operating cadence

| Cadence | Meeting | Purpose |
|---|---|---|
| Daily during build | Engineering stand-up | Blockers, dependencies and delivery |
| Weekly | Business workstream review | Validate process and operational adoption |
| Weekly | Data and model review | Data quality, labels, leakage and metrics |
| Fortnightly | MRM / Security review | Governance and control approvals |
| Weekly | CFO sponsor update | Benefits, risks, decisions and scope |
| At phase gates | Steering committee | Accept deliverables and authorize next phase |

## 15.2 FDE decision log

Every material decision should record:
- Decision ID.
- Date and owner.
- Business context.
- Evidence and source.
- Options considered.
- Decision and rationale.
- Risks and assumptions.
- Approver.
- Follow-up action and due date.

## 15.3 Escalation rules

Escalate immediately if:
- A proposed model uses post-event or unavailable-at-decision-time features.
- Raw PII or invoice ledgers are sent outside the approved perimeter.
- A duplicate collateral key can pass the funding gate.
- A production KPI cannot be reconciled to its source.
- A model's performance degrades beyond approved thresholds.
- A dispatch recommendation violates cash, truck or service constraints.
- A critical operational dependency threatens the 90-day pilot.

---

# 16. Final recommendation to the CFO and steering committee

## Decision requested

1. Reject RFC-042 as the quantitative scoring architecture.
2. Approve Verify-Then-Fund as the target architecture.
3. Prioritize deterministic SCF collateral and settlement controls first.
4. Re-anchor merchant activation to carrier POD under an approved policy definition.
5. Develop cost-sensitive fraud decisioning inside the bank perimeter.
6. Replace flat ATM cash buffers with a validated quantile forecasting and constrained CIT planning approach.
7. Assign owners and deadlines for all missing data dependencies.
8. Fund a 90-day controlled pilot with MRM, Security and business sign-off gates.

## Executive close

Apex Meridian's problems are not four unrelated AI use cases. They are four manifestations of weak event truth, disconnected operational systems and insufficiently governed decision controls.

The right FDE approach is to:
- Find the business failure.
- Prove it in source data.
- Identify the exact fields and event gaps.
- Quantify the operational and financial consequences.
- Design deterministic controls first.
- Add explainable quantitative models where prediction adds value.
- Use generative AI only in bounded, approved workflows.
- Deploy into the real operating process.
- Measure outcomes against reconciled business KPIs.

**The first milestone should be a working SCF invoice verification and settlement-truth control. A chatbot is not the first deliverable.**

---

# Appendix A — Key calculations

## A.1 Duplicate invoice fingerprint

```python
import hashlib

def fingerprint(vendor_id, customer_id, invoice_number, amount, currency):
    canonical = "|".join([
        str(vendor_id).strip().upper(),
        str(customer_id).strip().upper(),
        str(invoice_number).strip().upper(),
        f"{float(amount):.2f}",
        str(currency).strip().upper()
    ])
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()
```

Production implementation must use explicit decimal and currency normalization, atomic uniqueness reservation, idempotency and auditable state transitions.

## A.2 Paid invoice proportion

```sql
SELECT
    COUNT(*) FILTER (WHERE payment_status = 'Paid') AS paid_count,
    COUNT(*) AS total_count,
    100.0 * COUNT(*) FILTER (
        WHERE payment_status = 'Paid'
    ) / NULLIF(COUNT(*), 0) AS paid_percentage
FROM ar_b2b_invoices;
```

This is not the on-time settlement rate. Use verified actual cash receipt date and contractual due date for on-time settlement.

## A.3 ATM quantile forecast features

```python
atm = atm.sort_values(["atm_id", "date"])

atm["lag_1d"] = (
    atm.groupby("atm_id")["withdrawal_amount"].shift(1)
)
atm["lag_7d"] = (
    atm.groupby("atm_id")["withdrawal_amount"].shift(7)
)
atm["roll_mean_14d"] = (
    atm.groupby("atm_id")["withdrawal_amount"]
       .transform(lambda s: s.rolling(14).mean().shift(1))
)

atm["dow"] = atm["date"].dt.dayofweek
atm["dom"] = atm["date"].dt.day
```

A production model should include current cash balance, replenishment lead time and operational constraints when those data are available.

---

# Appendix B — Source files used

1. `documents_pdf/01_company_and_bfsi_channel_overview.pdf`
2. `documents_pdf/02_scf_credit_and_mrm_policy.pdf`
3. `documents_pdf/03_cto_rfc042_and_infrastructure_benchmarks.pdf`
4. `documents_pdf/04_stakeholder_interview_notes.pdf`
5. `documents_pdf/05_operations_inbox_export.pdf`
6. `documents_pdf/06_q3_finance_and_mis_pack.pdf`
7. `datasets/erp_supply_chain_orders.csv`
8. `datasets/ar_b2b_invoices.csv`
9. `datasets/card_payment_events.csv`
10. `datasets/atm_cash_logs.csv`
11. `notebooks/01_fde_data_verification_and_bfsi_bridge.py`
12. `notebooks/02_root_cause_eda_and_leakage_audit.py`
13. `notebooks/03_cto_llm_vs_xgboost_bakeoff_eval.py`
14. `notebooks/04_production_compound_ai_and_cit_optimizer.py`

---

**End of Project Meridian FDE engagement report.**
