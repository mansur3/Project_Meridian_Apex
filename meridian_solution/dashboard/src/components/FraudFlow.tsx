"use client";
import { useState } from "react";
import { friendly, useApi, post, usd, pct, num, J } from "@/lib/api";
import { Badge, Panel, Tone } from "@/components/ui";

const ACTION: Record<string, [Tone, string, string]> = {
  APPROVE: ["green", "Approved", "Low risk. The payment goes through."],
  STEP_UP: ["amber", "Ask for extra proof", "Medium risk. The customer is asked to confirm, and a case is opened for fraud operations."],
  HOLD: ["red", "Held for review", "High risk. The payment is held and fraud operations are alerted."],
  REJECTED: ["mut", "Not scored", "The event was not valid, so nothing was decided."],
};
const STEP: Record<string, string> = { VALIDATE: "Payment details are valid", TIMESTAMP: "Time of payment is valid", CHANNEL_FEATURES: "Channel handled correctly", SCORE: "Risk estimated", POLICY: "Policy applied", CASE: "Case opened for a person", DECISION: "Decision recorded" };
const ICON: Record<string, [string, string]> = { PASS: ["✓", "c-green"], QUEUED: ["!", "c-amber"], FAIL: ["✕", "c-red"] };
const detail = (t: J) => { const d = t.detail ?? {};
  if (t.step === "CHANNEL_FEATURES") return d.browser;
  if (t.step === "SCORE") return `${pct(d.probability, 1)} estimated chance of fraud (${d.band.toLowerCase()} band, ${d.latency_ms} ms)`;
  if (t.step === "POLICY") return d.rule;
  if (t.step === "CASE") return `case #${d.case_id}, ${d.priority.toLowerCase()} priority`;
  if (t.step === "VALIDATE" && t.outcome === "FAIL") return `check: ${d.invalid.join(", ")}`;
  if (t.step === "TIMESTAMP") return d.note ?? "";
  return ""; };

export function TryPayment() {
  const ex = useApi<J>("/api/fraud/examples");
  const [r, setR] = useState<J>(null); const [truth, setTruth] = useState<J>(null); const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  const e = ex.data;
  const run = async (x: J) => { setBusy(true); setErr(""); setTruth(x);
    try { setR(await post("/api/fraud/authorize", { amount: x.amount, avg_30d: x.avg_30d, declines: x.declines, chargebacks: x.chargebacks, hour: x.hour, dow: x.dow, merchant_category: x.merchant_category, channel: x.channel, browser: x.browser, dry_run: true })); }
    catch (z) { setErr(String(z)); } setBusy(false); };
  const sc = !e ? [] : [["Everyday purchase", e.everyday], ["Fraud, online", e.caught_online], ["Fraud, in store or ATM", e.caught_offline], ["Looks risky but is genuine", e.false_alarm]].filter(([, v]) => v);
  const a = r && (ACTION[r.action] ?? ACTION.REJECTED);
  return <Panel title="Try a card payment" right={<Badge t="mut">Test only: nothing is saved</Badge>}>
    <div className="sub">These are real transactions from the data. Pick one to see how the bank would decide at the moment of payment.</div>
    <div className="chip-row" style={{ margin: "10px 0" }}>{sc.map(([t, v]: any) => <button key={t} className="btn sm ghost" disabled={busy} onClick={() => run(v)}>{t}</button>)}</div>
    {err && <div className="callout bad">{err}</div>}
    {r && <>
      <div className={`callout ${a[0] === "green" ? "info" : "bad"}`} style={{ margin: "10px 0" }}><b>{a[1]}.</b> {a[2]} {truth && <span className="c-mut"> In reality this payment was <b>{truth.is_fraud ? "fraud" : "genuine"}</b> ({usd(truth.amount, 2)}, {truth.channel}).</span>}</div>
      <table><tbody>{r.trace.filter((t: J) => t.step !== "RECEIVED").map((t: J, i: number) => { const ic = ICON[t.outcome] ?? ["✓", "c-green"]; return <tr key={i}><td style={{ width: 28 }} className={ic[1]}><b>{ic[0]}</b></td><td>{STEP[t.step] ?? t.step}</td><td className="c-mut">{detail(t)}</td></tr>; })}</tbody></table>
      {r.reasons?.length > 0 && <div style={{ marginTop: 10 }}><b>Why:</b>{r.reasons.map((x: J) => <div key={x.code} className="sub"><span className="mono c-cyan">{x.code}</span> {x.text}</div>)}</div>}
    </>}
  </Panel>;
}

