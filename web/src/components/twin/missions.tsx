"use client";

import { useEffect, useState } from "react";
import { CheckCircle2, CircleX, Flag, Loader2, Square, Timer, Trophy } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { api } from "@/lib/api";
import { money } from "@/lib/format";
import type { MissionCatalogItem, MissionResult, MissionState } from "@/lib/types";

type MissionsResponse = { catalog: MissionCatalogItem[]; active: MissionState | null; results: MissionResult[] };

const GRADE_COLOR: Record<string, string> = {
  S: "text-amber-300",
  A: "text-emerald-300",
  B: "text-sky-300",
  C: "text-orange-300",
  D: "text-red-300",
};

function mmss(s: number) {
  const v = Math.max(0, Math.round(s));
  return `${Math.floor(v / 60)}:${String(v % 60).padStart(2, "0")}`;
}

function fmtObjective(o: MissionState["objectives"][number]) {
  if (o.now == null) return "–";
  if (o.metric === "powerKw") return `${o.now.toFixed(1)} kW (≤ ${o.target.toFixed(1)})`;
  if (o.metric === "rlfPerMin") return `${o.now.toFixed(1)}/min`;
  return `${(o.now * 100).toFixed(1)}%`;
}

export function MissionPicker({
  open,
  onOpenChange,
  notify,
}: {
  open: boolean;
  onOpenChange: (v: boolean) => void;
  notify: (t: string, tone?: "info" | "error") => void;
}) {
  const [data, setData] = useState<MissionsResponse | null>(null);
  const [starting, setStarting] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    let cancelled = false;
    api
      .get<MissionsResponse>("/api/missions")
      .then((d) => !cancelled && setData(d))
      .catch((e) => notify((e as Error).message, "error"));
    return () => {
      cancelled = true;
    };
  }, [open, notify]);

  const start = async (key: string) => {
    setStarting(key);
    try {
      await api.post("/api/missions/start", { key });
      onOpenChange(false);
    } catch (e) {
      notify((e as Error).message, "error");
    } finally {
      setStarting(null);
    }
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <Flag className="size-4 text-amber-300" /> Missions
          </DialogTitle>
          <DialogDescription>
            Each mission resets the city and scores you on three things: holding the objectives (60%), staying within budget (20%) and evidence
            discipline (20%). Changes the Experiment Lab cleared score full marks; overrides of the trust boundary cost points.
          </DialogDescription>
        </DialogHeader>
        {!data ? (
          <div className="grid gap-3 sm:grid-cols-2">
            {Array.from({ length: 4 }).map((_, i) => (
              <div key={i} className="h-36 animate-pulse rounded-lg bg-white/5" />
            ))}
          </div>
        ) : (
          <div className="grid gap-3 sm:grid-cols-2">
            {data.catalog.map((m) => (
              <div key={m.key} className="flex flex-col rounded-lg border border-white/10 bg-white/[0.03] p-3" data-testid={`mission-${m.key}`}>
                <div className="flex items-start justify-between gap-2">
                  <div className="font-medium">{m.title}</div>
                  {m.best != null ? <span className="text-xs text-muted-foreground">Best {m.best.toFixed(0)}</span> : null}
                </div>
                <p className="mt-1 text-xs text-muted-foreground">{m.brief}</p>
                <ul className="mt-2 space-y-0.5 text-xs">
                  {m.objectives.map((o) => (
                    <li key={o} className="flex items-center gap-1.5">
                      <span className="size-1 rounded-full bg-amber-300" /> {o}
                    </li>
                  ))}
                </ul>
                <div className="mt-auto flex items-center justify-between pt-3 text-xs text-muted-foreground">
                  <span>
                    {mmss(m.duration)} simulated · budget {m.budget ? money(m.budget) : "none"}
                  </span>
                  <Button size="sm" onClick={() => start(m.key)} disabled={starting != null}>
                    {starting === m.key ? <Loader2 className="animate-spin" /> : null} Start
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}
        {data && data.results.length ? (
          <div className="text-xs">
            <div className="mb-1 font-medium text-muted-foreground">Recent results</div>
            <div className="space-y-1">
              {data.results
                .slice()
                .reverse()
                .map((r, i) => (
                  <div key={i} className="flex justify-between">
                    <span>{r.title}</span>
                    <span className={GRADE_COLOR[r.grade]}>
                      {r.score.toFixed(0)} ({r.grade})
                    </span>
                  </div>
                ))}
            </div>
          </div>
        ) : null}
      </DialogContent>
    </Dialog>
  );
}

export function MissionHud({ mission, notify }: { mission: MissionState; notify: (t: string, tone?: "info" | "error") => void }) {
  const [busy, setBusy] = useState(false);
  const stop = async () => {
    setBusy(true);
    try {
      await api.post("/api/missions/stop");
      if (mission.done) await api.post("/api/control", { paused: false });
    } catch (e) {
      notify((e as Error).message, "error");
    } finally {
      setBusy(false);
    }
  };

  if (mission.done && mission.result) {
    const r = mission.result;
    return (
      <div className="pointer-events-auto w-[min(92vw,360px)] rounded-xl border border-amber-300/30 bg-slate-950/90 p-4 shadow-2xl backdrop-blur" data-testid="mission-result">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2 font-medium">
            <Trophy className="size-4 text-amber-300" /> {r.title} complete
          </div>
          <div className={`text-3xl font-bold ${GRADE_COLOR[r.grade]}`}>{r.grade}</div>
        </div>
        <div className="mt-1 text-sm">
          Score <span className="font-mono text-lg">{r.score.toFixed(0)}</span>
          <span className="text-muted-foreground"> / 100</span>
        </div>
        <div className="mt-3 space-y-1.5 text-xs">
          {[
            ["Objectives held", r.breakdown.objectives, 60],
            ["Budget", r.breakdown.budget, 20],
            ["Evidence discipline", r.breakdown.evidence, 20],
          ].map(([k, v, max]) => (
            <div key={k as string}>
              <div className="flex justify-between">
                <span>{k}</span>
                <span className="font-mono">
                  {(v as number).toFixed(0)} / {max}
                </span>
              </div>
              <div className="h-1 rounded-full bg-white/10">
                <div className="h-full rounded-full bg-amber-300" style={{ width: `${((v as number) / (max as number)) * 100}%` }} />
              </div>
            </div>
          ))}
        </div>
        <ul className="mt-3 space-y-0.5 text-xs">
          {r.objectives.map((o) => (
            <li key={o.label} className="flex items-center justify-between gap-2">
              <span className="flex items-center gap-1">
                {o.passed ? <CheckCircle2 className="size-3 text-emerald-300" /> : <CircleX className="size-3 text-red-300" />}
                {o.label}
              </span>
              <span className="font-mono text-muted-foreground">{Math.round(o.held * 100)}% of the time</span>
            </li>
          ))}
        </ul>
        <p className="mt-2 text-[11px] text-muted-foreground">
          Spent {money(r.spent)} of {r.budget ? money(r.budget) : "no budget"} · {r.actions} change{r.actions === 1 ? "" : "s"} applied
          {r.overrides ? `, ${r.overrides} by override` : ""}.
        </p>
        <Button size="sm" className="mt-3 w-full" onClick={stop} disabled={busy}>
          Back to the city
        </Button>
      </div>
    );
  }

  const remaining = mission.duration - mission.elapsed;
  const spentFrac = mission.budget ? mission.spent / mission.budget : mission.spent > 0 ? 1.5 : 0;
  return (
    <div className="pointer-events-auto w-[min(92vw,300px)] rounded-xl border border-amber-300/30 bg-slate-950/85 p-3 text-xs shadow-xl backdrop-blur" data-testid="mission-hud">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 font-medium">
          <Flag className="size-3.5 text-amber-300" /> {mission.title}
        </div>
        <div className="flex items-center gap-1 font-mono">
          <Timer className="size-3.5 text-muted-foreground" /> {mmss(remaining)}
        </div>
      </div>
      <div className="mt-1 h-1 rounded-full bg-white/10">
        <div className="h-full rounded-full bg-amber-300" style={{ width: `${(mission.elapsed / mission.duration) * 100}%` }} />
      </div>
      {mission.elapsed < mission.grace ? (
        <p className="mt-1 text-[10px] text-muted-foreground">Scoring starts in {Math.ceil(mission.grace - mission.elapsed)} s</p>
      ) : null}
      <ul className="mt-2 space-y-1">
        {mission.objectives.map((o) => (
          <li key={o.label}>
            <div className="flex items-center justify-between gap-2">
              <span className="flex items-center gap-1">
                <span className={`size-1.5 rounded-full ${o.met == null ? "bg-white/30" : o.met ? "bg-emerald-400" : "bg-red-400"}`} />
                {o.label}
              </span>
              <span className="shrink-0 font-mono">{fmtObjective(o)}</span>
            </div>
            {o.held != null ? (
              <div className="text-[10px] text-muted-foreground">held {Math.round(o.held * 100)}% of the time (80% needed)</div>
            ) : null}
          </li>
        ))}
      </ul>
      <div className="mt-2 flex items-center justify-between">
        <span className={spentFrac > 1 ? "text-red-300" : "text-muted-foreground"}>
          Spent {money(mission.spent)} / {mission.budget ? money(mission.budget) : "no budget"}
        </span>
        <Button size="xs" variant="ghost" onClick={stop} disabled={busy}>
          <Square /> Abandon
        </Button>
      </div>
    </div>
  );
}
