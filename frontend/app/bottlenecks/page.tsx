"use client";
import { useState } from "react";
import { C, Dots, HBars } from "@/components/charts";
import { Badge, Button, Card, Notice, NumField, PageHead, Table, WithData } from "@/components/ui";
import { useOptima } from "@/hooks/useOptima";
import { hours, label, num, pct } from "@/lib/format";
import type { Analysis, Bottleneck } from "@/types";

function Weights({ d }: { d: Analysis }) {
  const { update, loading } = useOptima();
  const [w, setW] = useState<Record<string, number>>(d.bottlenecks.weights);
  const sum = Object.values(w).reduce((a, b) => a + b, 0);
  return (
    <Card title="Score weights" note="Change what matters to you. Weights are rescaled to 100%, and metrics missing from your data are left out.">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">{Object.entries(w).map(([k, v]) => <NumField key={k} label={label(k)} min={0} step={0.05} value={v} onChange={(x) => setW({ ...w, [k]: Math.max(0, x ?? 0) })} hint={d.bottlenecks.unavailable_metrics.includes(k) ? "Not in this data" : sum > 0 ? `${num((100 * v) / sum, 0)}%` : undefined} />)}</div>
      <div className="mt-4 flex gap-2"><Button disabled={loading || sum <= 0} onClick={() => update({ weights: w })}>Recalculate scores</Button><Button kind="ghost" disabled={loading} onClick={() => update({ weights: {} })}>Use defaults</Button></div>
    </Card>
  );
}
const COLOR: Record<string, string> = { high: "#b42318", medium: C.amber, low: C.grey, "insufficient data": "#cbd5e1" };

export default function BottlenecksPage() {
  const [sel, setSel] = useState<string | null>(null);
  return <WithData>{(d) => {
    const items = d.bottlenecks.items, b: Bottleneck = items.find((x) => x.activity === sel) ?? items[0];
    return <>
      <PageHead title="Bottleneck Analysis">{d.bottlenecks.caveat}</PageHead>
      <div className="grid gap-4 xl:grid-cols-5">
        <Card title="Ranked activities" note={`High from ${d.bottlenecks.thresholds.high}, medium from ${d.bottlenecks.thresholds.medium}. Select one to see why.`} className="xl:col-span-3">
          <Table head={["Activity", "Severity", "Score", "Median wait", "95th pct wait", "Queue", "Utilisation"]} align={["l", "l", "r", "r", "r", "r", "r"]} rows={items.map((x) => [
            <button key="a" aria-pressed={x === b} className={`text-left underline decoration-slate-300 underline-offset-2 ${x === b ? "font-semibold text-blue" : ""}`} onClick={() => setSel(x.activity)}>{x.activity}</button>,
            <Badge key="s" tone={x.severity}>{label(x.severity)}</Badge>, num(x.score, 0), hours(x.median_wait_h), hours(x.p95_wait_h), num(x.avg_queue), x.utilisation === null ? "n/a" : pct(100 * x.utilisation, 0)])} />
        </Card>
        <Card title={`Why ${b.activity} scores ${num(b.score, 0)}`} note="Points each metric adds to the score." className="xl:col-span-2">
          <HBars label={`Score components for ${b.activity}`} data={b.components.map((c) => ({ name: label(c.metric), v: c.contribution, raw: c.raw, w: c.weight }))} series={[{ key: "v", name: "Points", color: C.blue }]} fmt={(v) => num(v)} extra={(r) => [["Measured value", num(r.raw as number, 2)], ["Weight", pct(100 * Number(r.w), 0)]]} />
          <ul className="mt-3 list-disc space-y-1 pl-5 text-sm">{b.evidence.map((e) => <li key={e}>{e}</li>)}</ul>
        </Card>
        <Card title="Severity matrix" note="Upper right: slow for many cases. Waiting is per event; volume is events per case. Hover for low-severity names." className="xl:col-span-3">
          <Dots label="Severity matrix of waiting time and frequency" labels h={360} xLabel="Events per case" yLabel="Median wait (h)" groups={(["high", "medium", "low", "insufficient data"] as const).map((s) => ({ name: label(s), color: COLOR[s], r: 6, points: items.filter((x) => x.severity === s).map((x) => ({ x: x.frequency, y: x.median_wait_h, title: x.activity, rows: [["Score", num(x.score, 0)], ["Median wait", hours(x.median_wait_h)], ["Events per case", num(x.frequency, 2)]] as [string, string][] })) })).filter((g) => g.points.length)} />
        </Card>
        <div className="space-y-4 xl:col-span-2"><Weights key={JSON.stringify(d.bottlenecks.weights)} d={d} />{d.bottlenecks.unavailable_metrics.length > 0 && <Notice tone="warn">Not scored because the data lacks them: {d.bottlenecks.unavailable_metrics.map(label).join(", ")}.</Notice>}</div>
      </div>
    </>;
  }}</WithData>;
}
