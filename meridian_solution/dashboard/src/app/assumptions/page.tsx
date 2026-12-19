"use client";
import { useApi, J } from "@/lib/api";
import { Page, Panel, Loading, ApiError, Badge, Tone } from "@/components/ui";

const TONE: Record<string, Tone> = { POLICY: "green", INTERVIEW: "cyan", ASSUMPTION: "amber" };
const LABEL: Record<string, string> = { POLICY: "Company policy", INTERVIEW: "Told to us by the business", ASSUMPTION: "Our assumption: please confirm" };

export default function Assumptions() {
  const r = useApi<J[]>("/api/assumptions");
  if (r.err) return <Page title="Assumptions" sub="" health={false}><ApiError e={r.err} /></Page>;
  if (!r.data) return <Page title="Assumptions" sub="Loading…"><Loading n={2} /></Page>;
  return <Page title="Assumptions" sub="The business inputs behind every number. Each one has an owner. Change the value in the database table ctrl.assumption and re-run the pipeline to update the results.">
    <Panel><table><thead><tr><th>Input</th><th className="num">Value</th><th>Unit</th><th>Owner</th><th>Where it comes from</th><th>Status</th></tr></thead>
      <tbody>{r.data.map((x) => <tr key={x.key}><td>{x.label}</td><td className="num"><b>{Number(x.value).toLocaleString("en-US")}</b></td><td>{x.unit}</td><td>{x.owner}</td><td>{x.source}</td><td><Badge t={TONE[x.kind]}>{LABEL[x.kind]}</Badge></td></tr>)}</tbody></table></Panel>
  </Page>;
}
