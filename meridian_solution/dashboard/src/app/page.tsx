"use client";
import Link from "next/link";
import { ReactNode } from "react";
import { useApi, usd, pct, num, J } from "@/lib/api";
import { Page, Panel, Loading, ApiError } from "@/components/ui";

type CardProps = { role: string; problem: string; value: ReactNode; label: ReactNode; detail: ReactNode; href: string; cta: string; tone?: string };
const Card = ({ role, problem, value, label, detail, href, cta, tone = "cyan" }: CardProps) => (
  <Panel className="kpi">
    <div className="l" style={{ textTransform: "uppercase", letterSpacing: ".6px", fontSize: 11 }}>{role}</div>
    <div style={{ margin: "6px 0 12px", fontSize: 14, lineHeight: 1.45 }}>{problem}</div>
    <div className={`v c-${tone}`}>{value}</div>
    <div className="l">{label}</div>
    <div className="sub" style={{ marginTop: 8 }}>{detail}</div>
    <div style={{ marginTop: 14 }}><Link href={href} className="btn sm">{cta}</Link></div>
  </Panel>
);

export default function Home() {
  const o = useApi<J>("/api/overview"); const a = useApi<J>("/api/atm");
  if (o.err) return <Page title="Home" sub="" health={false}><ApiError e={o.err} /></Page>;
  if (!o.data || !a.data) return <Page title="Home" sub="Loading…"><Loading n={3} /></Page>;
  const d = o.data, A = a.data, W = A.weekend_dry, usdDup = d.scf.duplicate_exposure.find((x: J) => x[0] === "USD");
  const open = d.hitl.OPEN ?? 0, warn = d.monitor.WARN + d.monitor.ESCALATE;
  return <Page title="Home" sub="Pick your role. Each card shows the problem, today's number from live data, and where to act.">
    <div className="grid g3">
      <Card role="Finance / CFO" problem="Are we funding invoices that were already funded elsewhere?"
        value={num(d.gate.BLOCK_DUPLICATE_COLLATERAL)} label="duplicate invoices stopped before funding"
        detail={<>{usdDup ? `${usd(usdDup[2])} in USD alone. ` : ""}Other currencies are on the detail page.</>} href="/cfo" cta="See finance summary" tone="green" />
      <Card role="Invoice underwriting" problem="Which invoices need a person to decide before we advance money?"
        value={num(open)} label="cases waiting for your decision"
        detail="Duplicates and high late-delivery risk are queued here with the reason for each." href="/scf" cta="Review the queue" tone={open ? "amber" : "green"} />
      <Card role="Fraud operations" problem="Which card transactions should we stop or check?"
        value={num(d.recovery.alerts)} label="transactions flagged for review"
        detail={<>Estimated loss prevented {usd(d.fraud.prevented_loss)} against {usd(d.fraud.review_cost)} of review cost. Recovered money is not loaded yet, so this is before recoveries.</>} href="/fraud" cta="Open flagged transactions" tone="red" />
      <Card role="Merchant onboarding" problem="Which merchants will miss their activation window because the terminal is stuck in transit?"
        value={num(d.merchant.transit_alerts)} label={<>of {num(d.merchant.kits)} terminal kits are late in transit</>}
        detail={<>Average delivery takes {d.merchant.avg_transit_days} days, which uses {d.merchant.avg_pct_of_sla_burned_before_delivery}% of the activation window before the merchant has the device.</>} href="/merchant" cta="See late kits" tone="amber" />
      <Card role="ATM & cash operations" problem="Which ATMs run out of cash while other cash sits idle?"
        value={`${W.legacy_atms} of ${W.tested}`} label={`ATMs ran dry on a weekend in the last ${A.test_days} days (current rule)`}
        detail={<>With the forecast it is {W.model_atms}. Idle cash falls from {pct(A.legacy.excess_cash_pct, 0)} to {pct(A.model.excess_cash_pct, 0)}. Based on {A.n_atms} of {num(A.network_size)} ATMs.</>} href="/atm" cta="Plan cash and routes" tone="cyan" />
      <Card role="Risk & compliance" problem="Are the models still behaving, and is anything waiting for sign-off?"
        value={warn === 0 ? "All clear" : num(warn)} label={warn === 0 ? `${d.monitor.OK} monitors normal` : "monitors need attention"}
        detail="Model cards, access rules and data checks are on the governance page." href="/governance" cta="Open controls" tone={warn ? "red" : "green"} />
    </div>
    <div className="callout info" style={{ marginTop: 18 }}>Every number here is calculated from the loaded data when the pipeline runs. The business inputs behind them (costs, limits, policy thresholds) are listed with their owner and source on the <Link href="/assumptions"><b>Assumptions</b></Link> page. Where a data feed is still missing, the page says so.</div>
  </Page>;
}
