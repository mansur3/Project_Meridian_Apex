"use client";
import { useState } from "react";
import { useApi, post, money, friendly, J } from "@/lib/api";
import { Badge, Panel, Tone } from "@/components/ui";

const KT: Record<string, [Tone, string]> = { DUPLICATE_COLLATERAL: ["red", "Duplicate collateral"], EXTERNAL_DUPLICATE: ["amber", "Cross-lender hit (sandbox)"], SCF_HIGH_RISK: ["violet", "High late-delivery risk"], EXTRACTION_EXCEPTION: ["cyan", "Extraction exception"] };

export default function Hitl() {
  const q = useApi<J[]>("/api/hitl"); const [busy, setBusy] = useState<number | null>(null); const [msg, setMsg] = useState("");
  const act = async (id: number, status: string) => { setBusy(id); setMsg(""); try { await post(`/api/hitl/${id}/resolve`, { status, note: `${status} via dashboard` }); } catch (e) { setMsg(friendly(e)); } setBusy(null); q.reload(); };
  const rows = q.data ?? [];
  return <Panel title="Human-in-the-loop queue · exceptions with evidence packets" right={<Badge t="cyan">{rows.length} open (showing ≤60)</Badge>}>
    {msg && <div className="callout bad" style={{ marginBottom: 10 }}>{msg}</div>}
    <div className="scroll" style={{ maxHeight: 420 }}><table><thead><tr><th>Case</th><th>Evidence</th><th>Priority</th><th /></tr></thead><tbody>
      {rows.map((r) => { const e = r.evidence; return <tr key={r.case_id}>
        <td><Badge t={(KT[r.kind] ?? ["mut", r.kind])[0]}>{(KT[r.kind] ?? ["mut", r.kind])[1]}</Badge><div className="mono c-mut" style={{ marginTop: 4 }}>#{r.case_id} · ref {r.ref}</div></td>
        <td className="sub">{r.kind === "DUPLICATE_COLLATERAL" && <>{e.invoice_number} · {e.vendor_id} · <b>{money(e.amount, e.currency)}</b><br />Re-pledged on order item {e.duplicate_order_item_id}; first claimed on item {e.original_order_item_id}. <span className="mono">{e.reason_code}</span></>}
          {r.kind === "EXTERNAL_DUPLICATE" && <>{e.other_lender} holds an advance of ${Math.round(e.other_amount).toLocaleString()} on the same fingerprint.</>}
          {r.kind === "SCF_HIGH_RISK" && <>{e.invoice_number} · {money(e.amount, e.currency)} · P(late) <b>{e.late_probability}</b><br />{(e.reasons ?? []).map((x: J) => <div key={x.code}><span className="mono c-violet">{x.code}</span> {x.text}</div>)}</>}
          {r.kind === "EXTRACTION_EXCEPTION" && <>{(e.reasons ?? []).join(", ")}</>}</td>
        <td><Badge t={r.priority === "URGENT" ? "red" : r.priority === "HIGH" ? "amber" : "mut"}>{r.priority}</Badge></td>
        <td style={{ whiteSpace: "nowrap" }}><button className="btn sm green" disabled={busy === r.case_id} onClick={() => act(r.case_id, "APPROVED")}>Release</button> <button className="btn sm red" disabled={busy === r.case_id} onClick={() => act(r.case_id, "REJECTED")}>Decline</button></td></tr>; })}
      {rows.length === 0 && <tr><td colSpan={4} className="sub">Queue clear.</td></tr>}</tbody></table></div></Panel>;
}
