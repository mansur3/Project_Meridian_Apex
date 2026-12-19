"use client";
import { useEffect, useState } from "react";
import SubmitInvoice from "@/components/SubmitInvoice";
import { useApi, post, usd, money, pct, num, J } from "@/lib/api";
import { Page, Panel, Badge, Ev, Loading, ApiError, Tone } from "@/components/ui";
import { Donut, HBars } from "@/components/charts";
import Hitl from "@/components/Hitl";

const VERDICT: Record<string, [Tone, string]> = { ELIGIBLE: ["green", "ELIGIBLE · may proceed to funding"], BLOCK_DUPLICATE_COLLATERAL: ["red", "BLOCKED · collateral already claimed"], HOLD_EXTERNAL_DUPLICATE: ["amber", "HOLD · another lender holds this invoice"] };
const TIER: Record<string, Tone> = { LOW: "green", MEDIUM: "amber", HIGH: "red" };

function GateChecker() {
  const ex = useApi<J>("/api/scf/examples");
  const [f, setF] = useState({ vendor_id: "", customer_id: "", invoice_number: "", amount: 0 }); const [r, setR] = useState<J>(null); const [busy, setBusy] = useState(false);
  const load = (x: J) => { if (x) { setF({ vendor_id: x.vendor_id, customer_id: x.customer_id, invoice_number: x.invoice_number, amount: x.amount }); setR(null); } };
  useEffect(() => { if (ex.data?.duplicate) load(ex.data.duplicate); }, [ex.data]);
  const run = async () => { setBusy(true); setR(await post("/api/scf/gate-check", f)); setBusy(false); };
  return <Panel glow title="Collateral gate · try to fund an invoice" right={<Ev k="BUILT" />}>
    <div className="chip-row" style={{ marginBottom: 12 }}><button className="btn sm ghost" onClick={() => load(ex.data?.duplicate)}>A real double-pledge</button><button className="btn sm ghost" onClick={() => load(ex.data?.external)}>Cross-lender sandbox hit</button><button className="btn sm ghost" onClick={() => load(ex.data?.clean)}>A clean invoice</button></div>
    <div className="form"><div><label>Vendor</label><input value={f.vendor_id} onChange={(e) => setF({ ...f, vendor_id: e.target.value })} /></div><div><label>Customer</label><input value={f.customer_id} onChange={(e) => setF({ ...f, customer_id: e.target.value })} /></div>
      <div><label>Invoice number</label><input value={f.invoice_number} onChange={(e) => setF({ ...f, invoice_number: e.target.value })} /></div><div><label>Amount</label><input type="number" value={f.amount} onChange={(e) => setF({ ...f, amount: +e.target.value })} /></div></div>
    <div style={{ marginTop: 12 }}><button className="btn" onClick={run} disabled={busy}>{busy ? "Hashing…" : "Run SHA-256 gate"}</button></div>
    {r && <div className="fade" style={{ marginTop: 14 }}><Badge t={VERDICT[r.verdict][0]}>{VERDICT[r.verdict][1]}</Badge>
      <div className="mono c-mut" style={{ marginTop: 8, wordBreak: "break-all" }}>sha256 {r.fingerprint}</div>
      {r.internal_owner && <div className="callout bad" style={{ marginTop: 10 }}>Already claimed by {r.internal_owner.invoice_number} on order item {r.internal_owner.order_item_id} ({r.internal_owner.invoice_date}, {money(r.internal_owner.total_amount, r.internal_owner.currency)}). Adverse-action code <b>AA-01</b>.</div>}
      {r.external_hit && <div className="callout" style={{ marginTop: 10 }}>{r.external_hit.other_lender} ({r.external_hit.registry}) reports an advance of {usd(r.external_hit.other_amount)}. Routed to human review.</div>}</div>}
  </Panel>;
}

