"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  Antenna,
  Bell,
  Bot,
  Brain,
  Flag,
  FlaskConical,
  Focus,
  ListTree,
  Minus,
  Plus,
  CalendarClock,
  Car,
  Hammer,
  Landmark,
  Moon,
  MousePointer2,
  Pause,
  Play,
  PowerOff,
  RadioTower,
  RotateCcw,
  Sun,
  Sunrise,
  Users,
  Wifi,
  Zap,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { ScrollArea } from "@/components/ui/scroll-area";
import { type CanvasControls, CityCanvas, type Selection } from "@/components/city/city-canvas";
import { CELL_COLORS, nightFactor } from "@/components/city/iso";
import { useTwin } from "@/hooks/use-twin";
import { api } from "@/lib/api";
import { money } from "@/lib/format";
import type { Alert, Cell, CellTypeKey, Overlay, Projection, Recommendation, Tool } from "@/lib/types";
import { KpiPanel } from "./kpi-panel";
import { EconomyBar, FinancePanel } from "./economy";
import { AgentsPanel, DecisionFeed } from "./agents-panel";
import { CellInspector, UeInspector, type UeTrace } from "./inspector";
import { TrafficPanel } from "./traffic-panel";
import { AdvisorPanel } from "./advisor-panel";
import { Mood, ZoneCards } from "./zone-cards";
import { LabPanel } from "./lab-panel";
import { MissionHud, MissionPicker } from "./missions";

const TRACE_LEN = 60;
const NEWS_TONE: Record<string, string> = {
  info: "text-sky-300",
  warn: "text-amber-300",
  bad: "text-red-300",
  good: "text-emerald-300",
};

const SPEEDS = [1, 2, 5, 10];

const TOOLS: { key: Tool; label: string; icon: React.ElementType; hint: string; shortcut: string }[] = [
  { key: "select", label: "Inspect", icon: MousePointer2, hint: "Click a site or device; drag to pan", shortcut: "1" },
  { key: "macro", label: "Macro gNB", icon: RadioTower, hint: "3.5 GHz coverage layer", shortcut: "2" },
  { key: "small", label: "mmWave cell", icon: Antenna, hint: "28 GHz capacity cell", shortcut: "3" },
  { key: "subthz", label: "Sub-THz AP", icon: Wifi, hint: "140 GHz 6G hotspot, line-of-sight only", shortcut: "4" },
  { key: "bulldoze", label: "Sell site", icon: Hammer, hint: "Click a site to sell it for half of what you paid", shortcut: "5" },
];

const SCENARIO_UI: { key: string; label: string; icon: React.ElementType }[] = [
  { key: "stadium", label: "Arena concert", icon: Users },
  { key: "rush_hour", label: "Rush hour", icon: Car },
  { key: "outage", label: "Cell outage", icon: PowerOff },
  { key: "night", label: "Jump to night", icon: Moon },
  { key: "morning", label: "Jump to morning", icon: Sunrise },
];

function MapButton({ label, onClick, children }: { label: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <Button size="icon-sm" variant="secondary" className="bg-slate-950/80 shadow-lg backdrop-blur" onClick={onClick} aria-label={label} title={label}>
      {children}
    </Button>
  );
}

