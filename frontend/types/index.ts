export type Num = number | null;

export interface DatasetInfo { id: string; label: string; synthetic: boolean; events: number; cases: number; injected_anomalies: number; seed: number }
export interface Inspection {
  columns: string[]; rows: number; suggested_mapping: Record<string, string | null>; preview: (string | null)[][];
  required: string[]; optional: string[]; descriptions: Record<string, string>;
}
export interface Filters { department?: string; activity?: string; priority?: string; variant?: string; case_id?: string; date_from?: string; date_to?: string }
export interface Bin { x0: number; x1: number; count: number }
export interface FlowNode {
  id: string; layer: number; slot: number; layer_size: number; frequency: number; cases: number; start_cases: number; end_cases: number;
  avg_duration_h: number; median_duration_h: number; avg_wait_h: number; median_wait_h: number; mean_position: number;
}
export interface FlowEdge { source: string; target: string; frequency: number; avg_wait_h: number; median_wait_h: number; p95_wait_h: number; overlap_share: number }
export interface Bottleneck {
  activity: string; department: string | null; events: number; score: number; severity: "high" | "medium" | "low" | "insufficient data";
  median_wait_h: number; p95_wait_h: number; median_duration_h: number; avg_queue: number; utilisation: Num; rework_rate: number;
  sla_violation_rate: Num; critical_share: number; frequency: number; evidence: string[];
  components: { metric: string; label: string; raw: Num; normalised: number; weight: number; contribution: number }[];
}
export interface CostRow { name: string; cost: number; events: number; avg_cost: number; rework_cost: number; share_pct: number; cv: Num }
export interface Cost {
  available: boolean; reason?: string; total_cost: number; cost_per_case: number; median_cost_per_case: number; coverage_pct: number;
  annualised_total_cost: number; rework_cost: number; rework_share_pct: number; basis: string;
  variability: { std: number; cv: Num; p5: number; p95: number }; by_department: CostRow[]; by_activity: CostRow[];
  waterfall: { name: string; value: number }[];
  delay: { waiting_hours: number; sla_breaches: Num; delay_opportunity_cost: Num; sla_penalty_cost: Num; note: string };
  capacity: { available: boolean; note?: string; total_capacity_cost?: number; unused_capacity_cost?: number;
    departments?: { department: string; headcount: number; busy_h: number; capacity_h: number; utilisation: number; unused_capacity_cost: number; idle_h: number }[] };
}
export interface Anomalies {
  available: boolean; reason?: string; events_scored: number; anomalies: number; contamination: number; features: string[]; limitations: string[];
  items: { event_index: number; case_id: string; activity: string; start: string; score: number; reason: string;
    explanation: { feature: string; label: string; value: number; activity_median: number; robust_z: number }[] }[];
  scatter: { duration_h: number; wait_h: number; score: number; anomaly: boolean; activity: string }[];
  by_activity: { activity: string; count: number }[];
}
export interface RegMetrics { mae: number; rmse: number; r2: number }
export interface Prediction {
  available: boolean; reason?: string; limitations: string[]; features: string[];
  split: { train_cases: number; test_cases: number; dropped_straddling_cases: number; cutoff: string; method: string };
  regression: { model: string; metrics: RegMetrics; baselines: (RegMetrics & { name: string })[]; confidence: string; mae_improvement_vs_best_baseline_pct: number;
    test_samples: number; importance: { feature: string; importance: number }[]; residual_interval_80: [number, number]; actual_vs_predicted: { actual: number; predicted: number }[] };
  classification: { available: boolean; reason?: string; model: string; test_samples: number; threshold: number; confusion: number[][]; confidence: string; note: string; test_breach_rate: number;
    metrics: { precision: number; recall: number; f1: number; roc_auc: Num; accuracy: number }; baseline: { name: string; accuracy: number; f1: number };
    importance: { feature: string; importance: number }[] };
}
export interface BusinessCase { annual_savings: number; net_annual_benefit: number; first_year_net_benefit: number; roi_first_year_pct: Num; payback_months: Num }
export interface Recommendation {
  id: string; category: string; title: string; problem: string; supporting_data: string[]; intervention: string; estimated_impact: string; annual_savings: Num;
  assumptions: string[]; implementation_cost: { one_time: Num; recurring: Num; supplied: boolean }; business_case: BusinessCase | null; priority: "High" | "Medium" | "Low";
  risks: string[]; success_metrics: string[];
}
export interface OptDepartment { name: string; headcount: number; hourly_cost: number; min_staff: number; max_staff: number }
export interface OptInput {
  available?: boolean; reason?: string; span_days: number; hours_per_fte: number; departments: OptDepartment[]; activities: { name: string; demand_h: number }[];
  eligibility: { department: string; activity: string; efficiency: number; current_h: number }[];
  target_utilisation?: number; demand_multiplier?: number; overtime_multiplier?: number; max_overtime_pct?: number; budget?: number | null;
}
export interface OptResult {
  status: string; proven_optimal: boolean; message: string; current_cost: number; caveat?: string; current_meets_target?: boolean;
  formulation: { objective: string; variables: string[]; constraints: string[] };
  solution: null | { cost: number; saving: number; annualised_saving: number;
    departments: { name: string; current_headcount: number; optimised_headcount: number; change: number; current_h: number; assigned_h: number; overtime_h: number; hourly_cost: number; current_utilisation: Num; optimised_utilisation: Num }[];
    allocation: { department: string; activity: string; current_h: number; optimised_h: number }[] };
}
export interface Uncertainty { dist: string; low: number; mode: number; high: number }
export interface SimBody { levers: Record<string, number>; uncertainty: Record<string, Uncertainty>; n: number; seed: number }
export interface SimResult {
  disclaimer: string; uncertainty: Record<string, Uncertainty>;
  scenarios: { name: string; note: string; scenario_cost: number; savings: number; recurring: number; one_time: number; annual_net: number; first_year_net: number; utilisation?: Num; business_case: BusinessCase }[];
  sensitivity: { parameter: string; label: string; at_low: number; at_high: number; swing: number; rank_correlation: number }[];
  monte_carlo: { n: number; seed: number; mean: number; median: number; p5: number; p95: number; prob_positive: number; histogram: Bin[] };
}
export interface Analysis {
  source: { type: string; id?: string; name: string; synthetic: boolean };
  quality: { rows_received: number; rows_valid: number; rows_excluded: number; duplicate_rows: number; cases: number; activities: number; quality_score: number; quality_score_definition: string;
    timezone: string; cost_basis: string; date_range: [string, string]; missing_values: Record<string, number>; missing_pct: Record<string, number>;
    issues: { code: string; severity: string; count: number; message: string }[]; notes: string[]; optional_fields_absent: string[] };
  mapping: Record<string, string | null>; filter_options: { departments: string[]; activities: string[]; priorities: string[] }; filters: Filters;
  kpis: { total_cost: Num; avg_cycle_h: number; throughput_per_day: number; sla_compliance_pct: Num; rework_case_rate_pct: number; bottlenecks: number; capacity_recovery_h: number; realizable_savings: Num };
  kpi_definitions: Record<string, string>;
  process: {
    summary: { cases: number; events: number; activities: number; span_days: number; avg_cycle_h: number; median_cycle_h: number; p95_cycle_h: number; avg_active_h: number; avg_wait_h: number;
      median_processing_h: number; flow_efficiency_pct: Num; throughput_per_day: number; rework_case_rate_pct: number; rework_event_rate_pct: number; overlapping_events: number;
      sla: { available: boolean; violations?: number; cases_with_sla?: number; compliance_pct?: number } };
    complexity: { variants: number; edges: number; cyclomatic_number: number; variant_entropy_bits: number; normalised_entropy: number; top5_variant_coverage_pct: number; graph_density: number };
    nodes: FlowNode[]; edges: FlowEdge[]; rework_loops: { activity: string; cases_with_repeat: number; repeat_events: number; repeat_hours: number }[];
    variants: { variant: string; cases: number; share_pct: number; avg_cycle_h: number; median_cycle_h: number }[]; cycle_histogram: Bin[];
    waiting_heatmap: { activity: string; day: number; median_wait_h: number }[];
    departments: { department: string; events: number; processing_h: number; waiting_h: number; median_wait_h: number; flow_efficiency_pct: Num }[];
    monthly: { month: string; completed: number; started: number; median_cycle_h: number }[];
  };
  bottlenecks: { items: Bottleneck[]; weights: Record<string, number>; unavailable_metrics: string[]; caveat: string; thresholds: { high: number; medium: number } };
  cost: Cost; anomalies: Anomalies; prediction: Prediction; optimisation_inputs: OptInput;
  simulation_baseline: { available: boolean; annual_cost: number; rework_share: number; labour_share: number; fte_annual_cost: number; headcount: Num; annual_volume: number };
  recommendations: { items: Recommendation[]; assumptions: Record<string, number>; total_annual_savings: Num; note: string };
  currency: string; hours_per_day: number; timing_s: Record<string, number>;
}
export interface Config {
  currency: string; hours_per_day: number; contamination: number; weights: Record<string, number>; assumptions: Record<string, number>;
  cost_assumptions: { delay_cost_per_hour?: number; sla_penalty_per_breach?: number }; implementation_costs: Record<string, { one_time?: number; recurring?: number }>; filters: Filters;
}