const MODES = ["First Class", "Second Class", "Same Day", "Standard Class"];
function Scorer({ late }: { late: J }) {
  const o = useApi<J>("/api/scf/options");
  const [f, setF] = useState<J>({ total_amount: 25000, terms_days: 45, days_ship_sched: 2, shipping_mode: "First Class", category_name: "", customer_segment: "", market: "", order_region: "", pay_type: "", order_channel: "" });
  const [r, setR] = useState<J>(null);
  useEffect(() => { if (o.data) setF((p: J) => ({ ...p, category_name: o.data.category_name.includes("POS Hardware Kit") ? "POS Hardware Kit" : o.data.category_name[0], customer_segment: o.data.customer_segment[0], market: o.data.market[0], order_region: o.data.order_region[0], pay_type: o.data.pay_type[0], order_channel: o.data.order_channel[0] })); }, [o.data]);
  const run = async () => setR(await post("/api/scf/score", f));
  useEffect(() => { if (f.market) run(); /* eslint-disable-next-line */ }, [f.shipping_mode, f.market, f.category_name, f.days_ship_sched]);
  const sel = (k: string, opts: string[]) => <div><label>{k.replace(/_/g, " ")}</label><select value={f[k]} onChange={(e) => setF({ ...f, [k]: e.target.value })}>{opts.map((x) => <option key={x}>{x}</option>)}</select></div>;
  if (!o.data) return <Panel title="Late-delivery scorer"><Loading n={1} /></Panel>;
  return <Panel glow title="Late-delivery scorer (SCF-2.2) · with adverse-action reasons" right={<Ev k="BUILT" />}>
    <div className="form">{sel("shipping_mode", o.data.shipping_mode)}{sel("category_name", o.data.category_name)}{sel("market", o.data.market)}
      <div><label>scheduled transit days: {f.days_ship_sched}</label><input type="range" min={0} max={6} value={f.days_ship_sched} onChange={(e) => setF({ ...f, days_ship_sched: +e.target.value })} /></div></div>
    {r && <div className="fade" style={{ marginTop: 14, display: "flex", gap: 18, alignItems: "flex-start", flexWrap: "wrap" }}>
      <div><Badge t={TIER[r.tier]}>{r.tier} risk</Badge><div className="kpi"><div className={`v c-${TIER[r.tier] === "red" ? "red" : TIER[r.tier] === "amber" ? "amber" : "green"}`}>{pct(r.late_probability, 0)}</div></div><div className="sub">P(late delivery) · {r.latency_ms.toFixed(1)} ms</div></div>
      <div style={{ flex: 1, minWidth: 220 }}>{r.reasons.length ? r.reasons.map((x: J) => <div key={x.code} style={{ marginBottom: 6 }}><span className="mono c-violet">{x.code}</span> <span className="sub">{x.text}</span></div>) : <div className="sub">No risk-raising factors above threshold.</div>}
        {r.policy_override && <div className="callout" style={{ marginTop: 8 }}>{r.policy_override}</div>}</div></div>}
    <div className="rule" /><div className="sub">Measured on {num(late.n_test)} held-out invoices: ROC-AUC <b>{late.roc_auc.toFixed(2)}</b>. Policy overrides needed: <b>{late.policy_overrides}</b> — the model already refuses to rate expedited tiers LOW.</div>
  </Panel>;
}

function Extract({ ex }: { ex: J }) {
  const base = ex?.clean ?? { vendor_id: "VEND-0001", customer_id: "CUST-00001", invoice_number: "INV-000000001", amount: 1000 };
  const a = Number(base.amount); const us = a.toLocaleString("en-US", { minimumFractionDigits: 2 });
  const S: Record<string, string> = {
    "Clean PDF text": `INVOICE ${base.invoice_number}\nVendor: ${base.vendor_id}\nBill to: ${base.customer_id}\nTotal: ${us} USD`,
    "European format": `INVOICE ${base.invoice_number}\nVendor: ${base.vendor_id}\nBill to: ${base.customer_id}\nTotal: ${us.replace(/,/g, "X").replace(".", ",").replace(/X/g, ".")} USD`,
    "Tampered amount": `INVOICE ${base.invoice_number}\nVendor: ${base.vendor_id}\nBill to: ${base.customer_id}\nTotal: ${(a + 1500).toLocaleString("en-US", { minimumFractionDigits: 2 })} USD`,
    "OCR noise": `INVOICE ${base.invoice_number}\nVendor: ${base.vendor_id}\nBill to: ${base.customer_id}\nTotal: ${us.replace(/\d/, "O")} USD`,
  };
  const [t, setT] = useState(""); const [r, setR] = useState<J>(null);
  useEffect(() => { setT(S["Clean PDF text"]); /* eslint-disable-next-line */ }, [ex]);
  const run = async (enq: boolean) => setR(await post("/api/extract", { text: t, enqueue: enq }));
  return <Panel glow title="Bounded extraction → deterministic routing (generative AI never decides credit)" right={<Ev k="STANDIN" note="Rule-based extractor; a perimeter VLM must pass the same golden harness" />}>
    <div className="chip-row" style={{ marginBottom: 10 }}>{Object.keys(S).map((k) => <button key={k} className="btn sm ghost" onClick={() => { setT(S[k]); setR(null); }}>{k}</button>)}</div>
    <textarea value={t} onChange={(e) => setT(e.target.value)} />
    <div className="chip-row" style={{ margin: "10px 0" }}><button className="btn" onClick={() => run(false)}>Extract & route</button><button className="btn ghost" onClick={() => run(true)}>…and queue exception</button></div>
    {r && <div className="fade"><Badge t={r.decision === "HITL" ? "amber" : "green"}>{r.decision === "HITL" ? "→ Human review" : "→ Auto-pass to collateral gate"}</Badge> {r.reasons.map((x: string) => <Badge key={x} t="red">{x}</Badge>)}
      <table style={{ marginTop: 10 }}><tbody>{Object.entries(r.fields).map(([k, v]) => <tr key={k}><td className="c-mut">{k}</td><td className="mono">{String(v)}</td><td className="num mono c-mut">{(r.confidence[k] ?? 0).toFixed(2)}</td></tr>)}</tbody></table>
      {r.fingerprint && <div className="mono c-mut" style={{ wordBreak: "break-all", marginTop: 6 }}>fingerprint {r.fingerprint}</div>}</div>}
  </Panel>;
}

