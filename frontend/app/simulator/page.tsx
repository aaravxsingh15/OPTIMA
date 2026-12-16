"use client";
import { useState } from "react";
import { C, HBars, Histogram } from "@/components/charts";
import { Button, Card, Empty, inputCls, Notice, NumField, PageHead, Stat, Table, WithData } from "@/components/ui";
import { useOptima } from "@/hooks/useOptima";
import { simulate } from "@/lib/api";
import { int, money, num, pct } from "@/lib/format";
import type { Analysis, SimBody, Uncertainty } from "@/types";

const FIELDS: [string, string, string?][] = [
  ["automation_pct", "Automated share of labour (%)"], ["duration_change_pct", "Processing duration change (%)", "Negative is faster"], ["rework_change_pct", "Rework change (%)", "Negative is less"],
  ["employee_change", "Employees added or removed"], ["resource_cost_change_pct", "Resource cost change (%)"], ["volume_change_pct", "Process volume change (%)"], ["demand_change_pct", "Further demand change (%)"],
  ["reallocation_saving", "Saving from staffing reallocation"], ["realisation_pct", "Share of savings realised (%)"], ["one_time_cost", "One-time implementation cost"], ["recurring_cost", "Recurring cost per year"],
];
const START: SimBody = {
  levers: { automation_pct: 10, duration_change_pct: -5, rework_change_pct: -20, employee_change: 0, resource_cost_change_pct: 0, volume_change_pct: 0, demand_change_pct: 0, reallocation_saving: 0, realisation_pct: 50, one_time_cost: 0, recurring_cost: 0 },
  uncertainty: {
    automation_pct: { dist: "triangular", low: 0.5, mode: 1, high: 1.25 }, duration_change_pct: { dist: "triangular", low: 0.5, mode: 1, high: 1.25 }, rework_change_pct: { dist: "triangular", low: 0.5, mode: 1, high: 1.25 },
    volume: { dist: "normal", low: 0.9, mode: 1, high: 1.1 }, one_time_cost: { dist: "triangular", low: 0.9, mode: 1, high: 1.5 }, recurring_cost: { dist: "triangular", low: 0.9, mode: 1, high: 1.3 },
  }, n: 5000, seed: 42,
};
const UNAMES: Record<string, string> = { automation_pct: "Automation effect", duration_change_pct: "Duration effect", rework_change_pct: "Rework effect", volume: "Process volume", one_time_cost: "One-time cost", recurring_cost: "Recurring cost" };

