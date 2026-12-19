"use client";
import { usd, pct, num, J } from "@/lib/api";
import { Badge, Panel } from "@/components/ui";

export function TomorrowPlan({ d }: { d: J }) {
  const p = d.priorities ?? {}, src = d.cash_sources ?? {}, est = src.ESTIMATE ?? 0, live = src.BALANCE_FEED ?? 0, total = est + live;
  const fb = d.policy_mode === "FALLBACK", stale = d.policy_mode !== d.plan_policy_mode;
  return <Panel title={`Cash plan for ${d.cit.plan_date}`} right={<div className="chip-row">{fb && <Badge t="red">fallback: legacy policy</Badge>}<Badge t={est ? "amber" : "green"}>{est ? "uses estimated cash" : "uses real balances"}</Badge></div>}>
    {fb && <div className="callout warn" style={{ marginBottom: 12 }}><b>The forecast is switched off for planning.</b> A named person activated the legacy policy fallback, so targets are the 30-day mean x buffer, not the forecast.{stale ? " This plan was built before that and has not been rebuilt yet: replan to apply it." : ""}</div>}
    <div className="grid g3">
      <div><div className="kpi"><div className="v c-red" style={{ fontSize: 26 }}>{num(p.URGENT ?? 0)}</div></div><div className="sub">urgent: measured balance is low, visit first{est > 0 && live === 0 ? ". Needs real balances." : ""}</div></div>
      <div><div className="kpi"><div className="v c-cyan" style={{ fontSize: 26 }}>{num(p.ROUTINE ?? 0)}</div></div><div className="sub">routine top-up</div></div>
      <div><div className="kpi"><div className="v c-mut" style={{ fontSize: 26 }}>{num(p.SKIP ?? 0)}</div></div><div className="sub">no visit needed</div></div></div>
    {est > 0 && <div className="callout" style={{ marginTop: 12 }}><b>{num(est)} of {num(total)} ATMs are planned from an estimate.</b> We do not receive the cash left in each machine, so we estimate it from yesterday's plan and withdrawals. {d.feeds.balance_feed === "LIVE" ? `Real balances cover ${num(live)} ATMs.` : "Once the vault balance feed is connected, real balances replace the estimate automatically."}</div>}
    {d.urgent.length > 0 && <div className="scroll" style={{ maxHeight: 220, marginTop: 10 }}><table><thead><tr><th>ATM</th><th className="num">Cash held</th><th className="num">Needed tomorrow</th><th className="num">Load</th><th>Based on</th></tr></thead><tbody>
      {d.urgent.map((u: J) => <tr key={u.atm_id}><td className="mono">{u.atm_id}</td><td className="num">{usd(u.available)}</td><td className="num">{usd(u.target)}</td><td className="num"><b>{usd(u.cash_to_load)}</b></td><td className="sub">{u.cash_source === "BALANCE_FEED" ? "real balance" : "estimate"}</td></tr>)}</tbody></table></div>}
    <div className="sub" style={{ marginTop: 10 }}>Need = {fb ? "legacy position (30-day mean x buffer)" : "forecast"} + safety stock − cash held. Routes are built per cluster of nearby ATMs, ordered by nearest neighbour and improved with 2-opt. This respects stops per truck, truck capacity and shift length. It does not yet know service windows, vault limits or staffing, because that data is not available.</div></Panel>;
}

export function AfterDispatch({ d }: { d: J }) {
  const f = d.feeds, o = (d.outcomes ?? [])[0];
  const waiting = f.execution_feed !== "LIVE";
  const syn = (f.synthetic_balances ?? 0) + (f.synthetic_executions ?? 0) + (f.synthetic_route_actuals ?? 0) + (f.synthetic_stockouts ?? 0);
  return <Panel title="What happened after the trucks went out" right={<div className="chip-row">{syn > 0 && <Badge t="violet">synthetic mock data</Badge>}<Badge t={waiting ? "amber" : "green"}>{waiting ? "waiting for dispatch data" : "live"}</Badge></div>}>
    {syn > 0 && <div className="callout warn" style={{ marginBottom: 10 }}><b>Mock rows are loaded.</b> They are invented to exercise the flow and are not Apex Meridian data. Anything below that comes from them describes the mock pack, not the business, and the feeds still count as not received.</div>}
    {waiting && <div className="sub">We do not yet receive what each truck actually loaded, the kilometres driven, or when an ATM ran dry. Without this we can compare the plan with the forecast but not with reality. Once these feeds arrive, this panel shows loaded vs planned cash, actual vs planned cost, stockouts and idle cash, and feeds the next forecast.</div>}
    <table style={{ marginTop: 8 }}><tbody>{[["Cash balance feed", f.balances, f.synthetic_balances], ["Truck load records", f.executions, f.synthetic_executions], ["Route actuals (km, cost)", f.route_actuals, f.synthetic_route_actuals], ["Stockout events", f.stockouts, f.synthetic_stockouts]].map(([l, n, m]: any) =>
      <tr key={l}><td>{l}</td><td className="num"><b>{num(n)}</b></td><td>{n > 0 ? <Badge t="green">loaded</Badge> : m > 0 ? <Badge t="violet">{num(m)} mock rows only</Badge> : <Badge t="amber">not received</Badge>}</td></tr>)}</tbody></table>
    {o && o.executed_stops > 0 && <div style={{ marginTop: 12 }}><b>Latest plan ({String(o.plan_date).slice(0, 10)}){syn > 0 ? " · includes synthetic mock rows" : ""}</b><table><tbody>
      <tr><td>Stops completed</td><td className="num">{num(o.executed_stops)} of {num(o.planned_stops)}</td></tr>
      <tr><td>Cash loaded vs planned</td><td className="num">{usd(o.loaded_cash)} vs {usd(o.planned_cash)}</td></tr>
      {o.actual_km != null && <tr><td>Distance actual vs planned</td><td className="num">{num(o.actual_km, 0)} vs {num(o.planned_km, 0)} km</td></tr>}
      {o.actual_cost != null && <tr><td>Truck cost actual vs planned</td><td className="num">{usd(o.actual_cost)} vs {usd(o.planned_cost)}</td></tr>}
      <tr><td>ATMs that ran dry</td><td className="num">{num(o.stockout_atms)}</td></tr>
      {o.avg_closing_balance != null && <tr><td>Average cash left at close</td><td className="num">{usd(o.avg_closing_balance)}</td></tr>}
      {o.realized_service_level != null && <tr><td>{d.policy_mode === "FALLBACK" ? "Days the plan covered demand (legacy policy now; earlier days may be forecast-based)" : "Days the forecast covered demand"}</td><td className="num">{pct(o.realized_service_level, 0)} (target {pct(d.assumptions.atm_service_level, 0)})</td></tr>}</tbody></table></div>}
  </Panel>;
}
