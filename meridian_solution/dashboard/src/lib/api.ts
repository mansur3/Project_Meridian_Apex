"use client";
import { useEffect, useState, useCallback } from "react";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type J = any;

// The token lives in sessionStorage: it is gone when the tab closes and is never put in a URL or a cookie.
const KEY = "meridian_token";
export const getToken = () => (typeof window === "undefined" ? null : window.sessionStorage.getItem(KEY));
export const setToken = (t: string) => window.sessionStorage.setItem(KEY, t);
export const clearToken = () => { window.sessionStorage.removeItem(KEY); window.dispatchEvent(new Event("meridian-auth")); };

export async function apiFetch(path: string, init: RequestInit = {}) {
  const t = getToken(); const headers = new Headers(init.headers);
  if (t) headers.set("authorization", `Bearer ${t}`);
  const r = await fetch(path, { ...init, headers });
  if (r.status === 401 && t) clearToken();          // the server no longer accepts this token: back to sign-in
  return r;
}

/** Turn a failed post() into a sentence a person can act on. */
export function friendly(e: unknown): string {
  const m = String((e as Error)?.message ?? e); const body = m.slice(m.indexOf(" ") + 1);
  try { const d = JSON.parse(body).detail; return typeof d === "string" ? d : d?.message ?? d?.reason ?? m; } catch { return m; }
}

export function useApi<T = J>(path: string | null) {
  const [data, setData] = useState<T | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [tick, setTick] = useState(0);
  useEffect(() => {
    if (!path) return;
    let live = true;
    apiFetch(path).then(async (r) => { if (!r.ok) throw new Error(`${r.status}`); return r.json(); })
      .then((d) => live && setData(d)).catch((e) => live && setErr(String(e)));
    return () => { live = false; };
  }, [path, tick]);
  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data, err, reload };
}

export async function post<T = J>(path: string, body: unknown): Promise<T> {
  const r = await apiFetch(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body) });
  if (!r.ok) throw new Error(`${r.status} ${await r.text()}`);
  return r.json();
}

export const usd = (n: number, d = 0) => (n < 0 ? "-" : "") + "$" + Math.abs(n).toLocaleString("en-US", { maximumFractionDigits: d, minimumFractionDigits: d });
export const money = (n: number, cur = "USD") => ({ USD: "$", EUR: "€", GBP: "£", INR: "₹" } as Record<string, string>)[cur] + Math.round(n).toLocaleString("en-US");
export const pct = (n: number, d = 1) => (n * 100).toFixed(d) + "%";
export const num = (n: number, d = 0) => Number(n).toLocaleString("en-US", { maximumFractionDigits: d });
export const compact = (n: number) => Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 2 }).format(n);
