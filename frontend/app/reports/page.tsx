"use client";
import { FileSpreadsheet, FileText } from "lucide-react";
import { useState } from "react";
import { Button, Card, Notice, PageHead, WithData } from "@/components/ui";
import { useOptima } from "@/hooks/useOptima";
import { downloadReport } from "@/lib/api";

const PDF = ["Executive summary and business context", "Data quality assessment", "Process overview and bottlenecks", "Financial impact", "Predictive analytics", "Optimisation and recommendations", "Roadmap, risks and methodology"];
const XLSX = ["Executive summary", "Validated input data", "Process metrics and bottlenecks", "Anomalies", "Cost breakdown", "Optimisation and scenarios", "Recommendations with cost inputs", "Assumptions and data dictionary"];

export default function Reports() {
  const { source, config, opt, sim } = useOptima();
  const [busy, setBusy] = useState<"pdf" | "xlsx" | null>(null);
  const [err, setErr] = useState<string | null>(null);
  async function go(ext: "pdf" | "xlsx") {
    setBusy(ext); setErr(null);
    try { await downloadReport(ext, source, { ...config, optimisation: opt?.body, simulation: sim?.body }); } catch (e) { setErr((e as Error).message); } finally { setBusy(null); }
  }
  return <WithData>{(d) => <>
    <PageHead title="Reports">Built from the current analysis of {d.source.name}, with your filters, weights and assumptions.</PageHead>
    <div className="space-y-4">
      {d.source.synthetic && <Notice tone="warn">Both files will be labelled as synthetic demonstration data.</Notice>}
      {!sim && <Notice>No scenario has been run, so the reports will leave that section out. Run one in the Scenario Simulator to include it.</Notice>}
      {err && <Notice tone="error">{err}</Notice>}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Consulting report (PDF)" note="Findings, charts and recommendations for decision makers."><ul className="mb-4 list-disc pl-5 text-sm">{PDF.map((x) => <li key={x}>{x}</li>)}</ul><Button icon={FileText} disabled={!!busy} onClick={() => void go("pdf")}>{busy === "pdf" ? "Building PDF" : "Download PDF"}</Button></Card>
        <Card title="Analysis workbook (Excel)" note="All tables, with live formulas you can audit and adapt."><ul className="mb-4 list-disc pl-5 text-sm">{XLSX.map((x) => <li key={x}>{x}</li>)}</ul><Button icon={FileSpreadsheet} disabled={!!busy} onClick={() => void go("xlsx")}>{busy === "xlsx" ? "Building workbook" : "Download Excel"}</Button></Card>
      </div>
    </div>
  </>}</WithData>;
}
