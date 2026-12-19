"use client";
import { useState } from "react";
import { post, friendly } from "@/lib/api";

const field: React.CSSProperties = { width: "100%", background: "transparent", color: "inherit", border: "1px solid rgba(255,255,255,.18)", borderRadius: 6, padding: "6px 8px", font: "inherit", fontSize: 12 };

/** Report a problem with a model by hand. This only opens the incident and proposes a fallback: a person still has to activate it. */
export default function OpenIncident({ models, onDone }: { models: string[]; onDone: () => void }) {
  const [open, setOpen] = useState(false), [model, setModel] = useState(models[0] ?? ""), [trigger, setTrigger] = useState(""), [sev, setSev] = useState("HIGH");
  const [busy, setBusy] = useState(false), [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const valid = model !== "" && trigger.trim().length > 0;
  const submit = async () => {
    setBusy(true); setMsg(null);
    try {
      const r = await post("/api/governance/incidents", { model_id: model, trigger: trigger.trim(), severity: sev });
      setMsg({ ok: true, text: r.created ? `Incident #${r.incident_id} opened. A fallback is proposed, not active: someone must decide on it.` : `Incident #${r.incident_id} is already open for this trigger, so no new one was created.` });
      setTrigger(""); setOpen(false); window.dispatchEvent(new Event("meridian-incident-changed")); onDone();
    } catch (e) { setMsg({ ok: false, text: friendly(e) }); } finally { setBusy(false); }
  };
  return <div style={{ marginBottom: 12 }}>
    {!open && <button className="btn sm" onClick={() => { setMsg(null); setOpen(true); }}>Open incident</button>}
    {open && <div className="grid g3" style={{ alignItems: "end" }}>
      <label className="sub">Model<select style={field} value={model} onChange={(e) => setModel(e.target.value)}>{models.map((m) => <option key={m} value={m}>{m}</option>)}</select></label>
      <label className="sub">What went wrong<input style={field} value={trigger} onChange={(e) => setTrigger(e.target.value)} placeholder="e.g. weekend withdrawals exceed the forecast" /></label>
      <div><label className="sub">Severity<select style={field} value={sev} onChange={(e) => setSev(e.target.value)}>{["HIGH", "MEDIUM", "LOW"].map((s) => <option key={s}>{s}</option>)}</select></label>
        <div className="chip-row" style={{ marginTop: 6 }}><button className="btn sm" disabled={!valid || busy} onClick={submit}>{busy ? "Opening..." : "Open incident"}</button>
          <button className="btn sm ghost" disabled={busy} onClick={() => { setOpen(false); setMsg(null); }}>Cancel</button></div></div>
    </div>}
    {msg && <div className={`callout ${msg.ok ? "info" : "warn"}`} style={{ marginTop: 6 }}>{msg.text}</div>}
  </div>;
}
