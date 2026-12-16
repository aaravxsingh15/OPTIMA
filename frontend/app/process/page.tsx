"use client";
import dynamic from "next/dynamic";
import { useState } from "react";
import { C, HBars, Heatmap, Histogram } from "@/components/charts";
import { Button, Card, inputCls, PageHead, Select, Stat, Table, WithData } from "@/components/ui";
import { useOptima } from "@/hooks/useOptima";
import { hours, int, num, pct, short } from "@/lib/format";
import type { Analysis, Filters } from "@/types";

const FlowGraph = dynamic(() => import("@/components/FlowGraph"), { ssr: false, loading: () => <div className="h-[460px] rounded-md bg-slate-100" /> });

function FilterBar({ d }: { d: Analysis }) {
  const { config, update, loading } = useOptima();
  const [f, setF] = useState<Filters>(config.filters);
  const [variants] = useState(d.process.variants);
  const set = (k: keyof Filters) => (v: string) => setF({ ...f, [k]: v || undefined });
  return (
    <form className="mb-4 rounded-lg border border-line bg-white p-4" onSubmit={(e) => { e.preventDefault(); update({ filters: f }); }}>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <Select label="Department" any="All" value={f.department ?? ""} onChange={set("department")} options={d.filter_options.departments} />
        <Select label="Activity" any="All" value={f.activity ?? ""} onChange={set("activity")} options={d.filter_options.activities} />
        <Select label="Priority" any="All" value={f.priority ?? ""} onChange={set("priority")} options={d.filter_options.priorities} />
        <Select label="Process variant" any="All" value={f.variant ?? ""} onChange={set("variant")} options={variants.map((v, i): [string, string] => [v.variant, `#${i + 1}, ${int(v.cases)} cases: ${short(v.variant, 60)}`])} />
        <label className="text-xs font-medium text-muted">Case ID<input className={`${inputCls} mt-1`} value={f.case_id ?? ""} onChange={(e) => set("case_id")(e.target.value)} /></label>
        <label className="text-xs font-medium text-muted">Started from<input type="date" className={`${inputCls} mt-1`} value={f.date_from ?? ""} onChange={(e) => set("date_from")(e.target.value)} /></label>
        <label className="text-xs font-medium text-muted">Started until<input type="date" className={`${inputCls} mt-1`} value={f.date_to ?? ""} onChange={(e) => set("date_to")(e.target.value)} /></label>
        <div className="flex items-end gap-2"><Button type="submit" disabled={loading}>Apply filters</Button><Button kind="ghost" disabled={loading} onClick={() => { setF({}); update({ filters: {} }); }}>Reset</Button></div>
      </div>
      <p className="mt-2 text-xs text-muted">Filters keep matching cases whole and apply to every page, so flows are never cut short.</p>
    </form>
  );
}

function Flow({ d }: { d: Analysis }) {
  const p = d.process, max = Math.max(...p.edges.map((e) => e.frequency), 1);
  const [share, setShare] = useState(0);
  const [sel, setSel] = useState<string | null>(null);
  const n = p.nodes.find((x) => x.id === sel);
  return (
    <Card title="Discovered process flow" note="Numbers on arrows are transitions. Dashed amber arrows go back to an earlier step. Select an activity for detail."
      action={<label className="shrink-0 text-xs text-muted">Hide rare paths<input aria-label="Minimum transition share" type="range" min={0} max={30} value={share} onChange={(e) => setShare(+e.target.value)} className="mt-1 block w-32 accent-blue-600" /></label>}>
      <FlowGraph nodes={p.nodes} edges={p.edges} bottlenecks={d.bottlenecks.items} minFreq={(share / 100) * max} selected={sel} onSelect={setSel} />
      {n && <div className="mt-3 grid grid-cols-2 gap-3 rounded-md bg-slate-50 p-3 text-sm sm:grid-cols-3 lg:grid-cols-6">
        {([["Activity", n.id], ["Events", int(n.frequency)], ["Median wait", hours(n.median_wait_h)], ["Average wait", hours(n.avg_wait_h)], ["Median work", hours(n.median_duration_h)], ["Average work", hours(n.avg_duration_h)]] as const).map(([a, b]) => <div key={a}><div className="text-xs text-muted">{a}</div><div className="font-medium">{b}</div></div>)}
      </div>}
    </Card>
  );
}

