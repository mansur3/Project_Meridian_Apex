# Prompt to generate the LinkedIn workflow image

Use this with an image generator (GPT-image, Gemini, Midjourney, Ideogram) or hand it to a designer. A ready-made, text-accurate version is already in this folder: `Meridian_LinkedIn_Workflow_1080x1350.png`. Image generators often garble small text, so if you use one, generate the layout and style, then check every word against the fact sheet below. Ideogram and GPT-image handle text best.

## Master prompt (copy everything in the block)

```
Create a premium, LinkedIn-ready infographic, portrait 4:5 (1080 x 1350 px), dark navy background (#080C1C) with subtle blue-teal radial glows, clean modern sans-serif type (Inter / Segoe UI style), generous spacing, rounded cards with thin 1px borders. Professional enterprise-engineering look, not cartoonish, no stock photos, no robots, no brains, no glowing neural-network art.

HEADLINE (huge, bold, white-to-amber gradient, two lines):
NOT EVERY PROBLEM
NEEDS AN AI CHATBOT.
Small pill above it: PROJECT MERIDIAN · BFSI · FORWARD-DEPLOYED ENGINEERING
Sub-headline: "The CTO proposed one LLM copilot to score fraud, credit and cash. Model risk vetoed it. We shipped a governed workflow instead: rules where answers must be exact, models where patterns matter, people where accountability lives."

SECTION 1: "THE WORKFLOW WE BUILT: VERIFY-THEN-FUND"
A 2 x 3 grid of cards joined by arrows, colour-coded:
 Row 1: [1 RULES, blue] Data contracts & quality gates | [2 RULES, blue] Deterministic controls | [3 ML MODELS, violet] In-VPC scoring
 Row 2: [4 HUMANS, green] Exception queues | [5 RULES, blue] Governance | [6 SOFTWARE, blue] Dashboard & API
Card text:
 1: Schema, grain and point-in-time checks. PII classified. Leaky columns stripped before any model sees data.
 2: SHA-256 collateral gate. Correct paid / DSO logic. POD-anchored 30-day SLA state machine. Cash policy engine.
 3: LightGBM late-delivery and fraud scorers. Quantile ATM forecast. SHAP reason codes on every score.
 4: Underwriter and fraud-analyst queues. Low-confidence extraction goes to a person, never straight through.
 5: MRM sign-off bound to the model hash. Drift monitoring. Incident, then a human-activated fallback.
 6: Token auth and roles. Append-only audit trail. Alerts to a webhook. 18-stop truck routes.
Legend under the grid: blue square = Deterministic rules, violet = ML model (explainable), green = Human decision, red = "LLM making a decision: none".

SECTION 2: "WHY NOT A CHATBOT?"
Two side-by-side cards.
 Left, red-tinted, title "One frontier-LLM copilot (RFC-042)" with a red badge VETOED:
   200 to 2,000 ms per call / $3k to $15k per month (RFC estimate) / Raw customer rows leave the VPC / Stochastic answers, no reproducible reason code
 Right, green-tinted, title "Rules + in-VPC LightGBM + people" with a green badge SHIPPED:
   1 to 50 ms per call (12.8 ms p99 measured, with SHAP) / $30 to $50 per month (RFC estimate) / Data stays in the perimeter / Same input, same answer, exact reasons
 Full-width dark-red banner: "Proof in the code: a control scans every scoring, funding and dispatch module and raises a CRITICAL finding if one imports an LLM or network client. Where AI does belong: explainable forecasting and scoring models, and bounded extraction that only turns text into fields and sends doubt to a person."

SECTION 3: "THE TECH STACK, ONLY WHAT IS ACTUALLY IN THE CODE"
Four columns of small rounded chips, each with its official logo and name:
 FRONTEND: Next.js 16, React 19, TypeScript
 BACKEND: Python 3.12, FastAPI, Pydantic, Uvicorn, psycopg 3
 DATA & ML: PostgreSQL, pandas, NumPy, scikit-learn, LightGBM, SHAP
 QUALITY & DELIVERY: pytest, uv, GitHub, Vercel, Neon
Do NOT add any other logos. In particular no OpenAI, Anthropic, LangChain, LangGraph, vector database, Kubernetes, Docker, Tailwind or OCR tools: none are in the code.

FOOTER: "The smartest AI decision is knowing where not to put an LLM." (second half in amber). Right-aligned small text: "Built from the real repo · github.com/mansur3/Project_Meridian_Apex · #FDE #BFSI #ResponsibleAI #ExplainableAI"

Colour system: rules = blue #7FB0FF, ML = violet #C4A8FF, humans = green #5EEAD4, warnings / LLM = red #FF8A8A, highlights = amber #FFD166. High contrast, large legible text, no text smaller than about 12 px at 1080 wide.
```

