"use client";
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { analyse, type Source } from "@/lib/api";
import type { Analysis, Config, OptInput, OptResult, SimBody, SimResult } from "@/types";

export const DEFAULT_CONFIG: Config = {
  currency: "USD", hours_per_day: 8, contamination: 0.02, weights: {}, assumptions: {}, cost_assumptions: {}, implementation_costs: {}, filters: {},
};
interface State {
  source: Source; config: Config; data: Analysis | null; loading: boolean; error: string | null;
  opt: { body: OptInput; result: OptResult } | null; sim: { body: SimBody; result: SimResult } | null;
  setSource: (s: Source) => void; update: (p: Partial<Config>) => void; retry: () => void;
  setOpt: (v: State["opt"]) => void; setSim: (v: State["sim"]) => void;
}
const Ctx = createContext<State | null>(null);

/** Everything lives in memory: a page refresh discards uploaded data and settings. */
export function OptimaProvider({ children }: { children: ReactNode }) {
  const [req, setReq] = useState<{ source: Source; config: Config }>({ source: { kind: "demo", id: "banking_loan_approval" }, config: DEFAULT_CONFIG });
  const [data, setData] = useState<Analysis | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [opt, setOpt] = useState<State["opt"]>(null);
  const [sim, setSim] = useState<State["sim"]>(null);
  const ctl = useRef<AbortController | null>(null);

  const run = useCallback((source: Source, config: Config) => {
    ctl.current?.abort();
    const c = (ctl.current = new AbortController());
    analyse(source, config, c.signal)
      .then((d) => { if (!c.signal.aborted) { setData(d); setError(null); setLoading(false); } })
      .catch((e: Error) => { if (!c.signal.aborted) { setError(e.message); setLoading(false); } });
  }, []);
  useEffect(() => { run(req.source, req.config); return () => ctl.current?.abort(); }, [req, run]);

  const value = useMemo<State>(() => {
    const begin = () => { setLoading(true); setError(null); };
    return {
      ...req, data, loading, error, opt, sim, setOpt, setSim,
      setSource: (source) => { begin(); setData(null); setOpt(null); setSim(null); setReq((r) => ({ source, config: { ...r.config, filters: {}, implementation_costs: {} } })); },
      update: (p) => {
        begin();
        if (p.filters || p.hours_per_day) { setOpt(null); setSim(null); } // their inputs depend on the selected cases
        setReq((r) => ({ ...r, config: { ...r.config, ...p } }));
      },
      retry: () => { begin(); setReq((r) => ({ ...r })); },
    };
  }, [req, data, loading, error, opt, sim]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useOptima(): State {
  const c = useContext(Ctx);
  if (!c) throw new Error("useOptima must be used inside OptimaProvider");
  return c;
}
