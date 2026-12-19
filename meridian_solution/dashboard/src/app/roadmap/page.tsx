"use client";
import { useState } from "react";
import { useApi, J } from "@/lib/api";
import { Page, Panel, Badge, Loading, ApiError, Tone } from "@/components/ui";

const TABS = ["Decisions", "Pilot gate", "Phases", "Dependencies", "Board checklist", "Steering pack"];
const S: Record<string, Tone> = { MET: "green", EVIDENCE_READY: "cyan", PARTIAL: "amber", NOT_MET: "red", BLOCKED_ON_FEED: "red", HUMAN_ONLY: "violet",
  DELIVERED: "green", CLOSED: "green", OPEN: "amber", AWAITING_FEED: "amber", NOT_READY: "red", READY_PENDING_SIGNATURES: "amber", READY: "green" };
const label = (s: string) => s.replace(/_/g, " ");
const rec = (r: string): Tone => (r.startsWith("APPROVE WITH") || r.includes("NOT DEPLOYMENT") || r.includes("GATED") ? "amber" : r === "APPROVE" ? "green" : "red");

export default function Roadmap() {
  const g = useApi<J>("/api/roadmap"); const pack = useApi<J>("/api/roadmap/steering-pack"); const [t, setT] = useState(TABS[0]);
  const title = "Delivery roadmap · steering decisions";
  if (g.err) return <Page title={title} sub="" health={false}><ApiError e={g.err} /></Page>;
  if (!g.data) return <Page title={title} sub="Loading…"><Loading n={3} /></Page>;
  const d = g.data; const gate = d.gate; const ds = d.dependency_summary;
  return <Page title={title} sub="90-day roadmap, exit criteria and the eight decisions requested. Computed from the live control plane: the system claims only what a query proves.">
    <div className="callout info" style={{ marginBottom: 12 }}>Pilot gate: <Badge t={S[gate.verdict]}>{label(gate.verdict)}</Badge> · {gate.blockers.length} blocker(s) · {gate.signatures_outstanding} signature(s) outstanding · {ds.undated} of {ds.total} dependencies undated</div>
    <div className="tabs">{TABS.map((x) => <button key={x} className={`btn ${x === t ? "on" : "ghost"}`} onClick={() => setT(x)}>{x}</button>)}</div>

    {t === "Decisions" && <Panel title="Decisions requested of the steering committee"><table><thead><tr><th>#</th><th>Decision</th><th>FDE recommendation</th><th>Evidence</th><th>Conditions</th></tr></thead><tbody>{d.decisions.map((x: J) => <tr key={x.n}>
      <td className="mono">{x.n}</td><td>{x.decision}</td><td><Badge t={rec(x.recommendation)}>{x.recommendation}</Badge></td><td className="sub">{x.evidence}</td><td className="sub">{x.conditions.map((c: string) => <div key={c}>• {c}</div>)}</td></tr>)}</tbody></table>
      <div className="callout info" style={{ marginTop: 12 }}>These are recommendations. The decision, and every signature behind it, belongs to the committee.</div></Panel>}

    {t === "Pilot gate" && <Panel title="Can a controlled pilot start?" right={<Badge t={S[gate.verdict]}>{label(gate.verdict)}</Badge>}>
      <div className="sub" style={{ marginBottom: 8 }}>{gate.rule}</div>
      {gate.blockers.map((b: string) => <div key={b} className="callout bad" style={{ marginBottom: 6 }}>{b}</div>)}
      {!gate.blockers.length && <div className="callout info">No mechanical blocker. {gate.signatures_outstanding} signature(s) are still people's to give.</div>}</Panel>}

    {t === "Phases" && d.phases.map((p: J) => <Panel key={p.phase} title={`Phase ${p.phase}: ${p.name} (days ${p.days})`} right={<div className="chip-row">{Object.entries(p.summary).map(([k, n]) => <Badge key={k} t={S[k]}>{n as number} {label(k)}</Badge>)}</div>}>
      <table><thead><tr><th>Exit criterion</th><th>State</th><th>Evidence</th><th>Owner</th></tr></thead><tbody>{p.criteria.map((c: J) => <tr key={c.id}><td><span className="mono">{c.id}</span> {c.criterion}</td><td><Badge t={S[c.state]}>{label(c.state)}</Badge></td><td className="sub">{c.evidence}</td><td className="sub">{c.owner}</td></tr>)}</tbody></table></Panel>)}

    {t === "Dependencies" && <Panel title="Dependency register" right={<Badge t="amber">{ds.undated} undated</Badge>}>
      <div className="scroll" style={{ maxHeight: 640 }}><table><thead><tr><th>ID</th><th>Dependency</th><th>Owner</th><th className="num">Needed by day*</th><th>Delivery date</th><th>Status</th><th>Blocks</th></tr></thead><tbody>{d.dependencies.map((x: J) => <tr key={x.dep_id}>
        <td className="mono" style={{ whiteSpace: "nowrap" }}>{x.dep_id}</td><td>{x.title}<div className="sub">{x.kind} · {x.basis}</div></td><td className="sub">{x.owner}</td><td className="num mono">{x.needed_by_day}</td>
        <td>{x.due_date ? <span className="mono">{x.due_date}<div className="sub">{x.due_set_by}</div></span> : x.undated ? <Badge t="red">not set</Badge> : "—"}</td><td><Badge t={S[x.status]}>{label(x.status)}</Badge></td><td className="sub">{x.blocks}</td></tr>)}</tbody></table></div>
      <div className="sub" style={{ marginTop: 8 }}>* Proposed from the blueprint priorities, not committed. Owners set delivery dates through <span className="mono">POST /api/roadmap/dependencies/&lt;id&gt;/due</span>; the system never fills one in. A feed is delivered when its data arrives and passes its contract.</div></Panel>}

    {t === "Board checklist" && <Panel title="Board review checklist (blueprint section 9)"><table><thead><tr><th>#</th><th>Item</th><th>State</th><th>Evidence</th></tr></thead><tbody>{d.checklist.map((x: J) => <tr key={x.n}>
      <td className="mono">{x.n}</td><td>{x.item}</td><td><Badge t={S[x.state]}>{label(x.state)}</Badge></td><td className="sub">{x.evidence}</td></tr>)}</tbody></table></Panel>}

    {t === "Steering pack" && <Panel title="Steering pack (markdown, also written to docs/steering_pack.md on every pipeline run)">
      {!pack.data ? <Loading n={1} /> : <><button className="btn ghost" style={{ marginBottom: 10 }} onClick={() => { const u = URL.createObjectURL(new Blob([pack.data.markdown], { type: "text/markdown" })); const a = document.createElement("a"); a.href = u; a.download = "steering_pack.md"; a.click(); URL.revokeObjectURL(u); }}>Download steering_pack.md</button><pre className="mono" style={{ whiteSpace: "pre-wrap", fontSize: 12, maxHeight: 620, overflow: "auto" }}>{pack.data.markdown}</pre></>}</Panel>}
  </Page>;
}
