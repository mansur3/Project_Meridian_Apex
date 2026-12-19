"use client";
import { useState } from "react";
import { useApi, post, num, J } from "@/lib/api";
import { Page, Panel, Badge, Ev, Flow, Loading, ApiError, Tone } from "@/components/ui";
import { Histogram } from "@/components/charts";

function Clock({ SLA, avg }: { SLA: number; avg: number }) {
  const [d, setD] = useState(Math.round(avg));
  const Bar = ({ start, len, color, label, note }: { start: number; len: number; color: string; label: string; note: string }) => <div style={{ marginBottom: 14 }}>
    <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5, marginBottom: 5 }}><b>{label}</b><span className="c-mut">{note}</span></div>
    <div style={{ position: "relative", height: 22, background: "rgba(120,150,255,.08)", borderRadius: 8 }}>
      <div style={{ position: "absolute", left: `${(start / (SLA + 10)) * 100}%`, width: `${(len / (SLA + 10)) * 100}%`, height: "100%", borderRadius: 8, background: `linear-gradient(90deg,${color}cc,${color}55)`, boxShadow: `0 0 16px ${color}55`, transition: "all .4s" }} /></div></div>;
  return <Panel glow title="Two clocks, one kit · drag the customs delay" right={<Ev k="BUILT" />}>
    <div><label>Kit transit time (contract → carrier delivery): <b className="c-amber">{d} days</b></label><input type="range" min={0} max={10} value={d} onChange={(e) => setD(+e.target.value)} /></div>
    <div style={{ marginTop: 16 }}>
      <Bar start={0} len={SLA} color="#ff5577" label="Legacy: clock starts at contract signature" note={`merchant has ${Math.max(SLA - d, 0)} days after the kit arrives (${Math.round((d / SLA) * 100)}% already burned)`} />
      <Bar start={d} len={SLA} color="#3dffa2" label="Policy SCF-2.4: clock starts at carrier POD" note={`full ${SLA} days to activate`} />
      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 10.5 }} className="c-mut"><span>day 0 · contract</span><span>day {d} · POD</span><span>day {SLA + 10}</span></div></div>
    <div className="callout info" style={{ marginTop: 14 }}>On the real extract the average kit takes <b>{avg} days</b>; customs holds of 6+ days (inbox, 28 Aug) burn 20%+ of the window and the merchant signs with a fintech instead — the MDR stream is lost before onboarding can start.</div></Panel>;
}

