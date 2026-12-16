"use client";
import { useEffect, useState } from "react";
import { C, HBars } from "@/components/charts";
import { Badge, Button, Card, Empty, Notice, NumField, PageHead, Select, Stat, Table, WithData } from "@/components/ui";
import { useOptima } from "@/hooks/useOptima";
import { optimise } from "@/lib/api";
import { int, label, money, pct } from "@/lib/format";
import type { Analysis, OptInput } from "@/types";

const DEFAULTS = { target_utilisation: 0.85, demand_multiplier: 1, overtime_multiplier: 1.5, max_overtime_pct: 0.1, budget: null };

function Optimiser({ d }: { d: Analysis }) {
  const { opt, setOpt } = useOptima();
  const [b, setB] = useState<OptInput>(opt?.body ?? { ...d.optimisation_inputs, ...DEFAULTS });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [pair, setPair] = useState({ department: "", activity: "", eff: 85 as number | undefined });
  const cur = d.currency, r = opt?.result;

  async function run(body: OptInput) {
    setBusy(true); setErr(null);
    try { setOpt({ body, result: await optimise(body) }); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  }
  // Solve once with the observed data so the page opens with a result.
  useEffect(() => {
    if (opt) return;
    let live = true;
    const body = { ...d.optimisation_inputs, ...DEFAULTS };
    optimise(body).then((result) => { if (live) setOpt({ body, result }); }).catch((e: Error) => { if (live) setErr(e.message); });
    return () => { live = false; };
  }, [opt, d, setOpt]);

  const dept = (i: number, k: "headcount" | "hourly_cost" | "min_staff" | "max_staff") => (v: number | undefined) => setB({ ...b, departments: b.departments.map((x, j) => (j === i ? { ...x, [k]: v ?? 0 } : x)) });
  const exists = b.eligibility.some((e) => e.department === pair.department && e.activity === pair.activity);
  const small = "w-20 rounded border border-slate-300 px-1.5 py-1 text-right text-sm";
  const cell = (i: number, k: "headcount" | "hourly_cost" | "min_staff" | "max_staff", name: string) => <input key={k} aria-label={`${name}, ${b.departments[i].name}`} type="number" min={0} className={small} value={b.departments[i][k]} onChange={(e) => dept(i, k)(e.target.valueAsNumber || 0)} />;

  return (
    <div className="space-y-4">
      {err && <Notice tone="error">{err}</Notice>}
      {r && <>
        <div className="flex flex-wrap items-center gap-2 text-sm"><Badge tone={r.status === "optimal" ? "good" : r.status === "infeasible" ? "high" : "medium"}>{label(r.status)}</Badge><span>{r.proven_optimal ? "The solver proved this is the lowest-cost plan for the model below." : r.message}</span></div>
        {r.solution ? <>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Current capacity cost" value={money(r.current_cost, cur, true)} sub={`over ${int(b.span_days)} days`} tip="Headcount x hours per person x hourly cost." />
            <Stat label="Optimised capacity cost" value={money(r.solution.cost, cur, true)} sub="including overtime" />
            <Stat label="Modelled change per year" value={money(-r.solution.annualised_saving, cur, true)} sub={r.solution.annualised_saving >= 0 ? "lower capacity cost" : "extra capacity needed"} tip={r.caveat} />
            <Stat label="Current staffing meets target" value={r.current_meets_target ? "Yes" : "No"} sub={`at ${pct(100 * (opt?.body.target_utilisation ?? 0.85), 0)} utilisation plus overtime`} />
          </div>
          <div className="grid gap-4 xl:grid-cols-2">
            <Card title="Headcount: current and optimised"><HBars label="Headcount by department, current and optimised" data={r.solution.departments.map((x) => ({ name: x.name, a: x.current_headcount, b: x.optimised_headcount }))} series={[{ key: "a", name: "Current", color: C.grey }, { key: "b", name: "Optimised", color: C.blue }]} fmt={int} /></Card>
            <Card title="Allocation detail" note={r.caveat}><Table head={["Department", "Change", "Hours", "Overtime", "Utilisation"]} align={["l", "r", "r", "r", "r"]} rows={r.solution.departments.map((x) => [x.name, x.change > 0 ? `+${x.change}` : x.change, int(x.assigned_h), int(x.overtime_h), `${x.current_utilisation === null ? "n/a" : pct(100 * x.current_utilisation, 0)} to ${x.optimised_utilisation === null ? "n/a" : pct(100 * x.optimised_utilisation, 0)}`])} /></Card>
          </div>
        </> : <Notice tone="warn">{r.message} No allocation is shown because none satisfies the constraints.</Notice>}
      </>}
      <div className="grid gap-4 xl:grid-cols-2">
        <Card title="Constraints" note="Starting values come from the event log. Adjust them, then solve again.">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            <NumField label="Demand vs. today (%)" min={0} value={Math.round((b.demand_multiplier ?? 1) * 100)} onChange={(v) => setB({ ...b, demand_multiplier: (v ?? 0) / 100 })} hint="Required throughput" />
            <NumField label="Target utilisation (%)" min={1} max={100} value={Math.round((b.target_utilisation ?? 0.85) * 100)} onChange={(v) => setB({ ...b, target_utilisation: (v ?? 0) / 100 })} hint="Headroom protects the SLA" />
            <NumField label={`Budget for the period (${cur})`} min={0} value={b.budget ?? undefined} onChange={(v) => setB({ ...b, budget: v || null })} hint="Empty means no limit" />
            <NumField label="Maximum overtime (%)" min={0} max={100} value={Math.round((b.max_overtime_pct ?? 0) * 100)} onChange={(v) => setB({ ...b, max_overtime_pct: (v ?? 0) / 100 })} />
            <NumField label="Overtime pay multiple" min={1} value={b.overtime_multiplier} onChange={(v) => setB({ ...b, overtime_multiplier: v ?? 1 })} />
          </div>
          <div className="mt-4"><Table head={["Department", "Staff", "Hourly cost", "Min", "Max"]} align={["l", "r", "r", "r", "r"]} rows={b.departments.map((x, i) => [x.name, cell(i, "headcount", "Current staff"), <input key="h" aria-label={`Hourly cost, ${x.name}`} type="number" min={0} step="any" className={small} value={Math.round(x.hourly_cost * 100) / 100} onChange={(e) => dept(i, "hourly_cost")(e.target.valueAsNumber || 0)} />, cell(i, "min_staff", "Minimum staff"), cell(i, "max_staff", "Maximum staff")])} /></div>
          <div className="mt-4 flex gap-2"><Button disabled={busy} onClick={() => void run(b)}>{busy ? "Solving" : "Solve"}</Button><Button kind="ghost" onClick={() => { const x = { ...d.optimisation_inputs, ...DEFAULTS }; setB(x); void run(x); }}>Reset</Button></div>
        </Card>
        <div className="space-y-4">
          <Card title="Cross-training" note="Let a department do work it does not do today, at an efficiency you set. The solver uses it only if it lowers cost.">
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3"><Select label="Department" any="Choose" value={pair.department} onChange={(v) => setPair({ ...pair, department: v })} options={b.departments.map((x) => x.name)} /><Select label="Activity" any="Choose" value={pair.activity} onChange={(v) => setPair({ ...pair, activity: v })} options={b.activities.map((x) => x.name)} /><NumField label="Efficiency (%)" min={1} max={200} value={pair.eff} onChange={(v) => setPair({ ...pair, eff: v })} /></div>
            <div className="mt-3 flex items-center gap-3"><Button kind="ghost" disabled={!pair.department || !pair.activity || !pair.eff || exists} onClick={() => setB({ ...b, eligibility: [...b.eligibility, { department: pair.department, activity: pair.activity, efficiency: (pair.eff ?? 85) / 100, current_h: 0 }] })}>Add pair</Button>{exists && <span className="text-xs text-muted">Already allowed</span>}</div>
            <ul className="mt-3 space-y-1 text-sm">{b.eligibility.filter((e) => e.current_h === 0).map((e) => <li key={e.department + e.activity}>{e.department} may do {e.activity} at {pct(100 * e.efficiency, 0)} <button className="text-blue underline" onClick={() => setB({ ...b, eligibility: b.eligibility.filter((x) => x !== e) })}>Remove</button></li>)}</ul>
          </Card>
          {r && <Card title="Mathematical model" note="Mixed-integer linear programme, solved with HiGHS through SciPy."><p className="font-mono text-sm">{r.formulation.objective}</p><h3 className="mt-3 text-sm font-semibold">Decision variables</h3><ul className="list-disc pl-5 text-sm">{r.formulation.variables.map((x) => <li key={x}>{x}</li>)}</ul><h3 className="mt-3 text-sm font-semibold">Constraints</h3><ul className="list-disc pl-5 text-sm">{r.formulation.constraints.map((x) => <li key={x}>{x}</li>)}</ul></Card>}
        </div>
        {r?.solution && <Card title="Hours by department and activity" className="xl:col-span-2"><Table max="360px" head={["Department", "Activity", "Current hours", "Optimised hours"]} align={["l", "l", "r", "r"]} rows={r.solution.allocation.map((x) => [x.department, x.activity, int(x.current_h), int(x.optimised_h)])} /></Card>}
      </div>
    </div>
  );
}

export default function Resources() {
  return <WithData>{(d) => <><PageHead title="Resource Optimisation">Finds the cheapest staffing that still covers demand, keeps utilisation below your target and respects your limits.</PageHead>{d.optimisation_inputs.available ? <Optimiser key={`${d.source.name}${d.quality.rows_valid}${JSON.stringify(d.filters)}${d.hours_per_day}`} d={d} /> : <Empty>{d.optimisation_inputs.reason}</Empty>}</>}</WithData>;
}