export function TwinApp() {
  const { world, state, heatmap, history, error, transport, mode, boot, reloadWorld } = useTwin();
  const [tool, setTool] = useState<Tool>("select");
  const [overlay, setOverlay] = useState<Overlay>("sinr");
  const [selection, setSelection] = useState<Selection>(null);
  const [hoverPt, setHoverPt] = useState<{ x: number; y: number } | null>(null);
  const [previewRaw, setPreviewRaw] = useState<(Projection & { key: string }) | null>(null);
  const [showLinks, setShowLinks] = useState(false);
  const [tab, setTab] = useState("live");
  const [follow, setFollow] = useState<string | null>(null);
  const [recFocus, setRecFocus] = useState<number | null>(null);
  const [trace, setTrace] = useState<UeTrace | null>(null);
  const [missionsOpen, setMissionsOpen] = useState(false);
  const controls = useRef<CanvasControls | null>(null);
  const camera = useCallback((fn: (c: CanvasControls) => void) => {
    if (controls.current) fn(controls.current);
  }, []);
  const [tracedT, setTracedT] = useState(-1);

  const watched = selection?.kind === "ue" ? selection.id : follow;
  const following = follow && state?.ues.id.includes(follow) ? follow : null;
  if (state && watched && state.t !== tracedT && state.ues.id.includes(watched)) {
    setTracedT(state.t);
    const i = state.ues.id.indexOf(watched);
    const cellName = (cid: number) => state.cells.find((c) => c.id === cid)?.name ?? "no coverage";
    setTrace((prev) => {
      const base: UeTrace = prev && prev.id === watched ? prev : { id: watched, sinr: [], thr: [], handovers: [], lastCell: null };
      const cell = state.ues.c[i];
      const handovers =
        base.lastCell !== null && base.lastCell !== cell
          ? [{ clock: state.clock, from: cellName(base.lastCell), to: cellName(cell) }, ...base.handovers].slice(0, 20)
          : base.handovers;
      return {
        id: watched,
        sinr: [...base.sinr, state.ues.s[i]].slice(-TRACE_LEN),
        thr: [...base.thr, state.ues.t[i]].slice(-TRACE_LEN),
        handovers,
        lastCell: cell,
      };
    });
  }
  const eco = state?.economy ?? null;
  const placing = tool === "macro" || tool === "small" || tool === "subthz";
  const previewKey = placing && hoverPt ? `${tool}:${Math.round(hoverPt.x)}:${Math.round(hoverPt.y)}` : null;
  useEffect(() => {
    if (!previewKey || !hoverPt) return;
    let dead = false;
    const id = setTimeout(async () => {
      try {
        const r = await api.post<Projection>("/api/economy/preview", { kind: "build", type: tool, x: hoverPt.x, y: hoverPt.y });
        if (!dead) setPreviewRaw({ ...r, key: previewKey });
      } catch {
        if (!dead) setPreviewRaw(null);
      }
    }, 250);
    return () => {
      dead = true;
      clearTimeout(id);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [previewKey]);
  const preview = previewRaw && previewRaw.key === previewKey ? previewRaw : null;
  const [toast, setToast] = useState<{ text: string; tone: "info" | "error"; id: number } | null>(null);

  const notify = useCallback((text: string, tone: "info" | "error" = "info") => {
    setToast({ text, tone, id: Date.now() });
  }, []);
  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), 3500);
    return () => clearTimeout(t);
  }, [toast]);

  const run = useCallback(
    async (fn: () => Promise<unknown>, ok?: string) => {
      try {
        await fn();
        if (ok) notify(ok);
      } catch (e) {
        notify((e as Error).message, "error");
      }
    },
    [notify],
  );

  const control = useCallback((body: Record<string, unknown>) => run(() => api.post("/api/control", body)), [run]);

  const onPlace = useCallback(
    (type: CellTypeKey, x: number, y: number) =>
      run(async () => {
        const cell = await api.post<Cell>("/api/cells", { type, x, y });
        setSelection({ kind: "cell", id: cell.id });
        notify(`Ordered ${cell.name} for ${money(world?.cellTypes[type].capex ?? 0)}: live in ${eco?.prices.buildTimeS[type] ?? 0} s`);
      }),
    [run, notify, world, eco],
  );

  const onBulldoze = useCallback(
    (cell: Cell) => run(() => api.del(`/api/cells/${cell.id}`), `Sold ${cell.name}`),
    [run],
  );

  const onAlertClick = useCallback(
    (a: Alert) => {
      camera((c) => c.focus(a.x, a.y, 2.6));
      const c = state?.cells.find((x) => x.name === a.target);
      if (c) setSelection({ kind: "cell", id: c.id });
    },
    [state, camera],
  );

  const onRecClick = useCallback((r: Recommendation) => {
    setTab("advisor");
    setRecFocus(r.id);
    const { x, y } = r;
    if (x != null && y != null) camera((c) => c.focus(x, y, 2.4));
  }, [camera]);

  const applyRec = useCallback(
    async (r: Recommendation, override = false) => {
      await run(async () => {
        await api.post(`/api/recommendations/${r.id}/apply`, { override });
        notify(`${override ? "Overrode the trust boundary" : "Applied"}: ${r.title}`);
      });
    },
    [run, notify],
  );

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return;
      const t = TOOLS.find((x) => x.shortcut === e.key);
      if (t) setTool(t.key);
      if (e.key === "Escape") {
        setTool("select");
        setSelection(null);
        setFollow(null);
      }
      if (e.key === " " && state) {
        e.preventDefault();
        control({ paused: !state.paused });
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [state, control]);

  if (!world) {
    return (
      <div className="dark flex h-dvh items-center justify-center bg-slate-950 p-6 text-slate-100">
        <div className="max-w-md space-y-3 text-center">
          <RadioTower className="mx-auto size-10 animate-pulse text-cyan-400" />
          <h1 className="text-xl font-semibold">
            {mode === "browser" ? "Starting the twin in your browser…" : "Connecting to the simulation engine…"}
          </h1>
          {mode === "browser" ? (
            boot?.phase === "error" ? (
              <p className="text-sm text-red-300">
                The in-browser engine couldn&apos;t start ({boot.detail}). Check your connection and reload the page.
              </p>
            ) : (
              <p className="text-sm text-slate-400" data-testid="boot-status">
                {boot?.detail ?? "Preparing the engine"}. The first visit downloads the Python runtime (about 10 MB).
              </p>
            )
          ) : error ? (
            <p className="text-sm text-slate-400">
              The twin engine isn&apos;t answering yet ({error}). Start it with <code className="rounded bg-white/10 px-1">./dev.sh</code>{" "}
              from the project root; this page retries automatically.
            </p>
          ) : (
            <p className="text-sm text-slate-400">Generating the city road network and seeding the RAN.</p>
          )}
        </div>
      </div>
    );
  }

  const selectedCell = selection?.kind === "cell" ? state?.cells.find((c) => c.id === selection.id) : undefined;
  const night = state ? nightFactor(state.hour) > 0.5 : false;
  const k = state?.kpis && "capex" in state.kpis ? state.kpis : undefined;

  return (
    <div className="dark flex h-dvh flex-col bg-slate-950 text-foreground">
      <header className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-white/10 bg-slate-900/80 px-4 py-2">
        <div className="flex items-center gap-2">
          <div className="flex size-8 items-center justify-center rounded-lg bg-gradient-to-br from-cyan-400 to-fuchsia-500">
            <RadioTower className="size-4 text-slate-950" />
          </div>
          <div className="leading-tight">
            <div className="text-sm font-semibold">NetCity 6G</div>
            <div className="text-[11px] text-muted-foreground">Network digital twin</div>
          </div>
        </div>

        <EconomyBar eco={eco} />

        <div className="flex items-center gap-2 rounded-lg bg-white/5 px-3 py-1">
          {night ? <Moon className="size-4 text-indigo-300" /> : <Sun className="size-4 text-amber-300" />}
          <span className="font-mono text-lg tabular-nums" data-testid="clock">{state?.clock ?? "--:--"}</span>
          {k ? <span className="text-[11px] text-muted-foreground">traffic {Math.round(k.trafficLevel * 100)}%</span> : null}
        </div>

        <div className="flex items-center gap-1">
          <Button
            size="icon-sm"
            variant="secondary"
            onClick={() => state && control({ paused: !state.paused })}
            aria-label={state?.paused ? "Resume" : "Pause"}
          >
            {state?.paused ? <Play /> : <Pause />}
          </Button>
          {SPEEDS.map((s) => (
            <Button
              key={s}
              size="sm"
              variant={state?.speed === s ? "default" : "ghost"}
              onClick={() => control({ speed: s, paused: false })}
              className="font-mono"
            >
              {s}×
            </Button>
          ))}
        </div>

        <div className="hidden items-center gap-1.5 text-[11px] 2xl:flex">
          <Badge variant="outline" className="gap-1"><Car className="size-3" /> {state?.mobilityEngine ?? world.world.mobilityEngine} traffic</Badge>
          <Badge variant="outline">3GPP TR 38.901 channel</Badge>
          <Badge variant="outline">O-RAN SMO · RIC</Badge>
        </div>

        {state ? (
          <div className="flex items-center gap-2" data-testid="happiness">
            <div className="flex items-center gap-1.5 rounded-lg bg-white/5 px-2.5 py-1" title="Citizen happiness: how well people get the service they want">
              <Mood value={state.happiness} className="size-5" />
              <div className="leading-tight">
                <div className="text-[10px] text-muted-foreground">Happiness</div>
                <div className="flex items-center gap-1.5">
                  <span className="font-mono text-sm font-semibold">{Math.round(state.happiness)}</span>
                  <div className="h-1.5 w-14 overflow-hidden rounded-full bg-white/10">
                    <div
                      className={`h-full ${state.happiness >= 75 ? "bg-emerald-400" : state.happiness >= 55 ? "bg-amber-400" : "bg-red-400"}`}
                      style={{ width: `${state.happiness}%` }}
                    />
                  </div>
                </div>
              </div>
            </div>
            <button
              onClick={() => state.alerts[0] && onAlertClick(state.alerts[0])}
              className={`flex items-center gap-1 rounded-lg px-2 py-1.5 text-xs ${
                state.alerts.some((a) => a.severity === "critical")
                  ? "bg-red-500/20 text-red-200"
                  : state.alerts.length
                    ? "bg-amber-500/15 text-amber-200"
                    : "bg-white/5 text-muted-foreground"
              }`}
              title={state.alerts.map((a) => a.title).join("\n") || "No active alerts"}
              data-testid="alerts-chip"
            >
              <Bell className="size-3.5" /> {state.alerts.length}
            </button>
            <button
              onClick={() => setTab("advisor")}
              className={`flex items-center gap-1 rounded-lg px-2 py-1.5 text-xs ${
                state.advisor.open.some((r) => r.status === "open") ? "bg-violet-500/20 text-violet-200" : "bg-white/5 text-muted-foreground"
              }`}
              title="AI recommendations"
            >
              <Bot className="size-3.5" /> {state.advisor.open.filter((r) => r.status === "open").length}
            </button>
          </div>
        ) : null}

        <div className="flex items-center gap-1.5">
          <Button size="sm" variant="secondary" onClick={() => setMissionsOpen(true)} data-testid="missions-button">
            <Flag className="text-amber-300" /> Missions
          </Button>
          {state?.lab ? (
            <button
              onClick={() => setTab("lab")}
              className="hidden items-center gap-1.5 rounded-lg bg-cyan-500/10 px-2 py-1.5 text-xs text-cyan-100 md:flex"
              title={state.lab.job ? `Testing: ${state.lab.job.label}` : "Experiment Lab"}
              data-testid="lab-chip"
            >
              <FlaskConical className={`size-3.5 ${state.lab.job ? "animate-pulse" : ""}`} />
              {state.lab.counts.cleared ?? 0} cleared · {state.lab.experiments} runs
            </button>
          ) : null}
        </div>

        <div className="ml-auto flex items-center gap-3">
          <span
            className="hidden items-center gap-1 text-[10px] uppercase tracking-wide text-muted-foreground md:flex"
            title={
              transport === "browser"
                ? "The Python twin runs in this tab (Pyodide), with built-in grid traffic"
                : transport === "stream"
                  ? "Live server-sent event stream"
                  : "Polling the engine"
            }
          >
            <span
              className={`size-1.5 rounded-full ${transport === "stream" || transport === "browser" ? "animate-pulse bg-emerald-400" : "bg-amber-400"}`}
            />
            {transport === "stream" ? "live" : transport === "browser" ? "in-browser" : transport}
          </span>
          {k ? (
            <div className="hidden text-right text-[11px] leading-tight text-muted-foreground sm:block">
              <div>Network build-out</div>
              <div className="font-mono text-sm text-foreground">{money(k.capex)}</div>
            </div>
          ) : null}
          <Button
            size="sm"
            variant="ghost"
            onClick={() =>
              run(async () => {
                await api.post("/api/reset");
                setSelection(null);
                setFollow(null);
                reloadWorld();
              }, "City reset")
            }
          >
            <RotateCcw /> Reset
          </Button>
        </div>
      </header>

      {state?.news.length ? (
        <div className="flex h-7 items-center overflow-hidden border-b border-white/10 bg-slate-950 text-[11px]" data-testid="news-ticker">
          <span className="z-10 flex h-full shrink-0 items-center gap-1 bg-red-600 px-2 font-semibold uppercase tracking-wide text-white">
            <Activity className="size-3" /> Live
          </span>
          <div className="relative min-w-0 flex-1 overflow-hidden">
            <div className="news-ticker flex w-max gap-8 pl-4 whitespace-nowrap">
              {[0, 1].map((copy) =>
                state.news.slice(0, 12).map((n, idx) => (
                  <span key={`${copy}-${idx}`} aria-hidden={copy === 1}>
                    <span className="font-mono text-muted-foreground">{n.clock}</span>{" "}
                    <span className={NEWS_TONE[n.tone] ?? ""}>{n.text}</span>
                  </span>
                )),
              )}
            </div>
          </div>
        </div>
      ) : null}

      {error && state ? (
        <div className="bg-red-500/15 px-4 py-1 text-xs text-red-300">Lost contact with the engine: {error}. Retrying…</div>
      ) : null}

      <div className="flex min-h-0 flex-1 flex-col overflow-y-auto lg:flex-row lg:overflow-hidden">
        <main className="relative h-[62dvh] shrink-0 overflow-hidden lg:h-auto lg:min-h-0 lg:flex-1 lg:shrink bg-[radial-gradient(ellipse_at_center,#1e293b_0%,#020617_75%)]">
          <CityCanvas
            world={world}
            state={state}
            heatmap={heatmap}
            overlay={overlay}
            tool={tool}
            selection={selection}
            follow={following}
            showLinks={showLinks}
            onSelect={(s) => {
              setSelection(s);
              if (!s || s.kind !== "ue") setFollow(null);
            }}
            onPlace={onPlace}
            onBulldoze={onBulldoze}
            onHover={setHoverPt}
            onAlertClick={onAlertClick}
            onRecClick={onRecClick}
            ref={controls}
          />

          <div className="absolute right-3 bottom-3 flex flex-col gap-1 sm:bottom-[140px]">
            <MapButton label="Zoom in" onClick={() => camera((c) => c.zoomBy(1.35))}>
              <Plus />
            </MapButton>
            <MapButton label="Zoom out" onClick={() => camera((c) => c.zoomBy(1 / 1.35))}>
              <Minus />
            </MapButton>
            <MapButton label="Whole city" onClick={() => camera((c) => c.fit())}>
              <Focus />
            </MapButton>
          </div>

          {following ? (
            <div className="absolute top-14 left-1/2 flex -translate-x-1/2 items-center gap-2 rounded-full bg-slate-950/90 py-1 pr-1 pl-3 text-xs shadow-lg">
              <span className="size-2 animate-pulse rounded-full bg-cyan-400" />
              Following <span className="font-mono">{following}</span>
              <Button size="xs" variant="secondary" onClick={() => setFollow(null)}>
                Stop
              </Button>
            </div>
          ) : null}

          {/* tool palette */}
          <div className="absolute top-1/2 left-3 flex -translate-y-1/2 flex-col gap-1 rounded-xl border border-white/10 bg-slate-950/80 p-1.5 shadow-xl backdrop-blur">
            {TOOLS.map((t) => {
              const Icon = t.icon;
              const active = tool === t.key;
              const color = t.key in CELL_COLORS ? CELL_COLORS[t.key] : undefined;
              const capex = t.key in CELL_COLORS ? world.cellTypes[t.key as CellTypeKey].capex : null;
              return (
                <button
                  key={t.key}
                  onClick={() => setTool(t.key)}
                  title={`${t.label} (${t.shortcut}) — ${t.hint}`}
                  className={`group relative flex size-11 flex-col items-center justify-center rounded-lg transition ${
                    active ? "bg-white/15 ring-1 ring-white/30" : "hover:bg-white/10"
                  }`}
                >
                  <Icon className="size-5" style={{ color: color ?? (t.key === "bulldoze" ? "#fca5a5" : undefined) }} />
                  {capex ? <span className={`text-[9px] ${eco && eco.cash < capex ? "text-red-300" : "text-muted-foreground"}`}>{money(capex)}</span> : null}
                  <span className="pointer-events-none absolute left-full ml-2 hidden w-48 rounded-md bg-slate-900 px-2 py-1 text-left text-xs shadow-lg group-hover:block">
                    <span className="font-medium">{t.label}</span>
                    <span className="block text-[11px] text-muted-foreground">{t.hint}</span>
                  </span>
                </button>
              );
            })}
          </div>

          {/* events */}
          <div className="absolute top-3 left-3 flex max-w-[calc(100%-1.5rem)] flex-wrap items-center gap-1.5">
            <span className="flex items-center gap-1 rounded-md bg-slate-950/80 px-2 py-1 text-[11px] text-muted-foreground backdrop-blur">
              <CalendarClock className="size-3" /> Events
            </span>
            {SCENARIO_UI.map((s) => {
              const Icon = s.icon;
              const activeScenario = state?.scenarios.find((x) => x.name === s.key);
              return (
                <Button
                  key={s.key}
                  size="xs"
                  variant={activeScenario ? "default" : "secondary"}
                  className={activeScenario ? "shadow-lg" : "bg-slate-950/80 backdrop-blur"}
                  onClick={() =>
                    run(async () => {
                      const r = await api.post<{ message: string }>("/api/scenario", { name: s.key });
                      notify(r.message);
                    })
                  }
                >
                  <Icon /> {s.label}
                  {activeScenario ? <span className="font-mono opacity-70">{activeScenario.remaining}s</span> : null}
                </Button>
              );
            })}
          </div>

          {/* inspector */}
          <div className="absolute top-14 right-3">
            {selectedCell ? (
              <CellInspector
                cell={selectedCell}
                world={world}
                onClose={() => setSelection(null)}
                onPatch={(p) => run(() => api.patch(`/api/cells/${selectedCell.id}`, p))}
                onRemove={() => {
                  onBulldoze(selectedCell);
                  setSelection(null);
                }}
                onUpgrade={() => run(() => api.post(`/api/cells/${selectedCell.id}/upgrade`), `Upgraded ${selectedCell.name}`)}
                eco={eco}
              />
            ) : selection?.kind === "ue" && state ? (
              <UeInspector
                id={selection.id}
                state={state}
                world={world}
                trace={trace?.id === selection.id ? trace : null}
                following={follow === selection.id}
                onFollow={(on) => setFollow(on ? selection.id : null)}
                onClose={() => {
                  setSelection(null);
                  setFollow(null);
                }}
              />
            ) : null}
          </div>

          {/* overlay + legend */}
          <div className="absolute bottom-3 left-3 space-y-1.5 rounded-xl border border-white/10 bg-slate-950/80 p-2 text-[11px] shadow-xl backdrop-blur">
            <div className="flex gap-1">
              {(
                [
                  ["sinr", "SINR coverage"],
                  ["band", "Serving band"],
                  ["none", "Off"],
                ] as [Overlay, string][]
              ).map(([o, label]) => (
                <button
                  key={o}
                  onClick={() => setOverlay(o)}
                  className={`rounded-md px-2 py-1 ${overlay === o ? "bg-white/15" : "hover:bg-white/10"}`}
                >
                  {label}
                </button>
              ))}
              <button
                onClick={() => setShowLinks((v) => !v)}
                className={`rounded-md px-2 py-1 ${showLinks ? "bg-white/15" : "hover:bg-white/10"}`}
              >
                Radio links
              </button>
            </div>
            {overlay === "sinr" ? (
              <div className="flex items-center gap-2">
                <span className="text-muted-foreground">SINR</span>
                <div className="h-2 w-40 rounded-full bg-[linear-gradient(90deg,#7f1d1d,#dc2626,#f97316,#facc15,#84cc16,#22c55e,#06b6d4)]" />
                <span className="font-mono text-muted-foreground">-12 → 30 dB</span>
              </div>
            ) : overlay === "band" ? (
              <div className="flex gap-3">
                {(["macro", "small", "subthz"] as CellTypeKey[]).map((t) => (
                  <span key={t} className="inline-flex items-center gap-1">
                    <span className="size-2 rounded-sm" style={{ background: CELL_COLORS[t] }} />
                    {world.cellTypes[t].band}
                  </span>
                ))}
              </div>
            ) : null}
            <div className="flex flex-wrap gap-x-3 gap-y-0.5 text-muted-foreground">
              <span className="inline-flex items-center gap-1"><span className="size-2 rounded-full bg-emerald-500" /> served</span>
              <span className="inline-flex items-center gap-1"><span className="size-2 rounded-full bg-amber-500" /> degraded</span>
              <span className="inline-flex items-center gap-1"><span className="size-2 rounded-full bg-red-500" /> starved</span>
              <span className="inline-flex items-center gap-1"><span className="size-2 bg-violet-400" /> IoT</span>
              <span className="inline-flex items-center gap-1"><span className="size-2 rounded-full bg-violet-600 ring-1 ring-violet-300" /> AI idea</span>
            </div>
          </div>

          {tool !== "select" && tool !== "bulldoze" ? (
            <div className="pointer-events-none absolute top-14 left-1/2 hidden -translate-x-1/2 rounded-xl bg-slate-950/85 px-3 py-1.5 text-center text-xs shadow-lg md:block">
              <div>
                Click to build a {world.cellTypes[tool].label} for {money(world.cellTypes[tool].capex)} · Esc to cancel
              </div>
              {preview ? (
                <div className={`mt-0.5 ${preview.netPerDay > 0 ? "text-emerald-300" : "text-amber-300"}`} data-testid="placement-preview">
                  {preview.satGainPts >= 0 ? "+" : ""}
                  {preview.satGainPts.toFixed(1)} pts satisfaction ·{" "}
                  {preview.paybackDays !== null
                    ? `${preview.netPerDay > 0 ? "+" : ""}${money(preview.netPerDay)}/day, pays back in ~${preview.paybackDays} days`
                    : "would not pay back here"}
                  {preview.affordable === false ? " · not enough cash" : ""}
                </div>
              ) : null}
            </div>
          ) : null}

          {state?.mission ? (
            state.mission.done ? (
              <div className="absolute inset-0 z-20 flex items-center justify-center bg-slate-950/40">
                <MissionHud mission={state.mission} notify={notify} />
              </div>
            ) : (
              <div className="absolute top-14 left-[76px] z-10">
                <MissionHud mission={state.mission} notify={notify} />
              </div>
            )
          ) : null}

          {toast ? (
            <div
              key={toast.id}
              className={`absolute bottom-16 left-1/2 max-w-sm -translate-x-1/2 rounded-lg px-3 py-2 text-sm shadow-xl ${
                toast.tone === "error" ? "bg-red-600 text-white" : "bg-slate-100 text-slate-900"
              }`}
              role="status"
            >
              {toast.text}
            </div>
          ) : null}
        </main>

        <aside className="flex min-h-[70dvh] w-full flex-col lg:min-h-0 border-t border-white/10 bg-slate-900/60 lg:w-[440px] lg:border-t-0 lg:border-l">
          <Tabs value={tab} onValueChange={(v) => setTab(String(v))} className="flex min-h-0 flex-1 flex-col gap-0">
            <div className="px-3 pt-3">
              <TabsList className="w-full">
                <TabsTrigger value="live" title="Live KPIs">
                  <Activity /> <span className="hidden sm:inline">Live</span>
                </TabsTrigger>
                <TabsTrigger value="traffic" title="Traffic profiles">
                  <Car /> <span className="hidden sm:inline">Traffic</span>
                </TabsTrigger>
                <TabsTrigger value="advisor" title="AI advisor">
                  <Bot /> <span className="hidden sm:inline">Advisor</span>
                  {state?.advisor.open.some((r) => r.status === "open") ? (
                    <span className="rounded-full bg-violet-500/30 px-1.5 font-mono text-[10px] text-violet-200">
                      {state.advisor.open.filter((r) => r.status === "open").length}
                    </span>
                  ) : null}
                </TabsTrigger>
                <TabsTrigger value="finance" title="Finance and return on investment">
                  <Landmark /> <span className="hidden sm:inline">Finance</span>
                </TabsTrigger>
                <TabsTrigger value="lab" title="Experiment Lab">
                  <FlaskConical /> <span className="hidden sm:inline">Lab</span>
                </TabsTrigger>
                <TabsTrigger value="agents" title="SMO agents">
                  <Brain /> <span className="hidden sm:inline">SMO</span>
                </TabsTrigger>
                <TabsTrigger value="log" title="Agent decisions">
                  <ListTree /> <span className="hidden sm:inline">Log</span>
                </TabsTrigger>
              </TabsList>
            </div>
            <ScrollArea className="min-h-0 flex-1">
              <div className="p-3">
                {!state || !k ? (
                  <div className="space-y-2">
                    {Array.from({ length: 6 }).map((_, i) => (
                      <div key={i} className="h-14 animate-pulse rounded-lg bg-white/5" />
                    ))}
                  </div>
                ) : (
                  <>
                    <TabsContent value="live" className="space-y-4">
                      <section>
                        <h3 className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">Neighbourhoods</h3>
                        <ZoneCards zones={state.zones} onLocate={(z) => camera((c) => c.focus(z.x, z.y, 2.2))} />
                      </section>
                      <KpiPanel kpis={k} history={history} />
                    </TabsContent>
                    <TabsContent value="traffic">
                      <TrafficPanel
                        world={world}
                        state={state}
                        onProfile={(body) =>
                          run(async () => {
                            const r = await api.post<{ label: string }>("/api/profile", body);
                            if (body.key) notify(`Traffic profile: ${r.label}`);
                          })
                        }
                      />
                    </TabsContent>
                    <TabsContent value="advisor">
                      <AdvisorPanel
                        open={state.advisor.open}
                        history={state.advisor.history}
                        focusId={recFocus}
                        onApply={applyRec}
                        onOpenLab={() => setTab("lab")}
                        onDismiss={(r) => run(() => api.post(`/api/recommendations/${r.id}/dismiss`))}
                        onLocate={(r) => {
                          const { x, y } = r;
                          if (x != null && y != null) camera((c) => c.focus(x, y, 2.4));
                        }}
                      />
                    </TabsContent>
                    <TabsContent value="finance">
                      <FinancePanel eco={eco} onLocate={(id) => {
                        const c = state.cells.find((x) => x.id === id);
                        if (c) {
                          camera((cam) => cam.focus(c.x, c.y, 2.6));
                          setSelection({ kind: "cell", id });
                        }
                      }} />
                    </TabsContent>
                    <TabsContent value="lab">
                      <LabPanel notify={notify} onLocate={(x, y) => camera((c) => c.focus(x, y, 2.4))} />
                    </TabsContent>
                    <TabsContent value="agents">
                      <AgentsPanel
                        agents={state.agents}
                        intent={state.intent}
                        intents={state.intents}
                        onToggle={(key, enabled) =>
                          run(() => api.patch(`/api/agents/${key}`, { enabled }), `${enabled ? "Enabled" : "Disabled"} ${key}`)
                        }
                        onIntent={(intent) => control({ intent })}
                      />
                    </TabsContent>
                    <TabsContent value="log">
                      <DecisionFeed
                        decisions={state.decisions}
                        onFocus={(name) => {
                          const c = state.cells.find((x) => x.name === name);
                          if (c) setSelection({ kind: "cell", id: c.id });
                        }}
                      />
                    </TabsContent>
                  </>
                )}
              </div>
            </ScrollArea>
          </Tabs>
          {k ? (
            <div className="flex items-center gap-2 border-t border-white/10 px-3 py-2 text-[11px] text-muted-foreground">
              <Zap className="size-3 text-amber-300" />
              MRO: hysteresis {k.hysteresisDb.toFixed(1)} dB · TTT {k.tttS.toFixed(0)} s
            </div>
          ) : null}
        </aside>
      </div>
      <MissionPicker open={missionsOpen} onOpenChange={setMissionsOpen} notify={notify} />
    </div>
  );
}