const STATE: Record<string, Tone> = { MET: "green", IN_SLA: "cyan", AWAITING_POD: "mut", SLA_BREACH: "red", SLA_BREACH_OPEN: "red" };
export default function Merchant() {
  const m = useApi<J>("/api/merchant"); const [sel, setSel] = useState<string | null>(null); const [res, setRes] = useState<J>(null); const tl = useApi<J>(sel ? `/api/merchant/${sel}` : null);
  if (m.err) return <Page title="Merchant Onboarding" sub="" health={false}><ApiError e={m.err} /></Page>;
  if (!m.data) return <Page title="Merchant Onboarding" sub="Loading…"><Loading n={3} /></Page>;
  const c = m.data.clock;
  const activate = async (days: number) => { if (!sel) return; const a = m.data.alerts.find((x: J) => x.merchant_id === sel);
    const at = new Date(new Date(a.carrier_pod_at).getTime() + days * 864e5);
    try { setRes(await post("/api/merchant/transaction", { merchant_id: sel, txn_id: `DEMO-${sel}-${days}-${Date.now()}`, at: at.toISOString(), amount: 25 })); }
    catch (e) { setRes({ error: String(e) }); } m.reload(); tl.reload(); };
  const k = m.data.kpis, fn = k.funnel;
  const KIND: Record<string, [Tone, string]> = { KIT_STUCK: ["amber", "Terminal not delivered yet"], CUSTOMS_HOLD: ["red", "Held in customs"], SLA_AT_RISK: ["amber", "Activation due soon"], SLA_BREACH_OPEN: ["red", "Activation overdue"] };
  const EV: Record<string, string> = { CONTRACT_SIGNED: "Contract signed", MID_GENERATED: "Merchant ID issued", DISPATCHED: "Terminal dispatched", IN_TRANSIT: "In transit", CUSTOMS_HOLD: "Held in customs", CUSTOMS_RELEASED: "Released from customs", DELIVERED_POD: "Delivered (proof received)", EXCEPTION: "Shipment problem", FIRST_TRANSACTION: "First successful transaction", CANCELLED: "Cancelled" };
  return <Page title="Merchant Onboarding" sub={<>The {m.data.policy.sla_days}-day activation SLA now starts when the carrier proves delivery of the POS kit. Kits at risk are flagged while they are still in transit, not after the merchant has gone.</>}>
    <Flow problem="Merchant Acquiring organic revenue −1.4%; kits stuck in LATAM / Pacific Asia customs" cause={`The ERP starts the ${m.data.policy.sla_days}-day clock at contract signature, so transit time silently consumes the SLA`} fix="Event-driven POD clock, SLA state machine, transit-risk alerts" />
    <div className="grid g4" style={{ marginBottom: 16 }}>
      <Panel className="kpi"><div className="v c-cyan">{num(c.kits)}</div><div className="l">real POS Hardware Kit orders from the ERP extract</div><div className="row"><Ev k="VERIFIED" /></div></Panel>
      <Panel className="kpi"><div className="v c-amber">{c.avg_transit_days}d</div><div className="l">average contract → delivery, {c.avg_pct_of_sla_burned_before_delivery}% of the {m.data.policy.sla_days}-day window</div></Panel>
      <Panel className="kpi"><div className="v c-red">{num(c.transit_alerts)}</div><div className="l">kits in transit ≥ {m.data.policy.alert_transit_days} days — proactive alerts</div><div className="row"><Ev k="ASSUMPTION" note={`${m.data.policy.alert_transit_days}-day alert threshold`} /></div></Panel>
      <Panel className="kpi"><div className="v c-violet" style={{ fontSize: 22 }}>{c.activation_feed === "LIVE" ? "Live" : "Awaiting"}</div><div className="l">activation event feed ({c.activations_loaded} loaded). Without it, breaches cannot be counted.</div><div className="row"><Ev k="AWAITING" /></div></Panel></div>
    <div className="grid g2"><Clock SLA={m.data.policy.sla_days} avg={c.avg_transit_days} />
      <Panel title="Transit time distribution · every real kit" right={<Ev k="VERIFIED" />}><Histogram data={c.transit_distribution.map((x: J) => ({ x: `${x.days}d`, y: x.kits }))} hi={(x) => parseInt(x) >= m.data.policy.alert_transit_days} label={`Red = ≥ ${m.data.policy.alert_transit_days} days in transit (alert threshold)`} /></Panel></div>
    <div className="grid g2" style={{ marginTop: 16 }}>
      <Panel title="Needs action today" right={<Badge t={m.data.attention.length ? "amber" : "green"}>{m.data.attention.length} merchants</Badge>}>
        <div className="sub">Terminals that are stuck, held in customs, or close to missing the activation deadline. Merchants onboarded before event tracking began are not listed, because their activation cannot be verified.</div>
        <div className="scroll" style={{ maxHeight: 220 }}><table><tbody>{m.data.attention.map((a: J, i: number) => <tr key={i} onClick={() => { setSel(a.merchant_id); setRes(null); }} style={{ cursor: "pointer" }}><td><Badge t={(KIND[a.kind] ?? ["mut", a.kind])[0]}>{(KIND[a.kind] ?? ["mut", a.kind])[1]}</Badge></td><td className="mono">{a.merchant_id}</td><td className="sub">{a.detail}</td></tr>)}
          {m.data.attention.length === 0 && <tr><td className="sub">Nothing needs action.</td></tr>}</tbody></table></div></Panel>
      <Panel title="From contract to first transaction">
        <table><tbody>{[["Contracts signed", fn.contracts], ["Merchant ID issued", fn.mid_generated], ["Terminal dispatched", fn.dispatched], ["Delivered, proof received", fn.delivered], ["Activated (first transaction)", fn.activated], ["Cancelled", fn.cancelled]].map(([l, v]: any) => <tr key={l}><td>{l}</td><td className="num"><b>{num(v)}</b></td></tr>)}</tbody></table>
        <div className="sub" style={{ marginTop: 8 }}>{k.time_to_first_transaction.activated ? <>Median time from delivery to first transaction: <b>{k.time_to_first_transaction.median_hours_from_delivery} hours</b> across {num(k.time_to_first_transaction.activated)} merchants.</> : "No first transactions recorded yet, so time to activation can't be measured."} {k.mdr.status === "AWAITING_MERCHANT_MDR_RATES" && "Revenue per merchant (MDR) is waiting for the rate data from Acquiring."}</div></Panel></div>
    <div className="grid g21" style={{ marginTop: 16 }}>
      <Panel title="Transit-risk alert queue" right={<Badge t="mut">top 20 by transit time</Badge>}>
        <div className="scroll"><table><thead><tr><th /><th>Merchant</th><th>Signed</th><th>Delivered</th><th>Detail</th></tr></thead><tbody>{m.data.alerts.map((a: J) => <tr key={a.merchant_id} onClick={() => { setSel(a.merchant_id); setRes(null); }} style={{ cursor: "pointer", background: sel === a.merchant_id ? "rgba(77,227,255,.08)" : undefined }}>
          <td><input type="radio" readOnly checked={sel === a.merchant_id} style={{ width: 14 }} /></td><td className="mono">{a.merchant_id}</td><td className="mono">{String(a.contract_signed_at).slice(0, 10)}</td><td className="mono">{String(a.carrier_pod_at).slice(0, 10)}</td><td>{a.detail}</td></tr>)}</tbody></table></div></Panel>
      <Panel title="Try it on a kit · writes to the demo database" right={<Ev k="BUILT" />}>
        <div className="sub">Select a merchant, then record its first transaction. Activation is proven by a real transaction, and the clock starts at proof of delivery. In production these events arrive from the carrier and the acquiring platform.</div>
        <div className="chip-row" style={{ margin: "12px 0" }}><button className="btn sm green" disabled={!sel} onClick={() => activate(Math.round(m.data.policy.sla_days * 0.4))}>First transaction {Math.round(m.data.policy.sla_days * 0.4)} days after delivery</button><button className="btn sm red" disabled={!sel} onClick={() => activate(m.data.policy.sla_days + 6)}>First transaction {m.data.policy.sla_days + 6} days after delivery</button></div>
        {res?.error && <div className="callout bad">{res.error}</div>}
        {res && !res.error && <div className="fade"><Badge t={STATE[res.sla_state] ?? "mut"}>{res.sla_state}</Badge><div className="sub" style={{ marginTop: 8 }}>{res.idempotent ? "Already recorded for this merchant." : res.activated_now ? "Activated by this transaction." : "Recorded."} The clock runs from delivery against the {m.data.policy.sla_days}-day policy window.</div></div>}
        {tl.data && <div style={{ marginTop: 12 }}><b>History of {sel}</b><table><tbody>{tl.data.timeline.map((e: J, i: number) => <tr key={i}><td className="mono c-mut">{String(e.at).slice(0, 16).replace("T", " ")}</td><td>{EV[e.event] ?? e.event}</td><td className="sub">{e.mid ?? e.proof_ref ?? e.reason ?? ""}</td></tr>)}</tbody></table></div>}
        <div className="rule" /><div className="ph"><h3>SLA states</h3></div><div className="chip-row">{m.data.states.map((s: J) => <Badge key={s.sla_state} t={STATE[s.sla_state] ?? "mut"}>{s.sla_state} · {num(s.n)}</Badge>)}</div></Panel></div>
  </Page>;
}
