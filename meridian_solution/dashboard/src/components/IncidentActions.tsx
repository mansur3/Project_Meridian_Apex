"use client";
import { useState } from "react";
import { post, friendly, J } from "@/lib/api";

// Same minimums the server enforces (incidents.py), so the button is only enabled for a request that can succeed.
const MIN = { fallback: 10, review: 20, action: 10 };
const field: React.CSSProperties = { width: "100%", minWidth: 240, background: "transparent", color: "inherit", border: "1px solid rgba(255,255,255,.18)", borderRadius: 6, padding: "6px 8px", font: "inherit", fontSize: 12 };

/** Activate the proposed fallback, or close the incident with a review. Who acts comes from the token, never from this form. */
export default function IncidentActions({ inc, onDone }: { inc: J; onDone: () => void }) {
  const [mode, setMode] = useState<null | "fallback" | "close">(null);
  const [note, setNote] = useState(""), [action, setAction] = useState("");
  const [busy, setBusy] = useState(false), [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const id = inc.incident_id, canActivate = inc.status === "OPEN", canClose = inc.status !== "RESOLVED";
  const reset = () => { setMode(null); setNote(""); setAction(""); };
  const valid = mode === "fallback" ? note.trim().length >= MIN.fallback : mode === "close" ? note.trim().length >= MIN.review && action.trim().length >= MIN.action : false;

  const submit = async () => {
    setBusy(true); setMsg(null);
    try {
      const r = mode === "fallback" ? await post(`/api/governance/incidents/${id}/fallback`, { note: note.trim() })
                                    : await post(`/api/governance/incidents/${id}/resolve`, { review_note: note.trim(), corrective_action: action.trim() });
      const p = r.plan ? (r.plan.replanned ? ` The ATM plan was rebuilt (${r.plan.policy_mode === "FALLBACK" ? "legacy policy" : "forecast"}).` : ` The ATM plan was not rebuilt: ${r.plan.reason}`) : "";
      setMsg({ ok: true, text: (mode === "fallback" ? "Fallback activated." : "Incident closed.") + p });
      reset(); window.dispatchEvent(new Event("meridian-incident-changed")); onDone();
    } catch (e) { setMsg({ ok: false, text: friendly(e) }); } finally { setBusy(false); }
  };

  if (!canClose && !msg) return <span className="sub">—</span>;
  return <div style={{ minWidth: 250 }}>
    {mode === null && <div className="chip-row">
      {canActivate && <button className="btn sm" onClick={() => { setMsg(null); setMode("fallback"); }}>Activate fallback</button>}
      {canClose && <button className="btn sm ghost" onClick={() => { setMsg(null); setMode("close"); }}>Close incident</button>}
    </div>}
    {mode !== null && <div>
      {mode === "fallback" && <div className="callout warn" style={{ marginBottom: 6 }}>This switches a live control to <b>{inc.proposed_fallback}</b>. {inc.fallback_description}</div>}
      <textarea rows={3} style={field} value={note} onChange={(e) => setNote(e.target.value)}
        placeholder={mode === "fallback" ? `Why switch? (at least ${MIN.fallback} characters)` : `Review: cause and impact (at least ${MIN.review} characters)`} />
      {mode === "close" && <textarea rows={2} style={{ ...field, marginTop: 6 }} value={action} onChange={(e) => setAction(e.target.value)} placeholder={`Corrective action (at least ${MIN.action} characters)`} />}
      <div className="chip-row" style={{ marginTop: 6 }}>
        <button className="btn sm" disabled={!valid || busy} onClick={submit}>{busy ? "Saving..." : mode === "fallback" ? "Confirm fallback" : "Confirm close"}</button>
        <button className="btn sm ghost" disabled={busy} onClick={() => { reset(); setMsg(null); }}>Cancel</button>
      </div>
    </div>}
    {msg && <div className={`callout ${msg.ok ? "info" : "warn"}`} style={{ marginTop: 6 }}>{msg.text}</div>}
  </div>;
}
