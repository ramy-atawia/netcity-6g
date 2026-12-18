"use client";

import { useEffect, useMemo, useState } from "react";
import { Button } from "@/components/ui/button";
import {
  COLS,
  GOAL_DAYS,
  GOAL_HAPPINESS,
  GOAL_POPULATION,
  ROWS,
  SELL_REFUND,
  SITES,
  build,
  endDay,
  evaluate,
  idx,
  newGame,
  sell,
  type GameState,
  type SiteType,
} from "./engine";

type Tool = SiteType | "sell" | "inspect";

const STORAGE_KEY = "netcity-simple-v1";
const ZONE_STYLE: Record<string, string> = {
  home: "bg-sky-900/60",
  shops: "bg-amber-800/60",
  industry: "bg-zinc-700/70",
  water: "bg-blue-950",
};
const ZONE_NAME: Record<string, string> = { home: "Homes", shops: "Shops and offices", industry: "Industry", water: "Water" };
const SITE_LETTER: Record<SiteType, string> = { macro: "M", small: "S", subthz: "T" };

const usd = (n: number) => `${n < 0 ? "-" : ""}$${Math.abs(Math.round(n)).toLocaleString("en-US")}`;

function servedColor(served: number) {
  if (served >= 0.7) return "ring-emerald-400";
  if (served >= 0.4) return "ring-amber-400";
  return "ring-red-500";
}

