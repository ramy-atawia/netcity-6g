import { X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { CELL_COLORS } from "@/components/city/iso";
import { mbps, money, pct } from "@/lib/format";
import type { Cell, EconomyState, TwinState, WorldInfo } from "@/lib/types";
import { Sparkline } from "./sparkline";

const SLICE_COLORS: Record<string, string> = { eMBB: "#60a5fa", URLLC: "#facc15", mMTC: "#a78bfa" };
const KIND_LABEL = ["Vehicle", "Pedestrian", "IoT sensor"];
const APP_LABEL: Record<string, string> = {
  video: "Video streaming",
  xr: "Holographic XR",
  infotainment: "In-car infotainment",
  v2x: "V2X safety messages",
  haptic: "Haptic / tactile",
  sensor: "Sensor telemetry",
};

function Row({ k, v }: { k: string; v: React.ReactNode }) {
  return (
    <div className="flex justify-between gap-3 text-xs">
      <span className="text-muted-foreground">{k}</span>
      <span className="text-right font-mono">{v}</span>
    </div>
  );
}

export function CellInspector({
  cell,
  world,
  onClose,
  onPatch,
  onRemove,
  onUpgrade,
  eco,
}: {
  cell: Cell;
  world: WorldInfo;
  onClose: () => void;
  onPatch: (patch: { sleeping?: boolean; failed?: boolean }) => void;
  onRemove: () => void;
  onUpgrade: () => void;
  eco: EconomyState | null;
}) {
  const ct = world.cellTypes[cell.type];
  const building = cell.buildLeft > 0;
  const status = building ? `Building ${Math.ceil(cell.buildLeft)} s` : cell.failed ? "Down" : cell.sleeping ? "Sleeping" : "On air";
  const asset = eco?.assets.find((a) => a.id === cell.id);
  const upgradeCost = eco?.prices.upgrade[cell.type] ?? 0;
  const maxed = cell.txBoost >= 5.9;
  return (
    <div className="w-72 rounded-xl border border-white/10 bg-slate-950/85 p-3 shadow-2xl backdrop-blur">
      <div className="flex items-start justify-between">
        <div>
          <div className="flex items-center gap-2">
            <span className="size-3 rounded-sm" style={{ background: CELL_COLORS[cell.type] }} />
            <span className="font-mono text-sm font-semibold">{cell.name}</span>
            <Badge variant={cell.failed ? "destructive" : "secondary"} className="text-[10px]">{status}</Badge>
          </div>
          <div className="mt-0.5 text-[11px] text-muted-foreground">
            {ct.label} · {cell.band} · {ct.bwMHz >= 1000 ? `${ct.bwMHz / 1000} GHz` : `${ct.bwMHz} MHz`} BW
          </div>
        </div>
        <button onClick={onClose} className="rounded p-1 text-muted-foreground hover:bg-white/10" aria-label="Close inspector">
          <X className="size-4" />
        </button>
      </div>
      <div className="mt-3 space-y-1">
        <Row k="PRB utilisation" v={pct(cell.util)} />
        <Row k="Connected UEs" v={cell.ues} />
        <Row k="Served / demand" v={`${mbps(cell.thr)} / ${mbps(cell.demand)}`} />
        <Row k="Power draw" v={`${cell.power.toFixed(0)} W`} />
        <Row k="URLLC latency (p90)" v={cell.urllcLatency ? `${cell.urllcLatency.toFixed(1)} ms` : "—"} />
        <Row k="CIO / Tx boost" v={`${cell.cio >= 0 ? "+" : ""}${cell.cio.toFixed(0)} dB / +${cell.txBoost.toFixed(0)} dB`} />
        <Row k="Mast height" v={`${cell.height.toFixed(0)} m`} />
      </div>
      <div className="mt-3">
        <div className="mb-1 text-[11px] text-muted-foreground">Slice PRB quota (bar) and usage (fill)</div>
        <div className="flex h-3 overflow-hidden rounded-full bg-white/5">
          {Object.entries(cell.sliceShare).map(([s, share]) => (
            <div key={s} className="relative h-full" style={{ width: `${share * 100}%`, background: `${SLICE_COLORS[s]}33` }}>
              <div className="h-full" style={{ width: `${Math.min(1, cell.sliceUtil[s] ?? 0) * 100}%`, background: SLICE_COLORS[s] }} />
            </div>
          ))}
        </div>
        <div className="mt-1 flex gap-3 text-[10px] text-muted-foreground">
          {Object.entries(cell.sliceShare).map(([s, share]) => (
            <span key={s} className="inline-flex items-center gap-1">
              <span className="size-1.5 rounded-full" style={{ background: SLICE_COLORS[s] }} />
              {s} {pct(share)}
            </span>
          ))}
        </div>
      </div>
      {asset ? (
        <div className="mt-3 rounded-lg bg-white/5 p-2 text-[11px]">
          <Row k="Earned / running cost" v={`${money(asset.revenue)} / ${money(asset.opex)}`} />
          <Row k="Net so far" v={<span className={asset.net >= 0 ? "text-emerald-300" : "text-red-300"}>{asset.net >= 0 ? "+" : "-"}{money(Math.abs(asset.net))}</span>} />
        </div>
      ) : null}
      <div className="mt-3 grid grid-cols-2 gap-1.5">
        <Button size="sm" variant="secondary" disabled={cell.failed || building} onClick={() => onPatch({ sleeping: !cell.sleeping })}>
          {cell.sleeping ? "Wake" : "Sleep (saves power)"}
        </Button>
        <Button size="sm" variant="secondary" onClick={() => onPatch({ failed: !cell.failed })} title={cell.failed ? `Repair crew ${money(eco?.prices.repair ?? 0)}` : "Simulate a failure"}>
          {cell.failed ? `Repair ${money(eco?.prices.repair ?? 0)}` : "Fail"}
        </Button>
        <Button size="sm" variant="secondary" disabled={building || maxed || (eco ? eco.cash < upgradeCost : false)} onClick={onUpgrade} data-testid="upgrade-mimo" title="Massive MIMO: +3 dB gain, higher running cost">
          {maxed ? "MIMO maxed" : `Upgrade MIMO ${money(upgradeCost)}`}
        </Button>
        <Button size="sm" variant="destructive" onClick={onRemove} data-testid="sell-site">
          Sell {asset ? `+${money(asset.sellValue)}` : ""}
        </Button>
      </div>
    </div>
  );
}

export interface UeTrace {
  id: string;
  sinr: number[];
  thr: number[];
  handovers: { clock: string; from: string; to: string }[];
  lastCell: number | null;
}

export function UeInspector({
  id,
  state,
  world,
  trace,
  following,
  onFollow,
  onClose,
}: {
  id: string;
  state: TwinState;
  world: WorldInfo;
  trace: UeTrace | null;
  following: boolean;
  onFollow: (on: boolean) => void;
  onClose: () => void;
}) {
  const i = state.ues.id.indexOf(id);
  if (i < 0) {
    return (
      <div className="w-72 rounded-xl border border-white/10 bg-slate-950/85 p-3 text-xs text-muted-foreground shadow-2xl backdrop-blur">
        {id} has reached its destination and left the map.
        <Button size="xs" variant="ghost" className="ml-2" onClick={onClose}>
          Close
        </Button>
      </div>
    );
  }
  const u = state.ues;
  const cell = state.cells.find((c) => c.id === u.c[i]);
  const app = u.a[i] >= 0 ? state.apps[u.a[i]] : null;
  const subtype = u.k[i] === 0 ? world.vehicleTypes[u.v[i]] : u.k[i] === 1 ? world.personas[u.v[i]] : null;
  const title = subtype ? subtype.charAt(0).toUpperCase() + subtype.slice(1) : KIND_LABEL[u.k[i]];
  return (
    <div className="w-72 rounded-xl border border-white/10 bg-slate-950/85 p-3 shadow-2xl backdrop-blur" data-testid="ue-inspector">
      <div className="flex items-start justify-between">
        <div>
          <div className="text-sm font-semibold">{title}</div>
          <div className="font-mono text-[11px] text-muted-foreground">
            {KIND_LABEL[u.k[i]]} · {id}
          </div>
        </div>
        <div className="flex items-center gap-1">
          <Button size="xs" variant={following ? "default" : "secondary"} onClick={() => onFollow(!following)} data-testid="follow-btn">
            {following ? "Following" : "Follow"}
          </Button>
          <button onClick={onClose} className="rounded p-1 text-muted-foreground hover:bg-white/10" aria-label="Close inspector">
            <X className="size-4" />
          </button>
        </div>
      </div>
      <div className="mt-3 space-y-1">
        <Row k="Application" v={app ? world.appLabels[app] ?? APP_LABEL[app] ?? app : "Idle"} />
        <Row k="Serving cell" v={cell ? `${cell.name} · ${cell.band}` : "No coverage"} />
        <Row k="SINR" v={`${u.s[i]} dB`} />
        <Row k="Throughput" v={app ? `${mbps(u.t[i])} of ${mbps(u.d[i])}` : "—"} />
      </div>
      {trace && trace.sinr.length > 1 ? (
        <div className="mt-3 space-y-2">
          <div>
            <div className="mb-0.5 text-[10px] text-muted-foreground">SINR, last {trace.sinr.length} s (dB)</div>
            <Sparkline series={[{ values: trace.sinr, color: "#22d3ee", label: "SINR", fill: true }]} height={40} format={(v) => v.toFixed(0)} />
          </div>
          <div>
            <div className="mb-0.5 text-[10px] text-muted-foreground">Throughput (Mbps)</div>
            <Sparkline series={[{ values: trace.thr, color: "#4ade80", label: "Mbps", fill: true }]} height={40} min={0} format={(v) => v.toFixed(0)} />
          </div>
        </div>
      ) : null}
      <div className="mt-3">
        <div className="mb-1 text-[10px] uppercase tracking-wide text-muted-foreground">Handovers</div>
        {trace?.handovers.length ? (
          <div className="max-h-24 space-y-0.5 overflow-y-auto font-mono text-[10px]">
            {trace.handovers.map((h, k) => (
              <div key={k} className="flex gap-2">
                <span className="text-muted-foreground">{h.clock}</span>
                <span>
                  {h.from} → {h.to}
                </span>
              </div>
            ))}
          </div>
        ) : (
          <div className="text-[11px] text-muted-foreground">None yet while watching.</div>
        )}
      </div>
    </div>
  );
}
