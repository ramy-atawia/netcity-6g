"use client";

import { AlertTriangle, Coins, TrendingDown, TrendingUp, Users } from "lucide-react";
import { money } from "@/lib/format";
import type { EconomyState, Projection } from "@/lib/types";
import { Sparkline } from "./sparkline";

const signed = (v: number) => `${v >= 0 ? "+" : "-"}${money(Math.abs(v))}`;

export function EconomyBar({ eco }: { eco: EconomyState | null }) {
  if (!eco) return null;
  const net = eco.netPerDay;
  const tight = eco.runwayDays !== null && eco.runwayDays < 3;
  return (
    <div className="flex items-center gap-1.5" data-testid="economy-bar">
      <div className={`rounded-lg px-3 py-1 ${eco.cash < 0 ? "bg-red-500/20" : "bg-emerald-500/10"}`} title="Cash on hand">
        <div className="text-[10px] leading-none text-muted-foreground">Cash</div>
        <div className="flex items-center gap-1 font-mono text-base leading-tight tabular-nums" data-testid="cash">
          <Coins className="size-3.5 text-emerald-300" />
          {eco.cash < 0 ? "-" : ""}
          {money(Math.abs(eco.cash))}
        </div>
      </div>
      <div className="rounded-lg bg-white/5 px-3 py-1" title={`Revenue ${money(eco.revenuePerDay)}/day minus running costs ${money(eco.opexPerDay)}/day. One day lasts ${eco.dayLengthS} simulated seconds.`}>
        <div className="text-[10px] leading-none text-muted-foreground">Net / day · day {Math.floor(eco.day)}</div>
        <div className={`flex items-center gap-1 font-mono text-base leading-tight tabular-nums ${net >= 0 ? "text-emerald-300" : "text-red-300"}`} data-testid="net-day">
          {net >= 0 ? <TrendingUp className="size-3.5" /> : <TrendingDown className="size-3.5" />}
          {signed(net)}
        </div>
      </div>
      <div className="hidden rounded-lg bg-white/5 px-3 py-1 md:block" title="Subscribers grow when service is good and churn when it is poor">
        <div className="text-[10px] leading-none text-muted-foreground">Subscribers</div>
        <div className="flex items-center gap-1 font-mono text-base leading-tight tabular-nums">
          <Users className="size-3.5 text-sky-300" />
          {(eco.subs / 1000).toFixed(1)}k
        </div>
      </div>
      {tight || eco.bankrupt ? (
        <div className="flex items-center gap-1 rounded-lg bg-red-500/20 px-2 py-1 text-[11px] text-red-200" role="alert">
          <AlertTriangle className="size-3.5" />
          {eco.bankrupt ? "Bankrupt: sell sites or cut costs" : `Cash runs out in ${eco.runwayDays} days`}
        </div>
      ) : null}
    </div>
  );
}

export function RoiLine({ roi, compact = false }: { roi: Projection | null; compact?: boolean }) {
  if (!roi) {
    return compact ? null : <p className="text-[10px] text-muted-foreground">Run an experiment to see the projected return.</p>;
  }
  const good = roi.netPerDay > 0 && (roi.paybackDays !== null || roi.capex <= 0);
  return (
    <p className={`text-[10px] leading-snug ${good ? "text-emerald-200" : "text-amber-200"}`} data-testid="roi-line">
      Projected {signed(roi.netPerDay)}/day net
      {roi.capex <= 0 ? ", no build cost" : roi.paybackDays !== null ? `, pays back in ~${roi.paybackDays} days` : ", does not pay back"}
      {roi.paybackBestDays !== null && roi.paybackWorstDays !== null && roi.paybackWorstDays !== roi.paybackBestDays
        ? ` (${roi.paybackBestDays}–${roi.paybackWorstDays})`
        : ""}
      {roi.paybackBestDays !== null && roi.paybackWorstDays === null ? " (could lose money)" : ""}
    </p>
  );
}

function Stat({ label, value, tone }: { label: string; value: string; tone?: string }) {
  return (
    <div className="rounded bg-slate-950/40 px-2 py-1.5">
      <div className="text-[10px] text-muted-foreground">{label}</div>
      <div className={`font-mono text-sm ${tone ?? ""}`}>{value}</div>
    </div>
  );
}

function Bars({ rows, color }: { rows: { label: string; value: number }[]; color: string }) {
  const max = Math.max(...rows.map((r) => r.value), 1);
  return (
    <div className="space-y-1">
      {rows.map((r) => (
        <div key={r.label} className="text-[11px]">
          <div className="flex justify-between">
            <span className="text-muted-foreground">{r.label}</span>
            <span className="font-mono">{money(r.value)}</span>
          </div>
          <div className="h-1 rounded-full bg-white/10">
            <div className="h-full rounded-full" style={{ width: `${(r.value / max) * 100}%`, background: color }} />
          </div>
        </div>
      ))}
    </div>
  );
}

function Block({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section>
      <h3 className="mb-1.5 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">{title}</h3>
      {children}
    </section>
  );
}

