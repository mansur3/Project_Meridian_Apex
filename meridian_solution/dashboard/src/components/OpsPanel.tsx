"use client";
import { useEffect, useState } from "react";
import { Panel, Badge } from "@/components/ui";
import { useApi, apiFetch, friendly, type J } from "@/lib/api";

const when = (s?: string | null) => (s ? new Date(s).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" }) : "none yet");
const SEV: Record<string, "red" | "amber" | "cyan"> = { HIGH: "red", MEDIUM: "amber", LOW: "cyan" };

export default function OpsPanel() {
  const st = useApi("/api/ops/status"), al = useApi("/api/ops/alerts?status=OPEN");
  const [msg, setMsg] = useState<string | null>(null), [busy, setBusy] = useState(false);
  const { reload: rs } = st, { reload: ra } = al;
  useEffect(() => { const f = () => { rs(); ra(); }; window.addEventListener("meridian-incident-changed", f); return () => window.removeEventListener("meridian-incident-changed", f); }, [rs, ra]);
  const act = async (path: string, okText: string) => {
    setBusy(true); setMsg(null);
    try {
      const r = await apiFetch(path, { method: "POST", headers: { "content-type": "application/json" }, body: "{}" });
      if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
      setMsg(okText); st.reload(); al.reload();
    } catch (e) { setMsg(friendly(e)); } finally { setBusy(false); }
  };
  if (!st.data || !al.data) return <Panel title="Monitoring and alerts">{st.err || al.err ? "Could not load monitoring status." : "Loading..."}</Panel>;
  const s: J = st.data.scheduler, ch: J = st.data.channel, c: J = st.data.alerts, open = al.data as J[];
  return (
    <Panel title="Monitoring scheduler and alerts" right={<Badge t={!s.enabled ? "amber" : s.overdue ? "red" : "green"}>{!s.enabled ? "scheduler off" : s.overdue ? "overdue" : `every ${Math.round(s.interval_s / 60)} min`}</Badge>}>
      <div className="chip-row">
        <Badge t={ch.configured ? "green" : "amber"}>{ch.configured ? `channel: webhook to ${ch.target}` : "no alert channel: alerts are visible here only"}</Badge>
        <Badge t={c.open ? "red" : "green"}>{c.open} open</Badge>
        {c.undelivered > 0 && <Badge t="amber">{c.undelivered} not yet delivered</Badge>}
        {c.delivery_failed > 0 && <Badge t="red">{c.delivery_failed} delivery failed</Badge>}
      </div>
      <div className="sub" style={{ margin: "8px 0" }}>Last good cycle: {when(s.last_ok_at)}{s.next_due ? ` · next due ${when(s.next_due)}` : ""}</div>
      <div className="chip-row">
        <button className="btn" disabled={busy} onClick={() => act("/api/ops/run-now", "Monitoring cycle finished.")}>Run monitoring now</button>
        <button className="btn ghost" disabled={busy || !ch.configured} onClick={() => act("/api/ops/channel-test", "Test message sent.")}>Send test message</button>
      </div>
      {msg && <div className="callout info" style={{ marginTop: 8 }}>{msg}</div>}
      <table style={{ marginTop: 10 }}><thead><tr><th>Severity</th><th>Alert</th><th>Delivery</th><th></th></tr></thead><tbody>
        {open.length === 0 && <tr><td colSpan={4} className="sub">No open alerts.</td></tr>}
        {open.map((a) => <tr key={a.alert_id}>
          <td><Badge t={SEV[a.severity]}>{a.severity}</Badge></td>
          <td><div>{a.subject}</div><div className="sub">{a.message}</div></td>
          <td className="sub">{a.delivery_status.replace("_", " ").toLowerCase()}</td>
          <td><button className="btn ghost" disabled={busy} onClick={() => act(`/api/ops/alerts/${a.alert_id}/ack`, "Acknowledged.")}>Acknowledge</button></td></tr>)}
      </tbody></table>
      {st.data.limits.map((x: string) => <div key={x} className="sub" style={{ marginTop: 4 }}>• {x}</div>)}
    </Panel>
  );
}
