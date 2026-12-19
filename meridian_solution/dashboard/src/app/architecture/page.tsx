"use client";
import { useState } from "react";
import { useApi, J } from "@/lib/api";
import { Page, Panel, Badge, STATE_BADGE, Tone } from "@/components/ui";

const LENSES = ["Executive", "Business operations", "Engineering", "Risk & compliance"] as const;
type Node = { id: string; x: number; y: number; w: number; t: string; s: string; c: string; what: string; code: string; proof: string; state: string };
const N: Node[] = [
  { id: "src", x: 20, y: 20, w: 150, t: "Source systems", s: "SAP · Oracle AR · Switch · ATM", c: "#8e9bc4", what: "Four warehouse extracts: ERP orders, AR invoices, card events, ATM logs.", code: "datasets/*.csv → load.py", proof: "15,000 + 15,000 + 20,000 + 21,600 rows landed", state: "BUILT" },
  { id: "trust", x: 200, y: 20, w: 170, t: "Data-trust layer", s: "grain · PII drop · DQ", c: "#4de3ff", what: "Item-grain keys, PII columns never landed, persisted data-quality checks.", code: "load.py · dq.py · sql/001", proof: "9 DQ checks; 3 real source defects surfaced", state: "BUILT" },
  { id: "pg", x: 400, y: 20, w: 190, t: "PostgreSQL 16", s: "raw · ctrl · mart · merch", c: "#9a8cff", what: "Constraints encode grain; the control plane lives in the database so it cannot be bypassed.", code: "sql/000-003", proof: "FK/CHECK/PK + role grants", state: "BUILT" },
  { id: "gate", x: 20, y: 150, w: 170, t: "Collateral gate", s: "SHA-256 · registry PK", c: "#ff5577", what: "Fingerprint over vendor, customer, invoice#, amount. A second claim cannot become ELIGIBLE.", code: "ctrl.run_funding_gate · fingerprint.py", proof: "223 duplicates blocked; SQL/Python parity tested", state: "BUILT" },
  { id: "models", x: 220, y: 150, w: 190, t: "Quant core (in-VPC)", s: "LightGBM · SHAP · q85", c: "#3dffa2", what: "Fraud scorer, SCF late-delivery scorer, ATM quantile forecaster. Deterministic SHAP reason codes.", code: "fraud.py · scf_late.py · atm.py · reasons.py", proof: "Reason codes identical on re-run; leakage guards tested", state: "BUILT" },
  { id: "ops", x: 440, y: 150, w: 150, t: "Ops engines", s: "CIT router · POD clock", c: "#ffc24d", what: "Capacity-constrained routing and the carrier-delivery SLA state machine.", code: "cit.py · merchant.py", proof: "≤18 stops, 0 violations; SLA tests", state: "BUILT" },
  { id: "ai", x: 20, y: 280, w: 190, t: "Bounded GenAI + HITL", s: "extract only · humans decide", c: "#ff7ad9", what: "A document extractor may only emit fields. Anything uncertain or inconsistent goes to a person.", code: "extraction.py · ctrl.hitl_queue", proof: "25-case golden gate: 0 wrong auto-accepts", state: "STAND_IN" },
  { id: "feeds", x: 240, y: 280, w: 170, t: "Feed adapters", s: "Treasury · recoveries · registry", c: "#9a8cff", what: "Contracts for the cash ledger, fraud recoveries and a cross-lender registry.", code: "ledger.py · registry.py", proof: "Ingest + view tests; sandbox registry", state: "BUILT_AWAITING_FEED" },
  { id: "api", x: 440, y: 280, w: 150, t: "FastAPI", s: "scoring · checks · queues", c: "#4de3ff", what: "Live reads of the control plane plus real-time scoring, gate checks and HITL actions.", code: "api.py", proof: "p99 12.8 ms incl. SHAP (measured)", state: "BUILT" },
  { id: "gov", x: 20, y: 410, w: 570, t: "Governance spine · RBAC · drift monitors · model cards · decision log · reconciliation", s: "SR 26-2 · ECOA · data residency", c: "#ffc24d", what: "Seven NOLOGIN roles with least privilege, PSI/outcome monitors, generated model cards, a decision log and a reported-vs-verified ledger.", code: "003_rbac.sql · monitor.py · modelcards.py · recon.py", proof: "RBAC permission tests; monitors 12 OK", state: "BUILT" },
];
const POLICY = [
  ["SR 26-2 §2.1", "Deterministic SHAP reason codes for in-scope models", "reasons.py · fraud.py · scf_late.py", "test_fraud_reason_codes…, determinism check", "BUILT"],
  ["SR 26-2 §2.1", "GenAI limited to OCR / HITL drafting behind deterministic gates", "extraction.py", "golden harness: 0 wrong auto-accepts", "STAND_IN"],
  ["Data residency / ECOA", "No PII or invoice ledger leaves the VPC; adverse-action reasons", "load.py (PII dropped) · AA-01/02 · registry (fingerprint only)", "test_no_pii_columns_landed", "BUILT"],
  ["SCF-2.1", "SHA-256 over vendor, customer, invoice#, amount before wire release", "ctrl.collateral_registry", "registry rejects 2nd claim from raw SQL", "BUILT"],
  ["SCF-2.2", "Origination score uses courier tier, corridor congestion, buyer disputes", "scf_late.py (tier + corridor; no dispute history in pack)", "expedited never LOW", "BUILT"],
  ["SCF-2.3", "DSO/delinquency filter payment_status = 'Paid'", "mart.scf_kpi · mart.settlement_true", "naive KPI reproduces 100% defect", "BUILT_AWAITING_FEED"],
  ["SCF-2.4", "30-day SLA starts at carrier POD", "merch.activation_sla", "SLA tests incl. 36-day breach", "BUILT_AWAITING_FEED"],
  ["§3.1", "Net savings = recovered − alerts × $18; never accuracy", "fraud.py · mart.fraud_net_savings", "net-savings test with recovery fixture", "BUILT_AWAITING_FEED"],
  ["§3.2", "Salary windows + weekends at an 85th-percentile; +40% padding prohibited", "atm.py · cit.py", "calendar rule agrees 100% with extract flags", "BUILT"],
];
const OPS = [
  ["Ananya Rao", "SCF credit analyst", "Stops exporting the ERP table to Excel. Opens the queue: duplicate-collateral and high-risk cases arrive with evidence and reason codes; one click releases or declines.", "/scf"],
  ["Fraud analyst", "Fraud operations", "Works REVIEW alerts sorted by score. Each shows the top reasons in plain language and a SHAP waterfall; customer IDs are pseudonymised.", "/fraud"],
  ["Sarah Jenkins", "Merchant onboarding lead", "Sees kits slipping in customs while they are still in transit, and an SLA that starts at delivery instead of signature.", "/merchant"],
  ["Carlos Mendez", "Head of Retail Cash & CIT", "Gets a next-day load plan per ATM and truck routes inside capacity; chooses the service level instead of padding every route +40%.", "/atm"],
  ["Dr. Elena Rostova", "VP MRM", "Reads generated model cards, drift monitors and a decision log; approval stays hers.", "/governance"],
];

