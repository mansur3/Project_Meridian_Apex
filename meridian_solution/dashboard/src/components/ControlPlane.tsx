"use client";
import { useApi, J } from "@/lib/api";
import { Panel, Badge, Loading, ApiError, Tone } from "@/components/ui";
import IncidentActions from "@/components/IncidentActions";
import OpenIncident from "@/components/OpenIncident";

const STATE: Record<string, [Tone, string]> = {
  VERIFIED: ["green", "VERIFIED"], PARTIAL: ["amber", "PARTIAL"], BUILT_AWAITING_INPUT: ["cyan", "BUILT · AWAITING INPUT"], NOT_IN_REPO: ["red", "NOT IN REPO"],
};
const RES: Record<string, Tone> = { PASS: "green", FAIL: "red", AWAITING_FEED: "amber" };
const MODE: Record<string, Tone> = { LIVE: "green", SHADOW: "amber", FALLBACK: "red" };
const STATUS: Record<string, Tone> = { APPROVED: "green", IN_VALIDATION: "amber", RESTRICTED_SHADOW: "amber", REJECTED: "red", RETIRED: "mut", SUPERSEDED: "mut", ROLLED_BACK: "red", OPEN: "red", FALLBACK_ACTIVE: "amber", RESOLVED: "green" };
const CLS: Record<string, Tone> = { DIRECT_ID: "red", PSEUDONYMOUS_ID: "amber", SENSITIVE_FINANCIAL: "violet", FREE_TEXT_RISK: "amber", BUSINESS_ID: "cyan", NON_PERSONAL: "mut" };
const sha = (s: string) => s.slice(0, 10);
const when = (s?: string) => (s ? s.replace("T", " ").slice(0, 16) : "—");

