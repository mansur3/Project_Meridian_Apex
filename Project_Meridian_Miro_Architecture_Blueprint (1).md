# Project Meridian — Miro Architecture Board Blueprint

**Purpose:** Turn the verified Project Meridian business gaps into an enterprise BFSI solution architecture and implementation flowchart.

**Board title:** Project Meridian | Verify-Then-Fund + Enterprise Decision Intelligence  
**Board layout:** 1 master architecture + 4 domain workflows + 1 governance/operations lane  
**Notation:** `<<GAP>>` = identified gap; `<<CONTROL>>` = deterministic control; `<<MODEL>>` = quantitative model; `<<HITL>>` = human review; `<<DATA GAP>>` = required source field not present in current extracts.

> This is a Mermaid source blueprint for building/importing editable diagrams in Miro. It is not a claim that a Miro board has already been created.

---

# 1. Master enterprise solution architecture

```mermaid
flowchart TB
    subgraph BIZ["BUSINESS PROBLEMS / VERIFIED GAPS"]
      G1["SCF: duplicate collateral, wrong payment-date semantics, DSO mismatch"]
      G2["FRAUD: class imbalance, channel-dependent missing browser data, accuracy-led evaluation"]
      G3["MERCHANT: activation clock starts at contract, not carrier POD"]
      G4["ATM / CIT: flat 30-day average + uniform 40% buffer"]
    end

    subgraph SRC["ENTERPRISE SOURCE SYSTEMS"]
      S1["SAP TM / WMS<br/>Orders, order items, logistics"]
      S2["Oracle AR / SCF<br/>Invoices, payment status"]
      S3["Core Switch / Fraud<br/>Payment events, channel"]
      S4["Merchant CRM + Acquiring<br/>Contract, MID, transactions"]
      S5["3PL / Carrier / Customs<br/>Dispatch, tracking, POD"]
      S6["ATM Switch / CIT / Vault<br/>Withdrawals, balances, dispatch"]
    end

    subgraph ING["INGESTION + DATA TRUST LAYER"]
      I1["Batch ingestion"]
      I2["Event/webhook ingestion"]
      I3["Schema contracts + data validation"]
      I4["Grain, primary-key and join-cardinality checks"]
      I5["PII classification, masking and access controls"]
      I6["Point-in-time feature store + lineage"]
    end

    subgraph CORE["SHARED DECISION PLATFORM — BANK VPC"]
      C1["Collateral fingerprint registry<br/>SHA-256 + atomic reservation"]
      C2["Payment truth / cash reconciliation"]
      C3["Merchant lifecycle event store"]
      C4["Feature engineering + approved feature service"]
      C5["Rules / policy decision service"]
      C6["Model registry + experiment tracking"]
      C7["Audit ledger + decision evidence"]
    end

    subgraph INTEL["QUANTITATIVE INTELLIGENCE — IN VPC"]
      M1["SCF risk model<br/>LightGBM / XGBoost"]
      M2["Fraud model<br/>LightGBM / XGBoost"]
      M3["ATM demand forecast<br/>85th percentile quantile model"]
      M4["CIT route optimizer<br/>capacity + distance + service windows"]
      M5["SHAP explanations + calibration + drift"]
    end

    subgraph DOC["BOUNDED DOCUMENT AI + HUMAN REVIEW"]
      D1["Perimeter OCR / Vision-LLM<br/>invoice field extraction only"]
      D2["Schema and confidence validation"]
      D3["Exception evidence packet"]
      D4["Underwriter / investigator / operations HITL"]
    end

    subgraph APPS["BUSINESS WORKFLOWS / CHANNELS"]
      A1["SCF Underwriting Console"]
      A2["Fraud Operations Console"]
      A3["Merchant Activation Control Tower"]
      A4["ATM / CIT Control Tower"]
      A5["CFO MIS / Benefits Dashboard"]
    end

    subgraph OUT["BUSINESS OUTCOMES"]
      O1["Lower duplicate-financing exposure"]
      O2["Reconciled settlement, DSO and NIM"]
      O3["Higher merchant activation and MDR"]
      O4["Improved fraud capture and net savings"]
      O5["Lower idle cash, stockouts and CIT cost"]
    end

    G1 --> S1
    G1 --> S2
    G2 --> S3
    G3 --> S4
    G3 --> S5
    G4 --> S6

    S1 --> I1
    S2 --> I1
    S3 --> I1
    S4 --> I1
    S5 --> I2
    S6 --> I1
    S6 --> I2

    I1 --> I3
    I2 --> I3
    I3 --> I4 --> I5 --> I6

    I6 --> C1
    I6 --> C2
    I6 --> C3
    I6 --> C4

    C1 --> C5
    C2 --> C5
    C3 --> C5
    C4 --> M1
    C4 --> M2
    C4 --> M3
    C4 --> M4

    D1 --> D2 --> C1
    D2 --> D3 --> D4
    M1 --> M5
    M2 --> M5
    M3 --> M5
    M4 --> M5
    M5 --> C5

    C5 --> A1
    C5 --> A2
    C3 --> A3
    M3 --> A4
    M4 --> A4
    C7 --> A5
    A1 --> C7
    A2 --> C7
    A3 --> C7
    A4 --> C7

    A1 --> O1
    A1 --> O2
    A2 --> O4
    A3 --> O3
    A4 --> O5
    A5 --> O1
    A5 --> O2
    A5 --> O3
    A5 --> O4
    A5 --> O5
```

