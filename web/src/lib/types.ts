export type CellTypeKey = "macro" | "small" | "subthz";

export interface Road {
  points: [number, number][];
  lanes: number;
}

export interface Building {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
  h: number;
  kind: "residential" | "commercial" | "tower" | "industrial";
}

export interface Zone {
  name: string;
  kind: "park" | "stadium" | "downtown" | "industrial";
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface WorldInfo {
  world: {
    width: number;
    height: number;
    roads: Road[];
    junctions: [number, number][];
    buildings: Building[];
    zones: Zone[];
    mobilityEngine: string;
  };
  cellTypes: Record<
    CellTypeKey,
    { label: string; band: string; capex: number; radius: number; bwMHz: number; fcGHz: number }
  >;
  scenarios: Record<string, string>;
  signals: Signal[];
  profiles: Record<string, { label: string; description: string }>;
  vehicleTypes: string[];
  personas: string[];
  appLabels: Record<string, string>;
  slices: string[];
  clockScale: number;
}

export interface Cell {
  id: number;
  name: string;
  type: CellTypeKey;
  band: string;
  x: number;
  y: number;
  height: number;
  sleeping: boolean;
  failed: boolean;
  buildLeft: number;
  cio: number;
  txBoost: number;
  sliceShare: Record<string, number>;
  sliceUtil: Record<string, number>;
  util: number;
  ues: number;
  thr: number;
  demand: number;
  power: number;
  urllcLatency: number;
}

export interface AgentStatus {
  key: string;
  name: string;
  ric: string;
  kind: string;
  interface: string;
  enabled: boolean;
  description: string;
  algorithm: string;
  decisions: number;
  reward: number | null;
}

export interface Decision {
  t: number;
  clock: string;
  agent: string;
  ric: string;
  interface: string;
  target: string;
  action: string;
  reason: string;
  reward: number | null;
}

export interface Kpis {
  t: number;
  clock: string;
  trafficLevel: number;
  ues: number;
  activeUes: number;
  connectedPct: number;
  vehicles: number;
  pedestrians: number;
  iot: number;
  throughputGbps: number;
  demandGbps: number;
  satisfaction: number;
  embbSla: number;
  urllcSla: number;
  urllcP95Ms: number;
  powerKw: number;
  energyCostPerDay: number;
  bitsPerJoule: number;
  cellsActive: number;
  cellsSleeping: number;
  cellsFailed: number;
  hoPerMin: number;
  rlfPerMin: number;
  pingPongPct: number;
  hysteresisDb: number;
  tttS: number;
  capex: number;
  happiness?: number;
}

export interface Signal {
  tls: string;
  i: number;
  x: number;
  y: number;
  dx: number;
  dy: number;
}

export interface ZoneKpi {
  key: string;
  label: string;
  x: number;
  y: number;
  devices: number;
  active: number;
  throughputMbps: number;
  demandMbps: number;
  satisfaction: number;
  urllcSla: number;
  urllcUes: number;
  connected: number;
  happiness: number;
}

export interface Alert {
  id: number;
  key: string;
  kind: "outage" | "congestion" | "sla" | "capacity" | "coverage";
  severity: "critical" | "warning" | "info";
  title: string;
  detail: string;
  x: number;
  y: number;
  target: string;
  since: number;
}

export interface NewsItem {
  t: number;
  clock: string;
  text: string;
  tone: "info" | "warn" | "bad" | "good";
}

export interface Recommendation {
  id: number;
  key: string;
  kind: string;
  title: string;
  detail: string;
  action: { type: string; cellType?: CellTypeKey; x?: number; y?: number; cellId?: number; agent?: string; intent?: string };
  impact: { servedMbps?: number; satisfactionPts?: number; powerW?: number };
  cost: number;
  x: number | null;
  y: number | null;
  priority: number;
  status: "open" | "applied" | "done" | "dismissed";
  created: number;
  narrative: string | null;
  outcome: string | null;
  applied_at: number | null;
  evidence?: Evidence | null;
}

export interface Confidence {
  overall: number;
  required: number;
  components: Record<string, number>;
  extrapolation: "low" | "medium" | "high";
  violationRisk: number;
  level: LabLevel;
}

export interface Evidence {
  candidate: number;
  status: CandidateStatus;
  verdict: string;
  confidence: Confidence | Record<string, never>;
  objective: number;
  uncertainty: number;
  levels: LabLevel[];
  stress: number | null;
}

export type LabLevel = "surrogate" | "snapshot" | "rollout" | "ensemble" | "stress";
export type CandidateStatus = "queued" | "testing" | "cleared" | "rejected" | "inconclusive" | "applied" | "invalid";

export interface LevelResult {
  level: LabLevel;
  t: number;
  n: number;
  objective: number;
  ci: number;
  delta: Record<string, number>;
  violations: number;
  wallMs: number;
  agreement?: number;
  passRate?: number;
  failures?: { key: string; label: string }[];
  runs: { seed: number; stress: string | null; objective: number; violation: boolean; passed: boolean | null }[];
}

export interface Candidate {
  id: number;
  key: string;
  label: string;
  source: "advisor" | "hypothesis" | "planner" | "operator" | "agent";
  hypothesis: string | null;
  action: Record<string, unknown>;
  actionLabel: string;
  capex: number;
  x: number | null;
  y: number | null;
  status: CandidateStatus;
  verdict: string;
  objective: number;
  uncertainty: number;
  estimateLevel: LabLevel;
  prediction: { mean: number; std: number; novelty: number; model: string };
  required: number;
  needsStress: boolean;
  confidence: Confidence | Record<string, never>;
  note: string | null;
  levels: Partial<Record<LabLevel, LevelResult>>;
  falsify: FalsifyState | null;
  roi: Projection | null;
}

export interface FalsifyScenario {
  surge: number;
  fail_rank: number;
  crowd: boolean;
  storm: boolean;
  label: string;
}

export interface FalsifyFinding {
  scenario: FalsifyScenario;
  low: number;
  high: number;
  confirmed: boolean;
  lowFlagged: boolean;
}

export type FalsifyState =
  | { status: "queued" | "running" }
  | { status: "failed"; error: string }
  | {
      status: "done";
      explored: number;
      lowFlagged: number;
      confirmed: FalsifyFinding[];
      worst: FalsifyFinding | null;
      property: string;
    };

export interface HypothesisView {
  key: string;
  label: string;
  description: string;
  status: "supported" | "weak" | "refuted" | "untested" | "untestable";
  posterior: number;
  focusGainPts: number | null;
  candidates: number[];
  tested: number;
  untestable: string | null;
}

export interface InvestigationView {
  id: number;
  problem: string;
  title: string;
  detail: string;
  focusZone: string | null;
  focusMetric: string;
  x: number | null;
  y: number | null;
  opened: number;
  resolved: boolean;
  closed: boolean;
  conclusion: string | null;
  hypotheses: HypothesisView[];
}

export interface Branch {
  id: number;
  from: number;
  clock: string;
  label: string;
  horizon: number;
  status: "queued" | "running" | "done" | "failed";
  series: { t: number[]; actual: (number | null)[]; replay: number[]; branch: number[] } | null;
  replayMatches?: boolean;
  divergedAt?: number | null;
  delta?: number;
  error?: string;
}

export interface LabJob {
  label: string;
  level: LabLevel | "branch";
  candidate: number | null;
  progress: number;
}

export interface LabState {
  enabled: boolean;
  investigation: InvestigationView | null;
  past: InvestigationView[];
  candidates: Candidate[];
  job: LabJob | null;
  log: { t: number; clock: string; text: string; tone: "info" | "good" | "warn" | "bad"; candidate: number | null; level: string | null }[];
  pareto: { id: number; label: string; status: CandidateStatus; satPts: number; powerW: number; capex: number; objective: number; level: LabLevel; frontier: boolean }[];
  worldModel: {
    version: string;
    samples: number;
    mae: number | null;
    calibration: number | null;
    trust: number;
    byType: Record<string, { n: number; mae: number; trust: number }>;
    topWeights: { feature: string; weight: number }[];
    recent: { type: string; predicted: number; observed: number }[];
  };
  timeline: { index: number; t: number; clock: string; kpis: { satisfaction: number; urllcSla: number; powerKw: number } }[];
  branches: Branch[];
  applied: { t: number; clock: string; title: string; confidence: number; required: number; cleared: boolean; override: boolean }[];
  stats: {
    pairs: number;
    ticks: number;
    experiments: number;
    records: number;
    msPerTick: number;
    wallMs: Record<LabLevel, number>;
    decisions: { cleared: number; rejected: number; inconclusive: number; surrogateOnly: number };
  };
  ladder: { key: LabLevel; label: string; fidelity: number; estSeconds: number; wallMs: number }[];
  confidenceLabels: Record<string, string>;
  constraints: { metric: string; min?: number; max?: number }[];
  horizon: number;
}

export interface LabSummary {
  job: LabJob | null;
  investigation: string | null;
  counts: Partial<Record<CandidateStatus, number>>;
  worldModel: string;
  experiments: number;
}

export interface MissionObjective {
  label: string;
  now: number | null;
  met: boolean | null;
  held: number | null;
  metric: string;
  target: number;
  kind: "min" | "max";
}

export interface MissionResult {
  key: string;
  title: string;
  score: number;
  grade: string;
  objectives: { label: string; held: number; passed: boolean }[];
  spent: number;
  budget: number;
  budgetScore: number;
  evidenceScore: number;
  actions: number;
  overrides: number;
  breakdown: { objectives: number; budget: number; evidence: number };
}

export interface MissionState {
  key: string;
  title: string;
  elapsed: number;
  duration: number;
  budget: number;
  spent: number;
  grace: number;
  objectives: MissionObjective[];
  done: boolean;
  result: MissionResult | null;
}

export interface MissionCatalogItem {
  key: string;
  title: string;
  brief: string;
  duration: number;
  budget: number;
  objectives: string[];
  best: number | null;
}

export interface Profile {
  key: string;
  label: string;
  description: string;
  vehicleDensity: number;
  pedDensity: number;
  xrAdoption: number;
  iotDensity: number;
  vehicleMix: Record<string, number>;
  personaMix: Record<string, number>;
}

export interface UeColumns {
  id: string[];
  x: number[];
  y: number[];
  k: number[];
  h: number[];
  c: number[];
  s: number[];
  t: number[];
  d: number[];
  a: number[];
  v: number[];
}

export interface TwinState {
  t: number;
  clock: string;
  hour: number;
  speed: number;
  paused: boolean;
  intent: string;
  intents: Record<string, string>;
  kpis: Kpis;
  cells: Cell[];
  economy: EconomyState | null;
  agents: AgentStatus[];
  decisions: Decision[];
  scenarios: { name: string; label: string; remaining: number }[];
  topologyVersion: number;
  mobilityEngine: string;
  ues: UeColumns;
  apps: string[];
  signals: string;
  profile: Profile;
  happiness: number;
  zones: ZoneKpi[];
  alerts: Alert[];
  news: NewsItem[];
  advisor: { open: Recommendation[]; history: Recommendation[] };
  lab: LabSummary | null;
  mission: MissionState | null;
}

export interface Heatmap {
  res: number;
  n: number;
  sinr: (number | null)[];
  band: number[];
  version: number;
}

export type HistoryPoint = Pick<
  Kpis,
  | "t"
  | "clock"
  | "throughputGbps"
  | "demandGbps"
  | "satisfaction"
  | "powerKw"
  | "urllcSla"
  | "embbSla"
  | "activeUes"
  | "cellsSleeping"
  | "bitsPerJoule"
> & { happiness?: number };

export type Tool = "select" | "bulldoze" | CellTypeKey;
export type Overlay = "sinr" | "band" | "none";

export interface Projection {
  capex: number;
  gainPerDay: number;
  opexPerDay: number;
  netPerDay: number;
  netLow: number;
  netHigh: number;
  paybackDays: number | null;
  paybackBestDays: number | null;
  paybackWorstDays: number | null;
  roi30: number | null;
  satGainPts: number;
  affordable?: boolean;
  deltaServedMbps?: number;
}

export interface EconomyAsset {
  id: number;
  name: string;
  type: CellTypeKey;
  capex: number;
  sunk: boolean;
  revenue: number;
  opex: number;
  net: number;
  paidBackPct: number | null;
  projected: { netPerDay: number; paybackDays: number | null; capex: number } | null;
  ageDays: number;
  sellValue: number;
}

export interface EconomyState {
  cash: number;
  subs: number;
  subsBase: number;
  subsCeiling: number;
  day: number;
  dayLengthS: number;
  revenuePerDay: number;
  opexPerDay: number;
  netPerDay: number;
  runwayDays: number | null;
  bankrupt: boolean;
  quality: number;
  demandScale: number;
  mix: Record<string, number>;
  bySlice: Record<string, number>;
  totals: {
    revenue: Record<string, number>;
    penalty: number;
    opex: { sites: number; energy: number; licences: number };
    capex: { build: number; upgrade: number; licence: number; repair: number };
    refund: number;
  };
  zones: { key: string; label: string; revenuePerDay: number }[];
  assets: EconomyAsset[];
  history: { t: number; cash: number; revenue: number; opex: number; subs: number; q: number }[];
  log: { t: number; clock: string; text: string }[];
  prices: {
    upgrade: Record<string, number>;
    upgradeDb: number;
    agentEnable: number;
    agentDaily: number;
    repair: number;
    sellRefund: number;
    siteOpexDay: Record<string, number>;
    buildTimeS: Record<string, number>;
  };
}
