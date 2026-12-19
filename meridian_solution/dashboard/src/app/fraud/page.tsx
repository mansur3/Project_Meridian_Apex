"use client";
import { useEffect, useRef, useState } from "react";
import { TryPayment, FraudCases } from "@/components/FraudFlow";
import { apiFetch, useApi, post, usd, pct, num, J } from "@/lib/api";
import { Page, Panel, Badge, Ev, Loading, ApiError, Tone } from "@/components/ui";
import { Waterfall, HBars } from "@/components/charts";

const PRESETS: Record<string, J> = {
  "Everyday ATM withdrawal": { amount: 85, avg_30d: 80, declines: 0, chargebacks: 0, hour: 14, dow: 2, channel: "ATM", browser: null },
  "Card-not-present spike": { amount: 780, avg_30d: 120, declines: 2, chargebacks: 0, hour: 2, dow: 5, channel: "Online", browser: "Chrome" },
  "Mule-ring pattern": { amount: 1500, avg_30d: 150, declines: 4, chargebacks: 2, hour: 3, dow: 6, channel: "Online", browser: "Chrome" },
  "Borderline (2.4× baseline)": { amount: 240, avg_30d: 100, declines: 0, chargebacks: 0, hour: 20, dow: 4, channel: "In-Store", browser: null },
};
const RING: Record<string, string> = { ALLOW: "ring-allow", REVIEW: "ring-review", BLOCK: "ring-block" };

function Scorer() {
  const o = useApi<J>("/api/fraud/options");
  const [t, setT] = useState<J>({ ...PRESETS["Card-not-present spike"], merchant_category: "Electronics" }); const [r, setR] = useState<J>(null); const [scan, setScan] = useState(false); const seq = useRef(0);
  useEffect(() => { const my = ++seq.current; setScan(true); const h = setTimeout(async () => { const res = await post("/api/fraud/score", t); if (my === seq.current) { setR(res); setTimeout(() => setScan(false), 350); } }, 120); return () => clearTimeout(h); }, [t]);
  const set = (k: string, v: J) => setT({ ...t, [k]: v });
  const slider = (k: string, lbl: string, min: number, max: number, step = 1) => <div><label>{lbl}: <b className="c-cyan">{t[k]}</b></label><input type="range" min={min} max={max} step={step} value={t[k]} onChange={(e) => set(k, +e.target.value)} /></div>;
  return <Panel glow title="Real-time scorer · every decision explained" right={<Ev k="BUILT" />}>
    <div className="chip-row" style={{ marginBottom: 14 }}>{Object.keys(PRESETS).map((k) => <button key={k} className="btn sm ghost" onClick={() => setT({ ...t, ...PRESETS[k] })}>{k}</button>)}</div>
    <div className="grid g2">
      <div style={{ display: "grid", gap: 12 }}>
        {slider("amount", "Transaction amount ($)", 5, 2000, 5)}{slider("avg_30d", "Customer 30-day average ($)", 20, 400, 5)}
        <div className="sub">Amount is <b className="c-amber">{(t.amount / t.avg_30d).toFixed(1)}×</b> the customer's baseline</div>
        {slider("declines", "Declines, last 30 days", 0, 8)}{slider("chargebacks", "Prior chargebacks", 0, 5)}{slider("hour", "Hour of day", 0, 23)}
        <div className="form"><div><label>Channel</label><select value={t.channel} onChange={(e) => setT({ ...t, channel: e.target.value, browser: e.target.value === "Online" ? "Chrome" : null })}>{(o.data?.channel ?? []).map((c: string) => <option key={c}>{c}</option>)}</select></div>
          <div><label>Merchant category</label><select value={t.merchant_category} onChange={(e) => set("merchant_category", e.target.value)}>{(o.data?.merchant_category ?? []).map((c: string) => <option key={c}>{c}</option>)}</select></div></div>
        {t.channel !== "Online" && <div className="sub">Browser is <b>not applicable</b> for {t.channel} — a structural null, kept, never dropped.</div>}
      </div>
      <div style={{ position: "relative" }}>
        {scan && <div className="scan" />}
        {r && <><div style={{ display: "flex", gap: 20, alignItems: "center", flexWrap: "wrap" }}>
          <div className={`big-action ${RING[r.action]}`}><div style={{ textAlign: "center" }}>{r.action}<small>score {r.score.toFixed(3)}</small></div></div>
          <div style={{ display: "grid", gap: 6 }}><Badge t="cyan">model {r.model_ms.toFixed(1)} ms</Badge><Badge t="violet">SHAP {r.explain_ms.toFixed(1)} ms</Badge><Badge t="mut">threshold {r.threshold.toFixed(3)}</Badge><Badge t="mut">{r.model_version}</Badge></div></div>
          <div className="rule" /><div className="ph"><h3>Why (SHAP, log-odds)</h3></div><Waterfall rows={r.contributions} />
          <div className="rule" /><div className="ph"><h3>Reason codes issued</h3></div>
          {r.reasons.length ? r.reasons.map((x: J) => <div key={x.code} style={{ marginBottom: 6 }}><span className="mono c-violet">{x.code}</span> <span className="sub">{x.text}</span></div>) : <div className="sub">No reason codes: transaction allowed.</div>}</>}
      </div></div></Panel>;
}