## Architecture interpretation

- All raw financial and customer data remains within the bank-approved perimeter.
- Document AI extracts invoice fields; it does not approve credit or calculate fraud probability.
- Deterministic controls execute before high-impact actions.
- Quantitative models provide risk/forecast estimates; policy services decide what action is permitted.
- High-impact exceptions go to authorized human reviewers.
- Every action writes to an auditable decision record.
- CFO reporting is based on reconciled source-of-truth outcomes, not model predictions alone.

---

# 2. SCF — Verify-Then-Fund workflow

```mermaid
flowchart TD
    A["Invoice received<br/>EDI / API / portal / PDF"] --> B["Perimeter OCR / Vision extraction"]
    B --> C["Validate mandatory fields<br/>supplier, buyer, invoice, amount, currency, PO"]
    C --> D{"Schema valid and confidence acceptable?"}
    D -- No --> E["Exception queue + human correction"]
    E --> C
    D -- Yes --> F["Normalize identifiers and amount"]
    F --> G["Generate canonical SHA-256 fingerprint"]
    G --> H["Atomic collateral registry reservation"]
    H --> I{"Fingerprint already reserved / financed?"}
    I -- Yes --> J["Block funding<br/>duplicate-collateral case"]
    J --> K["Evidence packet + underwriter investigation"]
    I -- No --> L["Validate buyer / supplier / order-item linkage"]
    L --> M["Check payment status and actual cash receipt"]
    M --> N["Check logistics, corridor, disputes and history"]
    N --> O["Approved in-VPC SCF risk model"]
    O --> P["Policy rules + reason codes"]
    P --> Q{"Within approved risk and policy limits?"}
    Q -- No --> R["Decline / hold / request more evidence"]
    Q -- Yes --> S["Underwriter approval where required"]
    S --> T["Reserve collateral and release funding"]
    T --> U["Monitor maturity, disputes and actual cash settlement"]
    U --> V["Reconcile ledger + update outcomes"]
    V --> W["Audit record / model feedback"]
```

### SCF gaps this flow closes

| Existing gap | Architecture control |
|---|---|
| Duplicate invoice PDFs | Canonical fingerprint + atomic reservation |
| Internal duplicate detection only | Cross-lender verification integration as a separate dependency |
| `payment_date` is pre-filled | Actual cash receipt event + payment status reconciliation |
| Order header/item confusion | Enforced `Order Item Id` grain and join tests |
| Post-event leakage | Point-in-time feature eligibility rules |
| Excel-based underwriting | API-driven workflow and underwriter console |