## Shorter version (for tools with a prompt-length limit)

```
Dark navy 4:5 LinkedIn infographic, enterprise-engineering style. Huge headline "NOT EVERY PROBLEM NEEDS AN AI CHATBOT." Below, a 6-step colour-coded workflow (blue = rules, violet = ML models, green = humans): data contracts, deterministic controls, in-VPC LightGBM scoring with SHAP, human exception queues, governance, dashboard. A two-card comparison: "One LLM copilot: VETOED, 200-2000 ms, raw data leaves the VPC" versus "Rules + LightGBM + people: SHIPPED, 1-50 ms, data stays in perimeter". A tech-stack logo strip: Next.js, React, TypeScript, Python, FastAPI, Pydantic, PostgreSQL, pandas, NumPy, scikit-learn, LightGBM, SHAP, pytest, uv, GitHub, Vercel, Neon. Footer: "The smartest AI decision is knowing where not to put an LLM." Clean type, rounded cards, no stock imagery.
```

## Fact sheet: every claim in the image, with its source

| Claim | Source in the repo |
|---|---|
| CTO proposed one frontier LLM for fraud, late-delivery and ATM scoring; model risk vetoed it | `Project_Meridian_Apex_Meridian_FDE_End_to_End_Case_Study.md` section 7; `reports/pdf_text/03_cto_rfc042_and_infrastructure_benchmarks.pdf.txt` |
| 200-2,000 ms and $3k-$15k a month (LLM) vs 1-50 ms and $30-$50 a month (LightGBM) | Same RFC. These are the source pack's **estimates**; the operations inbox quotes a different range ($12,400-$38,500 vs $42) |
| 12.8 ms p99 live fraud score including SHAP | `reports/run_report.md` (single process) |
| 223 duplicate-collateral invoices blocked; BI 100% paid vs real 65.45% | `reports/run_report.md` (SCF section) |
| 3.5 days / 11.7% of the 30-day SLA burned before delivery | `reports/run_report.md` (Merchant section) |
| 97.2% "accuracy" by predicting all legitimate | `reports/run_report.md` (Fraud section) |
| 31% idle cash, 93 of 120 ATMs dry on a weekend | ATM page of the dashboard, computed from the supplied extract |
| Weekend stockouts 13.4% to 4.3%; excess cash 30.7% to 14.7% (q95 vs legacy) | `reports/run_report.md` (ATM table) |
| A control fails if decision code imports an LLM or network client | `meridian_solution/src/meridian/controls.py`, `check_genai_boundary` (3 of 3 checks pass) |
| Extraction is rule-based behind a 0.90 confidence gate; 25-case golden test: 16 auto, 9 to humans, 0 wrong auto-accepts | `src/meridian/extraction.py`; `reports/run_report.md` |
| Tech stack | `pyproject.toml`, `dashboard/package.json`, `uv.lock` |

## Do not claim
- That the data is real. It is a fictional training dataset.
- That fraud recall (99.3%) proves production accuracy. The synthetic data is perfectly separable.
- That an OCR or Vision-LLM is built. The extractor is a rule-based stand-in with the interface ready.
- That cost figures are measured. They are estimates from the source pack.
