"use client";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { FormEvent, ReactNode, useEffect, useState } from "react";
import { apiFetch, clearToken, getToken, setToken, J } from "@/lib/api";

const NAV = [
  { h: "Start here", items: [{ href: "/", i: "⌂", t: "Home" }] },
  { h: "My work", items: [
    { href: "/cfo", i: "◈", t: "Finance summary" }, { href: "/scf", i: "⛓", t: "Invoice underwriting" }, { href: "/fraud", i: "⚡", t: "Fraud operations" },
    { href: "/merchant", i: "◎", t: "Merchant onboarding" }, { href: "/atm", i: "⬡", t: "ATM & cash in transit" }] },
  { h: "Controls & reference", items: [{ href: "/assumptions", i: "☰", t: "Assumptions" }, { href: "/governance", i: "⛨", t: "Risk & compliance" }, { href: "/architecture", i: "◫", t: "Technical design" }, { href: "/roadmap", i: "▤", t: "Roadmap & decisions" }] },
];

function SignIn({ onDone }: { onDone: (me: J) => void }) {
  const [tok, setTok] = useState(""); const [err, setErr] = useState(""); const [cfg, setCfg] = useState<J>(null); const [busy, setBusy] = useState(false);
  useEffect(() => { fetch("/api/auth/status").then((r) => r.json()).then(setCfg).catch(() => setErr("The API is not reachable.")); }, []);
  const go = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setErr("");
    try {
      const r = await fetch("/api/auth/me", { headers: { authorization: `Bearer ${tok.trim()}` } });
      if (r.ok) { setToken(tok.trim()); setTok(""); onDone(await r.json()); return; }
      setErr(r.status === 429 ? "Too many failed attempts from this address. Wait a minute and try again." : r.status === 401 ? "That token was not accepted. It may be mistyped, revoked or expired." : `Sign-in failed (${r.status}).`);
    } catch { setErr("The API is not reachable."); }
    setTok(""); setBusy(false);
  };
  return <div className="panel" style={{ width: "100%", maxWidth: 480 }}>
    <div className="brand" style={{ marginBottom: 14 }}><div className="logo" /><div><b>MERIDIAN</b><span>Verify-Then-Fund</span></div></div>
    <h2 style={{ margin: "0 0 6px" }}>Sign in</h2>
    <div className="sub" style={{ marginBottom: 14 }}>Paste the access token issued to you. Everything here, including reads, needs one: the audit trail and case evidence are not public.</div>
    <form onSubmit={go}><input type="password" autoComplete="off" spellCheck={false} placeholder="mer_…" value={tok} onChange={(e) => setTok(e.target.value)} aria-label="Access token"
      style={{ width: "100%", padding: "10px 12px", borderRadius: 10, border: "1px solid var(--line)", background: "rgba(0,0,0,.25)", color: "var(--text)", font: "inherit", marginBottom: 10 }} />
      <button className="btn on" disabled={busy || tok.trim().length < 8} type="submit">{busy ? "Checking…" : "Sign in"}</button></form>
    {err && <div className="callout bad" style={{ marginTop: 12 }}>{err}</div>}
    {cfg && !cfg.users_configured && <div className="callout" style={{ marginTop: 12 }}>No users exist yet. On the server run <span className="mono">python -m meridian.auth add --id u-you --name "Your Name" --roles PROGRAMME_LEAD</span> and paste the token it prints. Tokens are shown once.</div>}
  </div>;
}

export default function Shell({ children }: { children: ReactNode }) {
  const p = usePathname();
  const [me, setMe] = useState<J | null | undefined>(undefined);         // undefined = checking, null = signed out
  useEffect(() => {
    const check = async () => { if (!getToken()) return setMe(null); const r = await apiFetch("/api/auth/me"); setMe(r.ok ? await r.json() : null); };
    check(); const out = () => setMe(null); window.addEventListener("meridian-auth", out); return () => window.removeEventListener("meridian-auth", out);
  }, []);
  if (me === undefined) return <div className="app"><main className="main" /></div>;
  if (me === null) return <div style={{ minHeight: "100vh", display: "grid", placeItems: "center", padding: 20 }}><SignIn onDone={setMe} /></div>;
  return <div className="app"><aside className="rail">
    <div className="brand"><div className="logo" /><div><b>MERIDIAN</b><span>Verify-Then-Fund</span></div></div>
    {NAV.map((g) => <div key={g.h}><div className="nav-h">{g.h}</div>{g.items.map((n) => <Link key={n.href} href={n.href} className={`nav ${p === n.href ? "on" : ""}`}><i>{n.i}</i>{n.t}</Link>)}</div>)}
    <div className="rail-foot"><b>{me.name}</b><br />{me.roles.join(", ").replace(/_/g, " ").toLowerCase()} <button className="btn sm ghost" style={{ marginLeft: 6 }} onClick={clearToken}>Sign out</button>
      <div style={{ marginTop: 8 }}>Apex Meridian Financial Group<br />Fictional training dataset. Every figure is recomputed from the supplied extracts; assumptions and missing feeds are labelled on screen.</div></div>
  </aside><main className="main">{children}</main></div>;
}