function Bench() {
  const [b, setB] = useState<J>(null); const [busy, setBusy] = useState(false);
  const run = async () => { setBusy(true); setB(await (await apiFetch("/api/fraud/benchmark?n=300")).json()); setBusy(false); };
  return <Panel title="RFC-042 bake-off · measured, not claimed" right={<button className="btn sm" onClick={run} disabled={busy}>{busy ? "Running 300 calls…" : "Run live benchmark"}</button>}>
    <table><thead><tr><th>Architecture</th><th>Latency / call</th><th>Monthly cost @10M/day</th><th>SR 26-2 status</th></tr></thead><tbody>
      <tr><td>Frontier hosted LLM (zero-shot)</td><td className="mono">200–2,000 ms</td><td className="mono">$3k–$15k (up to $40k)</td><td><Badge t="red">Vetoed</Badge></td></tr>
      <tr><td>Tabular foundation model</td><td className="mono">4.3–173.6 s / batch</td><td className="mono">B200 GPU ~$5.98/h</td><td><Badge t="amber">Needs context rows</Badge></td></tr>
      <tr><td><b>LightGBM in-VPC (this build)</b></td><td className="mono c-green">{b ? `${b.p50_ms.toFixed(1)} ms p50 · ${b.p99_ms.toFixed(1)} ms p99` : "1–50 ms (source)"}</td><td className="mono">$30–$50</td><td><Badge t="green">Approved</Badge></td></tr></tbody></table>
    {b && <div className="sub" style={{ marginTop: 10 }}>Measured here: model {b.model_p50_ms.toFixed(1)} ms p50 + SHAP {b.explain_p50_ms.toFixed(1)} ms p50, single Python process, includes explanation. Source-reported figures for the other options; the cost column is not re-measured.</div>}</Panel>;
}

