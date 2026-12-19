"use client";
import { J } from "@/lib/api";
import { useState } from "react";

const PAL = ["#4de3ff", "#9a8cff", "#3dffa2", "#ffc24d", "#ff7ad9", "#ff5577", "#7aa2ff", "#9bf0e1"];
export const pal = (i: number) => PAL[i % PAL.length];

export function HBars({ rows, fmt = (v: number) => String(v), max, colors }: { rows: { label: string; value: number; sub?: string; tone?: string }[]; fmt?: (v: number) => string; max?: number; colors?: string[] }) {
  const m = max ?? Math.max(...rows.map((r) => r.value), 1);
  return <div style={{ display: "grid", gap: 10 }}>{rows.map((r, i) => <div key={r.label}>
    <div style={{ display: "flex", justifyContent: "space-between", fontSize: 12.5, marginBottom: 4 }}><span>{r.label}</span><span className="mono c-mut">{fmt(r.value)}{r.sub ? ` · ${r.sub}` : ""}</span></div>
    <div style={{ height: 9, borderRadius: 9, background: "rgba(120,150,255,.1)", overflow: "hidden" }}>
      <div style={{ width: `${(r.value / m) * 100}%`, height: "100%", borderRadius: 9, background: r.tone ?? colors?.[i] ?? pal(i), boxShadow: `0 0 12px ${r.tone ?? colors?.[i] ?? pal(i)}66`, transition: "width .8s" }} /></div></div>)}</div>;
}

