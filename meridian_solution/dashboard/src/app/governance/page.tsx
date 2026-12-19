"use client";
import { useState } from "react";
import { useApi, num, J } from "@/lib/api";
import { Page, Panel, Badge, Ev, Loading, ApiError, Tone } from "@/components/ui";
import ControlPlane from "@/components/ControlPlane";
import OpsPanel from "@/components/OpsPanel";

const TABS = ["Control plane", "Model lifecycle", "Incidents", "Model cards", "Monitoring", "Reconciliation", "Access control", "Decision log", "Data quality"];
const ST: Record<string, Tone> = { OK: "green", WARN: "amber", ESCALATE: "red", CONFIRMED: "green", CONTRADICTED: "red", NOT_VERIFIABLE: "amber" };

export default function Governance() {
  const g = useApi<J>("/api/governance"); const [t, setT] = useState(TABS[0]);
  if (g.err) return <Page title="MRM · Risk · Security" sub="" health={false}><ApiError e={g.err} /></Page>;
  if (!g.data) return <Page title="MRM · Risk · Security" sub="Loading…"><Loading n={3} /></Page>;
  const d = g.data;
  const rbac: Record<string, J[]> = {}; d.rbac.forEach((r: J) => (rbac[r.grantee] ??= []).push(r));
  return <Page title="MRM · Risk · Security" sub={<>Model documentation, drift monitoring, access control and decision audit — generated from the same run that produced the numbers. Nothing here is signed off: models stay <b>IN VALIDATION</b> (shadow) until an independent MRM owner signs.</>}>
    <div className="tabs">{TABS.map((x) => <button key={x} className={`btn ${x === t ? "on" : "ghost"}`} onClick={() => setT(x)}>{x}</button>)}</div>

    {t === "Control plane" && <ControlPlane view="plane" />}
    {t === "Model lifecycle" && <ControlPlane view="models" />}
    {t === "Incidents" && <><OpsPanel /><div style={{ height: 14 }} /><ControlPlane view="incidents" /></>}

    {t === "Model cards" && <div className="grid g3">{Object.values(d.cards).map((c: J) => <Panel glow key={c.name} title={c.name} right={<Badge t={c.approval === "APPROVED" ? "green" : "amber"}>{String(c.approval).replace(/_/g, " ")}</Badge>}>
      <div className="sub"><b>Use:</b> {c.intended_use}<br /><b>Not for:</b> {c.not_for}<br /><b>Validation:</b> {c.validation}</div><div className="rule" />
      <div className="ph"><h3>Metrics this run</h3></div>{Object.entries(c.metrics).map(([k, v]) => <div key={k} style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5, padding: "3px 0" }}><span className="c-mut">{k}</span><span className="mono">{typeof v === "number" ? (Math.abs(v as number) < 10 ? (v as number).toFixed(3) : num(v as number)) : String(v)}</span></div>)}
      <div className="rule" /><div className="ph"><h3>Excluded as leakage</h3></div><div className="chip-row">{c.excluded_leakage.length ? c.excluded_leakage.map((x: string) => <Badge key={x} t="red">{x}</Badge>) : <span className="sub">none</span>}</div>
      <div className="rule" /><div className="ph"><h3>Known limitations</h3></div>{c.limitations.map((x: string) => <div key={x} className="sub" style={{ marginBottom: 4 }}>• {x}</div>)}
      <div style={{ marginTop: 8 }}><Badge t={ST[c.monitoring]}>monitoring {c.monitoring}</Badge></div></Panel>)}</div>}

    {t === "Monitoring" && <Panel title="Drift & performance monitors" right={<Ev k="BUILT" />}>
      <div className="sub" style={{ marginBottom: 10 }}>PSI warn ≥ 0.10, escalate ≥ 0.25. Outcome-shift and service-level gaps use the thresholds shown. Escalation rules follow the engagement report §15.3.</div>
      <table><thead><tr><th>Model</th><th>Metric</th><th>Feature</th><th className="num">Value</th><th>Status</th></tr></thead><tbody>{d.monitor.map((m: J, i: number) => <tr key={i}><td>{m.model}</td><td>{m.metric}</td><td className="mono">{m.feature ?? "—"}</td><td className="num mono">{m.value.toFixed(3)}</td><td><Badge t={ST[m.status]}>{m.status}</Badge></td></tr>)}</tbody></table>
      <div className="callout info" style={{ marginTop: 12 }}>Drift is measured between the training and test windows of a synthetic extract; it proves the machinery works, not that production data is stable.</div></Panel>}

    {t === "Reconciliation" && <Panel title="Reported vs verified" right={<Ev k="VERIFIED" />}><table><thead><tr><th>ID</th><th>Claim</th><th>Source</th><th>Reported</th><th>Warehouse</th><th>Status</th></tr></thead><tbody>{d.reconciliation.map((r: J) => <tr key={r.claim_id}><td className="mono">{r.claim_id}</td><td>{r.claim}<div className="sub">{r.explanation}</div></td><td className="sub">{r.source_doc}</td><td className="mono">{r.reported}</td><td className="mono">{r.verified}</td><td><Badge t={ST[r.status]}>{r.status.replace("_", " ")}</Badge></td></tr>)}</tbody></table></Panel>}

    {t === "Access control" && <div className="grid g3">{Object.entries(rbac).map(([role, rows]) => <Panel key={role} title={role} right={<Badge t="cyan">NOLOGIN · SET ROLE</Badge>}>
      {rows.map((r) => <div key={r.obj} style={{ display: "flex", justifyContent: "space-between", gap: 8, fontSize: 12, padding: "3px 0" }}><span className="mono c-mut">{r.obj}</span><span className="mono c-green">{r.priv}</span></div>)}</Panel>)}
      <Panel title="Verified by test"><div className="sub">• Fraud analysts read <span className="mono">ctrl.fraud_score_masked</span> (pseudonymised customer) and get <b>permission denied</b> on <span className="mono">raw.card_events</span>.<br />• The CFO role reads KPI views only; raw invoices are denied.<br />• No PII column is ever landed from the ERP extract.</div></Panel></div>}

    {t === "Decision log" && <Panel title="FDE decision log (ctrl.decision_log)"><div className="scroll" style={{ maxHeight: 560 }}><table><thead><tr><th>ID</th><th>Decision</th><th>Evidence</th><th>Risks</th></tr></thead><tbody>{d.decisions.map((x: J) => <tr key={x.decision_id}><td className="mono">{x.decision_id}</td><td>{x.decision}<div className="sub">{x.context}</div></td><td className="sub">{x.evidence}</td><td className="sub">{x.risks}</td></tr>)}</tbody></table></div></Panel>}

    {t === "Data quality" && <Panel title="Data-trust checks (ctrl.dq_result)" right={<Ev k="VERIFIED" />}><table><thead><tr><th>Check</th><th>Entity</th><th>Observed</th><th>Expected</th><th>Severity</th><th>Result</th></tr></thead><tbody>{d.dq.map((r: J, i: number) => <tr key={i}><td className="mono">{r[0]}</td><td>{r[1]}</td><td className="mono">{r[3]}</td><td className="sub">{r[4]}</td><td><Badge t={r[5] === "CRITICAL" ? "red" : r[5] === "HIGH" ? "amber" : "mut"}>{r[5]}</Badge></td><td><Badge t={r[2] ? "green" : "red"}>{r[2] ? "PASS" : "FINDING"}</Badge></td></tr>)}</tbody></table>
      <div className="sub" style={{ marginTop: 10 }}>FINDING rows are real defects in the source data (duplicate invoice numbers, payment_date semantics, 120-of-1,200 ATM coverage) — surfaced, not hidden.</div></Panel>}
  </Page>;
}
