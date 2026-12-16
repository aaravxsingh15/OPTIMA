"use client";
import { useState } from "react";
import { Badge, Button, Card, Empty, NumField, PageHead, Stat, WithData } from "@/components/ui";
import { useOptima } from "@/hooks/useOptima";
import { label, money, num, pct } from "@/lib/format";
import type { Recommendation } from "@/types";

const List = ({ title, items }: { title: string; items: string[] }) => <div><h4 className="text-xs font-semibold text-muted">{title}</h4><ul className="mt-1 list-disc space-y-0.5 pl-4 text-sm">{items.map((i) => <li key={i}>{i}</li>)}</ul></div>;

function Rec({ r, cur }: { r: Recommendation; cur: string }) {
  const { config, update, loading } = useOptima();
  const [one, setOne] = useState(r.implementation_cost.one_time ?? undefined);
  const [rec, setRec] = useState(r.implementation_cost.recurring ?? undefined);
  const bc = r.business_case;
  return (
    <Card>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0"><div className="flex flex-wrap items-center gap-2"><Badge tone={r.priority}>{r.priority} priority</Badge><span className="text-xs text-muted">{r.category}</span></div><h2 className="mt-1.5 text-lg font-semibold text-navy">{r.title}</h2><p className="mt-1 max-w-3xl text-sm">{r.problem}</p></div>
        <div className="sm:text-right"><div className="text-xs text-muted">Estimated annual saving</div><div className="text-xl font-semibold text-navy">{r.annual_savings === null ? "Not claimed" : money(r.annual_savings, cur)}</div></div>
      </div>
      <p className="mt-3 rounded-md bg-slate-50 p-3 text-sm"><strong className="text-navy">Do this:</strong> {r.intervention} <span className="text-muted">{r.estimated_impact}</span></p>
      <div className="mt-4 grid gap-4 md:grid-cols-2 xl:grid-cols-4"><List title="Evidence" items={r.supporting_data} /><List title="Assumptions" items={r.assumptions} /><List title="Risks and limits" items={r.risks} /><List title="Track success with" items={r.success_metrics} /></div>
      {r.annual_savings !== null && <div className="mt-4 flex flex-wrap items-end gap-3 border-t border-line pt-4">
        <div className="w-40"><NumField label={`One-time cost (${cur})`} min={0} value={one} onChange={setOne} /></div><div className="w-40"><NumField label={`Yearly cost (${cur})`} min={0} value={rec} onChange={setRec} /></div>
        <Button kind="ghost" disabled={loading || one === undefined || one < 0 || (rec ?? 0) < 0} onClick={() => update({ implementation_costs: { ...config.implementation_costs, [r.id]: { one_time: one, recurring: rec } } })}>Work out net benefit</Button>
        {bc ? <p className="text-sm">First-year net benefit <strong>{money(bc.first_year_net_benefit, cur)}</strong>, ROI <strong>{bc.roi_first_year_pct === null ? "undefined without a cost" : pct(bc.roi_first_year_pct, 0)}</strong>, payback <strong>{bc.payback_months === null ? "never" : `${num(bc.payback_months)} months`}</strong></p> : <p className="text-sm text-muted">Enter your own cost estimate to see net benefit, ROI and payback.</p>}
      </div>}
    </Card>
  );
}

export default function Page() {
  const { update, loading } = useOptima();
  const [edit, setEdit] = useState<Record<string, number> | null>(null);
  return <WithData>{(d) => {
    const R = d.recommendations, a = edit ?? R.assumptions;
    return <>
      <PageHead title="Recommendations">{R.note}</PageHead>
      <div className="mb-4 grid gap-3 sm:grid-cols-3"><Stat label="Recommendations" value={R.items.length} sub={`${R.items.filter((r) => r.priority === "High").length} high priority`} /><Stat label="Combined annual saving" value={money(R.total_annual_savings, d.currency, true)} sub="estimate, before implementation cost" tip={d.kpi_definitions.realizable_savings} /><Stat label="With your cost estimates" value={R.items.filter((r) => r.business_case).length} sub={`of ${R.items.filter((r) => r.annual_savings !== null).length} with a saving`} /></div>
      <details className="mb-4 rounded-lg border border-line bg-white p-4"><summary className="text-sm font-semibold text-navy">Change the assumptions behind these figures</summary>
        <div className="mt-3 grid grid-cols-2 gap-3 lg:grid-cols-5">{Object.entries(a).map(([k, v]) => <NumField key={k} label={`${label(k)} (%)`} min={0} max={100} value={v} onChange={(x) => setEdit({ ...a, [k]: x ?? 0 })} />)}</div>
        <div className="mt-3 flex gap-2"><Button disabled={loading} onClick={() => update({ assumptions: a })}>Apply</Button><Button kind="ghost" disabled={loading} onClick={() => { setEdit(null); update({ assumptions: {} }); }}>Use defaults</Button></div>
        <p className="mt-2 text-xs text-muted">Defaults are illustrative planning values, not benchmarks.</p>
      </details>
      {R.items.length ? <div className="space-y-4">{R.items.map((r) => <Rec key={`${d.source.name}${r.id}`} r={r} cur={d.currency} />)}</div> : <Empty>No rule was triggered. This process is within every threshold.</Empty>}
    </>;
  }}</WithData>;
}
