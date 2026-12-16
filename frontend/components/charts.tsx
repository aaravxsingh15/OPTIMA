"use client";
import type { ReactNode } from "react";
import { Bar, BarChart, CartesianGrid, Cell, LabelList, Legend, Line, LineChart, ReferenceLine, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis, ZAxis } from "recharts";
import { int, num, short } from "@/lib/format";
import type { Bin } from "@/types";

export const C = { blue: "#2563eb", teal: "#0f9d94", amber: "#d97706", grey: "#94a3b8", grid: "#e7ecf2", text: "#56657a" };
const tick = { fontSize: 12, fill: C.text };
const axis = { tick, tickLine: false, axisLine: { stroke: C.grid } };
type Row = Record<string, string | number | null>;
type Fmt = (v: number) => string;

const Box = ({ h, children, label }: { h: number; children: ReactNode; label: string }) => (
  <div role="img" aria-label={label} style={{ height: h }} className="w-full"><ResponsiveContainer width="100%" height="100%">{children as React.ReactElement}</ResponsiveContainer></div>
);
export function TipBox({ title, rows }: { title?: ReactNode; rows: [string, ReactNode][] }) {
  return <div className="max-w-72 rounded-md border border-line bg-white p-2.5 text-xs shadow-md">{title && <div className="mb-1 font-semibold text-navy">{title}</div>}{rows.map(([k, v]) => <div key={k} className="flex justify-between gap-4"><span className="text-muted">{k}</span><span className="font-medium">{v}</span></div>)}</div>;
}

export interface Series { key: string; name: string; color: string }
/** Horizontal bars: one series with end labels, or several with a legend. */
export function HBars({ data, name = "name", series, fmt, label, stacked, extra }: { data: Row[]; name?: string; series: Series[]; fmt: Fmt; label: string; stacked?: boolean; extra?: (r: Row) => [string, ReactNode][] }) {
  const per = stacked || series.length === 1 ? 32 : 16 * series.length + 14;
  return (
    <Box h={data.length * per + (series.length > 1 ? 58 : 30)} label={label}>
      <BarChart data={data} layout="vertical" margin={{ left: 0, right: 64, top: 0, bottom: 0 }} barCategoryGap={6} barGap={2}>
        <CartesianGrid horizontal={false} stroke={C.grid} />
        <XAxis type="number" {...axis} tickFormatter={fmt} tickCount={5} />
        <YAxis type="category" dataKey={name} width={176} {...axis} tickFormatter={(v: string) => short(v)} interval={0} />
        <Tooltip cursor={{ fill: "#f1f5f9" }} content={({ active, payload }) => {
          const r = payload?.[0]?.payload as Row | undefined;
          return active && r ? <TipBox title={r[name]} rows={[...series.map((s): [string, ReactNode] => [s.name, r[s.key] === null ? "n/a" : fmt(Number(r[s.key]))]), ...(extra?.(r) ?? [])]} /> : null;
        }} />
        {series.length > 1 && <Legend wrapperStyle={{ fontSize: 12 }} formatter={(v) => <span style={{ color: C.text }}>{v}</span>} />}
        {series.map((s) => (
          <Bar key={s.key} dataKey={s.key} name={s.name} fill={s.color} stackId={stacked ? "a" : undefined} maxBarSize={series.length > 1 && !stacked ? 14 : 18} radius={stacked ? 0 : [0, 4, 4, 0]} stroke={stacked ? "#fff" : undefined} isAnimationActive={false}>
            {series.length === 1 && <LabelList dataKey={s.key} position="right" formatter={(v) => fmt(Number(v))} style={{ fontSize: 12, fill: C.text }} />}
          </Bar>
        ))}
      </BarChart>
    </Box>
  );
}

