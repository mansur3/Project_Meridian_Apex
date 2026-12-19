# PRD — Project Meridian
*BMAD phase: Planning (PM) · Implements: [01-product-brief](01-product-brief.md)*

## Personas
CFO (sponsor) · SCF underwriter · Fraud ops analyst · Merchant ops · ATM/CIT planner · Data engineering · MRM/Security reviewer.

## Functional requirements
| ID | Requirement | Domain |
|---|---|---|
| FR-1 | Every invoice gets a canonical SHA-256 fingerprint; a second claim on the same fingerprint cannot be marked ELIGIBLE (enforced by DB constraint). | SCF |
| FR-2 | Each decision stores reason and the invoice that owns the collateral. | SCF |
| FR-3 | "Paid" is derived from payment status, never from `payment_date` presence; KPI view shows naive vs correct values side by side. | SCF |
| FR-4 | Invoice↔ERP join at `Order Item Id` with automated cardinality check. | SCF |
| FR-5 | Overdue-risk score uses only origination-time features; post-event fields are blocked by test. Shadow mode until MRM approval. | SCF |
| FR-6 | Fraud scoring returns ALLOW/REVIEW/BLOCK from a threshold chosen to minimise (missed loss + review cost). | Fraud |
| FR-7 | Structurally-null fields are kept and encoded; no row dropping. | Fraud |
| FR-8 | Merchant activation SLA clock starts at carrier POD; legacy clock reported for comparison. | Merchant |
| FR-9 | ATM daily cash position = conformalised q95 forecast; compared against legacy policy on stockout, excess, capital cost. | ATM |
| FR-10 | ATMs grouped into ~18-ATM CIT clusters. | CIT |
| FR-11 | Persisted DQ results, decision log, model run metrics. | Gov |
| FR-12 | No PII columns landed in the analytics store. | Gov |

## Non-functional requirements
Deterministic and reproducible runs (fixed seeds) · controls enforced in-database · all scoring in-perimeter · every KPI traceable to a source table · decisions auditable (who/why/when).

## Constraints & assumptions (carried into backlog)
$8 review cost, 5.5% cost of capital and ×1.40 legacy buffer are inputs, not measurements · loaded-cash history absent, so "position" = policy output · extract covers 120 of 1,200 ATMs · fraud recoveries and cash-receipt dates absent.

## Out of scope this phase
OCR/Vision-LLM extraction, cross-lender registry, live routing optimiser, UI.
