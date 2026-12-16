"use client";
import { useState } from "react";
import { C, HBars, Waterfall } from "@/components/charts";
import { Button, Card, Empty, NumField, PageHead, Stat, Table, WithData } from "@/components/ui";
import { useOptima } from "@/hooks/useOptima";
import { int, money, num, pct } from "@/lib/format";
import type { Analysis } from "@/types";

function Delay({ d }: { d: Analysis }) {
  const { config, update, loading } = useOptima();
  const [a, setA] = useState(config.cost_assumptions);
  const x = d.cost.delay, cur = d.currency;
  return (
    <Card title="Cost of delay" note={x.note}>
      <div className="grid gap-3 sm:grid-cols-2"><NumField label={`Delay cost per waiting hour (${cur})`} min={0} value={a.delay_cost_per_hour} onChange={(v) => setA({ ...a, delay_cost_per_hour: v })} /><NumField label={`Penalty per SLA breach (${cur})`} min={0} value={a.sla_penalty_per_breach} onChange={(v) => setA({ ...a, sla_penalty_per_breach: v })} /></div>
      <div className="mt-3"><Button disabled={loading} onClick={() => update({ cost_assumptions: a })}>Calculate</Button></div>
      <div className="mt-4"><Table head={["Item", "Quantity", "Estimated cost"]} align={["l", "r", "r"]} rows={[["Waiting hours (opportunity cost)", int(x.waiting_hours), x.delay_opportunity_cost === null ? "Enter a rate" : money(x.delay_opportunity_cost, cur)], ["SLA breaches", int(x.sla_breaches), x.sla_penalty_cost === null ? "Enter a penalty" : money(x.sla_penalty_cost, cur)]]} /></div>
    </Card>
  );
}

export default function CostPage() {
  return <WithData>{(d) => {
    const c = d.cost, cur = d.currency, m = (v: number) => money(v, cur, true);
    return <>
      <PageHead title="Cost Intelligence">Direct expenditure recorded in the log, kept separate from estimated opportunity cost. Amounts are shown in {cur} as supplied; no conversion is applied.</PageHead>
      {!c.available ? <Empty>{c.reason}</Empty> : <>
        <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Stat label="Total direct cost" value={money(c.total_cost, cur, true)} sub={`${pct(c.coverage_pct, 0)} of events have a cost`} tip={`Basis: ${c.basis}. The two are never added together.`} />
          <Stat label="Cost per case" value={money(c.cost_per_case, cur)} sub={`Median ${money(c.median_cost_per_case, cur)}`} />
          <Stat label="Rework cost" value={money(c.rework_cost, cur, true)} sub={`${pct(c.rework_share_pct)} of direct cost`} tip="Cost of events marked as rework, or repeated activities if no rework field exists." />
          <Stat label="Cost variability" value={num(c.variability.cv, 2)} sub={`5th to 95th percentile: ${money(c.variability.p5, cur)} to ${money(c.variability.p95, cur)}`} tip="Standard deviation divided by mean of cost per case." />
        </div>
        <div className="grid gap-4 xl:grid-cols-2">
          <Card title="How direct cost builds up" note="First-time work by activity, then all rework. Bars add up to the total."><Waterfall label="Operational cost waterfall" steps={c.waterfall} fmt={m} /></Card>
          <Card title="Cost by department">{c.by_department.length ? <HBars label="Cost by department" stacked data={c.by_department.map((x) => ({ name: x.name, first: x.cost - x.rework_cost, rework: x.rework_cost }))} series={[{ key: "first", name: "First-time work", color: C.blue }, { key: "rework", name: "Rework", color: C.amber }]} fmt={m} /> : <p className="text-sm text-muted">No department field was supplied.</p>}</Card>
          <Delay key={d.source.name} d={d} />
          <Card title="Unused capacity" note={c.capacity.note}>{c.capacity.available && c.capacity.departments ? <><p className="mb-2 text-sm">Estimated opportunity value: <strong>{money(c.capacity.unused_capacity_cost, cur)}</strong></p><Table head={["Department", "People", "Utilisation", "Unused hours", "Value"]} align={["l", "r", "r", "r", "r"]} rows={c.capacity.departments.map((x) => [x.department, x.headcount, pct(100 * x.utilisation, 0), int(x.idle_h), money(x.unused_capacity_cost, cur)])} /></> : <p className="text-sm text-muted">Needs department, employee or resource, and hourly cost fields.</p>}</Card>
          <Card title="Cost by activity" className="xl:col-span-2"><Table head={["Activity", "Events", "Total", "Share", "Average", "Of which rework", "Variation (CV)"]} align={["l", "r", "r", "r", "r", "r", "r"]} rows={c.by_activity.map((x) => [x.name, int(x.events), money(x.cost, cur), pct(x.share_pct), money(x.avg_cost, cur), money(x.rework_cost, cur), num(x.cv, 2)])} /></Card>
        </div>
      </>}
    </>;
  }}</WithData>;
}
