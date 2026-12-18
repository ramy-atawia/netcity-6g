"use client";

import { useEffect, useMemo, useState } from "react";
import {
  Check,
  ChevronDown,
  Crosshair,
  Download,
  FlaskConical,
  GitBranch,
  Loader2,
  Microscope,
  Pause,
  Play,
  ShieldAlert,
  Sparkles,
  TriangleAlert,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { api } from "@/lib/api";
import { money } from "@/lib/format";
import { BROWSER_MODEL_LABEL, BROWSER_MODEL_SIZE, loadBrowserLlm, useBrowserLlm } from "@/lib/browser-llm";
import { type Plan, planWithBrowserLlm } from "@/lib/planner";
import { RoiLine } from "./economy";
import type { Branch, Candidate, Confidence, HypothesisView, LabLevel, LabState } from "@/lib/types";

const POLL_MS = 1500;
const LEVEL_ORDER: LabLevel[] = ["surrogate", "snapshot", "rollout", "ensemble", "stress"];
const LEVEL_SHORT: Record<LabLevel, string> = {
  surrogate: "Model",
  snapshot: "Re-solve",
  rollout: "Rollout",
  ensemble: "Ensemble",
  stress: "Stress",
};
const STATUS_STYLE: Record<string, string> = {
  cleared: "bg-emerald-500/20 text-emerald-200",
  testing: "bg-sky-500/20 text-sky-200",
  queued: "bg-white/10 text-muted-foreground",
  rejected: "bg-red-500/20 text-red-200",
  inconclusive: "bg-amber-500/20 text-amber-200",
  applied: "bg-violet-500/25 text-violet-100",
};
const HYP_STYLE: Record<HypothesisView["status"], string> = {
  supported: "text-emerald-300",
  weak: "text-amber-300",
  refuted: "text-red-300",
  untested: "text-muted-foreground",
  untestable: "text-muted-foreground/60",
};
const LOG_TONE: Record<string, string> = { info: "text-slate-300", good: "text-emerald-300", warn: "text-amber-300", bad: "text-red-300" };

function pct(v: number | null | undefined) {
  return v == null ? "–" : `${Math.round(v * 100)}%`;
}

export function ConfidenceMeter({ conf, compact = false }: { conf: Confidence | Record<string, never> | undefined; compact?: boolean }) {
  if (!conf || !("overall" in conf)) {
    return <div className="text-[10px] text-muted-foreground">No evidence yet</div>;
  }
  const ok = conf.overall >= conf.required;
  return (
    <div className="min-w-0" title={`Decision confidence ${pct(conf.overall)}; ${pct(conf.required)} required to cross the trust boundary`}>
      <div className="relative h-1.5 overflow-hidden rounded-full bg-white/10">
        <div className={`h-full rounded-full ${ok ? "bg-emerald-400" : "bg-amber-400"}`} style={{ width: `${Math.min(100, conf.overall * 100)}%` }} />
        <div className="absolute top-[-2px] h-2.5 w-0.5 bg-white" style={{ left: `${conf.required * 100}%` }} />
      </div>
      {compact ? null : (
        <div className="mt-0.5 flex justify-between text-[10px] text-muted-foreground">
          <span>
            confidence <span className={ok ? "text-emerald-300" : "text-amber-300"}>{pct(conf.overall)}</span>
          </span>
          <span>needs {pct(conf.required)}</span>
        </div>
      )}
    </div>
  );
}

function LadderDots({ c, running }: { c: Candidate; running: LabLevel | null }) {
  return (
    <div className="flex items-center gap-0.5" aria-label="Fidelity ladder">
      {LEVEL_ORDER.map((lvl) => {
        const done = lvl === "surrogate" || lvl in c.levels;
        const skip = lvl === "snapshot" && !["add_cell", "sleep_cell", "wake_cell", "repair", "combo"].includes(String(c.action.type));
        const now = running === lvl;
        return (
          <span
            key={lvl}
            title={`${LEVEL_SHORT[lvl]}${skip ? " (not applicable)" : done ? " done" : now ? " running" : ""}`}
            className={`h-1.5 w-4 rounded-sm ${
              now ? "animate-pulse bg-sky-400" : done ? (lvl === "stress" && (c.levels.stress?.passRate ?? 1) < 0.75 ? "bg-red-400" : "bg-cyan-400") : skip ? "bg-white/5" : "bg-white/15"
            }`}
          />
        );
      })}
    </div>
  );
}

function CandidateCard({
  c,
  lab,
  onApply,
  onEscalate,
  onLocate,
}: {
  c: Candidate;
  lab: LabState;
  onApply: (c: Candidate, override: boolean) => Promise<void>;
  onEscalate: (c: Candidate) => void;
  onLocate: (x: number, y: number) => void;
}) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const running = lab.job?.candidate === c.id ? (lab.job.level as LabLevel) : null;
  const conf = "overall" in c.confidence ? c.confidence : null;
  const stress = c.levels.stress;
  const apply = async (override: boolean) => {
    setBusy(true);
    try {
      await onApply(c, override);
    } finally {
      setBusy(false);
    }
  };
  return (
    <div className="rounded-lg border border-white/10 bg-white/[0.03] p-2.5" data-testid="lab-candidate" data-status={c.status}>
      <button className="flex w-full items-start justify-between gap-2 text-left" onClick={() => setOpen((v) => !v)}>
        <div className="min-w-0">
          <div className="text-xs font-medium leading-snug">{c.label}</div>
          <div className="mt-1 flex flex-wrap items-center gap-1.5 text-[10px] text-muted-foreground">
            <span className={`rounded px-1.5 py-0.5 font-medium ${STATUS_STYLE[c.status] ?? ""}`}>{c.status}</span>
            <LadderDots c={c} running={running} />
            <span className="font-mono">
              {c.objective >= 0 ? "+" : ""}
              {c.objective.toFixed(1)} ± {c.uncertainty.toFixed(1)}
            </span>
            {c.capex ? <span>{money(c.capex)}</span> : null}
          </div>
        </div>
        <ChevronDown className={`mt-0.5 size-3.5 shrink-0 text-muted-foreground transition ${open ? "rotate-180" : ""}`} />
      </button>
      <div className="mt-1.5">
        <ConfidenceMeter conf={c.confidence} />
      </div>
      <p className="mt-1 text-[10px] leading-snug text-muted-foreground">{c.verdict}</p>
      <RoiLine roi={c.roi} compact />
      {c.note ? (
        <p className="mt-1 rounded bg-violet-500/10 px-1.5 py-1 text-[10px] leading-snug text-violet-100">
          <Sparkles className="mr-1 inline size-3 text-violet-300" />
          {c.note}
        </p>
      ) : null}

      {open ? (
        <div className="mt-2 space-y-2 border-t border-white/10 pt-2 text-[10px]">
          {conf ? (
            <div className="grid grid-cols-2 gap-x-3 gap-y-1">
              {Object.entries(conf.components).map(([k, v]) => (
                <div key={k}>
                  <div className="flex justify-between text-muted-foreground">
                    <span>{lab.confidenceLabels[k] ?? k}</span>
                    <span className="font-mono">{pct(v)}</span>
                  </div>
                  <div className="h-1 rounded-full bg-white/10">
                    <div className="h-full rounded-full bg-cyan-400/70" style={{ width: `${v * 100}%` }} />
                  </div>
                </div>
              ))}
              <div className="col-span-2 flex gap-3 text-muted-foreground">
                <span>Extrapolation: <span className="text-foreground">{conf.extrapolation}</span></span>
                <span>Constraint risk: <span className="text-foreground">{pct(conf.violationRisk)}</span></span>
              </div>
            </div>
          ) : null}
          <table className="w-full text-left">
            <thead className="text-muted-foreground">
              <tr>
                <th className="font-normal">Level</th>
                <th className="font-normal">Objective</th>
                <th className="font-normal">Δ served</th>
                <th className="font-normal">Δ power</th>
                <th className="font-normal">Time</th>
              </tr>
            </thead>
            <tbody className="font-mono">
              <tr>
                <td className="font-sans">World model</td>
                <td>
                  {c.prediction.mean >= 0 ? "+" : ""}
                  {c.prediction.mean.toFixed(1)} ± {c.prediction.std.toFixed(1)}
                </td>
                <td colSpan={2} className="font-sans text-muted-foreground">
                  novelty {pct(c.prediction.novelty)}
                </td>
                <td>0 s</td>
              </tr>
              {LEVEL_ORDER.slice(1).map((lvl) => {
                const r = c.levels[lvl];
                if (!r) return null;
                return (
                  <tr key={lvl}>
                    <td className="font-sans">
                      {LEVEL_SHORT[lvl]} ×{r.n}
                    </td>
                    <td>
                      {r.objective >= 0 ? "+" : ""}
                      {r.objective.toFixed(1)} ± {r.ci.toFixed(1)}
                    </td>
                    <td>{((r.delta.satisfaction ?? 0) * 100).toFixed(1)} pt</td>
                    <td>{(r.delta.powerW ?? 0).toFixed(0)} W</td>
                    <td>{(r.wallMs / 1000).toFixed(1)} s</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <div data-testid="lab-falsify">
            <div className="mb-1 flex items-center justify-between gap-2">
              <span className="text-muted-foreground">Stress-test: search for scenarios that break the service level</span>
              <Button
                size="xs"
                variant="secondary"
                disabled={c.falsify?.status === "queued" || c.falsify?.status === "running"}
                onClick={() => api.post(`/api/lab/candidates/${c.id}/falsify`).catch(() => {})}
                data-testid="lab-falsify-run"
              >
                {c.falsify?.status === "queued" || c.falsify?.status === "running" ? <Loader2 className="animate-spin" /> : <FlaskConical />}{" "}
                {c.falsify?.status === "done" ? "Search again" : "Search"}
              </Button>
            </div>
            {c.falsify?.status === "failed" ? <p className="text-red-200">{c.falsify.error}</p> : null}
            {c.falsify?.status === "done" ? (
              <div className="space-y-1">
                <p className="text-muted-foreground">
                  {c.falsify.property}. Scanned {c.falsify.explored} scenarios cheaply ({c.falsify.lowFlagged} flagged), then re-ran the worst{" "}
                  {c.falsify.confirmed.length} at high fidelity on 3 seeds.
                </p>
                {c.falsify.confirmed.map((f) => (
                  <div
                    key={f.scenario.label}
                    className={`flex items-center justify-between gap-2 rounded px-1.5 py-0.5 ${f.confirmed ? "bg-red-500/10 text-red-200" : "bg-emerald-500/10 text-emerald-200"}`}
                  >
                    <span className="truncate">{f.scenario.label}</span>
                    <span className="shrink-0 font-mono">
                      {f.confirmed ? "breaks" : "holds"} {f.high >= 0 ? "+" : ""}
                      {f.high.toFixed(2)}
                      {f.lowFlagged && !f.confirmed ? " (false alarm)" : ""}
                    </span>
                  </div>
                ))}
                {!c.falsify.worst?.confirmed ? <p className="text-emerald-200">No confirmed violation found. Not a proof: only the scenarios searched.</p> : null}
              </div>
            ) : null}
          </div>
          {stress ? (
            <div>
              <div className="mb-1 text-muted-foreground">Stress battery ({pct(stress.passRate)} passed)</div>
              <div className="grid grid-cols-2 gap-1">
                {stress.runs.map((r) => (
                  <div
                    key={r.stress ?? r.seed}
                    className={`flex items-center justify-between rounded px-1.5 py-0.5 ${r.passed ? "bg-emerald-500/10 text-emerald-200" : "bg-red-500/10 text-red-200"}`}
                  >
                    <span>{STRESS_LABEL[r.stress ?? ""] ?? r.stress}</span>
                    <span className="font-mono">
                      {r.passed ? "✓" : "✗"} {r.objective >= 0 ? "+" : ""}
                      {r.objective.toFixed(1)}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          ) : null}
        </div>
      ) : null}

      <div className="mt-2 flex flex-wrap gap-1.5">
        {c.status === "applied" ? (
          <span className="text-[10px] text-violet-200">Applied to the live network</span>
        ) : (
          <>
            <Button size="xs" disabled={busy || c.status !== "cleared"} onClick={() => apply(false)} data-testid="lab-apply">
              {busy ? <Loader2 className="animate-spin" /> : <Check />} Apply
            </Button>
            {c.status !== "cleared" ? (
              <Button size="xs" variant="ghost" className="text-amber-200" disabled={busy} onClick={() => apply(true)} title="Cross the trust boundary without enough evidence (logged; costs mission points)">
                <ShieldAlert /> Override
              </Button>
            ) : null}
            {c.status !== "testing" ? (
              <Button size="xs" variant="secondary" onClick={() => onEscalate(c)} title="Prioritise more experiments on this candidate">
                <Microscope /> More evidence
              </Button>
            ) : null}
          </>
        )}
        {c.x != null && c.y != null ? (
          <Button size="xs" variant="ghost" onClick={() => onLocate(c.x as number, c.y as number)}>
            <Crosshair /> Locate
          </Button>
        ) : null}
      </div>
    </div>
  );
}

const STRESS_LABEL: Record<string, string> = {
  surge: "+40% traffic",
  site_failure: "Busiest macro fails",
  crowd: "Arena crowd",
  storm: "Handover storm",
};

function Hypotheses({ lab }: { lab: LabState }) {
  const inv = lab.investigation;
  if (!inv) return <p className="text-xs text-muted-foreground">The lab opens an investigation when it sees a problem.</p>;
  return (
    <div className="space-y-2">
      <div>
        <div className="flex items-center gap-1.5 text-sm font-medium">
          {inv.problem === "routine" ? <FlaskConical className="size-4 text-cyan-300" /> : <TriangleAlert className="size-4 text-amber-300" />}
          {inv.title}
        </div>
        <p className="text-[11px] text-muted-foreground">{inv.detail}</p>
      </div>
      <div className="space-y-1.5">
        {inv.hypotheses.map((h) => (
          <div key={h.key} title={h.untestable ?? h.description}>
            <div className="flex items-center justify-between gap-2 text-[11px]">
              <span className={h.status === "untestable" ? "text-muted-foreground/60" : ""}>{h.label}</span>
              <span className={`shrink-0 text-[10px] ${HYP_STYLE[h.status]}`}>
                {h.status}
                {h.focusGainPts != null ? ` · +${h.focusGainPts.toFixed(1)} pt` : ""}
              </span>
            </div>
            <div className="h-1 rounded-full bg-white/10">
              <div
                className={`h-full rounded-full ${h.status === "supported" ? "bg-emerald-400" : h.status === "refuted" ? "bg-red-400/60" : "bg-white/30"}`}
                style={{ width: `${h.posterior * 100}%` }}
              />
            </div>
          </div>
        ))}
      </div>
      {inv.conclusion ? <p className="rounded-md bg-emerald-500/10 px-2 py-1.5 text-[11px] text-emerald-100">{inv.conclusion}</p> : null}
    </div>
  );
}

function ParetoChart({ lab, onPick }: { lab: LabState; onPick: (id: number) => void }) {
  const pts = lab.pareto;
  if (pts.length < 2) return <p className="text-xs text-muted-foreground">Options appear here once two have been simulated.</p>;
  const W = 360;
  const H = 170;
  const pad = 28;
  const xs = pts.map((p) => p.powerW);
  const ys = pts.map((p) => p.satPts);
  const [x0, x1] = [Math.min(0, ...xs), Math.max(1, ...xs)];
  const [y0, y1] = [Math.min(0, ...ys), Math.max(0.5, ...ys)];
  const sx = (v: number) => pad + ((v - x0) / (x1 - x0 || 1)) * (W - pad - 8);
  const sy = (v: number) => H - pad - ((v - y0) / (y1 - y0 || 1)) * (H - pad - 8);
  const frontier = pts.filter((p) => p.frontier).sort((a, b) => a.powerW - b.powerW);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="Trade-off between demand served and power">
      <line x1={pad} y1={sy(0)} x2={W - 8} y2={sy(0)} stroke="rgba(255,255,255,0.15)" />
      <line x1={sx(0)} y1={8} x2={sx(0)} y2={H - pad} stroke="rgba(255,255,255,0.15)" />
      <polyline points={frontier.map((p) => `${sx(p.powerW)},${sy(p.satPts)}`).join(" ")} fill="none" stroke="#34d399" strokeDasharray="3 3" />
      {pts.map((p) => (
        <g key={p.id} onClick={() => onPick(p.id)} className="cursor-pointer">
          <title>{`${p.label}\n${p.satPts >= 0 ? "+" : ""}${p.satPts} pt served, ${p.powerW >= 0 ? "+" : ""}${p.powerW} W, ${money(p.capex)} (${p.level})`}</title>
          <circle
            cx={sx(p.powerW)}
            cy={sy(p.satPts)}
            r={4 + Math.min(6, p.capex / 15000)}
            fill={p.status === "cleared" ? "#34d399" : p.status === "rejected" ? "#f87171" : p.status === "applied" ? "#a78bfa" : "#38bdf8"}
            fillOpacity={p.frontier ? 0.9 : 0.35}
            stroke={p.frontier ? "white" : "none"}
          />
        </g>
      ))}
      <text x={W - 8} y={H - 8} textAnchor="end" fontSize="9" fill="#94a3b8">
        Δ power (W) →
      </text>
      <text x={4} y={12} fontSize="9" fill="#94a3b8">
        ↑ Δ demand served (pt)
      </text>
    </svg>
  );
}

function WorldModelCard({ lab }: { lab: LabState }) {
  const wm = lab.worldModel;
  const pts = wm.recent;
  const lim = Math.max(2, ...pts.flatMap((p) => [Math.abs(p.predicted), Math.abs(p.observed)]));
  const S = 120;
  const s = (v: number) => S / 2 + (v / lim) * (S / 2 - 6);
  return (
    <div className="flex gap-3">
      <svg viewBox={`0 0 ${S} ${S}`} className="size-28 shrink-0 rounded-md bg-slate-950/60" role="img" aria-label="World model predictions against simulator results">
        <line x1={0} y1={S} x2={S} y2={0} stroke="rgba(255,255,255,0.2)" strokeDasharray="2 2" />
        {pts.map((p, i) => (
          <circle key={i} cx={s(p.predicted)} cy={S - s(p.observed)} r={3} fill="#22d3ee" fillOpacity={0.4 + (0.6 * i) / pts.length} />
        ))}
        <text x={4} y={S - 4} fontSize="8" fill="#64748b">predicted →</text>
      </svg>
      <div className="min-w-0 space-y-0.5 text-[11px]">
        <div className="font-mono text-xs">{wm.version}</div>
        <div className="text-muted-foreground">
          {wm.samples} simulator runs learned · trust <span className="text-foreground">{pct(wm.trust)}</span>
        </div>
        <div className="text-muted-foreground">
          error {wm.mae ?? "–"} · within 2σ {pct(wm.calibration)}
        </div>
        <div className="text-muted-foreground">
          Cleared without simulation: <span className="text-foreground">{lab.stats.decisions.surrogateOnly}</span>
        </div>
        <p className="text-[10px] leading-snug text-muted-foreground">
          Each simulator result trains the model; where it disagrees with the simulator its trust drops and the lab simulates there instead.
        </p>
      </div>
    </div>
  );
}

function BranchChart({ b }: { b: Branch }) {
  if (!b.series) return null;
  const { actual, replay, branch } = b.series;
  const all = [...replay, ...branch, ...actual.filter((v): v is number => v != null)];
  const lo = Math.min(...all);
  const hi = Math.max(...all, lo + 0.01);
  const W = 340;
  const H = 70;
  const line = (vals: (number | null)[]) =>
    vals
      .map((v, i) => (v == null ? null : `${(i / Math.max(1, vals.length - 1)) * W},${H - 4 - ((v - lo) / (hi - lo)) * (H - 8)}`))
      .filter(Boolean)
      .join(" ");
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full" role="img" aria-label="Branch compared with what happened">
      <polyline points={line(actual)} fill="none" stroke="#94a3b8" strokeWidth={3} strokeOpacity={0.5} />
      <polyline points={line(replay)} fill="none" stroke="#e2e8f0" strokeWidth={1} strokeDasharray="3 2" />
      <polyline points={line(branch)} fill="none" stroke="#a78bfa" strokeWidth={1.5} />
    </svg>
  );
}

function TimeTravel({ lab, onBranch }: { lab: LabState; onBranch: (index: number, candidateId: number | null) => void }) {
  const [index, setIndex] = useState<number | null>(null);
  const [cand, setCand] = useState<string>("");
  const pick = index ?? (lab.timeline.length ? lab.timeline.length - 1 : null);
  return (
    <div className="space-y-2">
      {lab.timeline.length === 0 ? (
        <p className="text-xs text-muted-foreground">Snapshots are taken every 30 simulated seconds.</p>
      ) : (
        <>
          <div className="flex flex-wrap gap-1">
            {lab.timeline.map((s) => (
              <button
                key={s.index}
                onClick={() => setIndex(s.index)}
                className={`rounded px-1.5 py-0.5 font-mono text-[10px] ${pick === s.index ? "bg-violet-500/40 text-white" : "bg-white/5 text-muted-foreground hover:bg-white/10"}`}
                title={`${pct(s.kpis.satisfaction)} served, ${s.kpis.powerKw.toFixed(1)} kW`}
              >
                {s.clock}
              </button>
            ))}
          </div>
          <div className="flex gap-1.5">
            <select
              value={cand}
              onChange={(e) => setCand(e.target.value)}
              className="h-7 min-w-0 flex-1 rounded-md border border-white/10 bg-slate-950/60 px-1.5 text-[11px]"
              aria-label="Action to try in the branch"
            >
              <option value="">No change (replay check)</option>
              {lab.candidates
                .filter((c) => c.status !== "applied")
                .map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.label}
                  </option>
                ))}
            </select>
            <Button size="xs" disabled={pick == null} onClick={() => pick != null && onBranch(pick, cand ? Number(cand) : null)}>
              <GitBranch /> Branch
            </Button>
          </div>
        </>
      )}
      {lab.branches.map((b) => (
        <div key={b.id} className="rounded-md border border-white/10 p-2 text-[11px]" data-testid="lab-branch">
          <div className="flex justify-between gap-2">
            <span>
              From <span className="font-mono">{b.clock}</span>: {b.label}
            </span>
            <span className="shrink-0 text-muted-foreground">
              {b.status === "done" ? `${(b.delta ?? 0) >= 0 ? "+" : ""}${b.delta} pt` : b.status}
            </span>
          </div>
          <BranchChart b={b} />
          {b.status === "done" ? (
            <div className="flex flex-wrap gap-x-3 text-[10px] text-muted-foreground">
              <span><span className="text-slate-400">━</span> what happened</span>
              <span>┅ replay</span>
              <span><span className="text-violet-300">━</span> branch</span>
              <span className={b.replayMatches ? "text-emerald-300" : "text-amber-300"}>
                {b.replayMatches ? "replay reproduces history exactly" : "history diverged (operator or event changes)"}
              </span>
            </div>
          ) : b.error ? (
            <div className="text-red-300">{b.error}</div>
          ) : null}
        </div>
      ))}
    </div>
  );
}

function PlannerCard({ investigationId, notify }: { investigationId: number | null; notify: (t: string, tone?: "info" | "error") => void }) {
  const llm = useBrowserLlm();
  const [plan, setPlan] = useState<Plan | null>(null);
  const [planning, setPlanning] = useState(false);
  const [auto, setAuto] = useState(true);
  const [plannedFor, setPlannedFor] = useState<number | null>(null);

  const runPlan = async () => {
    setPlanning(true);
    try {
      const p = await planWithBrowserLlm();
      setPlan(p);
      notify(`${p.source} prioritised ${p.prioritised.length} experiment(s)`);
    } catch (e) {
      notify((e as Error).message, "error");
    } finally {
      setPlanning(false);
    }
  };

  useEffect(() => {
    if (!auto || llm.phase !== "ready" || investigationId == null || investigationId === plannedFor || planning) return;
    const id = setTimeout(() => {
      setPlannedFor(investigationId);
      void runPlan();
    }, 4000);
    return () => clearTimeout(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [auto, llm.phase, investigationId, plannedFor, planning]);

  return (
    <div className="space-y-2 text-[11px]">
      <p className="text-muted-foreground">
        The planner chooses which experiments to run next. It can only prioritise candidates the engine generated; the simulator and the trust boundary decide what changes the network.
      </p>
      {llm.phase === "ready" ? (
        <div className="flex flex-wrap items-center gap-2">
          <Badge variant="outline" className="gap-1 text-[10px]">
            <Sparkles className="size-3 text-violet-300" /> {BROWSER_MODEL_LABEL} in your browser
          </Badge>
          <Button size="xs" onClick={runPlan} disabled={planning || llm.busy} data-testid="plan-now">
            {planning ? <Loader2 className="animate-spin" /> : <Sparkles />} Plan experiments
          </Button>
          <label className="flex items-center gap-1 text-muted-foreground">
            <input type="checkbox" checked={auto} onChange={(e) => setAuto(e.target.checked)} /> auto on new investigations
          </label>
        </div>
      ) : llm.phase === "loading" ? (
        <div>
          <div className="mb-1 flex items-center gap-1.5 text-muted-foreground">
            <Loader2 className="size-3 animate-spin" /> Loading {BROWSER_MODEL_LABEL} ({Math.round(llm.progress * 100)}%)
          </div>
          <div className="h-1 rounded-full bg-white/10">
            <div className="h-full rounded-full bg-violet-400" style={{ width: `${llm.progress * 100}%` }} />
          </div>
          <div className="mt-1 truncate text-[10px] text-muted-foreground">{llm.detail}</div>
        </div>
      ) : llm.phase === "idle" || llm.phase === "error" ? (
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <Badge variant="outline" className="text-[10px]">Built-in planner</Badge>
            <Button size="xs" variant="secondary" onClick={() => void loadBrowserLlm()} data-testid="load-llm">
              <Download /> {llm.cached ? `Load ${BROWSER_MODEL_LABEL}` : `Load ${BROWSER_MODEL_LABEL} (${BROWSER_MODEL_SIZE})`}
            </Button>
          </div>
          {llm.phase === "error" ? <p className="text-red-300">Could not load the model: {llm.detail}</p> : null}
          {llm.cached ? <p className="text-muted-foreground">{llm.detail}</p> : <p className="text-muted-foreground">Runs on your GPU with WebGPU; the download is cached for next time.</p>}
        </div>
      ) : (
        <div className="flex items-center gap-2">
          <Badge variant="outline" className="text-[10px]">Built-in planner</Badge>
          <span className="text-muted-foreground">{llm.phase === "checking" ? "Checking for WebGPU…" : llm.detail}</span>
        </div>
      )}
      {plan ? (
        <div className="rounded-md bg-violet-500/10 p-2" data-testid="plan-result">
          <div className="text-violet-100">{plan.hypothesis || "No hypothesis given"}</div>
          <ul className="mt-1 list-disc pl-4 text-muted-foreground">
            {plan.experiments.map((e) => (
              <li key={e.id}>
                #{e.id}: {e.why}
                {plan.prioritised.includes(e.id) ? "" : " (not accepted)"}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
    </div>
  );
}

function Section({ title, icon: Icon, children, right }: { title: string; icon?: React.ElementType; children: React.ReactNode; right?: React.ReactNode }) {
  return (
    <section>
      <div className="mb-2 flex items-center justify-between gap-2">
        <h3 className="flex items-center gap-1.5 text-xs font-medium uppercase tracking-wide text-muted-foreground">
          {Icon ? <Icon className="size-3.5" /> : null}
          {title}
        </h3>
        {right}
      </div>
      {children}
    </section>
  );
}

export function LabPanel({
  notify,
  onLocate,
}: {
  notify: (text: string, tone?: "info" | "error") => void;
  onLocate: (x: number, y: number) => void;
}) {
  const [lab, setLab] = useState<LabState | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showAll, setShowAll] = useState(false);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    const load = async () => {
      try {
        const l = await api.get<LabState>("/api/lab");
        if (!cancelled) {
          setLab(l);
          setError(null);
        }
      } catch (e) {
        if (!cancelled) setError((e as Error).message);
      }
      if (!cancelled) timer = setTimeout(load, POLL_MS);
    };
    load();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [tick]);

  const refresh = () => setTick((t) => t + 1);
  const cands = useMemo(() => (lab ? (showAll ? lab.candidates : lab.candidates.slice(0, 6)) : []), [lab, showAll]);

  if (!lab) {
    return error ? (
      <p className="text-xs text-red-300">The lab is not answering: {error}</p>
    ) : (
      <div className="space-y-2">
        {Array.from({ length: 4 }).map((_, i) => (
          <div key={i} className="h-16 animate-pulse rounded-lg bg-white/5" />
        ))}
      </div>
    );
  }

  const onApply = async (c: Candidate, override: boolean) => {
    try {
      await api.post(`/api/lab/candidates/${c.id}/apply`, { override });
      notify(`${override ? "Overrode the trust boundary" : "Applied"}: ${c.label}`);
    } catch (e) {
      notify((e as Error).message, "error");
    }
    refresh();
  };
  const onEscalate = async (c: Candidate) => {
    try {
      await api.post(`/api/lab/candidates/${c.id}/escalate`);
      notify(`Prioritised experiments for ${c.label}`);
    } catch (e) {
      notify((e as Error).message, "error");
    }
    refresh();
  };
  const onBranch = async (index: number, candidateId: number | null) => {
    try {
      await api.post("/api/lab/branch", { index, candidateId, horizon: 40 });
      notify("Branch queued: it runs before the next experiment");
    } catch (e) {
      notify((e as Error).message, "error");
    }
    refresh();
  };
  const download = async () => {
    try {
      const d = await api.get<{ jsonl: string; count: number }>("/api/lab/dataset");
      const url = URL.createObjectURL(new Blob([d.jsonl + "\n"], { type: "application/x-ndjson" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `netcity-experiments-${d.count}.jsonl`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e) {
      notify((e as Error).message, "error");
    }
  };

  const job = lab.job;
  return (
    <div className="space-y-5" data-testid="lab-panel">
      <div className="rounded-lg border border-cyan-400/20 bg-cyan-500/10 p-2.5 text-xs">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <FlaskConical className="size-4 text-cyan-300" />
            <div className="leading-tight">
              <div className="font-medium">Experiment Lab</div>
              <div className="text-[11px] text-muted-foreground">Hypothesis → experiment → evidence → decision</div>
            </div>
          </div>
          <Button
            size="xs"
            variant="secondary"
            onClick={async () => {
              await api.post("/api/lab/enabled", { enabled: !lab.enabled });
              refresh();
            }}
            title={lab.enabled ? "Pause the lab" : "Resume the lab"}
          >
            {lab.enabled ? <Pause /> : <Play />} {lab.enabled ? "Pause" : "Resume"}
          </Button>
        </div>
        <div className="mt-2 text-[11px]" data-testid="lab-job">
          {job ? (
            <>
              <div className="flex justify-between gap-2">
                <span className="truncate">
                  <Loader2 className="mr-1 inline size-3 animate-spin" />
                  {job.level === "branch" ? "Time-travel branch" : LEVEL_SHORT[job.level as LabLevel]}: {job.label}
                </span>
                <span className="font-mono">{Math.round(job.progress * 100)}%</span>
              </div>
              <div className="mt-1 h-1 rounded-full bg-white/10">
                <div className="h-full rounded-full bg-cyan-400 transition-all" style={{ width: `${job.progress * 100}%` }} />
              </div>
            </>
          ) : (
            <span className="text-muted-foreground">{lab.enabled ? "Idle: nothing worth testing right now" : "Paused"}</span>
          )}
        </div>
        <div className="mt-2 grid grid-cols-4 gap-1 text-center text-[10px]">
          {[
            ["Experiments", lab.stats.experiments],
            ["Cleared", lab.stats.decisions.cleared],
            ["Rejected", lab.stats.decisions.rejected],
            ["Sim ticks", lab.stats.ticks],
          ].map(([k, v]) => (
            <div key={k} className="rounded bg-slate-950/40 py-1">
              <div className="font-mono text-sm">{v}</div>
              <div className="text-muted-foreground">{k}</div>
            </div>
          ))}
        </div>
      </div>

      <Section title="Investigation" icon={Microscope}>
        <Hypotheses lab={lab} />
      </Section>

      <Section
        title="Candidates"
        right={
          lab.candidates.length > 6 ? (
            <button className="text-[11px] text-muted-foreground hover:text-foreground" onClick={() => setShowAll((v) => !v)}>
              {showAll ? "Show fewer" : `Show all ${lab.candidates.length}`}
            </button>
          ) : null
        }
      >
        {cands.length === 0 ? (
          <p className="text-xs text-muted-foreground">No candidate actions yet.</p>
        ) : (
          <div className="space-y-2">
            {cands.map((c) => (
              <CandidateCard key={c.id} c={c} lab={lab} onApply={onApply} onEscalate={onEscalate} onLocate={onLocate} />
            ))}
          </div>
        )}
      </Section>

      <Section title="Planner" icon={Sparkles}>
        <PlannerCard investigationId={lab.investigation?.id ?? null} notify={notify} />
      </Section>

      <Section title="Trade-offs">
        <ParetoChart
          lab={lab}
          onPick={(id) => {
            const c = lab.candidates.find((x) => x.id === id);
            if (c?.x != null && c.y != null) onLocate(c.x, c.y);
          }}
        />
        <p className="mt-1 text-[10px] text-muted-foreground">Outlined points are the best available trade-offs (nothing else is better on served demand, power and cost at once).</p>
      </Section>

      <Section title="World model vs simulator">
        <WorldModelCard lab={lab} />
      </Section>

      <Section title="Fidelity ladder">
        <table className="w-full text-[11px]">
          <thead className="text-left text-muted-foreground">
            <tr>
              <th className="font-normal">Level</th>
              <th className="font-normal">Fidelity</th>
              <th className="font-normal">Est. cost</th>
              <th className="font-normal">Spent</th>
            </tr>
          </thead>
          <tbody>
            {lab.ladder.map((l) => (
              <tr key={l.key}>
                <td>{l.label}</td>
                <td className="font-mono">{pct(l.fidelity)}</td>
                <td className="font-mono">{l.estSeconds} s</td>
                <td className="font-mono">{(l.wallMs / 1000).toFixed(0)} s</td>
              </tr>
            ))}
          </tbody>
        </table>
      </Section>

      <Section title="Time travel" icon={GitBranch}>
        <TimeTravel lab={lab} onBranch={onBranch} />
      </Section>

      <Section
        title="Lab notebook"
        right={
          <Button size="xs" variant="ghost" onClick={download} disabled={!lab.stats.records} title="Every simulated (state, action, outcome) pair as JSON Lines">
            <Download /> Dataset ({lab.stats.records})
          </Button>
        }
      >
        <div className="space-y-1">
          {lab.log.map((l, i) => (
            <div key={i} className="text-[11px] leading-snug">
              <span className="font-mono text-muted-foreground">{l.clock}</span> <span className={LOG_TONE[l.tone]}>{l.text}</span>
            </div>
          ))}
        </div>
      </Section>
    </div>
  );
}