export default function ProcessPage() {
  return <WithData>{(d) => {
    const p = d.process, s = p.summary, c = p.complexity;
    return <>
      <PageHead title="Process Intelligence">How work actually flows, reconstructed from timestamps. Times are elapsed calendar hours, including nights and weekends.</PageHead>
      <FilterBar key={d.source.name} d={d} />
      <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-5">
        <Stat label="Median cycle time" value={hours(s.median_cycle_h)} sub={`95th percentile ${hours(s.p95_cycle_h)}`} tip="Last event end minus first event start, per case." />
        <Stat label="Active work per case" value={hours(s.avg_active_h)} sub="average" tip="Length of the union of a case's activities, so parallel work counts once." />
        <Stat label="Waiting per case" value={hours(s.avg_wait_h)} sub="average" tip="Time in which no recorded activity is running for the case." />
        <Stat label="Process variants" value={int(c.variants)} sub={`Top five cover ${pct(c.top5_variant_coverage_pct, 0)}`} tip="Distinct sequences of activities ordered by start time." />
        <Stat label="Complexity" value={num(c.normalised_entropy, 2)} sub={`${c.edges} transitions, cyclomatic ${c.cyclomatic_number}`} tip="Normalised entropy of variants: 0 means every case follows one path, 1 means all variants are equally common." />
      </div>
      <div className="grid gap-4 xl:grid-cols-2">
        <div className="min-w-0 xl:col-span-2"><Flow d={d} /></div>
        <Card title="Cycle time distribution" note="Values above the 99th percentile are grouped in the last bar."><Histogram label="Distribution of case cycle time" bins={p.cycle_histogram} xLabel="Cycle time (hours)" fmt={int} refs={[{ x: s.median_cycle_h, name: `Median ${num(s.median_cycle_h, 0)} h` }]} /></Card>
        <Card title="Department flow efficiency" note="Processing time as a share of processing plus the waiting before it. Higher is better.">
          {p.departments.length ? <HBars label="Flow efficiency by department" data={p.departments.map((x) => ({ name: x.department, v: x.flow_efficiency_pct, w: x.median_wait_h, e: x.events }))} series={[{ key: "v", name: "Flow efficiency", color: C.teal }]} fmt={(v) => `${num(v, 0)}%`} extra={(r) => [["Median wait", hours(Number(r.w))], ["Events", int(Number(r.e))]]} /> : <p className="text-sm text-muted">No department field was supplied.</p>}
        </Card>
        <Card title="Median waiting time by weekday" note="Hours waited before each activity, by the weekday it started."><Heatmap cells={p.waiting_heatmap} activities={[...p.nodes].sort((a, b) => a.mean_position - b.mean_position).map((n) => n.id).filter((a) => p.waiting_heatmap.some((h) => h.activity === a))} /></Card>
        <Card title="Repeated activities" note="Second and later occurrences of an activity within the same case.">{p.rework_loops.length ? <Table head={["Activity", "Cases", "Repeats", "Hours"]} align={["l", "r", "r", "r"]} rows={p.rework_loops.map((r) => [r.activity, int(r.cases_with_repeat), int(r.repeat_events), int(r.repeat_hours)])} /> : <p className="text-sm">No activity repeats within a case.</p>}</Card>
        <Card title="Process variants" className="xl:col-span-2"><Table max="360px" head={["Path", "Cases", "Share", "Median cycle"]} align={["l", "r", "r", "r"]} rows={p.variants.map((v) => [v.variant, int(v.cases), pct(v.share_pct), hours(v.median_cycle_h)])} /></Card>
      </div>
    </>;
  }}</WithData>;
}