export default function SCF() {
  const s = useApi<J>("/api/scf"); const g = useApi<J>("/api/extract/golden"); const ex = useApi<J>("/api/scf/examples");
  if (s.err) return <Page title="SCF Underwriting" sub="" health={false}><ApiError e={s.err} /></Page>;
  if (!s.data) return <Page title="SCF Underwriting" sub="Loading…"><Loading n={3} /></Page>;
  const d = s.data, k = d.kpi, late = d.late;
  const gate: Record<string, number> = Object.fromEntries(d.gate.map((x: J) => [x.decision, x.n]));
  const modes = Object.entries(late.late_rate_by_shipping_mode).map(([m, v]: [string, J]) => ({ label: m, value: v.late_rate * 100, sub: `${num(v.n)} orders`, tone: (m === "First Class" || m === "Second Class") ? "#ff5577" : "#4de3ff" }));
  return <Page title="SCF Underwriting" sub={<>Every advance passes a database-enforced collateral gate before wire release. Settlement is measured from ledger status, and late-delivery risk is scored with reasons that survive an audit.</>}>
    <div style={{ marginBottom: 16 }}><SubmitInvoice ex={ex} /></div>
    <div className="grid g3">
      <Panel title="Funding gate outcome" right={<Ev k="VERIFIED" />}><Donut size={140} center={num(k.invoices)} parts={[{ label: "Eligible", value: gate.ELIGIBLE, color: "#3dffa2" }, { label: "Blocked · duplicate collateral", value: gate.BLOCK_DUPLICATE_COLLATERAL, color: "#ff5577" }, { label: "Blocked · cancelled", value: gate.BLOCK_CANCELLED, color: "#8e9bc4" }]} />
        <div className="sub" style={{ marginTop: 10 }}>Each blocked duplicate re-uses an existing invoice on a <b>different order item</b> ({k.dups_on_different_order_item} of {gate.BLOCK_DUPLICATE_COLLATERAL}).</div></Panel>
      <Panel title="Settlement truth (SCF-2.3)" right={<Ev k="VERIFIED" />}>
        <HBars rows={[{ label: "BI logic: payment_date IS NOT NULL", value: k.naive_dashboard_paid_pct, tone: "#ff5577" }, { label: "Ledger truth: status = Paid", value: k.paid_status_pct, tone: "#3dffa2" }]} max={100} fmt={(v) => v.toFixed(1) + "%"} />
        <div className="sub" style={{ marginTop: 10 }}><b>{num(k.unpaid_with_payment_date)}</b> unpaid invoices carry a date because the ERP pre-fills the scheduled due date. The 92.1% shown in the BI portal cannot be reproduced from the supplied CSV.</div></Panel>
      <Panel title="True on-time rate & DSO" right={<Ev k="AWAITING" />}>
        <div className="kpi"><div className="v c-violet" style={{ fontSize: 26 }}>Treasury feed needed</div></div>
        <div className="sub" style={{ marginTop: 8 }}>Ingest contract live: <span className="mono">ctrl.cash_receipt(invoice_number, vendor_id, cash_received_date, amount_received)</span>. Indicative only until then: {k.dso_days_simple}d invoice-to-paid; {k.paid_after_due_pct}% of Paid invoices post-date their due date.</div></Panel>
    </div>

    <div className="grid g2" style={{ marginTop: 16 }}><GateChecker />
      <Panel title="Blocked double-pledge principal by currency" right={<Badge t="mut">not FX-summed</Badge>}>
        <table><thead><tr><th>Currency</th><th className="num">Invoices</th><th className="num">Amount</th><th className="num">Overdue</th></tr></thead><tbody>{d.exposure.map((x: J) => <tr key={x.currency}><td>{x.currency}</td><td className="num">{x.blocked_invoices}</td><td className="num mono">{money(x.blocked_amount, x.currency)}</td><td className="num mono c-red">{money(x.blocked_overdue_amount ?? 0, x.currency)}</td></tr>)}</tbody></table>
        <div className="rule" /><div className="sub"><b>Adverse-action sample (AA-01)</b></div>
        <div className="scroll" style={{ maxHeight: 190 }}><table><tbody>{d.adverse_action.map((x: J) => <tr key={x.invoice_number + x.amount}><td className="mono">{x.invoice_number}</td><td>{x.vendor_id}</td><td className="num mono">{money(x.amount, x.currency)}</td></tr>)}</tbody></table></div>
        <div className="callout info" style={{ marginTop: 10 }}>These prove <b>key re-use</b>, not confirmed cross-lender fraud. Cross-lender checks: {d.registry.hits} sandbox hits out of {num(d.registry.checked)} invoices — <Badge t="amber">sandbox registry</Badge></div></Panel></div>

    <div className="grid g2" style={{ marginTop: 16 }}>
      <Panel title="Courier tier vs late-delivery risk (SCF-2.2 bypass)" right={<Ev k="VERIFIED" />}><HBars rows={modes} max={100} fmt={(v) => v.toFixed(1) + "%"} />
        <div className="callout bad" style={{ marginTop: 12 }}>Policy audit: First/Second Class orders were auto-marked <b>low risk</b>. In the data they are the <b>worst</b> late-delivery tiers ({(s.data?.late_by_mode ?? []).filter((x: J) => x.shipping_mode.includes("Class") && x.shipping_mode !== "Standard Class").map((x: J) => `${x.shipping_mode} ${x.late_pct}%`).join(", ")} late vs {(s.data?.late_by_mode ?? []).find((x: J) => x.shipping_mode === "Standard Class")?.late_pct}% Standard). The scorer now treats expedited tiers as a risk signal and can never output LOW for them.</div></Panel>
      <Scorer late={late} /></div>

    <div className="grid g2" style={{ marginTop: 16 }}><Extract ex={ex.data} />
      <Panel title={`Golden evaluation harness (${g.data?.cases ?? "…"} cases)`} right={g.data && <Badge t={g.data.gate === "PASS" ? "green" : "red"}>Gate {g.data.gate}</Badge>}>
        {g.data ? <><div className="grid g3"><div><div className="kpi"><div className="v c-green">{g.data.auto_pass}</div></div><div className="sub">auto-passed</div></div><div><div className="kpi"><div className="v c-amber">{g.data.to_hitl}</div></div><div className="sub">sent to humans</div></div><div><div className="kpi"><div className="v c-red">{g.data.wrong_auto_accepts}</div></div><div className="sub">wrong auto-accepts</div></div></div>
          <table style={{ marginTop: 12 }}><thead><tr><th>Document type</th><th className="num">Cases</th><th className="num">Auto</th><th className="num">Human</th></tr></thead><tbody>{Object.entries(g.data.per_kind).map(([k, v]: [string, J]) => <tr key={k}><td>{k.replace("_", " ")}</td><td className="num">{v.n}</td><td className="num">{v.auto}</td><td className="num">{v.hitl}</td></tr>)}</tbody></table>
          <div className="sub" style={{ marginTop: 10 }}>{g.data.note} The extractor is conservative by design: ambiguous formats go to a person rather than risk a wrong auto-accept.</div></> : <Loading n={1} />}</Panel></div>
    <div style={{ marginTop: 16 }}><Hitl /></div>
  </Page>;
}