### SCF fields and events required

- Supplier ID, buyer ID, normalized invoice number, amount, currency.
- Invoice document checksum and extraction confidence.
- Order item ID and PO linkage.
- Collateral reservation ID and reservation status.
- Contractual due date and actual cash receipt timestamp.
- Payment status and dispute status.
- Carrier, route/corridor, scheduled delivery and actual delivery timestamps.
- Underwriting decision, reason code, approver and decision timestamp.

**Important:** a duplicate fingerprint identifies a duplicate key in the bank's data. It does not, by itself, prove cross-lender double financing. External verification requires a trusted network or partner.

---

# 3. Fraud — cost-sensitive real-time decisioning workflow

```mermaid
flowchart TD
    A["Payment authorization event"] --> B["In-VPC event ingestion"]
    B --> C["Validate event schema and scoring timestamp"]
    C --> D["Point-in-time feature lookup"]
    D --> E["Channel-aware feature handling"]
    E --> F["Fraud GBDT model<br/>LightGBM / XGBoost"]
    F --> G["Probability + calibrated risk band"]
    G --> H["Deterministic policy / threshold service"]
    H --> I{"Risk band and policy"}
    I -- Low --> J["Approve"]
    I -- Medium --> K["Step-up authentication / additional checks"]
    I -- High --> L["Hold / decline / alert<br/>subject to approved policy"]
    K --> M["Fraud operations queue"]
    L --> M
    M --> N["Investigator disposition"]
    N --> O["Chargeback / recovery outcome"]
    O --> P["Label maturity + feedback store"]
    P --> Q["Monitoring, retraining and MRM review"]
    J --> R["Decision audit record"]
    K --> R
    L --> R
```

### Fraud gaps this flow closes

- Raw accuracy replaced by PR-AUC, precision, recall, calibration and economic metrics.
- Browser nulls are handled by channel semantics; ATM and in-store nulls are not automatically dropped.
- `fraud_amount_lost` is not treated as a predictor if it is a post-event outcome.
- Recovery outcomes are integrated before claiming realized net savings.
- Every authorization action has a timestamp, reason and audit record.

### Fraud decision economics

`Net Savings = Recovered Fraud Principal − (Alert Count × USD 18 manual review cost)`

The production business case must also include false declines, customer friction, prevention value and recovery probability. Flagged amount is not the same as recovered amount.

---

# 4. Merchant Acquiring — POD-led activation workflow

```mermaid
flowchart TD
    A["Merchant contract signed"] --> B["MID generated"]
    B --> C["POS kit dispatched"]
    C --> D["Carrier tracking + customs events"]
    D --> E{"Valid carrier POD received?"}
    E -- No --> F["Track shipment / customs exception"]
    F --> G["Operations escalation / merchant communication"]
    G --> D
    E -- Yes --> H["Persist POD event and evidence"]
    H --> I["Start approved 30-day activation SLA"]
    I --> J["Merchant installation / configuration"]
    J --> K["First successful transaction"]
    K --> L["Activation completed"]
    L --> M["Monitor transaction volume and MDR"]
    M --> N["Merchant health / retention workflow"]
    N --> O["Activation, time-to-first-transaction and MDR dashboard"]
```

### Merchant gaps this flow closes

- Contract signature no longer acts as a proxy for physical kit delivery.
- Carrier POD becomes the activation SLA anchor, subject to policy approval.
- Customs and transit milestones become visible events.
- Activation completion is evidenced by first successful transaction.
- MDR impact is measured using merchant-level acquiring revenue.

### Merchant fields and events required

Contract signed timestamp, MID generated timestamp, dispatch timestamp, carrier/tracking ID, customs release, POD timestamp and proof, activation timestamp, first successful transaction timestamp, cancellation reason and merchant-level MDR.

