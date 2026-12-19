# LinkedIn post: caption, first comment and alt text

Attach: `Meridian_LinkedIn_Workflow_1080x1350.png` (single image), or upload `Meridian_Not_Every_Problem_Needs_a_Chatbot.pdf` as a document (carousel) and put the image first.

## Caption

Not every problem needs an AI chatbot.

On a recent BFSI engagement, the CTO's proposal was one frontier LLM to score fraud, credit risk and ATM cash. Model risk vetoed it: stochastic outputs, no reproducible reason codes, and raw customer rows leaving the VPC.

The real problems were never conversational:
- The same invoice financed twice (223 found)
- A 30-day SLA clock that started before the terminal arrived
- A fraud "model" that flags nothing would still score 97% accuracy
- Idle cash and empty ATMs at the same time

So we built a workflow instead:
1. Data contracts and quality gates
2. Deterministic controls (hash gate, state machine, cash policy engine)
3. In-VPC LightGBM models with SHAP reasons, only where there is a pattern to learn
4. Human queues for every consequential decision
5. Governance: sign-off, drift monitoring, human-activated fallback, audit trail

Merchant onboarding needed no model at all. A state machine was the right tool.

AI does belong in this system: explainable forecasting and scoring, and bounded extraction that sends doubt to a person. What stays out is an LLM making the decision. A control in the code checks exactly that.

The smartest AI decision is knowing where not to put an LLM.

Everything is built and tested (273 tests), on a fictional training dataset. Stack: Next.js, React, TypeScript, Python, FastAPI, PostgreSQL, scikit-learn, LightGBM, SHAP, deployed on Vercel and Neon.

Repo: github.com/mansur3/Project_Meridian_Apex

#FDE #BFSI #ResponsibleAI #ExplainableAI #MachineLearning #SoftwareEngineering

## First comment (optional)

Honest limits: the data is fictional, the fraud set is perfectly separable so recall is not production accuracy, and the invoice extractor is a rule-based stand-in with an OCR slot ready. Cost figures are the RFC's estimates, not measurements.

## Alt text for the image

Infographic titled "Not every problem needs an AI chatbot". A six-step colour-coded workflow (data contracts, deterministic controls, in-VPC ML scoring, human exception queues, governance, dashboard and API), a comparison of a vetoed single-LLM copilot against the shipped rules, LightGBM and human workflow, and a technology strip: Next.js, React, TypeScript, Python, FastAPI, Pydantic, PostgreSQL, pandas, NumPy, scikit-learn, LightGBM, SHAP, pytest, uv, GitHub, Vercel and Neon.
