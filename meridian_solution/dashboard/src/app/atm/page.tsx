"use client";
import { useState } from "react";
import { useApi, usd, pct, num, J } from "@/lib/api";
import { Page, Panel, Badge, Ev, Flow, Loading, ApiError } from "@/components/ui";
import { TomorrowPlan, AfterDispatch } from "@/components/AtmPlan";
import { Frontier, Lines, RouteMap, pal } from "@/components/charts";

export default function ATM() {
  const a = useApi<J>("/api/atm"); const [sl, setSl] = useState(0.95); const [cl, setCl] = useState<number | null>(null);
  if (a.err) return <Page title="ATM & Cash-in-Transit" sub="" health={false}><ApiError e={a.err} /></Page>;
  if (!a.data) return <Page title="ATM & Cash-in-Transit" sub="Loading…"><Loading n={3} /></Page>;
  const d = a.data, L = d.legacy, F: J = d.frontier.find((x: J) => x.service_level === sl), cit = d.cit, A = d.assumptions, W = d.weekend_dry;
  const yr = (L.capital_cost_per_atm_day - F.capital_cost_per_atm_day) * 365 * d.network_size;
  const delta = (leg: number, now: number, lowerBetter = true) => { const better = lowerBetter ? now < leg : now > leg; return <span className={better ? "c-green" : "c-red"}>{pct(leg)} → <b>{pct(now)}</b></span>; };
  return <Page title="ATM & Cash-in-Transit" sub={<>Cash positions come from a conformal quantile forecast that knows the salary window and the weekend, and the plan is routed with hard capacity limits — instead of a flat 30-day average padded by 40%.</>}>
    <Flow problem={<>{pct(L.excess_cash_pct, 0)} of loaded cash sat idle, yet {W.legacy_atms} of {W.tested} ATMs ran dry at least once on a weekend (last {d.test_days} days)</>} cause={<>A flat 30-day average × {A.atm_legacy_buffer} ignores salary days and weekends (weekend dry-run rate {pct(L.weekend_stockout_rate, 0)})</>} fix={<>Forecast each ATM at a service level you choose, and plan routes of at most {A.cit_max_stops} stops</>} />
    <div className="grid g2" style={{ marginBottom: 16 }}><TomorrowPlan d={d} /><AfterDispatch d={d} /></div>
    <div className="grid g2">
      <Panel glow title="Choose your risk: service-level frontier" right={<Ev k="VERIFIED" note={`Backtest, last ${d.test_days} days, ${d.n_atms} ATMs`} />}>
        <Frontier pts={d.frontier} legacy={L} sel={sl} onSel={setSl} />
        <div className="chip-row" style={{ marginTop: 10 }}>{d.frontier.map((x: J) => <button key={x.service_level} className={`btn sm ${x.service_level === sl ? "on" : "ghost"}`} onClick={() => setSl(x.service_level)}>q{Math.round(x.service_level * 100)}{x.service_level === A.atm_service_level ? " · policy floor" : ""}</button>)}</div></Panel>
      <Panel title={`At q${Math.round(sl * 100)} vs legacy policy`} right={<Badge t="mut">test {d.test_window[0]} → {d.test_window[1]}</Badge>}>
        <table><thead><tr><th>Metric</th><th>Legacy → Model</th></tr></thead><tbody>
          <tr><td>Overall stockout rate</td><td>{delta(L.stockout_rate, F.stockout_rate)}</td></tr><tr><td>Weekend stockouts</td><td>{delta(L.weekend_stockout_rate, F.weekend_stockout_rate)}</td></tr>
          <tr><td>Salary-window stockouts</td><td>{delta(L.salary_stockout_rate, F.salary_stockout_rate)}</td></tr><tr><td>Excess idle cash</td><td>{delta(L.excess_cash_pct, F.excess_cash_pct)}</td></tr>
          <tr><td>Capital cost / ATM-day ({pct(A.atm_cost_of_capital)})</td><td><span className="c-green">${L.capital_cost_per_atm_day.toFixed(2)} → <b>${F.capital_cost_per_atm_day.toFixed(2)}</b></span></td></tr></tbody></table>
        {d.policy_mode === "FALLBACK" && <div className="callout warn" style={{ marginTop: 12 }}><b>These are the forecast&apos;s test-window results.</b> While the legacy-policy fallback is active, the live plan does not get them.</div>}
        <div className="callout" style={{ marginTop: 12 }}><b>Indicative annual capital saving: {usd(yr)}</b> if this held across {num(d.network_size)} ATMs. Extrapolated from {d.n_atms} ATMs, assumes position = cash loaded (no balance feed); treat as a hypothesis, not a forecast.</div>
        {sl < 0.9 && <div className="callout bad" style={{ marginTop: 10 }}>At q{Math.round(sl * 100)} weekend stockouts are {pct(F.weekend_stockout_rate)} — about the same as legacy. Policy sets 85% as the floor; Sunday penalties argue for 90–95% on peak days (needs a policy variance).</div>}</Panel></div>

    <div className="grid g21" style={{ marginTop: 16 }}>
      <Panel title="Network cash position vs actual demand" right={<Ev k="VERIFIED" />}><Lines x={d.series.map((s: J) => s.log_date)} series={[{ name: "Actual withdrawals", values: d.series.map((s: J) => s.actual), color: "#e8eeff" }, { name: "Legacy position", values: d.series.map((s: J) => s.legacy), color: "#ff5577", dash: true }, { name: "Model q85 position", values: d.series.map((s: J) => s.model), color: "#4de3ff" }]} />
        <div className="sub" style={{ marginTop: 6 }}>In the test window, legacy sits far above demand every day (idle cash) yet is blind to spikes; the model tracks the weekly and salary rhythm.</div></Panel>
      <Panel title={`Next-day dispatch · ${["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday","Sunday"][(new Date(cit.plan_date + "T00:00:00Z").getUTCDay() + 6) % 7]}${cit.is_salary_window ? " (salary window)" : ""}${cit.is_weekend ? " (weekend)" : ""}`} right={<Badge t="amber">{cit.plan_date}</Badge>}>
        <div className="kpi"><div className="v c-cyan">{num(cit.atms_planned)}</div><div className="l">ATMs routed in {cit.routes.length} trucks · max {cit.max_stops} stops (limit 18)</div></div>
        <div className="grid g2" style={{ marginTop: 10 }}><div><div className="kpi"><div className="v" style={{ fontSize: 20 }}>{usd(cit.total_truck_cost)}</div></div><div className="sub">truck cost (${A.cit_truck_day}/day + ${A.cit_per_mile.toFixed(2)}/mile)</div></div><div><div className="kpi"><div className="v" style={{ fontSize: 20 }}>{num(cit.total_km)} km</div></div><div className="sub">total route distance</div></div></div>
        <div className="callout info" style={{ marginTop: 12 }}>{d.policy_mode === "FALLBACK" ? <>Planned <b>{usd(cit.cash_to_load_model)}</b> under the legacy policy (fallback active), the same as the legacy position <b>{usd(cit.cash_to_load_legacy)}</b>. The forecast is switched off, so this plan gets none of its extra cash on high-demand days or its savings on the others.</> : <>Model plans <b>{usd(cit.cash_to_load_model)}</b> vs legacy <b>{usd(cit.cash_to_load_legacy)}</b> — more cash on a salary Sunday, because demand really is higher. Savings come from the other days.</>}</div>
        <div className="chip-row" style={{ marginTop: 10 }}>{cit.violations.length === 0 ? <Badge t="green">0 constraint violations</Badge> : <Badge t="red">{cit.violations.length} violations</Badge>}<Ev k="ASSUMPTION" note={`Road factor ${A.cit_road_factor}, ${A.cit_speed_kmh} km/h, ${Math.round(A.cit_service_h * 60)} min/stop, ${usd(A.cit_truck_capacity)} truck cap, depot at network centroid`} /></div></Panel></div>

    <div className="grid g2" style={{ marginTop: 16 }}>
      <Panel title="Route map · click a cluster to isolate" right={<button className="btn sm ghost" onClick={() => setCl(null)}>Show all</button>}><RouteMap atms={cit.atm_points} routes={cit.routes} depot={cit.depot} selected={cl} onSelect={setCl} /></Panel>
      <Panel title="Truck routes" right={<Ev k="BUILT" />}><div className="scroll" style={{ maxHeight: 440 }}><table><thead><tr><th>Cluster</th><th className="num">Stops</th><th className="num">km</th><th className="num">Cash</th><th className="num">Hours</th><th className="num">Cost</th></tr></thead><tbody>
        {cit.routes.map((r: J) => <tr key={r.cluster} onClick={() => setCl(cl === r.cluster ? null : r.cluster)} style={{ cursor: "pointer", background: cl === r.cluster ? "rgba(77,227,255,.08)" : undefined }}>
          <td><span style={{ display: "inline-block", width: 10, height: 10, borderRadius: 3, background: pal(r.cluster), marginRight: 8 }} />Route {r.cluster + 1}</td><td className="num">{r.stops}</td><td className="num mono">{r.km.toFixed(0)}</td><td className="num mono">{usd(r.cash)}</td><td className="num mono">{r.hours.toFixed(1)}</td><td className="num mono">{usd(r.truck_cost)}</td></tr>)}</tbody></table></div>
        <div className="sub" style={{ marginTop: 10 }}>Clusters are hard-capped at {A.cit_max_stops} ATMs (balanced k-means), routed with nearest-neighbour + 2-opt, and checked against truck capacity and an assumed {A.cit_shift_h}-hour shift. Full-network and loaded-balance feeds are still needed to replace the carry-over twin.</div></Panel></div>
  </Page>;
}