---

# 5. ATM / CIT — forecast-led replenishment and route optimization

```mermaid
flowchart TD
    A["ATM withdrawal history + calendar"] --> B["Join salary-window / weekend features"]
    B --> C["Add live cash balance and replenishment history"]
    C --> D["Point-in-time ATM feature pipeline"]
    D --> E["85th percentile demand forecast"]
    E --> F["Forecast backtest vs legacy 30-day average + 40% buffer"]
    F --> G["Cash policy engine"]
    G --> H["Calculate replenishment need<br/>forecast + safety stock - available cash"]
    H --> I["ATM priority and service-level constraints"]
    I --> J["Geospatial grouping / cluster formation"]
    J --> K["Vehicle-routing optimization"]
    K --> L["Truck capacity, road time, service windows, vault and staffing"]
    L --> M["Dispatch plan"]
    M --> N["CIT execution + actual replenishment events"]
    N --> O["Stockout, idle cash, mileage and cost outcomes"]
    O --> P["Forecast and route feedback"]
```

### ATM/CIT gaps this flow closes

- Salary-window and weekend seasonality are modeled.
- ATM-specific cash demand replaces a uniform buffer.
- Live cash balance and lead time determine replenishment quantities.
- Clustering is not mistaken for full route optimization.
- Dispatch outcomes feed forecast and policy evaluation.

### ATM/CIT data dependencies

Current ATM cash balance, cash replenishment quantity and timestamp, stockout start/end, dispatch time, truck capacity, road-network travel time, mileage, route cost, service windows, vault constraints and stockout penalties.

**Critical limitation:** the supplied ATM CSV contains withdrawals and calendar/location fields but not the operational balance and dispatch fields. It supports demand analysis, not a complete production replenishment optimizer by itself.

---

# 6. Cross-cutting governance and operational control plane

```mermaid
flowchart TB
    A["Data and event sources"] --> B["Data contracts + quality checks"]
    B --> C["PII classification + bank-perimeter controls"]
    C --> D["Feature lineage + point-in-time validation"]
    D --> E["Model development and experiment tracking"]
    E --> F["Independent MRM validation"]
    F --> G{"Approved for intended use?"}
    G -- No --> H["Remediate / restrict to shadow mode"]
    H --> E
    G -- Yes --> I["Controlled deployment"]
    I --> J["Input, output, latency and drift monitoring"]
    J --> K["Business KPI and outcome monitoring"]
    K --> L{"Threshold breach / incident?"}
    L -- Yes --> M["Alert, human fallback, rollback"]
    M --> N["Incident review and corrective action"]
    L -- No --> O["Continue monitored operation"]
    O --> P["Periodic review / revalidation"]
    P --> E
```

## Mandatory controls

- Bank-perimeter processing for raw customer, PAN metadata and invoice-ledger data.
- Least privilege, encryption, secrets management and audit logs.
- Point-in-time feature reconstruction and leakage tests.
- Model cards, versioning, independent validation and change control.
- SHAP or equivalent reason-code support where appropriate.
- Human review for policy-defined exceptions.
- Service health, latency, data quality, model drift and business outcome monitoring.
- Fallback and rollback procedures.

## Generative AI boundary

**Allowed for the proposed design:** OCR, invoice field extraction, document normalization assistance and draft evidence packets for human review, subject to bank approval and in-perimeter processing.

**Not proposed:** an external hosted LLM as the credit, fraud or liquidity scoring engine; autonomous funding or dispatch decisions.

---

# 7. Miro board construction plan

Create a single Miro board with these frames, in this order:

| Frame | Title | Content | Suggested placement |
|---|---|---|---|
| 00 | Executive problem statement | Four symptoms, baseline KPIs and desired outcomes | Top-left |
| 01 | Root-cause and data gaps | Gap → evidence → missing field → owner | Top-center |
| 02 | Master target architecture | Master diagram from section 1 | Center, largest frame |
| 03 | SCF Verify-Then-Fund | Section 2 workflow | Lower-left |
| 04 | Fraud decisioning | Section 3 workflow | Lower-center-left |
| 05 | Merchant POD activation | Section 4 workflow | Lower-center-right |
| 06 | ATM/CIT optimization | Section 5 workflow | Lower-right |
| 07 | Governance and control plane | Section 6 workflow | Far-right |
| 08 | Delivery roadmap | 90-day phases, deliverables, owners and gates | Bottom |

## Visual conventions

- **Red:** current-state gaps / failed controls.
- **Blue:** data sources and integration.
- **Purple:** AI/ML and model services.
- **Orange:** deterministic policy and risk controls.
- **Green:** approved business action / measurable outcome.
- **Grey:** governance, audit and platform infrastructure.
- Solid arrow: synchronous processing.
- Dashed arrow: asynchronous event or feedback loop.
- Diamond: decision gate.
- Document icon: evidence or source artifact.
- Human icon: HITL approval.

## Miro build sequence

1. Create the board and add the nine frames above.
2. Add the master architecture first; keep the four domain workflows in separate frames.
3. Mark every verified gap with a red `GAP` label.
4. Add the exact source fields and missing fields beside the relevant workflow nodes.
5. Connect each missing field to its owning system/team.
6. Add approval diamonds before funding, fraud action and cash dispatch.
7. Add audit/monitoring feedback arrows to every domain.
8. Add a small evidence legend distinguishing dataset-verified facts from reported claims and proposed controls.
9. Review with CFO, CTO, MRM, Data Engineering and domain owners.
10. Export a PDF for steering committee review and retain the editable Miro board as the working architecture artifact.

---

# 8. Implementation sequencing and ownership

| Priority | Work package | Primary owner | Supporting teams | Gate |
|---|---|---|---|---|
| P0 | Confirm definitions, data owners and source-of-truth events | CFO / FDE | Finance, DE, domain owners | Baseline sign-off |
| P0 | SCF fingerprint registry and settlement truth | SCF Operations | Engineering, Finance, DE | Duplicate and reconciliation tests |
| P1 | Merchant POD event integration | Merchant Operations | 3PL, Acquiring, Engineering | POD completeness and SLA UAT |
| P1 | Fraud point-in-time dataset and cost-sensitive model | Fraud Operations | DE, MRM, Security | Independent validation |
| P1 | ATM balance and dispatch data integration | CIT Operations | ATM Switch, CIT partner, DE | Data readiness |
| P2 | ATM quantile forecast and constrained routing | CIT Operations | Data Science, Engineering | Backtest and route feasibility |
| P2 | Shared dashboards, monitoring and audit | CTO / FDE | All workstreams | Operational readiness |

## Recommended first production slice

Start with **SCF invoice verification + payment truth** because it addresses a deterministic control failure and creates an auditable funding gate before attempting broader autonomous intelligence.

First release scope:
1. Invoice ingestion and validation.
2. Canonical fingerprint generation.
3. Atomic reservation and duplicate block.
4. Payment status reconciliation.
5. Underwriter exception console.
6. Audit event and CFO control dashboard.

Do not put the predictive model in the critical funding path until its labels, feature timing, validation and MRM approval are complete.

---

# 9. Board review checklist

- [ ] Every business symptom maps to a verified or explicitly unverified root cause.
- [ ] Every root cause maps to a control, workflow or data remediation.
- [ ] Every data gap has an owner and delivery date.
- [ ] Every model has a defined target, decision timestamp and validation plan.
- [ ] Every high-impact action has a deterministic policy gate.
- [ ] Every exception has a human owner and evidence packet.
- [ ] Every business outcome is measured from reconciled source data.
- [ ] Security, privacy, MRM and operational resilience are represented.
- [ ] The first pilot slice is achievable with available data and integrations.
- [ ] CFO and domain owners approve acceptance criteria.

**End of Miro architecture board blueprint.**