export default function Arch() {
  const [lens, setLens] = useState<(typeof LENSES)[number]>("Executive"); const [sel, setSel] = useState<Node>(N[3]);
  const oi = useApi<J[]>("/api/open-items");
  return <Page title="Architecture · CTO" sub={<>One platform, four lenses. Switch the audience to see the same system as outcomes, daily workflows, engineering structure, or policy traceability.</>}>
    <div className="tabs">{LENSES.map((l) => <button key={l} className={`btn ${l === lens ? "on" : "ghost"}`} onClick={() => setLens(l)}>{l}</button>)}</div>

    {lens === "Executive" && <div className="grid g2">
      {[["SCF margin & write-offs", "Duplicate collateral cannot be funded; settlement is measured from the ledger.", "223 blocked advances · 65.4% true paid vs 100% BI"],
        ["Fraud losses", "Cost-based decisions with reproducible reasons, in-perimeter.", "$30–50 / month vs $3k–15k hosted LLM (source-reported)"],
        ["Merchant revenue", "SLA clock starts at delivery; at-risk kits flagged in transit.", "586 of 2,748 kits flagged · 11.7% of window burned"],
        ["Idle cash & stockouts", "Forecast-led positions at a service level you choose.", "excess 30.7% → 14.7% at 95% · weekend stockouts 13.4% → 4.3%"]].map(([h, p, m]) => <Panel glow key={h} title={h}><div style={{ fontSize: 15, lineHeight: 1.5 }}>{p}</div><div className="rule" /><Badge t="cyan">{m}</Badge></Panel>)}
      <Panel title="Why this is not “an AI project”" className="" ><div className="sub">Four manifestations of one disease: no event truth, disconnected systems, ungoverned decisions. The first milestone is a settlement-truth control — not a chatbot. Generative models are confined to extraction behind human review; RFC-042's LLM scorer stays vetoed.</div></Panel>
      <Panel title="90-day pilot path"><table><tbody>{[["0–15", "Data contracts, DQ baseline, owners for missing feeds"], ["15–45", "Collateral gate + settlement truth in shadow"], ["45–75", "Fraud & ATM shadow with MRM review; POD events live"], ["75–90", "Controlled go-live, KPI reconciliation, steering gate"]].map(([d, t]) => <tr key={d}><td className="mono c-cyan" style={{ width: 70 }}>Day {d}</td><td>{t}</td></tr>)}</tbody></table></Panel></div>}

    {lens === "Business operations" && <div className="grid g2">{OPS.map(([n, r, p, h]) => <Panel glow key={n} title={`${n} · ${r}`} right={<a href={h} className="btn sm ghost">Open screen →</a>}><div style={{ fontSize: 14, lineHeight: 1.6 }}>{p}</div></Panel>)}</div>}

    {lens === "Engineering" && <div className="grid g21"><Panel glow title="Component map · click a node"><svg viewBox="0 0 610 480" style={{ width: "100%", height: "auto" }}>
      {[["src", "trust"], ["trust", "pg"], ["pg", "gate"], ["pg", "models"], ["pg", "ops"], ["gate", "ai"], ["models", "feeds"], ["ops", "api"], ["models", "api"]].map(([a, b], i) => { const A = N.find((n) => n.id === a)!, B = N.find((n) => n.id === b)!; return <line key={i} className="dash" x1={A.x + A.w / 2} y1={A.y + 52} x2={B.x + B.w / 2} y2={B.y} stroke="#4de3ff" strokeOpacity={0.35} />; })}
      {N.map((n) => <g key={n.id} className="node" onClick={() => setSel(n)}><rect x={n.x} y={n.y} width={n.w} height={n.id === "gov" ? 56 : 62} rx="12" fill="#0e162b" stroke={sel.id === n.id ? n.c : "rgba(120,150,255,.25)"} strokeWidth={sel.id === n.id ? 2 : 1} style={{ filter: sel.id === n.id ? `drop-shadow(0 0 10px ${n.c})` : undefined }} />
        <rect x={n.x} y={n.y} width="5" height={n.id === "gov" ? 56 : 62} rx="2" fill={n.c} /><text x={n.x + 16} y={n.y + 24} fontSize="12.5" fill="#e8eeff" fontWeight="600">{n.t.length > 40 ? n.t.slice(0, 38) + "…" : n.t}</text><text x={n.x + 16} y={n.y + 44} fontSize="10.5" fill="#8e9bc4">{n.s}</text></g>)}</svg></Panel>
      <Panel title={sel.t} right={<Badge t={STATE_BADGE[sel.state][0]}>{STATE_BADGE[sel.state][1]}</Badge>}><div style={{ lineHeight: 1.6 }}>{sel.what}</div><div className="rule" /><div className="sub"><b>Where:</b> <span className="mono">{sel.code}</span></div><div className="sub" style={{ marginTop: 6 }}><b>Proof:</b> {sel.proof}</div></Panel></div>}

    {lens === "Risk & compliance" && <Panel title="Policy → control → proof" right={<Badge t="mut">FIN-POL-2026-08 · SR 26-2</Badge>}><table><thead><tr><th>Rule</th><th>Requirement</th><th>Control</th><th>Proof</th><th>State</th></tr></thead><tbody>{POLICY.map((r) => <tr key={r[0] + r[1]}><td className="mono">{r[0]}</td><td>{r[1]}</td><td className="sub">{r[2]}</td><td className="sub">{r[3]}</td><td><Badge t={STATE_BADGE[r[4]][0] as Tone}>{STATE_BADGE[r[4]][1]}</Badge></td></tr>)}</tbody></table></Panel>}

    <div style={{ marginTop: 16 }}><Panel title="Open-items register · honest status" right={<Badge t="mut">{(oi.data ?? []).length} items</Badge>}>
      <table><thead><tr><th>ID</th><th>Epic</th><th>Item</th><th>State</th><th>Detail</th></tr></thead><tbody>{(oi.data ?? []).map((x: J) => <tr key={x.id}><td className="mono">{x.id}</td><td>{x.epic}</td><td>{x.item}</td><td><Badge t={STATE_BADGE[x.state][0]}>{STATE_BADGE[x.state][1]}</Badge></td><td className="sub">{x.detail}</td></tr>)}</tbody></table></Panel></div>
  </Page>;
}