export function GameApp() {
  const [g, setG] = useState<GameState>(() => newGame());
  const [tool, setTool] = useState<Tool>("small");
  const [hover, setHover] = useState<{ x: number; y: number } | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [ready, setReady] = useState(false);

  useEffect(() => {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      // eslint-disable-next-line react-hooks/set-state-in-effect -- saved games load after hydration to avoid a server mismatch
      if (raw) setG(JSON.parse(raw) as GameState);
    } catch {}
    setReady(true);
  }, []);

  useEffect(() => {
    if (ready) localStorage.setItem(STORAGE_KEY, JSON.stringify(g));
  }, [g, ready]);

  const ev = useMemo(() => evaluate(g), [g]);
  const playing = g.status === "playing";

  const act = (r: ReturnType<typeof build>) => {
    if (r.ok) {
      setG(r.state);
      setMessage(null);
    } else setMessage(r.error);
  };

  const click = (x: number, y: number) => {
    if (!playing) return;
    const site = g.sites.find((s) => s.x === x && s.y === y);
    if (tool === "sell") {
      if (site) act(sell(g, site.id));
      else setMessage("Click one of your sites to sell it.");
    } else if (tool !== "inspect") act(build(g, tool, x, y));
  };

  const finishDay = () => {
    setG((s) => endDay(s));
    setMessage(null);
  };

  const restart = () => {
    setG(newGame());
    setTool("small");
    setMessage(null);
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "1") setTool("macro");
      else if (e.key === "2") setTool("small");
      else if (e.key === "3") setTool("subthz");
      else if (e.key === "4") setTool("sell");
      else if (e.key === "Escape") setTool("inspect");
      else if (e.key === "Enter") setG((s) => endDay(s));
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const preview = useMemo(() => {
    if (!hover || tool === "sell" || tool === "inspect") return null;
    const r = SITES[tool].radius;
    const set = new Set<number>();
    for (let y = 0; y < ROWS; y++) for (let x = 0; x < COLS; x++) if (Math.hypot(x - hover.x, y - hover.y) <= r) set.add(idx(x, y));
    return set;
  }, [hover, tool]);

  const hoverTile = hover ? g.tiles[idx(hover.x, hover.y)] : null;
  const hoverEval = hover ? ev.tiles[idx(hover.x, hover.y)] : null;
  const hoverSite = hover ? g.sites.find((s) => s.x === hover.x && s.y === hover.y) : undefined;
  const popPct = Math.min(100, Math.round((ev.population / GOAL_POPULATION) * 100));
  const hapPct = Math.round(ev.happiness * 100);
  const runway = ev.net < 0 && g.cash > 0 ? Math.floor(g.cash / -ev.net) : null;

  return (
    <main className="mx-auto flex w-full max-w-6xl flex-1 flex-col gap-4 p-3 sm:p-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">NetCity</h1>
          <p className="text-sm text-muted-foreground">Connect a growing town with 6G sites without going broke.</p>
        </div>
        <div className="flex flex-wrap gap-2 text-sm" data-testid="stats">
          <Stat label="Day" value={`${Math.min(g.day, GOAL_DAYS)} / ${GOAL_DAYS}`} testid="day" />
          <Stat label="Cash" value={usd(g.cash)} testid="cash" tone={g.cash < 20_000 ? "bad" : undefined} />
          <Stat label="Taxes / day" value={usd(ev.income)} testid="income" />
          <Stat label="Upkeep / day" value={usd(ev.upkeep)} testid="upkeep" />
          <Stat label="Net / day" value={`${ev.net >= 0 ? "+" : ""}${usd(ev.net)}`} testid="net" tone={ev.net < 0 ? "bad" : "good"} />
        </div>
      </header>

      <section className="grid gap-2 rounded-xl border bg-card p-3 text-sm sm:grid-cols-2" aria-label="Goal">
        <Progress label={`People connected: ${ev.population.toLocaleString("en-US")} of ${GOAL_POPULATION.toLocaleString("en-US")}`} pct={popPct} testid="goal-pop" />
        <Progress label={`Happiness: ${hapPct}% (needs ${Math.round(GOAL_HAPPINESS * 100)}%)`} pct={Math.min(100, Math.round((hapPct / (GOAL_HAPPINESS * 100)) * 100))} testid="goal-happy" />
      </section>

      {g.status !== "playing" && (
        <div
          role="status"
          data-testid="game-over"
          className={`rounded-xl border p-4 ${g.status === "won" ? "border-emerald-500/60 bg-emerald-500/10" : "border-red-500/60 bg-red-500/10"}`}
        >
          <p className="text-lg font-semibold">{g.status === "won" ? `You win on day ${g.day - 1}.` : "Game over."}</p>
          <p className="text-sm text-muted-foreground">{g.log[0]?.text}</p>
          <Button className="mt-3" onClick={restart} data-testid="new-game">
            Start a new town
          </Button>
        </div>
      )}

      <div className="grid gap-4 lg:grid-cols-[1fr_20rem]">
        <section aria-label="Map" className="min-w-0">
          <div
            className="grid gap-[3px] rounded-xl border bg-black/40 p-2"
            style={{ gridTemplateColumns: `repeat(${COLS}, minmax(0, 1fr))` }}
            onMouseLeave={() => setHover(null)}
            data-testid="map"
          >
            {g.tiles.map((t, i) => {
              const x = i % COLS;
              const y = Math.floor(i / COLS);
              const site = g.sites.find((s) => s.x === x && s.y === y);
              const te = ev.tiles[i];
              const inPreview = preview?.has(i);
              const settled = t.zone !== "water" && t.pop > 0;
              return (
                <button
                  key={i}
                  type="button"
                  data-testid={`tile-${x}-${y}`}
                  aria-label={`${ZONE_NAME[t.zone]} at ${x},${y}${site ? `, ${SITES[site.type].label}` : ""}`}
                  onMouseEnter={() => setHover({ x, y })}
                  onFocus={() => setHover({ x, y })}
                  onClick={() => click(x, y)}
                  className={`relative flex aspect-square min-w-0 items-center justify-center rounded-md text-[10px] font-medium outline-none transition focus-visible:ring-2 focus-visible:ring-white ${ZONE_STYLE[t.zone]} ${
                    settled ? `ring-2 ring-inset ${servedColor(te.served)}` : t.zone === "water" ? "" : "opacity-60"
                  } ${inPreview ? "brightness-150 outline outline-2 outline-sky-300" : ""}`}
                >
                  {site ? (
                    <span className="flex size-6 items-center justify-center rounded-full bg-white text-xs font-bold text-slate-900 sm:size-8 sm:text-sm">
                      {SITE_LETTER[site.type]}
                    </span>
                  ) : settled ? (
                    <span className="text-white/80">{t.pop}</span>
                  ) : null}
                </button>
              );
            })}
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
            <span><span className="mr-1 inline-block size-2 rounded-full bg-emerald-400" />Well served</span>
            <span><span className="mr-1 inline-block size-2 rounded-full bg-amber-400" />Struggling</span>
            <span><span className="mr-1 inline-block size-2 rounded-full bg-red-500" />Unserved</span>
            <span>Numbers are people living in a block. Dim blocks are empty land.</span>
          </div>
          <div className="mt-2 min-h-10 rounded-lg border bg-card px-3 py-2 text-sm" data-testid="tile-info" aria-live="polite">
            {message ? (
              <span className="text-red-400" data-testid="message">{message}</span>
            ) : hoverTile && hoverEval ? (
              hoverSite ? (
                <span>
                  {SITES[hoverSite.type].label}: {Math.round((ev.sites.get(hoverSite.id)?.load ?? 0) * 100)}% loaded, reaches{" "}
                  {ev.sites.get(hoverSite.id)?.covered ?? 0} populated blocks, costs {usd(SITES[hoverSite.type].upkeep)} a day.
                  {(ev.sites.get(hoverSite.id)?.load ?? 0) > 1 && " Overloaded: add capacity nearby."}
                </span>
              ) : hoverTile.zone === "water" ? (
                <span>Water: nothing can be built here.</span>
              ) : hoverTile.pop > 0 ? (
                <span>
                  {ZONE_NAME[hoverTile.zone]}: {hoverTile.pop} people, {Math.round(hoverEval.served * 100)}% served, pays {usd(hoverEval.income)} a day.
                </span>
              ) : (
                <span>{ZONE_NAME[hoverTile.zone]}: empty land. It fills up when a neighbouring block is well served.</span>
              )
            ) : (
              <span className="text-muted-foreground">Pick a site type, then click a block. Blocks only pay when they are covered.</span>
            )}
          </div>
        </section>

        <aside className="flex flex-col gap-4">
          <section aria-label="Build" className="rounded-xl border bg-card p-3">
            <h2 className="mb-2 text-sm font-semibold">Build</h2>
            <div className="flex flex-col gap-2">
              {(Object.keys(SITES) as SiteType[]).map((k, i) => {
                const s = SITES[k];
                const afford = s.cost <= g.cash;
                return (
                  <button
                    key={k}
                    type="button"
                    data-testid={`tool-${k}`}
                    onClick={() => setTool(k)}
                    aria-pressed={tool === k}
                    className={`rounded-lg border p-2 text-left text-sm transition ${tool === k ? "border-sky-400 bg-sky-400/10" : "hover:bg-muted"}`}
                  >
                    <div className="flex items-center justify-between">
                      <span className="font-medium">{i + 1}. {s.label}</span>
                      <span className={afford ? "" : "text-red-400"}>{usd(s.cost)}</span>
                    </div>
                    <div className="text-xs text-muted-foreground">
                      {s.blurb}. Serves {s.capacity.toLocaleString("en-US")} people, reach {s.radius} blocks, {usd(s.upkeep)} a day.
                    </div>
                  </button>
                );
              })}
              <button
                type="button"
                data-testid="tool-sell"
                onClick={() => setTool("sell")}
                aria-pressed={tool === "sell"}
                className={`rounded-lg border p-2 text-left text-sm transition ${tool === "sell" ? "border-red-400 bg-red-400/10" : "hover:bg-muted"}`}
              >
                <span className="font-medium">4. Sell a site</span>
                <div className="text-xs text-muted-foreground">Get back {Math.round(SELL_REFUND * 100)}% of what you paid.</div>
              </button>
            </div>
          </section>

          <section aria-label="Turn" className="rounded-xl border bg-card p-3">
            <Button size="lg" className="h-10 w-full text-base" onClick={finishDay} disabled={!playing} data-testid="end-day">
              End day {g.day}
            </Button>
            <p className="mt-2 text-xs text-muted-foreground">
              Nothing changes until you end the day. Then taxes come in, upkeep goes out and blocks grow or shrink. Press Enter to end the day.
            </p>
            {runway !== null && playing && (
              <p className="mt-2 text-xs text-amber-400" data-testid="runway">
                Losing money: cash lasts about {runway} more {runway === 1 ? "day" : "days"}.
              </p>
            )}
          </section>

          <section aria-label="Log" className="rounded-xl border bg-card p-3">
            <h2 className="mb-2 text-sm font-semibold">What happened</h2>
            <ul className="space-y-1 text-xs text-muted-foreground" data-testid="log">
              {g.log.slice(0, 6).map((l, i) => (
                <li key={`${l.day}-${i}`}>
                  <span className="text-foreground/70">Day {l.day}:</span> {l.text}
                </li>
              ))}
            </ul>
          </section>
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <button type="button" className="underline-offset-2 hover:underline" onClick={restart} data-testid="restart">
              Restart
            </button>
            <a className="underline-offset-2 hover:underline" href="/twin">
              Advanced network twin
            </a>
          </div>
        </aside>
      </div>
    </main>
  );
}

function Stat({ label, value, testid, tone }: { label: string; value: string; testid: string; tone?: "good" | "bad" }) {
  return (
    <div className="rounded-lg border bg-card px-3 py-1.5">
      <div className="text-[10px] uppercase tracking-wide text-muted-foreground">{label}</div>
      <div className={`font-mono text-sm ${tone === "bad" ? "text-red-400" : tone === "good" ? "text-emerald-400" : ""}`} data-testid={testid}>
        {value}
      </div>
    </div>
  );
}

function Progress({ label, pct, testid }: { label: string; pct: number; testid: string }) {
  return (
    <div>
      <div className="mb-1 flex justify-between text-xs text-muted-foreground">
        <span data-testid={testid}>{label}</span>
      </div>
      <div className="h-2 overflow-hidden rounded-full bg-muted" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
        <div className="h-full rounded-full bg-sky-400 transition-all" style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}