function Simulator({ d }: { d: Analysis }) {
  const { sim, setSim, opt } = useOptima();
  const [b, setB] = useState<SimBody>(sim?.body ?? START);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const cur = d.currency, m = (v: number) => money(v, cur, true), r = sim?.result, mc = r?.monte_carlo, base = d.simulation_baseline;
  const unc = (k: string, p: Partial<Uncertainty>) => setB({ ...b, uncertainty: { ...b.uncertainty, [k]: { ...b.uncertainty[k], ...p } } });
  async function run() { setBusy(true); setErr(null); try { setSim({ body: b, result: await simulate(base, b) }); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); } }
  const solved = opt?.result.solution?.annualised_saving;
  return (
    <div className="grid gap-4 xl:grid-cols-3">
      <div className="space-y-4">
        <Card title="Your assumptions" note={`Baseline: ${money(base.annual_cost, cur)} direct cost a year, ${int(base.annual_volume)} cases, ${pct(100 * base.labour_share, 0)} labour.`}>
          <div className="grid grid-cols-2 gap-3">{FIELDS.map(([k, l, h]) => <NumField key={k} label={k.includes("cost") && !k.endsWith("pct") || k === "reallocation_saving" ? `${l} (${cur})` : l} hint={h} value={b.levers[k]} onChange={(v) => setB({ ...b, levers: { ...b.levers, [k]: v ?? 0 } })} />)}</div>
          {solved !== undefined && solved > 0 && <button className="mt-2 text-left text-xs font-medium text-blue underline" onClick={() => setB({ ...b, levers: { ...b.levers, reallocation_saving: Math.round(solved) } })}>Use {money(solved, cur)} from Resource Optimisation as the reallocation saving</button>}
          {(b.levers.reallocation_saving ?? 0) > 0 && (b.levers.automation_pct > 0 || b.levers.duration_change_pct < 0) && <p className="mt-2 text-xs text-amber-800">Possible double counting: a headcount saving and a labour saving from automation or faster work may be the same hours. Keep only one.</p>}
          <div className="mt-4"><Button disabled={busy} onClick={() => void run()}>{busy ? "Simulating" : "Run simulation"}</Button></div>
          {err && <div className="mt-3"><Notice tone="error">{err}</Notice></div>}
        </Card>
        <Card title="Uncertainty" note="Multipliers on your inputs: 1 means as entered. Low and high also define the conservative and optimistic scenarios.">
          <div className="space-y-3">{Object.entries(b.uncertainty).map(([k, u]) => <fieldset key={k}><legend className="mb-1 text-xs font-medium text-muted">{UNAMES[k]}</legend><div className="grid grid-cols-[1.6fr_1fr_1fr_1fr] gap-1.5">
            <select aria-label={`${UNAMES[k]} distribution`} className={inputCls} value={u.dist} onChange={(e) => unc(k, { dist: e.target.value })}>{["triangular", "normal", "uniform", "lognormal", "fixed"].map((x) => <option key={x}>{x}</option>)}</select>
            {(["low", "mode", "high"] as const).map((q) => <input key={q} aria-label={`${UNAMES[k]} ${q}`} title={q} type="number" step={0.05} min={0} className={inputCls} value={u[q]} onChange={(e) => unc(k, { [q]: e.target.valueAsNumber || 0 })} />)}</div></fieldset>)}</div>
          <div className="mt-3 grid grid-cols-2 gap-3"><NumField label="Simulation runs" min={100} max={50000} value={b.n} onChange={(v) => setB({ ...b, n: Math.round(v ?? 0) })} /><NumField label="Random seed" min={0} value={b.seed} onChange={(v) => setB({ ...b, seed: Math.round(v ?? 0) })} hint="Same seed, same result" /></div>
        </Card>
      </div>
      <div className="min-w-0 space-y-4 xl:col-span-2">
        {!r || !mc ? <Empty>Set your assumptions and run the simulation. Enter implementation costs to see a realistic payback; none are assumed.</Empty> : <>
          <Notice><strong>Simulated results.</strong> {r.disclaimer}</Notice>
          <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
            <Stat label="Expected net benefit" value={m(mc.mean)} sub="first year, mean" tip="Mean of all simulated first-year net benefits: savings minus recurring and one-time cost." />
            <Stat label="Median net benefit" value={m(mc.median)} sub="first year" />
            <Stat label="5th to 95th percentile" value={<span className="text-lg">{m(mc.p5)} to {m(mc.p95)}</span>} />
            <Stat label="Chance of a net benefit" value={pct(100 * mc.prob_positive, 0)} sub={`${int(mc.n)} runs, seed ${mc.seed}`} />
          </div>
          <Card title="Scenario comparison"><HBars label="Annual savings and first-year net benefit by scenario" data={r.scenarios.map((s) => ({ name: s.name, a: s.savings, b: s.first_year_net }))} series={[{ key: "a", name: "Annual savings", color: C.blue }, { key: "b", name: "First-year net benefit", color: C.teal }]} fmt={m} />
            <div className="mt-3"><Table head={["Scenario", "Annual cost", "Savings", "First-year net", "ROI, first year", "Payback", "Utilisation"]} align={["l", "r", "r", "r", "r", "r", "r"]} rows={r.scenarios.map((s) => [<span key="n" title={s.note}>{s.name}</span>, m(s.scenario_cost), m(s.savings), m(s.first_year_net), s.business_case.roi_first_year_pct === null ? "No investment" : pct(s.business_case.roi_first_year_pct, 0), s.name === "Baseline" ? "n/a" : s.one_time <= 0 ? "No investment" : s.business_case.payback_months === null ? "Not repaid" : `${num(s.business_case.payback_months)} months`, s.utilisation == null ? "n/a" : pct(100 * s.utilisation, 0)])} /></div></Card>
          <Card title="Distribution of first-year net benefit"><Histogram label="Monte Carlo distribution of first-year net benefit" bins={mc.histogram} xLabel={`First-year net benefit (${cur}, simulated)`} countName="Runs" fmt={m} refs={[{ x: mc.p5, name: "5th" }, { x: mc.median, name: "Median" }, { x: mc.p95, name: "95th" }]} /></Card>
          <Card title="Sensitivity: which assumption matters most" note="Swing in first-year net benefit when one input moves from its low to its high value and the rest stay put."><HBars label="Sensitivity of net benefit to each assumption" data={r.sensitivity.map((s) => ({ name: s.label, v: s.swing, lo: s.at_low, hi: s.at_high, rc: s.rank_correlation }))} series={[{ key: "v", name: "Swing", color: C.blue }]} fmt={m} extra={(x) => [["At low", m(Number(x.lo))], ["At high", m(Number(x.hi))], ["Rank correlation", num(Number(x.rc), 2)]]} /></Card>
        </>}
      </div>
    </div>
  );
}

export default function Page() {
  return <WithData>{(d) => <><PageHead title="Scenario Simulator">Test an improvement before paying for it. Volume and pay changes apply to both sides of the comparison, so growth never looks like a loss.</PageHead>{d.simulation_baseline.available ? <Simulator key={`${d.source.name}${JSON.stringify(d.filters)}${d.hours_per_day}`} d={d} /> : <Empty>Scenarios need cost data. Add processing cost or hourly resource cost to your event log.</Empty>}</>}</WithData>;
}
