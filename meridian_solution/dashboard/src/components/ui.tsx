"use client";
import { ReactNode, useEffect, useRef, useState } from "react";
import { J } from "@/lib/api";

export type Tone = "green" | "cyan" | "amber" | "red" | "violet" | "mut";
export const Badge = ({ t = "mut", children, title }: { t?: Tone; children: ReactNode; title?: string }) => <span className={`badge b-${t}`} title={title}>{children}</span>;

// Evidence labels keep every number honest about where it comes from
const EV: Record<string, [Tone, string]> = {
  VERIFIED: ["green", "● Verified from data"], BUILT: ["cyan", "◆ Built & tested"], ASSUMPTION: ["amber", "△ Assumption"],
  AWAITING: ["violet", "◌ Awaiting feed"], SANDBOX: ["amber", "△ Sandbox"], STANDIN: ["amber", "△ Stand-in"], SYNTHETIC: ["amber", "△ Synthetic data"],
};
export const Ev = ({ k, note }: { k: keyof typeof EV; note?: string }) => <Badge t={EV[k][0]} title={note}>{EV[k][1]}</Badge>;
export const STATE_BADGE: Record<string, [Tone, string]> = {
  BUILT: ["green", "Built"], BUILT_AWAITING_FEED: ["violet", "Built · awaiting feed"], SANDBOX: ["amber", "Sandbox adapter"], STAND_IN: ["amber", "Stand-in"], CONTRACT_ONLY: ["red", "Contract only"],
};

export function Panel({ title, right, children, glow, className = "" }: { title?: ReactNode; right?: ReactNode; children: ReactNode; glow?: boolean; className?: string }) {
  return <section className={`panel fade ${glow ? "glow" : ""} ${className}`}>{(title || right) && <div className="ph"><h3>{title}</h3>{right}</div>}{children}</section>;
}

export function CountUp({ to, d = 0, pre = "", suf = "" }: { to: number; d?: number; pre?: string; suf?: string }) {
  const [v, setV] = useState(0); const raf = useRef(0);
  useEffect(() => {
    const t0 = performance.now(); const dur = 900;
    const f = (t: number) => { const p = Math.min(1, (t - t0) / dur); setV(to * (1 - Math.pow(1 - p, 3))); if (p < 1) raf.current = requestAnimationFrame(f); };
    raf.current = requestAnimationFrame(f); return () => cancelAnimationFrame(raf.current);
  }, [to]);
  return <>{pre}{v.toLocaleString("en-US", { minimumFractionDigits: d, maximumFractionDigits: d })}{suf}</>;
}

export function Kpi({ value, label, ev, tone, children, d = 0, pre, suf }: { value: number; label: ReactNode; ev?: keyof typeof EV; tone?: Tone; children?: ReactNode; d?: number; pre?: string; suf?: string }) {
  return <Panel className="kpi"><div className={`v ${tone ? "c-" + tone : ""}`}><CountUp to={value} d={d} pre={pre} suf={suf} /></div><div className="l">{label}</div>
    <div className="row">{ev && <Ev k={ev} />}{children}</div></Panel>;
}

export function Loading({ n = 3 }: { n?: number }) { return <div className="grid g3">{Array.from({ length: n }).map((_, i) => <div key={i} className="skel" />)}</div>; }
export function ApiError({ e }: { e: string }) { return <div className="callout bad">API not reachable ({e}). Start it with <span className="mono">uv run uvicorn meridian.api:app --port 8000</span> in <span className="mono">meridian_solution</span>.</div>; }

export function Flow({ problem, cause, fix }: { problem: ReactNode; cause: ReactNode; fix: ReactNode }) {
  return <div className="flow"><div className="st"><b>Problem</b>{problem}</div><div className="ar">→</div><div className="st"><b>Root cause (proven)</b>{cause}</div><div className="ar">→</div><div className="st"><b>Control shipped</b>{fix}</div></div>;
}

export function Page({ title, sub, children, health }: { title: string; sub: ReactNode; children: ReactNode; health?: J }) {
  return <><div className="top"><div><h1>{title}</h1><p>{sub}</p></div>
    <div className="status"><span className={`dot ${health === false ? "off" : ""}`} />{health === false ? "API offline" : "Live · Postgres 16 control plane"}</div></div>{children}</>;
}