export default function Fraud() {
  const f = useApi<J>("/api/fraud");
  if (f.err) return <Page title="Fraud Operations" sub="" health={false}><ApiError e={f.err} /></Page>;
  if (!f.data) return <Page title="Fraud Operations" sub="Loading…"><Loading n={3} /></Page>;
  const m = f.data.metrics, rec = f.data.recovery;
  return <Page title="Fraud Operations" sub={<>Fraud is scored on <b>expected net savings</b> ({usd(f.data.review_cost_each)} per review, policy §3.1), never accuracy. Every ALLOW/REVIEW/BLOCK is explainable and reproducible for regulators.</>}>
    <div className="callout" style={{ marginBottom: 16 }}><b>Read the headline with care:</b> in this synthetic extract every fraud has amount ≥ {f.data.separation.fraud_min_ratio.toFixed(2)}× its 30-day average and no legitimate transaction exceeds {f.data.separation.legit_max_ratio.toFixed(2)}×, so any competent model separates them perfectly. The architecture, thresholds and explanations are proven; real-world accuracy is not. Validate on production data before claiming performance.</div>
    <div className="grid g2" style={{ marginBottom: 16 }}><TryPayment /><FraudCases /></div>
    <Scorer />
    <div className="grid g3" style={{ marginTop: 16 }}>
      <Panel title="The accuracy trap" right={<Ev k="VERIFIED" />}><HBars rows={[{ label: "“Predict all legit” accuracy", value: m.naive_accuracy_predict_all_legit * 100, tone: "#ff5577" }, { label: "Fraud caught by that model", value: 0, tone: "#ff5577" }, { label: "This model: recall", value: m.recall * 100, tone: "#3dffa2" }, { label: "This model: precision", value: m.precision * 100, tone: "#4de3ff" }]} max={100} fmt={(v) => v.toFixed(1) + "%"} />
        <div className="sub" style={{ marginTop: 10 }}>The data engineer's 98.0% prototype is indistinguishable from doing nothing.</div></Panel>
      <Panel title="Net savings (policy §3.1)" right={<Ev k={rec.status === "LIVE" ? "VERIFIED" : "AWAITING"} />}>
        <div className="kpi"><div className="v c-green">{usd(m.prevented_loss)}</div></div><div className="sub">fraud principal stopped on the held-out window</div><div className="kpi" style={{ marginTop: 8 }}><div className="v c-amber" style={{ fontSize: 22 }}>− {usd(m.review_cost)}</div></div><div className="sub">{num(m.flagged)} alerts × $18 review</div>
        <div className="callout info" style={{ marginTop: 10 }}>Policy defines savings on <b>recovered</b> principal. The chargeback/recovery feed is not in the pack ({rec.status.replace(/_/g, " ").toLowerCase()}), so this is gross of recovery.</div></Panel>
      <Panel title="Never drop the nulls" right={<Ev k="VERIFIED" />}><table><thead><tr><th>Channel</th><th className="num">Txns</th><th className="num">Fraud %</th><th className="num">Browser null</th></tr></thead><tbody>{f.data.by_channel.map((c: J) => <tr key={c.channel}><td>{c.channel}</td><td className="num">{num(c.n)}</td><td className="num">{c.rate_pct}%</td><td className="num mono">{c.browser_null_pct}%</td></tr>)}</tbody></table>
        <div className="sub" style={{ marginTop: 10 }}>Null iff not Online. The “drop 41,700 rows” advice would delete every ATM and in-store transaction ({num(f.data.by_channel.filter((c: J) => c.channel !== "Online").reduce((a: number, c: J) => a + c.n, 0))} rows, {pct(f.data.by_channel.filter((c: J) => c.channel !== "Online").reduce((a: number, c: J) => a + c.n, 0) / f.data.by_channel.reduce((a: number, c: J) => a + c.n, 0))}).</div></Panel>
    </div>
    <div className="grid g21" style={{ marginTop: 16 }}>
      <Panel title="Live alert queue · with SHAP reason codes" right={<Badge t="cyan">{m.actions.BLOCK ?? 0} block · {m.actions.REVIEW ?? 0} review</Badge>}>
        <div className="scroll"><table><thead><tr><th>Txn</th><th>Action</th><th className="num">Amount</th><th>Reasons</th></tr></thead><tbody>{f.data.alerts.map((a: J) => <tr key={a.transaction_id}>
          <td className="mono">{a.transaction_id}<div className="c-mut">{a.channel}</div></td><td><Badge t={(a.action === "BLOCK" ? "red" : "amber") as Tone}>{a.action}</Badge></td><td className="num mono">{usd(a.amount, 2)}</td>
          <td className="sub">{(a.reasons ?? []).map((r: J) => <div key={r.code}><span className="mono c-violet">{r.code}</span> {r.text}</div>)}</td></tr>)}</tbody></table></div></Panel>
      <Panel title="Reason-code mix" right={<Badge t={m.reason_code_deterministic ? "green" : "red"}>{m.reason_code_deterministic ? "Deterministic ✓" : "Non-deterministic ✗"}</Badge>}>
        <HBars rows={f.data.reason_mix.map((r: J) => ({ label: `${r.reason_code} · ${r.example.replace(/\$?\d[\d,]*(\.\d+)?x?/, "N").slice(0, 30)}`, value: r.n }))} fmt={(v) => String(v)} />
        <div className="sub" style={{ marginTop: 10 }}>Re-running the explainer on the same input yields identical codes — the SR 26-2 / ECOA reproducibility test.</div></Panel></div>
    <div style={{ marginTop: 16 }}><Bench /></div>
  </Page>;
}