export function FinancePanel({ eco, onLocate }: { eco: EconomyState | null; onLocate: (id: number) => void }) {
  if (!eco) return <p className="text-xs text-muted-foreground">Finance starts with the first tick.</p>;
  const t = eco.totals;
  const spentCapex = Object.values(t.capex).reduce((a, b) => a + b, 0);
  const earned = Object.values(t.revenue).reduce((a, b) => a + b, 0) - t.penalty;
  const running = t.opex.sites + t.opex.energy + t.opex.licences;
  const profit = earned - running - spentCapex + t.refund;
  return (
    <div className="space-y-5" data-testid="finance-panel">
      <div className="grid grid-cols-3 gap-1.5">
        <Stat label="Revenue / day" value={money(eco.revenuePerDay)} tone="text-emerald-300" />
        <Stat label="Running cost / day" value={money(eco.opexPerDay)} tone="text-amber-300" />
        <Stat label="Net / day" value={signed(eco.netPerDay)} tone={eco.netPerDay >= 0 ? "text-emerald-300" : "text-red-300"} />
        <Stat label="Subscribers" value={`${(eco.subs / 1000).toFixed(1)}k`} />
        <Stat label="Service quality" value={`${Math.round(eco.quality * 100)}%`} />
        <Stat label="Traffic vs start" value={`${Math.round(eco.demandScale * 100)}%`} />
      </div>

      <Block title="Cash">
        <Sparkline
          series={[{ values: eco.history.map((h) => h.cash), color: "#34d399", label: "Cash", fill: true }]}
          height={70}
          format={(v) => money(v)}
        />
        <Sparkline
          series={[
            { values: eco.history.map((h) => h.revenue), color: "#38bdf8", label: "Revenue/day" },
            { values: eco.history.map((h) => h.opex), color: "#fbbf24", label: "Cost/day" },
          ]}
          height={50}
          min={0}
          format={(v) => money(v)}
        />
        <p className="mt-1 text-[10px] text-muted-foreground">
          Since the start: earned {money(earned)}, running costs {money(running)}, built {money(spentCapex)}, sold {money(t.refund)}. Profit{" "}
          <span className={profit >= 0 ? "text-emerald-300" : "text-red-300"}>{signed(profit)}</span>.
        </p>
      </Block>

      <Block title="Where the money comes from (per day)">
        <Bars
          color="#38bdf8"
          rows={[
            { label: "Mobile broadband (eMBB)", value: eco.bySlice.eMBB },
            { label: "Enterprise URLLC contracts", value: eco.bySlice.URLLC },
            { label: "IoT connectivity (mMTC)", value: eco.bySlice.mMTC },
          ]}
        />
        {t.penalty > 0 ? <p className="mt-1 text-[10px] text-amber-200">SLA penalties so far: {money(t.penalty)} (URLLC below 85%)</p> : null}
        <div className="mt-2">
          <Bars color="#a78bfa" rows={eco.zones.map((z) => ({ label: z.label, value: z.revenuePerDay }))} />
        </div>
      </Block>

      <Block title="What it costs">
        <Bars
          color="#fbbf24"
          rows={[
            { label: "Sites, backhaul, spectrum", value: t.opex.sites },
            { label: "Electricity", value: t.opex.energy },
            { label: "AI agent licences", value: t.opex.licences },
            { label: "Builds and upgrades", value: t.capex.build + t.capex.upgrade },
            { label: "Licence fees and repairs", value: t.capex.licence + t.capex.repair },
          ]}
        />
      </Block>

      <Block title="Return on what you built">
        <div className="space-y-1.5">
          {eco.assets.map((a) => (
            <button
              key={a.id}
              onClick={() => onLocate(a.id)}
              className="w-full rounded-lg border border-white/10 bg-white/[0.03] p-2 text-left text-[11px] hover:border-white/20"
              data-testid="asset-row"
            >
              <div className="flex justify-between">
                <span className="font-mono font-medium">{a.name}</span>
                <span className={`font-mono ${a.net >= 0 ? "text-emerald-300" : "text-red-300"}`}>{signed(a.net)}</span>
              </div>
              <div className="mt-0.5 flex justify-between text-[10px] text-muted-foreground">
                <span>
                  earned {money(a.revenue)} − costs {money(a.opex)}
                </span>
                <span>{a.sunk ? "existing network" : `paid ${money(a.capex)}`}</span>
              </div>
              {a.paidBackPct !== null && !a.sunk ? (
                <div className="mt-1 h-1 rounded-full bg-white/10">
                  <div className="h-full rounded-full bg-emerald-400" style={{ width: `${Math.max(0, Math.min(1, a.paidBackPct)) * 100}%` }} />
                </div>
              ) : null}
              {a.projected ? (
                <div className="mt-1 text-[10px] text-violet-200">
                  Lab projected {signed(a.projected.netPerDay)}/day
                  {a.projected.paybackDays !== null ? `, payback ${a.projected.paybackDays} days` : ""}; so far{" "}
                  {a.ageDays > 0.05 ? `${signed(a.net / Math.max(a.ageDays, 0.05))}/day` : "too early to tell"}
                </div>
              ) : null}
            </button>
          ))}
        </div>
        <p className="mt-1 text-[10px] text-muted-foreground">
          Revenue is shared out by each site&apos;s served traffic. A site that lifts nobody&apos;s service earns little, so check coverage before you
          build. Selling returns {Math.round(eco.prices.sellRefund * 100)}% of what you paid.
        </p>
      </Block>

      {eco.log.length ? (
        <Block title="Ledger">
          <ul className="space-y-0.5 text-[11px]">
            {eco.log.map((l, i) => (
              <li key={`${l.t}-${i}`} className="flex justify-between gap-2">
                <span className="truncate">{l.text}</span>
                <span className="shrink-0 font-mono text-muted-foreground">{l.clock}</span>
              </li>
            ))}
          </ul>
        </Block>
      ) : null}
    </div>
  );
}
