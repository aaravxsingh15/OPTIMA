"use client";
import "@xyflow/react/dist/style.css";
import { Background, Controls, Handle, MarkerType, Position, ReactFlow, type Edge, type Node, type NodeProps } from "@xyflow/react";
import { useMemo } from "react";
import { hours, int } from "@/lib/format";
import type { Bottleneck, FlowEdge, FlowNode } from "@/types";

type Data = { n: FlowNode; severity: string; selected: boolean };
const BORDER: Record<string, string> = { high: "#b42318", medium: "#d97706" };

function ActivityNode({ data }: NodeProps<Node<Data>>) {
  const { n, severity, selected } = data;
  const c = BORDER[severity] ?? "#94a3b8";
  return (
    <div className="w-[176px] rounded-md bg-white px-3 py-2 text-left shadow-sm" style={{ border: `${severity === "high" ? 2.5 : 1.5}px solid ${c}`, outline: selected ? "3px solid #93c5fd" : undefined }}>
      <Handle type="target" position={Position.Left} className="!bg-slate-400" />
      <div className="text-[13px] font-semibold leading-tight text-navy">{n.id}</div>
      <div className="mt-1 text-[11px] leading-snug text-muted">{int(n.frequency)} events<br />wait {hours(n.median_wait_h)}, work {hours(n.median_duration_h)}</div>
      {BORDER[severity] && <div className="mt-1 text-[11px] font-semibold" style={{ color: severity === "high" ? "#b42318" : "#92400e" }}>{severity === "high" ? "High" : "Medium"} bottleneck</div>}
      <Handle type="source" position={Position.Right} className="!bg-slate-400" />
    </div>
  );
}
const nodeTypes = { activity: ActivityNode };

export default function FlowGraph({ nodes, edges, bottlenecks, minFreq, selected, onSelect }: { nodes: FlowNode[]; edges: FlowEdge[]; bottlenecks: Bottleneck[]; minFreq: number; selected: string | null; onSelect: (id: string) => void }) {
  const rn = useMemo<Node<Data>[]>(() => {
    const sev = new Map(bottlenecks.map((b) => [b.activity, b.severity]));
    return nodes.map((n) => ({
      id: n.id, type: "activity", position: { x: n.layer * 232, y: (n.slot - (n.layer_size - 1) / 2) * 150 + (n.layer_size === 1 && n.layer % 2 ? 46 : 0) },
      data: { n, severity: sev.get(n.id) ?? "low", selected: selected === n.id },
    }));
  }, [nodes, bottlenecks, selected]);
  const re = useMemo<Edge[]>(() => {
    const max = Math.max(...edges.map((e) => e.frequency), 1);
    const layer = new Map(nodes.map((n) => [n.id, n.layer]));
    return edges.filter((e) => e.frequency >= minFreq).map((e) => {
      const back = (layer.get(e.target) ?? 0) <= (layer.get(e.source) ?? 0);
      const color = back ? "#d97706" : "#64748b";
      return {
        id: `${e.source}>${e.target}`, source: e.source, target: e.target, label: int(e.frequency), type: back ? "smoothstep" : "default",
        style: { stroke: color, strokeWidth: 1 + 4 * (e.frequency / max), strokeDasharray: back ? "6 4" : undefined }, labelStyle: { fontSize: 11, fill: "#16243a" },
        labelBgStyle: { fill: "#fff", fillOpacity: 0.9 }, markerEnd: { type: MarkerType.ArrowClosed, color, width: 14, height: 14, markerUnits: "userSpaceOnUse" },
      };
    });
  }, [edges, nodes, minFreq]);
  return (
    <div className="h-[460px] w-full rounded-md border border-line bg-slate-50">
      <ReactFlow key={nodes.map((n) => n.id).join("|")} nodes={rn} edges={re} nodeTypes={nodeTypes} className="light" fitView fitViewOptions={{ padding: 0.04 }} minZoom={0.15} nodesConnectable={false} nodesDraggable={false} onNodeClick={(_, n) => onSelect(n.id)} preventScrolling={false} zoomOnScroll={false}>
        <Background color="#d5dde8" gap={22} /><Controls showInteractive={false} />
      </ReactFlow>
    </div>
  );
}
