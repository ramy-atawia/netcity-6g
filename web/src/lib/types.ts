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
