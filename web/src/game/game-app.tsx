"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { Button } from "@/components/ui/button";
import { params } from "./params";
import { DiagnosticsPanel } from "./diagnostics-panel";
import { getOrCreateSessionId, resetSessionId, uploadFlightLog } from "./flight-upload";
import { createFlightRecorder, type FlightRecorder } from "./recorder";
import {
  buildCoachOptions,
  buildSemIfPayload,
  type CoachOption,
} from "./candidates";
import {
  COLS,
  ROWS,
  SITES,
  STEP_HOURS,
  advance,
  outlook,
  rivalQuality,
  service,
  serviceCost,
  type Outlook,
  build,
  clockStr,
  evaluate,
  idx,
  newGame,
  sell,
  type GameState,
  type SiteType,
} from "./engine";

type Tool = SiteType | "sell" | "service" | "inspect";

const STORAGE_KEY = "netcity-world-v3";
/** Real ms between 0.25 game-hour steps. Slow ≈ 72s/day so you can react. */
type Speed = "slow" | "normal" | "fast";
const SPEED_MS: Record<Speed, number> = { slow: 750, normal: 400, fast: 200 };
/** Ask SemIf about every N game hours while playing (paused while a popup is open). */
const COACH_EVERY_HOURS = 12;
const COACH_DENY_COOLDOWN_HOURS = 24;

type SemIfOffer = {
  option: CoachOption;
  confidence: number;
  probabilities: Record<string, number>;
  model?: string;
};
const ZONE_STYLE: Record<string, string> = {
  home: "bg-sky-900/60",
  shops: "bg-amber-800/60",
  industry: "bg-zinc-700/70",
  water: "bg-blue-950",
};
const ZONE_NAME: Record<string, string> = { home: "Homes", shops: "Shops and offices", industry: "Industry", water: "Water" };
const SITE_LETTER: Record<SiteType, string> = { macro: "M", small: "S", subthz: "T" };

const usd = (n: number) => `${n < 0 ? "-" : ""}$${Math.abs(Math.round(n)).toLocaleString("en-US")}`;

