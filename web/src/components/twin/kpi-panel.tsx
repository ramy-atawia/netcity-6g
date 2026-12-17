import type { HistoryPoint, Kpis } from "@/lib/types";
import { money, pct } from "@/lib/format";
import { Sparkline } from "./sparkline";

function Stat({ label, value, hint, tone }: { label: string; value: string; hint?: string; tone?: "good" | "warn" | "bad" }) {
  const color =
    tone === "good" ? "text-emerald-400" : tone === "warn" ? "text-amber-400" : tone === "bad" ? "text-red-400" : "text-foreground";
  return (
    <div className="rounded-lg border border-white/5 bg-white/[0.03] px-3 py-2">
      <div className="text-[11px] uppercase tracking-wide text-muted-foreground">{label}</div>
      <div className={`font-mono text-lg font-semibold leading-tight ${color}`}>{value}</div>
      {hint ? <div className="text-[11px] text-muted-foreground">{hint}</div> : null}
    </div>
  );
}

const tone = (v: number, good: number, warn: number): "good" | "warn" | "bad" => (v >= good ? "good" : v >= warn ? "warn" : "bad");

export function KpiPanel({ kpis, history }: { kpis: Kpis; history: HistoryPoint[] }) {
  const h = history.slice(-300);
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-2">
        <Stat
          label="Throughput"
          value={`${kpis.throughputGbps.toFixed(2)} Gbps`}
          hint={`demand ${kpis.demandGbps.toFixed(2)} Gbps`}
        />
        <Stat label="Demand served" value={pct(kpis.satisfaction, 1)} tone={tone(kpis.satisfaction, 0.9, 0.7)} />
        <Stat label="eMBB SLA met" value={pct(kpis.embbSla)} tone={tone(kpis.embbSla, 0.9, 0.7)} hint="≥80% of requested rate" />
        <Stat
          label="URLLC SLA met"
          value={pct(kpis.urllcSla)}
          tone={tone(kpis.urllcSla, 0.95, 0.8)}
          hint={`p95 latency ${kpis.urllcP95Ms.toFixed(1)} ms`}
        />
        <Stat label="RAN power" value={`${kpis.powerKw.toFixed(2)} kW`} hint={`${money(kpis.energyCostPerDay)}/day energy`} />
        <Stat label="Energy efficiency" value={`${kpis.bitsPerJoule.toFixed(2)} Mb/J`} hint="served bits per joule" />
        <Stat
          label="Handovers / min"
          value={`${kpis.hoPerMin}`}
          hint={`ping-pong ${pct(kpis.pingPongPct)} · RLF ${kpis.rlfPerMin}/min`}
        />
        <Stat
          label="Cells"
          value={`${kpis.cellsActive} on`}
          hint={`${kpis.cellsSleeping} asleep · ${kpis.cellsFailed} down`}
          tone={kpis.cellsFailed ? "bad" : undefined}
        />
      </div>

      <div className="space-y-1">
        <div className="text-xs font-medium">Traffic (Gbps)</div>
        <Sparkline
          min={0}
          series={[
            { label: "Demand", color: "#94a3b8", values: h.map((p) => p.demandGbps) },
            { label: "Served", color: "#22d3ee", values: h.map((p) => p.throughputGbps), fill: true },
          ]}
        />
      </div>
      <div className="space-y-1">
        <div className="text-xs font-medium">Service levels</div>
        <Sparkline
          min={0}
          max={1}
          format={(v) => pct(v)}
          series={[
            { label: "eMBB", color: "#60a5fa", values: h.map((p) => p.embbSla) },
            { label: "URLLC", color: "#facc15", values: h.map((p) => p.urllcSla) },
          ]}
        />
      </div>
      <div className="space-y-1">
        <div className="text-xs font-medium">RAN power (kW)</div>
        <Sparkline
          min={0}
          series={[{ label: "Power", color: "#4ade80", values: h.map((p) => p.powerKw), fill: true }]}
        />
      </div>

      <div className="grid grid-cols-3 gap-2 text-center text-[11px] text-muted-foreground">
        <div className="rounded-md bg-white/[0.03] py-1.5">
          <div className="font-mono text-sm text-foreground">{kpis.vehicles}</div>vehicles
        </div>
        <div className="rounded-md bg-white/[0.03] py-1.5">
          <div className="font-mono text-sm text-foreground">{kpis.pedestrians}</div>pedestrians
        </div>
        <div className="rounded-md bg-white/[0.03] py-1.5">
          <div className="font-mono text-sm text-foreground">{kpis.iot}</div>IoT sensors
        </div>
      </div>
    </div>
  );
}
