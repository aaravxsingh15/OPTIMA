"use client";
import { C, Dots, HBars } from "@/components/charts";
import { Badge, Card, Empty, PageHead, Stat, Table, WithData } from "@/components/ui";
import { hours, int, label, num, pct } from "@/lib/format";

function Confusion({ m }: { m: number[][] }) {
  const total = m.flat().reduce((a, b) => a + b, 0);
  const cell = (v: number, name: string, good: boolean) => <td className={`rounded p-3 text-center ${good ? "bg-blue-100" : "bg-slate-100"}`}><div className="text-lg font-semibold text-navy">{int(v)}</div><div className="text-xs text-slate-600">{name}, {pct((100 * v) / total)}</div></td>;
  return <table className="w-full border-separate border-spacing-1 text-sm"><thead><tr><td /><th scope="col" className="text-xs font-medium text-muted">Predicted on time</th><th scope="col" className="text-xs font-medium text-muted">Predicted breach</th></tr></thead><tbody>
    <tr><th scope="row" className="w-24 text-left text-xs font-medium text-muted">Actually on time</th>{cell(m[0][0], "Correct", true)}{cell(m[0][1], "False alarm", false)}</tr>
    <tr><th scope="row" className="text-left text-xs font-medium text-muted">Actual breach</th>{cell(m[1][0], "Missed", false)}{cell(m[1][1], "Caught", true)}</tr></tbody></table>;
}

