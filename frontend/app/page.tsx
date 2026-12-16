"use client";
import Link from "next/link";
import { C, HBars, Trend } from "@/components/charts";
import { Badge, Card, PageHead, Stat, Table, WithData } from "@/components/ui";
import { hours, int, money, num, pct } from "@/lib/format";

export default function Overview() {
  return <WithData>{(d) => {
    const k = d.kpis, t = d.kpi_definitions, s = d.process.summary, top = d.bottlenecks.items[0], cur = d.currency;
    return <>
      <PageHead title="Executive Overview">{d.source.name}: {int(s.cases)} cases and {int(s.events)} events from {d.quality.date_range[0].slice(0, 10)} to {d.quality.date_range[1].slice(0, 10)}.</PageHead>
      <section className="mb-4 rounded-lg bg-navy p-5 text-white">
        <h2 className="text-lg font-semibold">{top.activity} constrains this process most</h2>
        <p className="mt-1.5 max-w-4xl text-sm leading-relaxed text-slate-200">Cases wait a median of {hours(top.median_wait_h)} before it, and it is the largest time contributor in {pct(100 * top.critical_share, 0)} of cases. An average case takes {hours(s.avg_cycle_h)} but contains only {hours(s.avg_active_h)} of active work. <Link className="font-medium text-teal-300 underline" href="/bottlenecks">See the evidence</Link></p>
      </section>
      <div className="mb-4 grid grid-cols-1 gap-3 min-[440px]:grid-cols-2 xl:grid-cols-4">
        <Stat label="Total operational cost" value={money(k.total_cost, cur, true)} sub={d.cost.available ? `${money(d.cost.cost_per_case, cur)} per case` : "No cost fields supplied"} tip={t.total_cost} />
        <Stat label="Average cycle time" value={hours(k.avg_cycle_h)} sub={`Median ${hours(s.median_cycle_h)}`} tip={t.avg_cycle_h} />
        <Stat label="Throughput" value={`${num(k.throughput_per_day)} / day`} sub={`${int(s.cases)} cases over ${int(s.span_days)} days`} tip={t.throughput_per_day} />
        <Stat label="SLA compliance" value={pct(k.sla_compliance_pct)} sub={s.sla.available ? `${int(s.sla.violations)} breaches` : "No SLA field supplied"} tip={t.sla_compliance_pct} />
        <Stat label="Rework rate" value={pct(k.rework_case_rate_pct)} sub="of cases" tip={t.rework_case_rate_pct} />
        <Stat label="Identified bottlenecks" value={k.bottlenecks} sub={`of ${s.activities} activities`} tip={t.bottlenecks} />
        <Stat label="Potential capacity recovery" value={`${int(k.capacity_recovery_h)} h`} sub="per year, estimate" tip={t.capacity_recovery_h} />
        <Stat label="Estimated realizable savings" value={money(k.realizable_savings, cur, true)} sub="per year, before implementation cost" tip={t.realizable_savings} />
      </div>
      <div className="grid gap-4 xl:grid-cols-2">
        <Card title="Bottleneck score by activity" note="0 to 100, relative to other activities in this process."><HBars label="Bottleneck score by activity" data={d.bottlenecks.items.map((b) => ({ name: b.activity, score: b.score }))} series={[{ key: "score", name: "Score", color: C.blue }]} fmt={(v) => num(v, 0)} /></Card>
        <Card title="Cases completed per month" note="First and last months may be incomplete."><Trend label="Cases completed per month" data={d.process.monthly.map((m) => ({ ...m }))} x="month" y="completed" name="Completed cases" fmt={int} /></Card>
        <Card title="Highest-priority recommendations" className="xl:col-span-2" action={<Link href="/recommendations" className="text-sm font-medium text-blue underline">View all</Link>}>
          <Table head={["Priority", "Recommendation", "Finding", "Estimated annual saving"]} align={["l", "l", "l", "r"]} rows={d.recommendations.items.slice(0, 4).map((r) => [<Badge key="b" tone={r.priority}>{r.priority}</Badge>, r.title, r.problem, r.annual_savings === null ? "Not claimed" : money(r.annual_savings, cur)])} />
        </Card>
      </div>
    </>;
  }}</WithData>;
}