/** Map rings follow live % served (instant), not satisfaction (slow stock). */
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
  const [flightCount, setFlightCount] = useState(0);
  const [sessionId, setSessionId] = useState("pending");
  const [speed, setSpeed] = useState<Speed>("slow");
  const [modelFault, setModelFault] = useState<string | null>(null);
  const [coachOffer, setCoachOffer] = useState<SemIfOffer | null>(null);
  const [coachOpen, setCoachOpen] = useState(false);
  const [coachStatus, setCoachStatus] = useState<"off" | "ready" | "asking" | "down">("off");
  const [coachError, setCoachError] = useState<string | null>(null);
  const recorderRef = useRef<FlightRecorder | null>(null);
  const sessionIdRef = useRef("pending");
  const coachBusyRef = useRef(false);
  const coachOpenRef = useRef(false);
  const coachOfferRef = useRef<SemIfOffer | null>(null);
  const lastCoachAtRef = useRef(-999);
  const denyUntilRef = useRef(0);
  const deniedIdsRef = useRef<Set<string>>(new Set());
  if (!recorderRef.current) recorderRef.current = createFlightRecorder({ seed: g.seed, mode: "standard", stage: 4 });

  useEffect(() => {
    const id = getOrCreateSessionId();
    sessionIdRef.current = id;
    setSessionId(id);
  }, []);

  useEffect(() => {
    try {
      const raw = localStorage.getItem(STORAGE_KEY);
      // eslint-disable-next-line react-hooks/set-state-in-effect -- saved games load after hydration to avoid a server mismatch
      if (raw) {
        const loaded = JSON.parse(raw) as GameState;
        setG(loaded);
        recorderRef.current?.reset({ seed: loaded.seed, mode: "standard", stage: 4 });
      }
    } catch {}
    setReady(true);
  }, []);

  useEffect(() => {
    if (ready) localStorage.setItem(STORAGE_KEY, JSON.stringify(g));
  }, [g, ready]);

  const ev = useMemo(() => evaluate(g), [g]);
  const latest = useRef(g);
  useEffect(() => {
    latest.current = g;
  }, [g]);
  const [look, setLook] = useState<Outlook | null>(null);
  useEffect(() => {
    if (!ready) return;
    // outlook() must not receive the flight recorder — it runs many silent advance steps
    const run = () => setLook(latest.current.status === "playing" ? outlook(latest.current) : null);
    const first = setTimeout(run, 300);
    const id = setInterval(run, 2500);
    return () => {
      clearTimeout(first);
      clearInterval(id);
    };
  }, [ready]);
  const playing = g.status === "playing";

  const act = (
    r: ReturnType<typeof build>,
    action?: { action: "build" | "sell" | "service"; detail: Record<string, unknown>; cashBefore: number },
  ) => {
    if (r.ok) {
      if (action && recorderRef.current) {
        recorderRef.current.recordAction({
          t: g.t,
          action: action.action,
          detail: action.detail,
          cashBefore: action.cashBefore,
          cashAfter: r.state.cash,
        });
        setFlightCount(recorderRef.current.size());
      }
      setG(r.state);
      setMessage(null);
    } else setMessage(r.error);
  };

  const click = (x: number, y: number) => {
    if (!playing) return;
    const site = g.sites.find((s) => s.x === x && s.y === y);
    if (tool === "service") {
      if (site) act(service(g, site.id), { action: "service", detail: { siteId: site.id, type: site.type }, cashBefore: g.cash });
      else setMessage("Click one of your sites to service it.");
    } else if (tool === "sell") {
      if (site) act(sell(g, site.id), { action: "sell", detail: { siteId: site.id, type: site.type }, cashBefore: g.cash });
      else setMessage("Click one of your sites to sell it.");
    } else if (tool !== "inspect") {
      act(build(g, tool, x, y), { action: "build", detail: { type: tool, x, y }, cashBefore: g.cash });
    }
  };

  useEffect(() => {
    if (!ready || !playing) return;
    const tickMs = SPEED_MS[speed];
    const id = setInterval(() => {
      if (document.hidden) return;
      // Freeze the world while the SemIf popup is open so it can't re-ask / re-render-dismiss.
      if (coachOpenRef.current) return;
      setG((s) => advance(s, STEP_HOURS, { recorder: recorderRef.current ?? undefined }));
      const rec = recorderRef.current;
      setFlightCount(rec?.size() ?? 0);
      const recent = rec?.recent(12) ?? [];
      for (let i = recent.length - 1; i >= 0; i--) {
        const r = recent[i];
        if (r?.kind === "fault") {
          setModelFault(`${r.invariantId}: ${r.message}`);
          break;
        }
      }
    }, tickMs);
    return () => clearInterval(id);
  }, [ready, playing, speed]);

  // Auto-upload flight log every ~20s and when the tab hides.
  useEffect(() => {
    if (!ready) return;
    const push = () => {
      const rec = recorderRef.current;
      const sid = sessionIdRef.current;
      if (!rec || rec.size() === 0 || sid === "pending") return;
      void uploadFlightLog(rec, sid);
    };
    const interval = setInterval(push, 20_000);
    const onHide = () => {
      if (document.visibilityState === "hidden") push();
    };
    document.addEventListener("visibilitychange", onHide);
    window.addEventListener("pagehide", push);
    return () => {
      clearInterval(interval);
      document.removeEventListener("visibilitychange", onHide);
      window.removeEventListener("pagehide", push);
    };
  }, [ready]);

  // Upload once more when the game ends.
  useEffect(() => {
    if (!ready || g.status === "playing") return;
    const rec = recorderRef.current;
    const sid = sessionIdRef.current;
    if (rec && sid !== "pending") void uploadFlightLog(rec, sid);
  }, [g.status, ready]);

  const restart = () => {
    const rec = recorderRef.current;
    const sid = sessionIdRef.current;
    if (rec && sid !== "pending" && rec.size() > 0) void uploadFlightLog(rec, sid);
    const next = newGame();
    recorderRef.current?.recordAction({ t: g.t, action: "restart", detail: {}, cashBefore: g.cash, cashAfter: next.cash });
    recorderRef.current?.reset({ seed: next.seed, mode: "standard", stage: 4 });
    const newId = resetSessionId();
    sessionIdRef.current = newId;
    setSessionId(newId);
    setFlightCount(0);
    setG(next);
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
      else if (e.key === "5") setTool("service");
      else if (e.key === "Escape") setTool("inspect");
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);

  const preview = useMemo(() => {
    if (!hover || tool === "sell" || tool === "service" || tool === "inspect") return null;
    const r = SITES[tool].radius;
    const set = new Set<number>();
    for (let y = 0; y < ROWS; y++) for (let x = 0; x < COLS; x++) if (Math.hypot(x - hover.x, y - hover.y) <= r) set.add(idx(x, y));
    return set;
  }, [hover, tool]);

  const hoverTile = hover ? g.tiles[idx(hover.x, hover.y)] : null;
  const hoverEval = hover ? ev.tiles[idx(hover.x, hover.y)] : null;
  const hoverSite = hover ? g.sites.find((s) => s.x === hover.x && s.y === hover.y) : undefined;
  const inc24 = g.recent.reduce((a, r) => a + r.income, 0) * (24 / Math.max(1, g.recent.length));
  const cost24 = g.recent.reduce((a, r) => a + r.cost, 0) * (24 / Math.max(1, g.recent.length));
  const net24 = inc24 - cost24;
  const runway = g.recent.length >= 6 && net24 < 0 && g.cash > 0 ? Math.floor(g.cash / -net24) : null;
  const rival = rivalQuality(g.t);
  const sharePct = Math.round(ev.share * 100);
  const phase = (() => {
    const h = g.t % 24;
    if (h >= 6 && h < 10) return "Morning rush";
    if (h >= 10 && h < 16) return "Daytime";
    if (h >= 16 && h < 19) return "Afternoon";
    if (h >= 19 && h < 23) return "Evening peak";
    return "Night";
  })();

  const WEAR_WARN = 0.4;
  const WEAR_CRITICAL = 0.7;
  const downSites = g.sites.filter((s) => ev.sites.get(s.id)?.down);
  const wornSites = [...g.sites].filter((s) => s.wear >= WEAR_WARN).sort((a, b) => b.wear - a.wear);
  const worstWorn = wornSites[0];
  const alerts: { tone: "bad" | "warn"; title: string; body: string; siteId?: number }[] = [];
  for (const s of downSites) {
    alerts.push({
      tone: "bad",
      title: `${SITES[s.type].label} is DOWN`,
      body: `At (${s.x},${s.y}), ${Math.round(s.wear * 100)}% worn. Service it now or cash will keep bleeding.`,
      siteId: s.id,
    });
  }
  for (const s of wornSites) {
    if (downSites.some((d) => d.id === s.id)) continue;
    const critical = s.wear >= WEAR_CRITICAL;
    alerts.push({
      tone: critical ? "bad" : "warn",
      title: critical ? `${SITES[s.type].label} about to break` : `${SITES[s.type].label} needs service`,
      body: `At (${s.x},${s.y}): ${Math.round(s.wear * 100)}% worn. Press Service, then click that site (costs ${usd(serviceCost(s.type))}).`,
      siteId: s.id,
    });
  }

  const serviceSite = (siteId: number) => {
    setTool("service");
    act(service(g, siteId), { action: "service", detail: { siteId, type: g.sites.find((s) => s.id === siteId)?.type }, cashBefore: g.cash });
  };

  const closeCoach = (mode: "confirm" | "deny") => {
    const offer = coachOfferRef.current;
    if (mode === "deny" && offer) deniedIdsRef.current.add(offer.option.id);
    if (mode === "deny") denyUntilRef.current = latest.current.t + COACH_DENY_COOLDOWN_HOURS;
    lastCoachAtRef.current = latest.current.t;
    coachOfferRef.current = null;
    coachOpenRef.current = false;
    setCoachOffer(null);
    setCoachOpen(false);
  };

  const askSemIf = async (state: GameState) => {
    if (coachBusyRef.current || state.status !== "playing") return;
    if (coachOpenRef.current || coachOfferRef.current) return;
    if (state.t < denyUntilRef.current) return;
    if (state.t - lastCoachAtRef.current < COACH_EVERY_HOURS) return;
    const options = buildCoachOptions(state);
    if (options.length < 2) return;
    const filtered = options.filter((o) => !deniedIdsRef.current.has(o.id));
    if (filtered.length < 2) return;

    coachBusyRef.current = true;
    setCoachStatus("asking");
    setCoachError(null);
    try {
      const payload = buildSemIfPayload(state, filtered);
      const res = await fetch("/api/coach/decide", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      const data = (await res.json()) as {
        choice?: string;
        confidence?: number;
        probabilities?: Record<string, number>;
        model?: { source?: string };
        error?: string;
        detail?: string;
        hint?: string;
      };
      if (!res.ok) {
        setCoachStatus("down");
        setCoachError(data.hint ?? data.detail ?? data.error ?? `SemIf HTTP ${res.status}`);
        return;
      }
      // Ignore late answers if the player already has a popup or denied recently.
      if (coachOpenRef.current || coachOfferRef.current) return;
      if (latest.current.t < denyUntilRef.current) return;

      const choice = data.choice;
      const picked = filtered.find((o) => o.id === choice);
      if (!picked || !choice) {
        setCoachStatus("ready");
        setCoachError("SemIf returned an unknown option");
        return;
      }
      setCoachStatus("ready");
      lastCoachAtRef.current = latest.current.t;
      if (picked.action.kind === "wait") return;

      const offer: SemIfOffer = {
        option: picked,
        confidence: data.confidence ?? data.probabilities?.[choice] ?? 0,
        probabilities: data.probabilities ?? {},
        model: data.model?.source,
      };
      coachOfferRef.current = offer;
      coachOpenRef.current = true;
      setCoachOffer(offer);
      setCoachOpen(true);
    } catch (err) {
      setCoachStatus("down");
      setCoachError(err instanceof Error ? err.message : String(err));
    } finally {
      coachBusyRef.current = false;
    }
  };

  useEffect(() => {
    if (!ready || !playing) return;
    void fetch("/api/coach/decide")
      .then(async (r) => {
        setCoachStatus(r.ok ? "ready" : "down");
        if (!r.ok) {
          const d = (await r.json().catch(() => ({}))) as { detail?: string };
          setCoachError(d.detail ?? "SemIf server unreachable");
        }
      })
      .catch(() => {
        setCoachStatus("down");
        setCoachError("SemIf server unreachable");
      });
  }, [ready, playing]);

  useEffect(() => {
    // Latch: never re-ask while a recommendation is on screen (refs stay true across renders).
    if (!ready || !playing || coachOpenRef.current || coachOfferRef.current) return;
    void askSemIf(g);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- poll on game time only
  }, [ready, playing, g.t]);

  // Escape = Deny only; no outside-click / focus-out dismiss (those caused the open/close flicker).
  useEffect(() => {
    if (!coachOpen) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        closeCoach("deny");
      }
    };
    window.addEventListener("keydown", onKey, true);
    return () => window.removeEventListener("keydown", onKey, true);
  }, [coachOpen]);

  const confirmCoach = () => {
    const offer = coachOfferRef.current;
    if (!offer) return;
    const a = offer.option.action;
    if (a.kind === "service") {
      act(service(g, a.siteId), { action: "service", detail: { siteId: a.siteId, type: a.type, source: "semif" }, cashBefore: g.cash });
    } else if (a.kind === "build") {
      act(build(g, a.type, a.x, a.y), { action: "build", detail: { type: a.type, x: a.x, y: a.y, source: "semif" }, cashBefore: g.cash });
    } else if (a.kind === "sell") {
      act(sell(g, a.siteId), { action: "sell", detail: { siteId: a.siteId, type: a.type, source: "semif" }, cashBefore: g.cash });
    }
    closeCoach("confirm");
  };

  const denyCoach = () => {
    closeCoach("deny");
  };

  const coachTarget =
    coachOffer && (coachOffer.option.action.kind === "service" || coachOffer.option.action.kind === "build" || coachOffer.option.action.kind === "sell")
      ? { x: coachOffer.option.action.x, y: coachOffer.option.action.y }
      : null;

  const coachTitle = (() => {
    if (!coachOffer) return "SemIf recommendation";
    const a = coachOffer.option.action;
    if (a.kind === "service") return `Service ${SITES[a.type].label} at (${a.x},${a.y})?`;
    if (a.kind === "build") return `Build ${SITES[a.type].label} at (${a.x},${a.y})?`;
    if (a.kind === "sell") return `Sell ${SITES[a.type].label} at (${a.x},${a.y})?`;
    return "SemIf recommendation";
  })();

  return (
    <main className="mx-auto flex w-full max-w-6xl flex-1 flex-col gap-4 p-3 sm:p-6">
      <header className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold tracking-tight">NetCity</h1>
          <p className="text-sm text-muted-foreground">Connect a growing town with 6G sites without going broke.</p>
        </div>
        <div className="flex flex-wrap gap-2 text-sm" data-testid="stats">
          <Stat label="Time" value={`Day ${g.day}, ${clockStr(g.t)}`} testid="clock" />
          <Stat label="Cash" value={usd(g.cash)} testid="cash" tone={g.cash < 20_000 ? "bad" : undefined} />
          <Stat label="Taxes / day" value={usd(inc24)} testid="income" />
          <Stat label="Costs / day" value={usd(cost24)} testid="upkeep" />
          <Stat label="Net / day" value={`${net24 >= 0 ? "+" : ""}${usd(net24)}`} testid="net" tone={net24 < 0 ? "bad" : "good"} />
        </div>
      </header>

      <section className="grid gap-2 rounded-xl border bg-card p-3 text-sm sm:grid-cols-2" aria-label="Town">
        <Progress label={`Your share of the town's market: ${sharePct}% (${Math.round(ev.population).toLocaleString("en-US")} people)`} pct={sharePct} testid="goal-pop" />
        <Progress label={`Quality: yours ${Math.round(ev.satisfaction * 100)}% vs rival ${Math.round(rival * 100)}%`} pct={Math.round(ev.satisfaction * 100)} marker={Math.round(rival * 100)} testid="goal-happy" />
      </section>

      {modelFault && (
        <div
          role="alert"
          data-testid="model-fault"
          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-fuchsia-500/50 bg-fuchsia-500/10 px-3 py-2 text-sm"
        >
          <div>
            <div className="font-semibold text-fuchsia-200">Model fault (engine bug, not your play)</div>
            <div className="text-xs text-muted-foreground font-mono">{modelFault}</div>
          </div>
          <Button type="button" size="sm" variant="outline" onClick={() => setModelFault(null)}>
            Dismiss
          </Button>
        </div>
      )}

      {playing && (
        <div
          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border bg-card px-3 py-2 text-xs"
          data-testid="semif-coach-status"
          role="status"
        >
          <div>
            <span className="font-semibold">SemIf coach</span>
            <span className="text-muted-foreground">
              {" "}
              —{" "}
              {coachStatus === "asking"
                ? "asking SemIf…"
                : coachStatus === "ready"
                  ? "live (no heuristic)"
                  : coachStatus === "down"
                    ? "offline — start scripts/semif/semif_server.py"
                    : "starting…"}
            </span>
            {coachError && <span className="ml-2 text-red-400">{coachError}</span>}
          </div>
          <Button
            type="button"
            size="sm"
            variant="outline"
            data-testid="semif-ask-now"
            disabled={coachStatus === "asking" || coachStatus === "down" || !playing}
            onClick={() => {
              lastCoachAtRef.current = -999;
              denyUntilRef.current = 0;
              void askSemIf(latest.current);
            }}
          >
            Ask SemIf now
          </Button>
        </div>
      )}

      {playing && alerts.length > 0 && (
        <div className="space-y-2" data-testid="wear-alerts" role="status" aria-live="polite">
          {alerts.slice(0, 3).map((a) => (
            <div
              key={`${a.title}-${a.siteId}`}
              className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border px-3 py-2 text-sm ${
                a.tone === "bad" ? "border-red-500/60 bg-red-500/15" : "border-amber-400/50 bg-amber-400/10"
              }`}
            >
              <div className="min-w-0">
                <div className={`font-semibold ${a.tone === "bad" ? "text-red-300" : "text-amber-200"}`}>{a.title}</div>
                <div className="text-xs text-muted-foreground">{a.body}</div>
              </div>
              {a.siteId !== undefined && (
                <Button
                  type="button"
                  size="sm"
                  className={a.tone === "bad" ? "bg-red-500 text-white hover:bg-red-400" : ""}
                  data-testid={`fix-site-${a.siteId}`}
                  onClick={() => serviceSite(a.siteId!)}
                >
                  Service now
                </Button>
              )}
            </div>
          ))}
          {worstWorn && alerts.length > 3 && (
            <p className="text-xs text-muted-foreground">+{alerts.length - 3} more worn sites — Service tool (5), then click the amber/red markers on the map.</p>
          )}
        </div>
      )}

      {g.status !== "playing" && (
        <div
          role="status"
          data-testid="game-over"
          className="rounded-xl border border-red-500/60 bg-red-500/10 p-4"
        >
          <p className="text-lg font-semibold">Game over: you went broke on day {g.day} with {ev.population.toLocaleString("en-US")} people connected.</p>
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
              const inPreview = preview?.has(i);
              const settled = t.zone !== "water" && t.pop >= 8;
              const siteDown = site ? !!ev.sites.get(site.id)?.down : false;
              const wearLevel = site ? (siteDown || site.wear >= WEAR_CRITICAL ? "critical" : site.wear >= WEAR_WARN ? "warn" : "ok") : "ok";
              const siteBadge =
                wearLevel === "critical"
                  ? "bg-red-500 text-white ring-2 ring-red-200"
                  : wearLevel === "warn"
                    ? "bg-amber-400 text-slate-900 ring-2 ring-amber-200"
                    : "bg-white text-slate-900";
              const coachHere = coachTarget?.x === x && coachTarget?.y === y;
              return (
                <button
                  key={i}
                  type="button"
                  data-testid={`tile-${x}-${y}`}
                  aria-label={`${ZONE_NAME[t.zone]} at ${x},${y}${site ? `, ${SITES[site.type].label}${siteDown ? " down" : ""}, ${Math.round(site.wear * 100)}% worn` : ""}${coachHere ? ", SemIf recommendation" : ""}`}
                  onMouseEnter={() => setHover({ x, y })}
                  onFocus={() => setHover({ x, y })}
                  onClick={() => click(x, y)}
                  className={`relative flex aspect-square min-w-0 items-center justify-center rounded-md text-[10px] font-medium outline-none transition focus-visible:ring-2 focus-visible:ring-white ${ZONE_STYLE[t.zone]} ${
                    settled ? `ring-2 ring-inset ${servedColor(ev.tiles[i]?.served ?? 0)}` : t.zone === "water" ? "" : "opacity-60"
                  } ${inPreview ? "brightness-150 outline outline-2 outline-sky-300" : ""} ${
                    coachHere ? "z-10 outline outline-2 outline-offset-1 outline-violet-300 ring-2 ring-violet-400/80 animate-pulse" : ""
                  }`}
                >
                  {site ? (
                    <span className={`flex size-6 items-center justify-center rounded-full text-xs font-bold sm:size-8 sm:text-sm ${siteBadge}`}>
                      {siteDown ? "!" : SITE_LETTER[site.type]}
                      {wearLevel !== "ok" && !siteDown && (
                        <span className="absolute -right-0.5 -top-0.5 size-2 rounded-full bg-amber-300 sm:size-2.5" aria-hidden />
                      )}
                    </span>
                  ) : settled ? (
                    <span className="text-white/80">{Math.round(t.pop)}</span>
                  ) : null}
                </button>
              );
            })}
          </div>
          <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
            <span><span className="mr-1 inline-block size-2 rounded-full bg-emerald-400" />Well served now</span>
            <span><span className="mr-1 inline-block size-2 rounded-full bg-amber-400" />Struggling now</span>
            <span><span className="mr-1 inline-block size-2 rounded-full bg-red-500" />Unserved now</span>
            <span><span className="mr-1 inline-block size-2 rounded-full bg-amber-400 ring-1 ring-amber-200" />Worn site</span>
            <span><span className="mr-1 inline-block size-2 rounded-full bg-red-500" />Down / about to break</span>
            <span>Numbers are people living in a block. Dim blocks are empty land.</span>
          </div>
          <div className="mt-2 min-h-10 rounded-lg border bg-card px-3 py-2 text-sm" data-testid="tile-info" aria-live="polite">
            {message ? (
              <span className="text-red-400" data-testid="message">{message}</span>
            ) : hoverTile && hoverEval ? (
              hoverSite ? (
                <span>
                  {SITES[hoverSite.type].label}
                  {ev.sites.get(hoverSite.id)?.down ? " — DOWN" : ""}: {Math.round((ev.sites.get(hoverSite.id)?.load ?? 0) * 100)}% loaded, reaches{" "}
                  {ev.sites.get(hoverSite.id)?.covered ?? 0} populated blocks, {usd(SITES[hoverSite.type].upkeep)}/day,{" "}
                  <span className={hoverSite.wear >= WEAR_WARN ? (hoverSite.wear >= WEAR_CRITICAL ? "font-semibold text-red-300" : "font-semibold text-amber-300") : ""}>
                    {Math.round(hoverSite.wear * 100)}% worn
                  </span>
                  .
                  {ev.sites.get(hoverSite.id)?.down
                    ? " Recommendation: Service now (button above, or tool 5 then click this tile)."
                    : hoverSite.wear >= WEAR_CRITICAL
                      ? " Recommendation: Service soon — this site is likely to break."
                      : hoverSite.wear >= WEAR_WARN
                        ? " Recommendation: Service when you can afford it."
                        : ""}
                  {(ev.sites.get(hoverSite.id)?.load ?? 0) > 1 && " Overloaded: add capacity nearby."}
                </span>
              ) : hoverTile.zone === "water" ? (
                <span>Water: nothing can be built here.</span>
              ) : hoverTile.pop > 0 ? (
                <span>
                  {ZONE_NAME[hoverTile.zone]}: {hoverTile.pop} people, {Math.round(hoverEval.served * 100)}% served now
                  (mood {Math.round(hoverTile.sat * 100)}% — rises slowly), pays {usd(hoverEval.income)} an hour.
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
                <div className="text-xs text-muted-foreground">Get back {Math.round(params.sellRefund * 100)}% of the price, less for worn sites.</div>
              </button>
              <button
                type="button"
                data-testid="tool-service"
                onClick={() => setTool("service")}
                aria-pressed={tool === "service"}
                className={`rounded-lg border p-2 text-left text-sm transition ${
                  tool === "service"
                    ? "border-amber-400 bg-amber-400/10"
                    : alerts.length > 0
                      ? "border-amber-400/70 bg-amber-400/10 animate-pulse"
                      : "hover:bg-muted"
                }`}
              >
                <span className="font-medium">5. Service a site{alerts.length > 0 ? " — needed" : ""}</span>
                <div className="text-xs text-muted-foreground">
                  Resets wear so sites cost less and break less. {usd(serviceCost("small"))} to {usd(serviceCost("macro"))}.
                  {alerts.length > 0 ? " Or tap Service now on the alert above." : ""}
                </div>
              </button>
            </div>
          </section>

          <section aria-label="Live city" className="rounded-xl border bg-card p-3">
            <div className="flex items-baseline justify-between">
              <h2 className="text-sm font-semibold">Live city</h2>
              <span className="text-xs text-muted-foreground" data-testid="phase">{phase}</span>
            </div>
            <p className="mt-1 text-xs text-muted-foreground">
              The city runs by itself: about {Math.round((SPEED_MS[speed] / 1000) * (24 / STEP_HOURS))} seconds a day at this speed. Traffic, taxes and costs move continuously.
            </p>
            <div className="mt-2 flex flex-wrap gap-1" data-testid="speed-controls" role="group" aria-label="Game speed">
              {(["slow", "normal", "fast"] as Speed[]).map((s) => (
                <button
                  key={s}
                  type="button"
                  data-testid={`speed-${s}`}
                  aria-pressed={speed === s}
                  onClick={() => setSpeed(s)}
                  className={`rounded-md border px-2 py-1 text-xs capitalize transition ${
                    speed === s ? "border-sky-400 bg-sky-400/15 font-medium" : "hover:bg-muted"
                  }`}
                >
                  {s}
                </button>
              ))}
            </div>
            <div className="mt-2 rounded-lg border p-2 text-sm" data-testid="outlook">
              <div className="text-[10px] uppercase tracking-wide text-muted-foreground">Outlook if you take no further actions (next 20 days)</div>
              <div className={`font-medium ${look?.verdict === "insolvent" || look?.verdict === "declining" ? "text-red-400" : look?.verdict === "thriving" ? "text-emerald-400" : "text-amber-300"}`} data-testid="verdict">
                {look ? look.label : "Calculating..."}
              </div>
              {look && (
                <div className="text-xs text-muted-foreground">
                  Company value {usd(look.valueNow)} now, about {usd(look.valueLater)} then. Market share {Math.round(look.shareNow * 100)}% now, {Math.round(look.shareLater * 100)}% then.
                </div>
              )}
            </div>
            <Chart title="Traffic served" series={g.history.map((h) => h.traffic)} color="#38bdf8" testid="chart-traffic" />
            <Chart title="Taxes per hour" series={g.history.map((h) => h.income)} color="#34d399" testid="chart-income" />
            <Chart title="Costs per hour" series={g.history.map((h) => h.cost)} color="#f87171" testid="chart-cost" />
            {g.events.length > 0 && (
              <ul className="mt-2 space-y-1" data-testid="events">
                {g.events.map((e, i) => (
                  <li key={i} className={`rounded px-2 py-1 text-xs ${e.kind === "outage" ? "bg-red-500/15 text-red-300" : "bg-sky-500/15 text-sky-300"}`}>
                    {e.label} at ({e.x},{e.y}) until {clockStr(e.until)}
                  </li>
                ))}
              </ul>
            )}
            {runway !== null && playing && (
              <p className="mt-2 text-xs text-amber-400" data-testid="runway">
                Losing money: cash lasts about {runway} more {runway === 1 ? "day" : "days"}.
              </p>
            )}
          </section>

          <DiagnosticsPanel recorder={recorderRef.current} recordCount={flightCount} sessionId={sessionId} />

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

          <div className="flex items-center justify-between gap-2 text-xs text-muted-foreground">
            <button type="button" className="underline-offset-2 hover:underline" onClick={restart} data-testid="restart">
              Restart
            </button>
            <a className="underline-offset-2 hover:underline" href="/twin">
              Advanced network twin
            </a>
          </div>
        </aside>
      </div>

      {coachOpen && coachOffer && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4"
          data-testid="semif-coach-dialog"
          role="dialog"
          aria-modal="true"
          aria-labelledby="semif-coach-title"
          // Swallow outside presses — only Confirm / Deny / Escape close this.
          onPointerDown={(e) => e.stopPropagation()}
        >
          <div
            className="grid w-full max-w-md gap-4 rounded-xl bg-popover p-4 text-sm text-popover-foreground ring-1 ring-foreground/10 shadow-lg"
            onPointerDown={(e) => e.stopPropagation()}
          >
            <div className="flex flex-col gap-2">
              <h2 id="semif-coach-title" className="font-heading text-base leading-none font-medium">
                {coachTitle}
              </h2>
              <p className="text-sm text-muted-foreground">
                SemIf recommendation on the highlighted grid cell. Confirm to apply it, or deny to skip. Time is paused while this is
                open.
              </p>
            </div>
            <div className="space-y-2 text-sm">
              <p>{coachOffer.option.description}</p>
              <p className="text-xs text-muted-foreground">
                Confidence {Math.round(coachOffer.confidence * 100)}%
                {coachOffer.model ? ` · ${coachOffer.model}` : ""} · engine SemIf direct logits (no heuristic)
              </p>
              {coachTarget && (
                <p className="text-xs font-medium text-violet-300" data-testid="semif-coach-cell">
                  Target cell ({coachTarget.x}, {coachTarget.y})
                </p>
              )}
            </div>
            <div className="-mx-4 -mb-4 flex flex-col-reverse gap-2 rounded-b-xl border-t bg-muted/50 p-4 sm:flex-row sm:justify-end">
              <Button type="button" variant="outline" data-testid="semif-deny" onClick={denyCoach}>
                Deny
              </Button>
              <Button type="button" data-testid="semif-confirm" onClick={confirmCoach}>
                Confirm
              </Button>
            </div>
          </div>
        </div>
      )}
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

function Progress({ label, pct, testid, marker }: { label: string; pct: number; testid: string; marker?: number }) {
  return (
    <div>
      <div className="mb-1 flex justify-between text-xs text-muted-foreground">
        <span data-testid={testid}>{label}</span>
      </div>
      <div className="relative h-2 overflow-hidden rounded-full bg-muted" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100}>
        <div className="h-full rounded-full bg-sky-400 transition-all" style={{ width: `${Math.min(100, pct)}%` }} />
        {marker !== undefined && <div className="absolute top-0 h-full w-0.5 bg-red-400" style={{ left: `${Math.min(100, marker)}%` }} />}
      </div>
    </div>
  );
}

function Chart({ title, series, color, testid }: { title: string; series: number[]; color: string; testid: string }) {
  const w = 240;
  const h = 36;
  const max = Math.max(1, ...series);
  const pts = series.map((v, i) => `${(i / Math.max(1, series.length - 1)) * w},${h - (v / max) * (h - 4) - 2}`).join(" ");
  return (
    <div className="mt-2" data-testid={testid}>
      <div className="flex justify-between text-[10px] uppercase tracking-wide text-muted-foreground">
        <span>{title}</span>
        <span className="font-mono normal-case">{series.length ? Math.round(series[series.length - 1]).toLocaleString("en-US") : "-"}</span>
      </div>
      <svg viewBox={`0 0 ${w} ${h}`} className="h-9 w-full" role="img" aria-label={`${title}, last 3 days`}>
        {series.length > 1 && <polyline points={pts} fill="none" stroke={color} strokeWidth="1.5" strokeLinejoin="round" />}
      </svg>
    </div>
  );
}