export default function Predictive() {
  return <WithData>{(d) => {
    const p = d.prediction, a = d.anomalies, r = p.regression, c = p.classification;
    const top = p.available ? Math.max(...r.actual_vs_predicted.map((x) => Math.max(x.actual, x.predicted))) : 0;
    return <>
      <PageHead title="Predictive Analytics">Models are trained on earlier cases and scored on later cases they have never seen. Each prediction uses only what was known at that moment.</PageHead>
      {!p.available ? <Empty>{p.reason}</Empty> : <>
        <div className="mb-4 grid grid-cols-2 gap-3 lg:grid-cols-4">
          <Stat label="Remaining time error" value={hours(r.metrics.mae)} sub="mean absolute error" tip="Average gap between predicted and actual remaining time on unseen cases." />
          <Stat label="Better than baseline" value={pct(r.mae_improvement_vs_best_baseline_pct, 0)} sub={<>Confidence: <Badge tone={r.confidence === "low" ? "high" : r.confidence}>{label(r.confidence)}</Badge></>} tip="Reduction in error compared with the average remaining time after each activity." />
          <Stat label="SLA breach recall" value={c.available ? pct(100 * c.metrics.recall, 0) : "n/a"} sub={c.available ? <>Confidence: <Badge tone={c.confidence === "low" ? "high" : c.confidence}>{label(c.confidence)}</Badge></> : "Not trained"} tip="Share of real breaches the model catches." />
          <Stat label="Test cases" value={int(p.split.test_cases)} sub={`${int(p.split.train_cases)} used for training`} tip={`Split: ${p.split.method}. ${p.split.dropped_straddling_cases} cases spanning the cut-off were dropped.`} />
        </div>
        <div className="grid gap-4 xl:grid-cols-2">
          <Card title="Actual and predicted remaining time" note="A sample of test predictions. The dashed line marks a perfect prediction."><Dots label="Actual versus predicted remaining time" diagonal={Math.ceil(top / 20) * 20} xLabel="Predicted (h)" yLabel="Actual (h)" groups={[{ name: "Test sample", color: C.blue, r: 3.5, points: r.actual_vs_predicted.map((x) => ({ x: x.predicted, y: x.actual })) }]} /></Card>
          <Card title="Remaining time: model and baselines" note={`80% of actual values fall between ${num(r.residual_interval_80[0], 0)} h and +${num(r.residual_interval_80[1], 0)} h of the prediction.`}>
            <Table head={["Model", "MAE (h)", "RMSE (h)", "R²"]} align={["l", "r", "r", "r"]} rows={[{ name: r.model, ...r.metrics }, ...r.baselines].map((x, i) => [i ? x.name : <strong key="m">{x.name}</strong>, num(x.mae), num(x.rmse), num(x.r2, 2)])} />
            <h3 className="mb-2 mt-5 text-sm font-semibold text-navy">What the model relies on</h3>
            <HBars label="Feature importance, remaining time" data={r.importance.slice(0, 7).map((x) => ({ name: label(x.feature), v: 100 * x.importance }))} series={[{ key: "v", name: "Importance", color: C.blue }]} fmt={(v) => `${num(v, 0)}%`} />
          </Card>
          <Card title="SLA breach prediction" className="xl:col-span-2">{c.available ? <div className="grid gap-6 lg:grid-cols-3">
            <div><Confusion m={c.confusion} /><p className="mt-2 text-xs text-muted">{int(c.test_samples)} test moments at a threshold of {c.threshold}. {c.note}</p></div>
            <Table head={["Metric", "Model", "Majority baseline"]} align={["l", "r", "r"]} rows={[["Precision", num(c.metrics.precision, 2), "n/a"], ["Recall", num(c.metrics.recall, 2), "n/a"], ["F1 score", num(c.metrics.f1, 2), num(c.baseline.f1, 2)], ["ROC-AUC", num(c.metrics.roc_auc, 2), "0.50"], ["Accuracy", num(c.metrics.accuracy, 2), num(c.baseline.accuracy, 2)]]} />
            <HBars label="Feature importance, SLA breach" data={c.importance.slice(0, 6).map((x) => ({ name: label(x.feature), v: 100 * x.importance }))} series={[{ key: "v", name: "Importance", color: C.blue }]} fmt={(v) => `${num(v, 0)}%`} />
          </div> : <Empty>{c.reason}</Empty>}</Card>
        </div>
        <Card title="Model limitations" className="mt-4"><ul className="list-disc space-y-1 pl-5 text-sm">{p.limitations.map((l) => <li key={l}>{l}</li>)}</ul></Card>
      </>}
      <h2 className="mb-3 mt-8 text-lg font-semibold text-navy">Unusual events</h2>
      {!a.available ? <Empty>{a.reason}</Empty> : <div className="grid gap-4 xl:grid-cols-2">
        <Card title={`${int(a.anomalies)} of ${int(a.events_scored)} events flagged`} note={`All or up to 250 flagged events, with 500 random others. Compared: ${a.features.join(", ")}.`}>
          <Dots label="Anomaly scatter of duration and waiting time" xLabel="Processing duration (h)" yLabel="Waiting time (h)" groups={[{ name: "Typical", color: C.grey, r: 3 }, { name: "Flagged", color: C.amber, r: 4.5 }].map((g, i) => ({ ...g, points: a.scatter.filter((s) => s.anomaly === !!i).map((s) => ({ x: s.duration_h, y: s.wait_h, title: s.activity, rows: [["Duration", hours(s.duration_h)], ["Wait", hours(s.wait_h)], ["Score", num(s.score, 2)]] as [string, string][] })) }))} />
        </Card>
        <Card title="Flagged events by activity"><HBars label="Flagged events by activity" data={a.by_activity.map((x) => ({ name: x.activity, v: x.count }))} series={[{ key: "v", name: "Flagged events", color: C.amber }]} fmt={int} /></Card>
        <Card title="Most unusual events" className="xl:col-span-2" note={a.limitations.join(" ")}><Table max="420px" head={["Case", "Activity", "Started", "Score", "Why"]} align={["l", "l", "l", "r", "l"]} rows={a.items.slice(0, 100).map((x) => [x.case_id, x.activity, x.start.slice(0, 16).replace("T", " "), num(x.score, 2), x.reason])} /></Card>
      </div>}
    </>;
  }}</WithData>;
}
