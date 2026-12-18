"use client";

import { AlertTriangle, Coins, TrendingDown, TrendingUp } from "lucide-react";
import { money } from "@/lib/format";
import type { EconomyState } from "@/lib/types";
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
      <div
        className="rounded-lg bg-white/5 px-3 py-1"
        title={`Taxes ${money(eco.incomePerDay)}/day minus upkeep ${money(eco.upkeepPerDay)}/day. One day lasts ${eco.prices.dayLengthS} simulated seconds.`}
      >
        <div className="text-[10px] leading-none text-muted-foreground">Net / day · day {Math.floor(eco.day)}</div>
        <div className={`flex items-center gap-1 font-mono text-base leading-tight tabular-nums ${net >= 0 ? "text-emerald-300" : "text-red-300"}`} data-testid="net-day">
          {net >= 0 ? <TrendingUp className="size-3.5" /> : <TrendingDown className="size-3.5" />}
          {signed(net)}
        </div>
      </div>
      {tight ? (
        <div className="flex items-center gap-1 rounded-lg bg-red-500/20 px-2 py-1 text-[11px] text-red-200" role="alert">
          <AlertTriangle className="size-3.5" />
          Cash runs out in {eco.runwayDays} days
        </div>
      ) : null}
    </div>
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

export function BudgetPanel({ eco }: { eco: EconomyState | null }) {
  if (!eco) return <p className="text-xs text-muted-foreground">The budget starts with the first tick.</p>;
  const max = Math.max(...eco.districts.map((d) => d.incomePerDay), 1);
  return (
    <div className="space-y-5" data-testid="finance-panel">
      <div className="grid grid-cols-3 gap-1.5">
        <Stat label="Taxes / day" value={money(eco.incomePerDay)} tone="text-emerald-300" />
        <Stat label="Upkeep / day" value={money(eco.upkeepPerDay)} tone="text-amber-300" />
        <Stat label="Net / day" value={signed(eco.netPerDay)} tone={eco.netPerDay >= 0 ? "text-emerald-300" : "text-red-300"} />
      </div>

      <section>
        <h3 className="mb-1.5 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Cash</h3>
        <Sparkline series={[{ values: eco.history.map((h) => h.cash), color: "#34d399", label: "Cash", fill: true }]} height={70} format={(v) => money(v)} />
        <Sparkline
          series={[
            { values: eco.history.map((h) => h.income), color: "#38bdf8", label: "Taxes/day" },
            { values: eco.history.map((h) => h.upkeep), color: "#fbbf24", label: "Upkeep/day" },
          ]}
          height={50}
          min={0}
          format={(v) => money(v)}
        />
        <p className="mt-1 text-[10px] text-muted-foreground">
          Since the start: collected {money(eco.totals.income)}, paid upkeep {money(eco.totals.upkeep)}, built {money(eco.totals.built)}, sold{" "}
          {money(eco.totals.refund)}. The city is {eco.trendPerDay > 0.02 ? "growing" : eco.trendPerDay < -0.02 ? "shrinking" : "holding steady"} ({eco.trendPerDay >= 0 ? "+" : ""}{Math.round(eco.trendPerDay * 100)}% a day): serve people well and more move in, neglect them and they leave.
        </p>
      </section>

      <section>
        <h3 className="mb-1.5 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Taxes by district (per day)</h3>
        <div className="space-y-1.5">
          {eco.districts.map((d) => (
            <div key={d.key} className="text-[11px]">
              <div className="flex justify-between">
                <span>{d.label}</span>
                <span className="font-mono text-muted-foreground">
                  {Math.round(d.served * 100)}% served · {money(d.incomePerDay)}
                </span>
              </div>
              <div className="h-1.5 rounded-full bg-white/10">
                <div
                  className={`h-full rounded-full ${d.served >= 0.9 ? "bg-emerald-400" : d.served >= 0.7 ? "bg-amber-400" : "bg-red-400"}`}
                  style={{ width: `${(d.incomePerDay / max) * 100}%` }}
                />
              </div>
            </div>
          ))}
        </div>
        <p className="mt-1.5 text-[10px] text-muted-foreground">
          A district pays in proportion to how well it is served, and poor service is punished hard. Find the red ones and cover them.
        </p>
      </section>

      <section>
        <h3 className="mb-1.5 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Price list</h3>
        <table className="w-full text-[11px]">
          <tbody className="font-mono">
            {Object.entries(eco.prices.upkeepDay).map(([k, v]) => (
              <tr key={k}>
                <td className="font-sans capitalize">{k === "subthz" ? "Sub-THz AP" : k === "small" ? "mmWave cell" : "Macro gNB"}</td>
                <td className="text-right text-muted-foreground">upkeep {money(v)}/day</td>
                <td className="text-right text-muted-foreground">{eco.prices.buildTimeS[k]} s to build</td>
              </tr>
            ))}
          </tbody>
        </table>
        <p className="mt-1 text-[10px] text-muted-foreground">Sleeping sites cost less upkeep. Selling returns {Math.round(eco.prices.sellRefund * 100)}% of the build price.</p>
      </section>

      {eco.log.length ? (
        <section>
          <h3 className="mb-1.5 text-[11px] font-semibold tracking-wide text-muted-foreground uppercase">Ledger</h3>
          <ul className="space-y-0.5 text-[11px]">
            {eco.log.map((l, i) => (
              <li key={`${l.t}-${i}`} className="flex justify-between gap-2">
                <span className="truncate">{l.text}</span>
                <span className="shrink-0 font-mono text-muted-foreground">{l.clock}</span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}
    </div>
  );
}
