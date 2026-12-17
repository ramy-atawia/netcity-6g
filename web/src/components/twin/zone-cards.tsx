import { Frown, Meh, Smile } from "lucide-react";
import { mbps, pct } from "@/lib/format";
import type { ZoneKpi } from "@/lib/types";

export function Mood({ value, className = "size-4" }: { value: number; className?: string }) {
  if (value >= 75) return <Smile className={`${className} text-emerald-400`} />;
  if (value >= 55) return <Meh className={`${className} text-amber-400`} />;
  return <Frown className={`${className} text-red-400`} />;
}

export function ZoneCards({ zones, onLocate }: { zones: ZoneKpi[]; onLocate: (z: ZoneKpi) => void }) {
  if (!zones.length) return null;
  return (
    <div className="grid grid-cols-2 gap-2" data-testid="zone-cards">
      {zones.map((z) => {
        const served = z.demandMbps > 0 ? Math.min(1, z.throughputMbps / z.demandMbps) : 1;
        const bar = served >= 0.95 ? "bg-emerald-500" : served >= 0.75 ? "bg-amber-500" : "bg-red-500";
        return (
          <button
            key={z.key}
            onClick={() => onLocate(z)}
            title={`Fly to ${z.label}`}
            className="rounded-lg border border-white/5 bg-white/[0.03] p-2.5 text-left transition hover:border-white/20 hover:bg-white/[0.06]"
          >
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium">{z.label}</span>
              <span className="flex items-center gap-1 font-mono text-[11px]">
                <Mood value={z.happiness} className="size-3.5" />
                {Math.round(z.happiness)}
              </span>
            </div>
            <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-white/5">
              <div className={`h-full ${bar}`} style={{ width: `${served * 100}%` }} />
            </div>
            <div className="mt-1 flex justify-between text-[10px] text-muted-foreground">
              <span>{mbps(z.throughputMbps)}</span>
              <span>{pct(served)} met</span>
            </div>
            <div className="mt-0.5 flex justify-between text-[10px] text-muted-foreground">
              <span>
                {z.active}/{z.devices} online
              </span>
              <span>{z.urllcUes ? `URLLC ${pct(z.urllcSla)}` : "no URLLC"}</span>
            </div>
          </button>
        );
      })}
    </div>
  );
}
