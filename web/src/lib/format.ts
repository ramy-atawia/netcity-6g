export const pct = (v: number, digits = 0) => `${(v * 100).toFixed(digits)}%`;

export const money = (v: number) =>
  v >= 1_000_000 ? `$${(v / 1_000_000).toFixed(2)}M` : v >= 1000 ? `$${(v / 1000).toFixed(0)}k` : `$${v.toFixed(0)}`;

export const mbps = (v: number) => (v >= 1000 ? `${(v / 1000).toFixed(2)} Gbps` : `${v.toFixed(1)} Mbps`);

export const AGENT_COLORS: Record<string, string> = {
  "Energy Saver": "#4ade80",
  "Self-Healing": "#f87171",
  "Load Balancer": "#60a5fa",
  "Slice Assurance": "#facc15",
  "Mobility Robustness": "#c084fc",
};
