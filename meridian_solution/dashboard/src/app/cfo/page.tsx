"use client";
import Link from "next/link";
import { useApi, usd, pct, num, money, J } from "@/lib/api";
import { Page, Panel, Kpi, Badge, Ev, Flow, Loading, ApiError, STATE_BADGE, Tone } from "@/components/ui";

const RECON_TONE: Record<string, Tone> = { CONFIRMED: "green", CONTRADICTED: "red", NOT_VERIFIABLE: "amber" };

export default function CFO() {
  const o = useApi<J>("/api/overview"); const g = useApi<J>("/api/governance"); const oi = useApi<J>("/api/open-items");
  if (o.err) return <Page title="CFO Command Center" sub="" health={false}><ApiError e={o.err} /></Page>;
  if (!o.data) return <Page title="CFO Command Center" sub="Loading live control plane…"><Loading n={4} /></Page>;
  const d = o.data, s = d.scf, f = d.fraud, a = d.atm, m = d.merchant;
  const dupUsd = s.duplicate_exposure.find((x: J) => x[0] === "USD");
  const overdueShare = s.duplicate_exposure.reduce((a: number, x: J) => a + x[3], 0) / s.duplicate_exposure.reduce((a: number, x: J) => a + x[2], 0);
  const yr = (c0: number, c1: number) => (c0 - c1) * 365 * d.atm.network_size;
  const gaps = (oi.data ?? []).filter((x: J) => x.state !== "BUILT");
  return <Page title="CFO Command Center" sub={<>Four reported crises, one root: <b>weak event truth and ungoverned decisions</b>, not missing AI. Below, each crisis is traced to the proof in the data and the control that now closes it. Everything is recomputed live from the warehouse extracts.</>}>
    <div className="hero"><h2>From “the dashboard says 92.1% settled” to controls that cannot be bypassed.</h2>
      <p>Verify-Then-Fund puts a deterministic gate in front of every advance, replaces broken KPIs with settlement truth, scores fraud and late-delivery risk in-perimeter with reproducible SHAP reasons, re-anchors merchant SLAs to carrier delivery, and plans ATM cash from demand — not a flat +40%.</p>
      <div className="chip-row" style={{ marginTop: 14 }}><Badge t="green">{num(d.gate.BLOCK_DUPLICATE_COLLATERAL)} duplicate advances blocked</Badge><Badge t="cyan">{d.tests} automated tests</Badge><Badge t="violet">{d.monitor.OK} monitors OK · {d.monitor.WARN} warn · {d.monitor.ESCALATE} escalate</Badge><Badge t="amber">{d.hitl.OPEN ?? 0} cases in human review</Badge></div></div>

    <div className="grid g2">
      <Panel glow title="① Supply-Chain Finance · NIM −35 bp, $4.8M write-offs" right={<Link href="/scf" className="btn sm ghost">Underwriter view →</Link>}>
        <Flow problem="Same invoice funded twice; BI says 92.1% settled" cause={<>{num(s.unpaid_with_payment_date)} unpaid invoices carry a <span className="mono">payment_date</span>; no uniqueness gate</>} fix="SHA-256 collateral registry + status-based settlement" />
        <div className="grid g3"><div><div className="kpi"><div className="v c-red">{usd(dupUsd[2])}</div></div><div className="sub">USD collateral blocked from double funding ({dupUsd[1]} invoices)</div></div>
          <div><div className="kpi"><div className="v c-amber">{s.naive_dashboard_paid_pct.toFixed(0)}% → {s.paid_status_pct.toFixed(1)}%</div></div><div className="sub">Dashboard “paid” vs ledger truth</div></div>
          <div><div className="kpi"><div className="v c-cyan">{pct(overdueShare, 0)}</div></div><div className="sub">of blocked duplicate principal is Overdue: the double-pledge pattern</div></div></div>
        <div className="chip-row" style={{ marginTop: 12 }}>{s.duplicate_exposure.map((x: J) => <Badge key={x[0]} t="mut">{x[0]} {money(x[2], x[0])}</Badge>)}<Ev k="VERIFIED" /><Badge t="mut">no FX sum — rates not supplied</Badge></div>
      </Panel>

      <Panel glow title="② Fraud · accuracy-led evaluation on a 2.7% fraud base" right={<Link href="/fraud" className="btn sm ghost">Fraud ops view →</Link>}>
        <Flow problem="98% “accurate” model, fraud still leaks" cause="Predict-all-legit already scores 97.3%; browser nulls dropped as noise" fix="Cost-based scoring, SHAP reason codes, nulls kept" />
        <div className="grid g3"><div><div className="kpi"><div className="v c-green">{pct(f.recall)}</div></div><div className="sub">fraud caught on held-out window at {pct(f.precision)} precision</div></div>
          <div><div className="kpi"><div className="v c-cyan">{usd(f.net_benefit_gross_of_recovery)}</div></div><div className="sub">net benefit, gross of recovery ($18/review)</div></div>
          <div><div className="kpi"><div className="v c-violet">{num(f.reason_code_rows)}</div></div><div className="sub">SHAP reason codes issued on {num(f.flagged)} alerts · deterministic on re-run: {String(f.reason_code_deterministic)}</div></div></div>
        <div className="chip-row" style={{ marginTop: 12 }}><Ev k="SYNTHETIC" note="Every fraud has amount ≥2.41× its 30-day average; no legit txn exceeds 1.75×" /><Badge t="violet">Recoveries: {d.recovery.status.replace(/_/g, " ").toLowerCase()}</Badge></div>
      </Panel>

      <Panel glow title="③ Merchant Acquiring · revenue −1.4%" right={<Link href="/merchant" className="btn sm ghost">Merchant view →</Link>}>
        <Flow problem="Merchants sign with fintechs while kits are stuck in customs" cause="30-day activation clock starts at contract, not carrier delivery" fix="POD-anchored SLA clock + transit-risk alerts" />
        <div className="grid g3"><div><div className="kpi"><div className="v c-amber">{m.avg_pct_of_sla_burned_before_delivery}%</div></div><div className="sub">of the SLA window burned before the kit arrives (avg {m.avg_transit_days}d)</div></div>
          <div><div className="kpi"><div className="v c-red">{num(m.transit_alerts)}</div></div><div className="sub">of {num(m.kits)} real POS kits in transit ≥5 days — flagged</div></div>
          <div><div className="kpi"><div className="v c-violet">{m.max_transit_days}d</div></div><div className="sub">longest transit in extract</div></div></div>
        <div className="chip-row" style={{ marginTop: 12 }}><Ev k="VERIFIED" /><Badge t="violet">◌ Activation events: awaiting feed</Badge></div>
      </Panel>

      <Panel glow title="④ ATM cash · 38% idle cash and Sunday stockouts" right={<Link href="/atm" className="btn sm ghost">Cash & CIT view →</Link>}>
        <Flow problem="Idle cash and dry ATMs at once" cause={`Flat 30-day mean ×${d.assumptions.atm_legacy_buffer} ignores salary window (+) and weekends (+)`} fix="Conformal quantile forecast + capacity-constrained routes" />
        <div className="grid g3"><div><div className="kpi"><div className="v c-green">{pct(a.legacy.excess_cash_pct)} → {pct(a.q95.excess_cash_pct)}</div></div><div className="sub">excess cash at 95% service level (q85: {pct(a.q85.excess_cash_pct)})</div></div>
          <div><div className="kpi"><div className="v c-cyan">{pct(a.legacy.weekend_stockout_rate)} → {pct(a.q95.weekend_stockout_rate)}</div></div><div className="sub">weekend stockouts, same comparison</div></div>
          <div><div className="kpi"><div className="v c-violet">${a.q95.capital_cost_per_atm_day.toFixed(2)}</div></div><div className="sub">capital cost / ATM-day vs ${a.legacy.capital_cost_per_atm_day.toFixed(2)} legacy</div></div></div>
        <div className="chip-row" style={{ marginTop: 12 }}><Ev k="VERIFIED" note={`Backtest on last ${d.atm.test_days} days, ${d.atm.n_atms} ATMs`} /><Ev k="ASSUMPTION" note="Position = cash loaded; no balance feed" /><Badge t="mut">≈ {usd(yr(a.legacy.capital_cost_per_atm_day, a.q95.capital_cost_per_atm_day))}/yr if extrapolated to {num(d.atm.network_size)} ATMs</Badge></div>
      </Panel>
    </div>

    <div className="grid g21" style={{ marginTop: 16 }}>
      <Panel title="Truth ledger · what was reported vs what the data says" right={<div className="chip-row">{Object.entries(d.reconciliation).map(([k, v]) => <Badge key={k} t={RECON_TONE[k]}>{String(v)} {k.replace("_", " ").toLowerCase()}</Badge>)}</div>}>
        <div className="scroll"><table><thead><tr><th>Claim</th><th>Reported</th><th>Warehouse says</th><th>Status</th></tr></thead><tbody>
          {(g.data?.reconciliation ?? []).map((r: J) => <tr key={r.claim_id}><td>{r.claim}<div className="sub">{r.explanation}</div></td><td className="mono">{r.reported}</td><td className="mono">{r.verified}</td><td><Badge t={RECON_TONE[r.status]}>{r.status.replace("_", " ")}</Badge></td></tr>)}</tbody></table></div>
      </Panel>
      <Panel title="Decisions & data needed from you">
        <div style={{ display: "grid", gap: 10 }}>{gaps.map((x: J) => <div key={x.id} style={{ borderBottom: "1px solid var(--line)", paddingBottom: 9 }}>
          <div style={{ display: "flex", justifyContent: "space-between", gap: 8 }}><b style={{ fontSize: 13 }}>{x.id} · {x.item}</b><Badge t={STATE_BADGE[x.state][0]}>{STATE_BADGE[x.state][1]}</Badge></div><div className="sub" style={{ marginTop: 4 }}>{x.detail}</div></div>)}</div>
        <div className="callout info" style={{ marginTop: 12 }}>Policy §3.2 requires an 85th-percentile service level. Sunday stockouts trigger SLA penalties, so a higher level on salary/weekend days needs your approval as a policy variance. See the trade-off curve on the ATM page.</div>
      </Panel>
    </div>
  </Page>;
}