export function Histogram({ bins, xLabel, fmt, label, refs = [], countName = "Cases" }: { bins: Bin[]; xLabel: string; fmt: Fmt; label: string; refs?: { x: number; name: string }[]; countName?: string }) {
  if (!bins.length) return null;
  const data = bins.map((b) => ({ ...b, mid: (b.x0 + b.x1) / 2 }));
  const lo = bins[0].x0, hi = bins[bins.length - 1].x1;
  return (
    <Box h={260} label={label}>
      <BarChart data={data} margin={{ left: 0, right: 16, top: 22, bottom: 18 }} barCategoryGap={1}>
        <CartesianGrid vertical={false} stroke={C.grid} />
        <XAxis dataKey="mid" type="number" domain={[lo, hi]} {...axis} tickFormatter={fmt} tickCount={6} label={{ value: xLabel, position: "insideBottom", offset: -12, fontSize: 12, fill: C.text }} />
        <YAxis {...axis} width={44} tickFormatter={int} />
        <Tooltip cursor={{ fill: "#f1f5f9" }} content={({ active, payload }) => { const r = payload?.[0]?.payload as Bin | undefined; return active && r ? <TipBox title={`${fmt(r.x0)} to ${fmt(r.x1)}`} rows={[[countName, int(r.count)]]} /> : null; }} />
        <Bar dataKey="count" fill={C.blue} radius={[3, 3, 0, 0]} isAnimationActive={false} />
        {refs.map((r, i) => <ReferenceLine key={r.name} x={r.x} stroke={C.text} strokeWidth={1.5} strokeDasharray="6 4" label={{ value: r.name, position: "top", fontSize: 11, fill: C.text, dy: i % 2 ? -10 : 0 }} />)}
      </BarChart>
    </Box>
  );
}

export function Trend({ data, x, y, name, fmt, label }: { data: Row[]; x: string; y: string; name: string; fmt: Fmt; label: string }) {
  return (
    <Box h={230} label={label}>
      <LineChart data={data} margin={{ left: 0, right: 16, top: 8, bottom: 0 }}>
        <CartesianGrid vertical={false} stroke={C.grid} />
        <XAxis dataKey={x} {...axis} minTickGap={24} /><YAxis {...axis} width={44} tickFormatter={fmt} />
        <Tooltip content={({ active, payload }) => { const r = payload?.[0]?.payload as Row | undefined; return active && r ? <TipBox title={r[x]} rows={[[name, fmt(Number(r[y]))]]} /> : null; }} />
        <Line dataKey={y} stroke={C.blue} strokeWidth={2} dot={{ r: 3, fill: C.blue }} activeDot={{ r: 5 }} isAnimationActive={false} />
      </LineChart>
    </Box>
  );
}

export interface Pt { x: number; y: number; title?: string; rows?: [string, string][] }
export function Dots({ groups, xLabel, yLabel, label, diagonal, labels, h = 320, refX, refY }: { groups: { name: string; color: string; points: Pt[]; r?: number }[]; xLabel: string; yLabel: string; label: string; diagonal?: number; labels?: boolean; h?: number; refX?: number; refY?: number }) {
  return (
    <Box h={h} label={label}>
      <ScatterChart margin={{ left: 4, right: 24, top: 12, bottom: 18 }}>
        <CartesianGrid stroke={C.grid} />
        <XAxis type="number" dataKey="x" {...axis} tickFormatter={(v) => num(v, v < 10 && v % 1 ? 1 : 0)} label={{ value: xLabel, position: "insideBottom", offset: -12, fontSize: 12, fill: C.text }} domain={diagonal ? [0, diagonal] : [0, "auto"]} allowDataOverflow={!!diagonal} />
        <YAxis type="number" dataKey="y" {...axis} width={58} tickFormatter={(v) => num(v, v < 10 && v % 1 ? 1 : 0)} label={{ value: yLabel, angle: -90, position: "insideLeft", offset: 8, fontSize: 12, fill: C.text, style: { textAnchor: "middle" } }} domain={diagonal ? [0, diagonal] : [0, "auto"]} allowDataOverflow={!!diagonal} />
        <ZAxis range={[40, 40]} />
        <Tooltip content={({ active, payload }) => { const p = payload?.[0]?.payload as Pt | undefined; return active && p ? <TipBox title={p.title} rows={p.rows ?? [[xLabel, num(p.x)], [yLabel, num(p.y)]]} /> : null; }} />
        {groups.length > 1 && <Legend verticalAlign="top" itemSorter={null} wrapperStyle={{ fontSize: 12 }} formatter={(v) => <span style={{ color: C.text }}>{v}</span>} />}
        {diagonal && <ReferenceLine segment={[{ x: 0, y: 0 }, { x: diagonal, y: diagonal }]} stroke={C.text} strokeWidth={1.5} strokeDasharray="6 4" />}
        {refX !== undefined && <ReferenceLine x={refX} stroke={C.text} strokeDasharray="6 4" />}
        {refY !== undefined && <ReferenceLine y={refY} stroke={C.text} strokeDasharray="6 4" />}
        {groups.map((g) => <Scatter key={g.name} name={g.name} data={g.points} fill={g.color} isAnimationActive={false} shape={(p: { cx?: number; cy?: number }) => <circle cx={p.cx} cy={p.cy} r={g.r ?? 4} fill={g.color} fillOpacity={labels ? 1 : 0.65} stroke="#fff" strokeWidth={labels ? 2 : 0.5} />}>{labels && g.name !== "Low" && <LabelList dataKey="title" position="top" offset={9} style={{ fontSize: 11, fill: C.text }} />}</Scatter>)}
      </ScatterChart>
    </Box>
  );
}

