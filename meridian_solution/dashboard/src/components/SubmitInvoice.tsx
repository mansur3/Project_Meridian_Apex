"use client";
import { useState } from "react";
import { post, usd, J } from "@/lib/api";
import { Badge, Panel, Tone } from "@/components/ui";

const OUTCOME: Record<string, [Tone, string, string]> = {
  APPROVED_FOR_FUNDING: ["green", "Approved to fund", "Collateral is reserved and every control passed."],
  BLOCKED_DUPLICATE_COLLATERAL: ["red", "Blocked: already used as collateral", "This invoice matches one that was already claimed. An underwriter has the evidence."],
  HOLD_EXTERNAL_DUPLICATE: ["amber", "On hold: another lender may have funded it", "Needs an underwriter decision."],
  HOLD_UNDERWRITER: ["amber", "Waiting for underwriter approval", "Policy requires a person to approve."],
  EXCEPTION_QUEUE: ["amber", "Sent to a person to correct", "The document could not be read with enough confidence. Nothing was funded."],
  REJECTED_LINKAGE: ["red", "Rejected: no matching order", "The invoice does not match an open order item."],
  BLOCKED_CANCELLED: ["red", "Blocked: invoice cancelled", "Cancelled invoices never fund."],
};
const STEP: Record<string, string> = {
  RECEIVED: "Invoice received", EXTRACT: "Read the document", VALIDATE: "Required fields present", FINGERPRINT: "Unique fingerprint created", COLLATERAL_CHECK: "Not already used as collateral",
  LINKAGE: "Matches an order", RESERVE: "Collateral reserved", EXTERNAL_REGISTRY: "Not funded by another lender", PAYMENT_TRUTH: "Payment status checked against cash received",
  RISK_MODEL: "Late-delivery risk estimate", POLICY: "Policy check", DECISION: "Decision recorded",
};
const ICON: Record<string, [string, string]> = { PASS: ["✓", "c-green"], INFO: ["•", "c-mut"], ADVISORY: ["i", "c-cyan"], INPUT: ["i", "c-cyan"], WARN: ["!", "c-amber"], HOLD: ["!", "c-amber"], FAIL: ["✕", "c-red"], BLOCK: ["✕", "c-red"] };

function why(t: J): string {
  const d = t.detail ?? {};
  if (t.step === "VALIDATE" && t.outcome === "FAIL") return [d.missing?.length && `missing ${d.missing.join(", ")}`, d.invalid?.length && `invalid ${d.invalid.join(", ")}`].filter(Boolean).join("; ");
  if (t.step === "EXTRACT" && t.outcome === "FAIL") return `not confident about ${d.low_confidence.join(", ")}`;
  if (t.step === "COLLATERAL_CHECK" && t.outcome === "BLOCK") return `same invoice already financed on order item ${d.original_order_item_id}`;
  if (t.step === "LINKAGE" && t.outcome === "FAIL") return String(d.reason).replaceAll("_", " ").toLowerCase();
  if (t.step === "PAYMENT_TRUTH" && d.note) return d.note;
  if (t.step === "RISK_MODEL") return `${d.tier} risk (${Math.round(d.late_probability * 100)}% chance of late delivery). ${d.note ?? ""}`;
  if (t.step === "EXTERNAL_REGISTRY" && t.outcome === "HOLD") return `${d.other_lender} reports ${usd(d.other_amount)}`;
  return "";
}

export default function SubmitInvoice({ ex }: { ex: J }) {
  const [r, setR] = useState<J>(null); const [busy, setBusy] = useState(false); const [err, setErr] = useState("");
  const e = ex?.data;
  const run = async (body: J) => { setBusy(true); setErr(""); try { setR(await post("/api/scf/submit", { dry_run: true, ...body })); } catch (x) { setErr(String(x)); } setBusy(false); };
  const rnd = () => "INV-" + String(Math.floor(Math.random() * 1e9)).padStart(9, "0");
  const scen = !e ? [] : [
    { t: "New invoice, all good", f: () => run({ fields: { ...e.clean, amount: e.clean.amount, invoice_number: rnd() }, simulate_new_order_like: e.clean.order_item_id }) },
    { t: "Same invoice sent again", f: () => run({ fields: e.duplicate, order_item_id: e.duplicate.order_item_id }) },
    { t: "Blurry scan", f: () => run({ text: `Invoice ${rnd()} VEND-1001 CUST-10001 Total 1,2O0.5l USD`, order_item_id: e.clean.order_item_id }) },
    { t: "Missing supplier", f: () => run({ fields: { ...e.clean, vendor_id: "", invoice_number: rnd() }, order_item_id: e.clean.order_item_id }) },
    { t: "Marked Paid, no cash received", f: () => run({ fields: { ...e.clean, invoice_number: rnd() }, payment_status: "Paid", simulate_new_order_like: e.clean.order_item_id }) },
  ];
  const o = r && (OUTCOME[r.outcome] ?? ["mut", r.outcome, ""]);
  return <Panel title="Try an invoice before it is funded" right={<Badge t="mut">Test only: nothing is saved</Badge>}>
    <div className="sub">Choose a situation. You will see each check in the order the bank runs it, and the decision.</div>
    <div className="chip-row" style={{ margin: "10px 0" }}>{scen.map((s) => <button key={s.t} className="btn sm ghost" disabled={busy} onClick={s.f}>{s.t}</button>)}</div>
    {err && <div className="callout bad">{err}</div>}
    {r && <>
      <div className={`callout ${o[0] === "green" ? "info" : "bad"}`} style={{ margin: "10px 0" }}><b>{o[1]}.</b> {o[2]}</div>
      <table><tbody>{r.trace.filter((t: J) => t.step !== "DECISION").map((t: J, i: number) => { const ic = ICON[t.outcome] ?? ["•", "c-mut"]; return <tr key={i}>
        <td style={{ width: 28 }} className={ic[1]}><b>{ic[0]}</b></td><td>{STEP[t.step] ?? t.step}</td><td className="c-mut">{why(t)}</td></tr>; })}</tbody></table>
    </>}
  </Panel>;
}
