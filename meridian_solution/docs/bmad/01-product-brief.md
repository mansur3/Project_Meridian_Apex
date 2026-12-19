# Product Brief — Project Meridian: Verify-Then-Fund
*BMAD phase: Analysis (Analyst) · Status: Draft for CFO sign-off · Source: Apex Meridian FDE pack (fictional training artefact)*

## Problem
Four symptoms were reported to the CFO: SCF NIM −35 bp, USD 4.8M fraud write-offs, merchant revenue −1.4%, 38% excess ATM cash with weekend stockouts.
Evidence in the supplied extracts shows these are **control and data-semantics failures**, not a shortage of AI.

## Verified evidence (recomputed from the CSVs by this solution)
| Finding | Number |
|---|---|
| Invoices re-using an existing vendor/customer/invoice#/amount/currency fingerprint | 225 of 15,000 (1.5%), each on a *different* order item; 223 blocked by gate, 2 already Cancelled |
| Blocked duplicate amount (not FX-summed) | USD 1,383,513 · EUR 352,287 · INR 290,004 · GBP 144,331 — **100% are Overdue** |
| Dashboard "paid %" (`payment_date IS NOT NULL`) vs real status | 100.0% vs 65.45%; 5,183 unpaid invoices carry a payment_date |
| ERP grain | 15,000 items but 7,569 order ids → join at `Order Item Id` only |
| Fraud prevalence / naive accuracy | 2.705% / 97.3% for "predict all legit" |
| Browser null | 100% for ATM and In-Store, 0% for Online → structural, never drop |
| ATM legacy policy (flat 30d mean ×1.40), last 28 days | excess 30.7%, weekend stockouts 13.4%, salary-window stockouts 14.1% |

## Goal (90-day pilot)
Ship working controls in the operating process: (1) a funding gate no duplicate can pass, (2) settlement truth, (3) a cost-sensitive fraud decision service, (4) forecast-led ATM positioning, (5) POD-anchored merchant activation SLA — each measured against reconciled KPIs.

## Non-goals
Chatbot-first delivery; LLM scoring of invoices (RFC-042 rejected as a quantitative scorer); production claims from a fictional extract.

## Success measures
Zero duplicate fingerprints ELIGIBLE · dashboard paid-% reconciles to ledger · fraud: recall at fixed review budget, net benefit after recoveries · ATM: stockout ≤5% and excess cash down vs legacy · merchant: % activations within SLA of POD.