/** Cumulative build-up from zero to the total. */
export function Waterfall({ steps, fmt, label }: { steps: { name: string; value: number }[]; fmt: Fmt; label: string }) {
  const total = steps.reduce((a, s) => a + s.value, 0);
  const shown = steps.filter((s) => s.value > 0);
  const rows = shown.map((s, i) => ({ name: s.name, value: s.value, base: shown.slice(0, i).reduce((a, x) => a + x.value, 0), last: false }));
  const data = [...rows, { name: "Total direct cost", value: total, base: 0, last: true }];
  return (
    <Box h={data.length * 32 + 30} label={label}>
      <BarChart data={data} layout="vertical" margin={{ left: 0, right: 70, top: 0, bottom: 0 }} barCategoryGap={6}>
        <CartesianGrid horizontal={false} stroke={C.grid} />
        <XAxis type="number" {...axis} tickFormatter={fmt} tickCount={5} />
        <YAxis type="category" dataKey="name" width={176} {...axis} tickFormatter={(v: string) => short(v)} interval={0} />
        <Tooltip cursor={{ fill: "#f1f5f9" }} content={({ active, payload }) => { const r = payload?.[0]?.payload as { name: string; value: number } | undefined; return active && r ? <TipBox title={r.name} rows={[["Cost", fmt(r.value)], ["Share", `${num((100 * r.value) / total)}%`]]} /> : null; }} />
        <Bar dataKey="base" stackId="a" fill="transparent" isAnimationActive={false} maxBarSize={18} />
        <Bar dataKey="value" stackId="a" maxBarSize={18} radius={3} isAnimationActive={false}>
          {data.map((d) => <Cell key={d.name} fill={d.last ? "#0b1f3a" : d.name.startsWith("Rework (") ? C.amber : C.blue} />)}
          <LabelList dataKey="value" position="right" formatter={(v) => fmt(Number(v))} style={{ fontSize: 12, fill: C.text }} />
        </Bar>
      </BarChart>
    </Box>
  );
}

const DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const RAMP = ["#eff5ff", "#d3e3fd", "#a9c7fa", "#74a2f3", "#3f78e6", "#1d4fb8", "#12346f"];
export function Heatmap({ cells, activities }: { cells: { activity: string; day: number; median_wait_h: number }[]; activities: string[] }) {
  const max = Math.max(...cells.map((c) => c.median_wait_h), 0.001);
  const map = new Map(cells.map((c) => [`${c.activity}|${c.day}`, c.median_wait_h]));
  const days = DAYS.map((_, i) => i).filter((i) => cells.some((c) => c.day === i));
  return (
    <div className="overflow-x-auto"><table className="w-full min-w-[480px] border-separate border-spacing-0.5 text-xs">
      <thead><tr><th scope="col" className="text-left font-medium text-muted">Activity</th>{days.map((d) => <th key={d} scope="col" className="pb-1 font-medium text-muted">{DAYS[d]}</th>)}</tr></thead>
      <tbody>{activities.map((a) => <tr key={a}><th scope="row" className="pr-2 text-left font-normal">{a}</th>{days.map((d) => {
        const v = map.get(`${a}|${d}`);
        const k = v === undefined ? -1 : Math.min(RAMP.length - 1, Math.floor((v / max) * RAMP.length));
        return <td key={d} title={v === undefined ? "No events" : `${a}, starting ${DAYS[d]}: median wait ${num(v)} h`} className="h-8 rounded-sm text-center" style={{ background: k < 0 ? "#f8fafc" : RAMP[k], color: k >= 4 ? "#fff" : "#16243a" }}>{v === undefined ? "" : num(v)}</td>;
      })}</tr>)}</tbody>
    </table></div>
  );
}