export default function ControlPlane({ view }: { view: "plane" | "models" | "incidents" }) {
  const g = useApi<J>("/api/governance/control-plane");
  if (g.err) return <ApiError e={g.err} />;
  if (!g.data) return <Loading n={3} />;
  const d = g.data;

  if (view === "plane") {
    const failing = d.results.filter((r: J) => r.status !== "PASS");
    const pii = d.pii as J[]; const counts: Record<string, number> = {};
    pii.forEach((p) => { counts[p.classification] = (counts[p.classification] || 0) + 1; });
    return <>
      <Panel title="Blueprint section 6: the eight mandatory controls" right={<Badge t="cyan">computed from evidence</Badge>}>
        <table><thead><tr><th>Control</th><th>State</th><th>Evidence</th><th>Gap</th></tr></thead><tbody>{d.scorecard.map((s: J) => <tr key={s.control}>
          <td>{s.control}</td><td><Badge t={STATE[s.state][0]}>{STATE[s.state][1]}</Badge></td><td className="sub">{s.evidence}</td><td className="sub">{s.gap}</td></tr>)}</tbody></table>
      </Panel>
      <div className="grid g3" style={{ marginTop: 14 }}>{Object.entries(d.summary).map(([area, c]: [string, J]) => <Panel key={area} title={area.replace("_", " ")}>
        <div className="chip-row"><Badge t="green">{c.PASS} pass</Badge>{c.FAIL > 0 && <Badge t="red">{c.FAIL} finding</Badge>}{c.AWAITING_FEED > 0 && <Badge t="amber">{c.AWAITING_FEED} awaiting feed</Badge>}</div></Panel>)}</div>
      <Panel title="Open findings and feeds not yet delivered">
        <table><thead><tr><th>Area</th><th>Subject</th><th>Check</th><th>Observed</th><th>Severity</th><th>Result</th></tr></thead><tbody>{failing.map((r: J, i: number) => <tr key={i}>
          <td>{r.area}</td><td className="mono">{r.subject}</td><td className="mono">{r.check}</td><td className="sub">{r.observed}</td><td><Badge t={r.severity === "CRITICAL" ? "red" : r.severity === "HIGH" ? "amber" : "mut"}>{r.severity}</Badge></td><td><Badge t={RES[r.status]}>{r.status.replace("_", " ")}</Badge></td></tr>)}</tbody></table>
        <div className="callout info" style={{ marginTop: 12 }}>A finding is a real property of the data or model, shown rather than hidden. A feed marked awaiting delivery has a contract but no data yet: it is neither passed nor failed.</div>
      </Panel>
      <Panel title="PII classification of the perimeter"><div className="chip-row">{Object.entries(counts).map(([k, n]) => <Badge key={k} t={CLS[k]}>{k.replace("_", " ")} · {n}</Badge>)}</div>
        <div className="scroll" style={{ maxHeight: 320, marginTop: 10 }}><table><thead><tr><th>Column</th><th>Class</th><th>Handling</th></tr></thead><tbody>{pii.filter((p) => p.classification !== "NON_PERSONAL").map((p, i) => <tr key={i}>
          <td className="mono">{p.schema}.{p.table}.{p.column}</td><td><Badge t={CLS[p.classification]}>{p.classification.replace("_", " ")}</Badge></td><td className="sub">{p.handling}</td></tr>)}</tbody></table></div></Panel>
      <Panel title="What this does not cover">{d.limits.map((x: string) => <div key={x} className="sub" style={{ marginBottom: 4 }}>• {x}</div>)}</Panel>
    </>;
  }

  if (view === "models") {
    const cur = (d.registry.models as J[]).filter((m) => m.is_current);
    return <>
      <div className="grid g3">{cur.map((m) => { const gt = d.gates[m.model_id]; return <Panel glow key={m.model_id} title={m.model_id} right={<Badge t={MODE[d.modes[m.model_id]]}>{d.modes[m.model_id]}</Badge>}>
        <div className="sub">Version {m.version} · artefact <span className="mono">{sha(m.sha)}</span></div>
        <div style={{ margin: "8px 0" }}><Badge t={STATUS[m.status]}>{m.status.replace("_", " ")}</Badge></div>
        <div className="rule" /><div className="ph"><h3>Approval gates</h3></div>
        <div className="chip-row"><Badge t={gt.blocking_lineage_failures.length ? "red" : "green"}>{gt.blocking_lineage_failures.length} blocking lineage failures</Badge><Badge t={gt.open_incidents ? "red" : "green"}>{gt.open_incidents} open incidents</Badge><Badge t={gt.monitor_escalations ? "red" : "green"}>{gt.monitor_escalations} escalations</Badge></div>
        {gt.open_findings.map((f: J) => <div key={f.check} className="sub" style={{ marginTop: 6 }}>• For the approver: <span className="mono">{f.check}</span> — {f.observed}</div>)}
        <div style={{ marginTop: 8 }}><Badge t={gt.can_approve ? "green" : "red"}>{gt.can_approve ? "eligible for MRM decision" : "approval blocked"}</Badge></div></Panel>; })}</div>
      <Panel title="Change log (append-only)"><div className="scroll" style={{ maxHeight: 360 }}><table><thead><tr><th>When</th><th>Model</th><th>Artefact</th><th>Change</th><th>By</th><th>Note</th></tr></thead><tbody>{d.registry.events.map((e: J) => <tr key={e.event_id}>
        <td className="mono">{when(e.at)}</td><td className="mono">{e.model_id}</td><td className="mono">{sha(e.sha)}</td><td>{e.from_status ?? "—"} → <b>{e.to_status}</b></td><td>{e.actor}<div className="sub">{e.role}</div></td><td className="sub">{e.note}</td></tr>)}</tbody></table></div>
        <div className="callout info" style={{ marginTop: 12 }}>Sign-off is an API action (<span className="mono">POST /api/governance/models/&lt;id&gt;/decision</span>) made by a signed-in user holding the MRM role: identity comes from the token, never from the request. Approval binds to the artefact hash and voids if the model is retrained.</div></Panel>
    </>;
  }

  const inc = d.incidents as J[];
  return <>
    <div className="grid g3">{Object.entries(d.fallbacks).map(([m, f]: [string, J]) => <Panel key={m} title={m} right={<Badge t={MODE[d.modes[m]] ?? "mut"}>{d.modes[m]}</Badge>}>
      <div className="ph"><h3>If it breaches: {f.code.replace("_", " ")}</h3></div><div className="sub">{f.description}</div>
      {m === "atm_q85" && <div className="callout warn" style={{ marginTop: 8 }}>Enforced in the planner: while this fallback is active, the next dispatch plan targets the legacy position (30-day mean x buffer). Activating or closing the incident replans straight away.</div>}</Panel>)}</div>
    <Panel title="Incidents" right={<Badge t={inc.some((i) => i.status !== "RESOLVED") ? "red" : "green"}>{inc.filter((i) => i.status !== "RESOLVED").length} active</Badge>}>
      <OpenIncident models={Object.keys(d.fallbacks)} onDone={g.reload} />
      {inc.length === 0 ? <div className="sub">No incident has been raised. A monitor ESCALATE opens one and proposes a fallback; a named person activates it and closes it with a review.</div> :
        <table><thead><tr><th>#</th><th>Model</th><th>Trigger</th><th>Status</th><th>Fallback</th><th>Review</th><th>Action</th></tr></thead><tbody>{inc.map((i) => <tr key={i.incident_id}>
          <td className="mono">{i.incident_id}</td><td className="mono">{i.model_id}</td><td>{i.trigger}<div className="sub">{i.source} · {when(i.opened_at)}</div></td><td><Badge t={STATUS[i.status]}>{i.status.replace("_", " ")}</Badge></td>
          <td className="sub">{i.proposed_fallback}{i.fallback_activated_by ? ` · by ${i.fallback_activated_by}` : " · not activated"}</td><td className="sub">{i.review_note ? <>{i.review_note}<br /><b>Action:</b> {i.corrective_action}</> : "—"}</td><td><IncidentActions inc={i} onDone={g.reload} /></td></tr>)}</tbody></table>}
    </Panel>
  </>;
}