export function Donut({ parts, size = 150, center }: { parts: { label: string; value: number; color?: string }[]; size?: number; center?: string }) {
  const tot = parts.reduce((a, p) => a + p.value, 0) || 1; const r = size / 2 - 12; const c = 2 * Math.PI * r; let off = 0;
  return <div style={{ display: "flex", gap: 18, alignItems: "center", flexWrap: "wrap" }}>
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`}><g transform={`rotate(-90 ${size / 2} ${size / 2})`}>
      <circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="rgba(120,150,255,.1)" strokeWidth={14} />
      {parts.map((p, i) => { const len = (p.value / tot) * c; const el = <circle key={p.label} cx={size / 2} cy={size / 2} r={r} fill="none" stroke={p.color ?? pal(i)} strokeWidth={14} strokeDasharray={`${Math.max(len - 2, 0)} ${c}`} strokeDashoffset={-off} strokeLinecap="butt" style={{ filter: `drop-shadow(0 0 5px ${p.color ?? pal(i)}88)` }} />; off += len; return el; })}</g>
      {center && <text x="50%" y="50%" textAnchor="middle" dominantBaseline="middle" fill="#e8eeff" fontSize="18" fontWeight="650">{center}</text>}</svg>
    <div style={{ display: "grid", gap: 6, fontSize: 12.5 }}>{parts.map((p, i) => <div key={p.label} style={{ display: "flex", gap: 8, alignItems: "center" }}>
      <span style={{ width: 10, height: 10, borderRadius: 3, background: p.color ?? pal(i) }} /><span>{p.label}</span><span className="mono c-mut">{p.value.toLocaleString()}</span></div>)}</div></div>;
}

export function Lines({ x, series, h = 230, fmt = (v: number) => v.toLocaleString("en-US", { notation: "compact" }) }: { x: string[]; series: { name: string; values: number[]; color: string; dash?: boolean }[]; h?: number; fmt?: (v: number) => string }) {
  const W = 760, P = { l: 52, r: 12, t: 12, b: 26 };
  const all = series.flatMap((s) => s.values); const lo = Math.min(...all) * 0.95, hi = Math.max(...all) * 1.04;
  const X = (i: number) => P.l + (i / Math.max(x.length - 1, 1)) * (W - P.l - P.r), Y = (v: number) => P.t + (1 - (v - lo) / (hi - lo)) * (h - P.t - P.b);
  const [hv, setHv] = useState<number | null>(null);
  return <svg viewBox={`0 0 ${W} ${h}`} style={{ width: "100%", height: "auto" }} onMouseLeave={() => setHv(null)}
    onMouseMove={(e) => { const b = e.currentTarget.getBoundingClientRect(); const px = ((e.clientX - b.left) / b.width) * W; setHv(Math.max(0, Math.min(x.length - 1, Math.round(((px - P.l) / (W - P.l - P.r)) * (x.length - 1))))); }}>
    {[0, 1, 2, 3].map((i) => { const v = lo + ((hi - lo) * i) / 3; return <g key={i}><line x1={P.l} x2={W - P.r} y1={Y(v)} y2={Y(v)} stroke="rgba(120,150,255,.12)" /><text x={P.l - 8} y={Y(v) + 4} textAnchor="end" fontSize="10" fill="#8e9bc4">{fmt(v)}</text></g>; })}
    {x.map((d, i) => (i % Math.ceil(x.length / 7) === 0 ? <text key={i} x={X(i)} y={h - 8} textAnchor="middle" fontSize="10" fill="#8e9bc4">{d.slice(5)}</text> : null))}
    {series.map((s) => <polyline key={s.name} fill="none" stroke={s.color} strokeWidth={2.2} strokeDasharray={s.dash ? "6 5" : undefined} points={s.values.map((v, i) => `${X(i)},${Y(v)}`).join(" ")} style={{ filter: `drop-shadow(0 0 4px ${s.color}88)` }} />)}
    {hv !== null && <g><line x1={X(hv)} x2={X(hv)} y1={P.t} y2={h - P.b} stroke="#8e9bc4" strokeDasharray="3 3" />
      {series.map((s) => <circle key={s.name} cx={X(hv)} cy={Y(s.values[hv])} r={4} fill={s.color} />)}
      <g transform={`translate(${Math.min(X(hv) + 10, W - 170)},${P.t + 4})`}><rect width="160" height={20 + series.length * 15} rx="8" fill="#0b1226" stroke="rgba(120,150,255,.3)" />
        <text x="8" y="14" fontSize="10" fill="#8e9bc4">{x[hv]}</text>{series.map((s, i) => <text key={s.name} x="8" y={29 + i * 15} fontSize="11" fill={s.color}>{s.name}: {fmt(s.values[hv])}</text>)}</g></g>}
  </svg>;
}

// SHAP waterfall: base risk -> each feature pushes the log-odds up or down
export function Waterfall({ rows }: { rows: { feature: string; shap: number }[] }) {
  const top = rows.slice(0, 7); const m = Math.max(...top.map((r) => Math.abs(r.shap)), 0.01);
  return <div style={{ display: "grid", gap: 7 }}>{top.map((r) => { const w = (Math.abs(r.shap) / m) * 46; const up = r.shap > 0;
    return <div key={r.feature} style={{ display: "grid", gridTemplateColumns: "140px 1fr 64px", alignItems: "center", gap: 8, fontSize: 12.5 }}>
      <span className="mono c-mut">{r.feature}</span>
      <div style={{ position: "relative", height: 16 }}><div style={{ position: "absolute", left: "50%", top: 0, bottom: 0, width: 1, background: "rgba(120,150,255,.3)" }} />
        <div style={{ position: "absolute", top: 2, height: 12, borderRadius: 6, width: `${w}%`, left: up ? "50%" : `${50 - w}%`, background: up ? "linear-gradient(90deg,#ff5577,#ff7ad9)" : "linear-gradient(90deg,#3dffa2,#4de3ff)", boxShadow: `0 0 12px ${up ? "#ff557788" : "#3dffa288"}`, transition: "all .6s" }} /></div>
      <span className={`mono ${up ? "c-red" : "c-green"}`} style={{ textAlign: "right" }}>{r.shap > 0 ? "+" : ""}{r.shap.toFixed(2)}</span></div>; })}
    <div className="sub" style={{ display: "flex", justifyContent: "space-between" }}><span className="c-green">◀ lowers fraud risk</span><span className="c-red">raises fraud risk ▶</span></div></div>;
}

export function Histogram({ data, hi, color = "#4de3ff", label }: { data: { x: string; y: number }[]; hi?: (x: string) => boolean; color?: string; label?: string }) {
  const m = Math.max(...data.map((d) => d.y), 1);
  return <div><div style={{ display: "flex", alignItems: "flex-end", gap: 8, height: 150, padding: "0 4px" }}>{data.map((d) => <div key={d.x} style={{ flex: 1, display: "grid", gap: 4, justifyItems: "center" }}>
    <span className="mono c-mut" style={{ fontSize: 10 }}>{d.y}</span>
    <div style={{ width: "100%", height: `${(d.y / m) * 110}px`, borderRadius: "6px 6px 2px 2px", background: hi?.(d.x) ? "linear-gradient(180deg,#ff5577,#ff7ad9)" : `linear-gradient(180deg,${color},${color}33)`, boxShadow: `0 0 14px ${hi?.(d.x) ? "#ff557766" : color + "55"}` }} /></div>)}</div>
    <div style={{ display: "flex", gap: 8, padding: "6px 4px 0" }}>{data.map((d) => <span key={d.x} className="mono c-mut" style={{ flex: 1, textAlign: "center", fontSize: 10.5 }}>{d.x}</span>)}</div>
    {label && <div className="sub" style={{ textAlign: "center", marginTop: 6 }}>{label}</div>}</div>;
}

// Stockout vs excess cash scatter with the legacy policy as the anchor
export function Frontier({ pts, legacy, sel, onSel }: { pts: J[]; legacy: J; sel: number; onSel: (s: number) => void }) {
  const W = 560, H = 300, P = { l: 56, r: 20, t: 16, b: 40 }; const all = [...pts, { ...legacy, service_level: -1 }];
  const xs = all.map((p) => p.stockout_rate * 100), ys = all.map((p) => p.excess_cash_pct * 100);
  const xmax = Math.max(...xs) * 1.15, ymax = Math.max(...ys) * 1.15;
  const X = (v: number) => P.l + (v / xmax) * (W - P.l - P.r), Y = (v: number) => P.t + (1 - v / ymax) * (H - P.t - P.b);
  return <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", height: "auto" }}>
    {[0, .25, .5, .75, 1].map((f) => <g key={f}><line x1={P.l} x2={W - P.r} y1={Y(ymax * f)} y2={Y(ymax * f)} stroke="rgba(120,150,255,.1)" /><text x={P.l - 8} y={Y(ymax * f) + 4} textAnchor="end" fontSize="10" fill="#8e9bc4">{(ymax * f).toFixed(0)}%</text>
      <text x={X(xmax * f)} y={H - 20} textAnchor="middle" fontSize="10" fill="#8e9bc4">{(xmax * f).toFixed(0)}%</text></g>)}
    <text x={W / 2} y={H - 4} textAnchor="middle" fontSize="11" fill="#8e9bc4">Stockout rate (lower is safer) →</text>
    <text transform={`rotate(-90 14 ${H / 2})`} x={14} y={H / 2} textAnchor="middle" fontSize="11" fill="#8e9bc4">Excess idle cash (lower is cheaper)</text>
    <polyline fill="none" stroke="#9a8cff" strokeWidth={2} strokeDasharray="5 4" points={pts.map((p) => `${X(p.stockout_rate * 100)},${Y(p.excess_cash_pct * 100)}`).join(" ")} />
    <g><circle cx={X(legacy.stockout_rate * 100)} cy={Y(legacy.excess_cash_pct * 100)} r={9} fill="#ff5577" style={{ filter: "drop-shadow(0 0 8px #ff5577)" }} /><text x={X(legacy.stockout_rate * 100) + 13} y={Y(legacy.excess_cash_pct * 100) + 4} fontSize="11" fill="#ff9aae">Legacy 30d × 1.40</text></g>
    {pts.map((p) => <g key={p.service_level} className="node" onClick={() => onSel(p.service_level)}>
      <circle cx={X(p.stockout_rate * 100)} cy={Y(p.excess_cash_pct * 100)} r={p.service_level === sel ? 11 : 7} fill={p.service_level === sel ? "#4de3ff" : "#0e162b"} stroke="#4de3ff" strokeWidth={2} style={{ filter: p.service_level === sel ? "drop-shadow(0 0 10px #4de3ff)" : undefined }} />
      <text x={X(p.stockout_rate * 100)} y={Y(p.excess_cash_pct * 100) - 15} textAnchor="middle" fontSize="10.5" fill="#c8f4ff">q{Math.round(p.service_level * 100)}</text></g>)}
  </svg>;
}

// Route map: lat/lon plane, clusters coloured, truck routes animated
export function RouteMap({ atms, routes, depot, selected, onSelect }: { atms: J[]; routes: J[]; depot: number[]; selected: number | null; onSelect: (c: number | null) => void }) {
  const W = 620, H = 440, M = 30; const la = atms.map((a) => a.lat), lo = atms.map((a) => a.lon);
  const [la0, la1, lo0, lo1] = [Math.min(...la), Math.max(...la), Math.min(...lo), Math.max(...lo)];
  const X = (v: number) => M + ((v - lo0) / (lo1 - lo0 || 1)) * (W - 2 * M), Y = (v: number) => H - M - ((v - la0) / (la1 - la0 || 1)) * (H - 2 * M);
  return <svg viewBox={`0 0 ${W} ${H}`} style={{ width: "100%", height: "auto", background: "radial-gradient(circle at 50% 50%, rgba(77,227,255,.06), transparent 70%)", borderRadius: 14 }}>
    {routes.map((r) => { const pts = [depot, ...r.path.map((p: J) => [p.lat, p.lon]), depot]; const on = selected === null || selected === r.cluster;
      return <polyline key={r.cluster} className={on ? "dash" : ""} fill="none" stroke={pal(r.cluster)} strokeWidth={on ? 2 : 1} opacity={on ? 0.9 : 0.12} points={pts.map((p: number[]) => `${X(p[1])},${Y(p[0])}`).join(" ")} />; })}
    {atms.map((a) => { const on = selected === null || selected === a.cluster; return <circle key={a.atm_id} cx={X(a.lon)} cy={Y(a.lat)} r={on ? 4.5 : 3} fill={pal(a.cluster)} opacity={on ? 1 : 0.25} style={{ cursor: "pointer", filter: on ? `drop-shadow(0 0 4px ${pal(a.cluster)})` : undefined }} onClick={() => onSelect(selected === a.cluster ? null : a.cluster)}><title>{a.atm_id} · load ${Math.round(a.load).toLocaleString()}</title></circle>; })}
    <g><rect x={X(depot[1]) - 7} y={Y(depot[0]) - 7} width="14" height="14" rx="3" fill="#ffc24d" style={{ filter: "drop-shadow(0 0 8px #ffc24d)" }} /><text x={X(depot[1]) + 12} y={Y(depot[0]) + 4} fontSize="11" fill="#ffe2a3">Vault depot (assumed)</text></g>
  </svg>;
}