export function FraudCases() {
  const q = useApi<J[]>("/api/hitl?kind=FRAUD_REVIEW"); const eco = useApi<J>("/api/fraud/economics"); const [busy, setBusy] = useState(""); const [msg, setMsg] = useState("");
  const act = async (ref: string, outcome: string) => { setBusy(ref); setMsg(""); try { await post("/api/fraud/outcome", { transaction_id: ref, outcome }); } catch (e) { setMsg(friendly(e)); } finally { setBusy(""); q.reload(); eco.reload(); } };
  const rows = q.data ?? []; const l = eco.data?.live;
  return <Panel title="Fraud cases waiting for a person" right={<Badge t="cyan">{rows.length} open</Badge>}>
    {msg && <div className="callout bad" style={{ marginBottom: 10 }}>{msg}</div>}
    {l && <div className="grid g4" style={{ marginBottom: 14 }}>
      <div><div className="kpi"><div className="v" style={{ fontSize: 22 }}>{num(l.alerts)}</div></div><div className="sub">alerts raised</div></div>
      <div><div className="kpi"><div className="v c-green" style={{ fontSize: 22 }}>{num(l.true_alerts)}</div></div><div className="sub">confirmed fraud stopped ({usd(l.prevented_loss)})</div></div>
      <div><div className="kpi"><div className="v c-amber" style={{ fontSize: 22 }}>{num(l.false_alarms)}</div></div><div className="sub">false alarms (customers we inconvenienced)</div></div>
      <div><div className="kpi"><div className="v c-red" style={{ fontSize: 22 }}>{num(l.missed_fraud)}</div></div><div className="sub">fraud we approved by mistake ({usd(l.missed_loss)})</div></div></div>}
    {l && <div className="sub" style={{ marginBottom: 10 }}>Money actually recovered: <b>{usd(l.recovered)}</b>. Review cost: <b>{usd(l.review_cost)}</b> ({num(l.alerts)} alerts × {usd(l.review_cost_each)}). <b>Net savings: {usd(l.net_savings)}</b>. Savings only count money recovered, not the amount flagged.</div>}
    <div className="scroll" style={{ maxHeight: 360 }}><table><thead><tr><th>Payment</th><th>Why it was flagged</th><th /></tr></thead><tbody>
      {rows.map((r) => { const e = r.evidence; return <tr key={r.case_id}>
        <td><b>{usd(e.amount, 2)}</b> · {e.channel}<div className="mono c-mut">{r.ref}</div><Badge t={r.priority === "HIGH" ? "red" : "amber"}>{e.action === "HOLD" ? "Held" : "Extra proof asked"}</Badge></td>
        <td className="sub">{pct(e.probability, 0)} estimated chance of fraud{(e.reasons ?? []).map((x: J) => <div key={x.code}><span className="mono c-cyan">{x.code}</span> {x.text}</div>)}</td>
        <td style={{ whiteSpace: "nowrap" }}><button className="btn sm red" disabled={busy === r.ref} onClick={() => act(r.ref, "CONFIRMED_FRAUD")}>Confirm fraud</button> <button className="btn sm green" disabled={busy === r.ref} onClick={() => act(r.ref, "FALSE_POSITIVE")}>Not fraud</button></td></tr>; })}
      {rows.length === 0 && <tr><td colSpan={3} className="sub">No open cases. Payments decided through the live API appear here.</td></tr>}</tbody></table></div></Panel>;
}
