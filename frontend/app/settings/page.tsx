"use client";
import { useState } from "react";
import { Button, Card, NumField, PageHead, Select } from "@/components/ui";
import { DEFAULT_CONFIG, useOptima } from "@/hooks/useOptima";

export default function SettingsPage() {
  const { config, update, loading, data } = useOptima();
  const [cur, setCur] = useState(config.currency);
  const [h, setH] = useState<number | undefined>(config.hours_per_day);
  const [c, setC] = useState<number | undefined>(config.contamination * 100);
  const ok = h !== undefined && h > 0 && h <= 24 && c !== undefined && c >= 0.1 && c <= 20;
  return <>
    <PageHead title="Settings">Settings last until you refresh or close this page.</PageHead>
    <div className="grid gap-4 xl:grid-cols-2">
      <Card title="Analysis settings">
        <div className="grid gap-4 sm:grid-cols-2">
          <Select label="Currency" value={cur} onChange={setCur} options={["INR", "USD", "EUR", "GBP"]} />
          <NumField label="Working hours per person per day" min={1} max={24} value={h} onChange={setH} hint="Used for utilisation and capacity, 5 days a week" />
          <NumField label="Share of events to flag as unusual (%)" min={0.1} max={20} value={c} onChange={setC} hint="Between 0.1 and 20" />
        </div>
        <p className="mt-3 text-sm text-muted">Changing the currency changes the symbol only. Choose the currency your data is already in.</p>
        <div className="mt-4 flex gap-2"><Button disabled={!ok || loading} onClick={() => update({ currency: cur, hours_per_day: h, contamination: (c ?? 2) / 100 })}>Save and recalculate</Button>
          <Button kind="ghost" disabled={loading} onClick={() => { setCur("USD"); setH(8); setC(2); update({ ...DEFAULT_CONFIG, filters: config.filters }); }}>Restore all defaults</Button></div>
      </Card>
      <Card title="Data handling"><ul className="list-disc space-y-1.5 pl-5 text-sm">
        <li>Your file stays in this browser tab and is sent to the analytics service only when an analysis or report runs.</li><li>The service reads it in memory, returns the result and keeps no copy.</li><li>No data goes to external AI services, and there are no analytics trackers.</li><li>The hosting provider records standard request logs, such as time and address.</li><li>This is a demonstration without sign-in and holds no security certification. Remove personal data before uploading.</li></ul></Card>
      {data && <Card title="Last analysis" className="xl:col-span-2"><p className="text-sm">Computed in {Object.values(data.timing_s).reduce((a, b) => a + b, 0).toFixed(1)} s on the server. API documentation: <a className="text-blue underline" href="/api/docs">/api/docs</a></p></Card>}
    </div>
  </>;
}
