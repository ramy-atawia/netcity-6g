"use client";

import { useEffect, useState } from "react";
import { Bot, Check, Cpu, Crosshair, FlaskConical, Loader2, Send, ShieldAlert, Sparkles, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { api } from "@/lib/api";
import { money } from "@/lib/format";
import type { Recommendation } from "@/lib/types";
import { BROWSER_MODEL_LABEL, useBrowserLlm } from "@/lib/browser-llm";
import { askBrowserLlm } from "@/lib/planner";
import { ConfidenceMeter } from "./lab-panel";

interface LlmStatus {
  enabled: boolean;
  available: boolean;
  model: string;
  error: string | null;
}

const KIND_LABEL: Record<string, string> = {
  capacity: "Capacity",
  fault: "Fault",
  energy: "Energy",
  policy: "Policy",
};

const SUGGESTIONS = [
  "Where is the network struggling right now?",
  "Is it safe to save energy now?",
  "What should I build next?",
];

function ImpactChips({ r }: { r: Recommendation }) {
  const chips: { text: string; tone: string }[] = [];
  if (r.impact.servedMbps) chips.push({ text: `${r.impact.servedMbps > 0 ? "+" : ""}${Math.round(r.impact.servedMbps)} Mbps served`, tone: "text-emerald-300 bg-emerald-400/10" });
  if (r.impact.satisfactionPts) chips.push({ text: `${r.impact.satisfactionPts > 0 ? "+" : ""}${r.impact.satisfactionPts.toFixed(1)} pts demand met`, tone: "text-emerald-300 bg-emerald-400/10" });
  if (r.impact.powerW) {
    const saving = r.impact.powerW < 0;
    chips.push({
      text: `${saving ? "−" : "+"}${Math.abs(Math.round(r.impact.powerW))} W`,
      tone: saving ? "text-lime-300 bg-lime-400/10" : "text-amber-300 bg-amber-400/10",
    });
  }
  chips.push({ text: r.cost ? `${money(r.cost)} capex` : "no capex", tone: "text-slate-300 bg-white/5" });
  return (
    <div className="flex flex-wrap gap-1">
      {chips.map((c) => (
        <span key={c.text} className={`rounded px-1.5 py-0.5 font-mono text-[10px] ${c.tone}`}>
          {c.text}
        </span>
      ))}
    </div>
  );
}

export function AdvisorPanel({
  open,
  history,
  focusId,
  onApply,
  onDismiss,
  onLocate,
  onOpenLab,
}: {
  open: Recommendation[];
  history: Recommendation[];
  focusId: number | null;
  onApply: (r: Recommendation, override?: boolean) => Promise<void>;
  onDismiss: (r: Recommendation) => void;
  onLocate: (r: Recommendation) => void;
  onOpenLab?: () => void;
}) {
  const [llm, setLlm] = useState<LlmStatus | null>(null);
  const browserLlm = useBrowserLlm();
  const useBrowser = !llm?.available && browserLlm.phase === "ready";
  const [question, setQuestion] = useState("");
  const [asking, setAsking] = useState(false);
  const [answer, setAnswer] = useState<{ q: string; text: string; source: string; note?: string } | null>(null);
  const [applying, setApplying] = useState<number | null>(null);

  useEffect(() => {
    let cancelled = false;
    const load = () => api.get<LlmStatus>("/api/llm").then((s) => !cancelled && setLlm(s)).catch(() => {});
    load();
    const id = setInterval(load, 15000);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, []);

  useEffect(() => {
    if (focusId == null) return;
    document.getElementById(`rec-${focusId}`)?.scrollIntoView({ behavior: "smooth", block: "nearest" });
  }, [focusId]);

  const ask = async (q: string) => {
    const text = q.trim();
    if (text.length < 2 || asking) return;
    setAsking(true);
    setAnswer(null);
    try {
      if (useBrowser) {
        const reply = await askBrowserLlm(text);
        setAnswer({ q: text, text: reply.trim(), source: `${BROWSER_MODEL_LABEL} in your browser` });
      } else {
        const r = await api.post<{ answer: string; source: string; note?: string }>("/api/advisor/ask", { question: text });
        setAnswer({ q: text, text: r.answer, source: r.source, note: r.note });
      }
      setQuestion("");
    } catch (e) {
      setAnswer({ q: text, text: (e as Error).message, source: "error" });
    } finally {
      setAsking(false);
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-2 rounded-lg border border-violet-400/20 bg-violet-500/10 px-3 py-2 text-xs">
        <div className="flex items-center gap-2">
          <Bot className="size-4 text-violet-300" />
          <div className="leading-tight">
            <div className="font-medium">AI Network Advisor</div>
            <div className="text-[11px] text-muted-foreground">Scans the twin every 10 s and tests each idea in a what-if copy</div>
          </div>
        </div>
        <Badge variant="outline" className="shrink-0 gap-1 text-[10px]" title={llm?.error ?? undefined} data-testid="llm-status">
          <Cpu className="size-3" />
          {llm == null ? "…" : llm.available ? llm.model.split("-q")[0] : useBrowser ? BROWSER_MODEL_LABEL : "built-in"}
        </Badge>
      </div>

      <section>
        <h3 className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">
          Recommendations {open.length ? <span className="font-mono">({open.length})</span> : null}
        </h3>
        {open.length === 0 ? (
          <div className="rounded-lg border border-dashed border-white/10 p-4 text-center text-xs text-muted-foreground">
            <Sparkles className="mx-auto mb-1 size-4 text-violet-300" />
            Nothing to fix right now. Try an event like the arena concert and the advisor will react.
          </div>
        ) : (
          <div className="space-y-2" data-testid="rec-list">
            {open.map((r) => (
              <div
                key={r.id}
                id={`rec-${r.id}`}
                className={`rounded-lg border p-3 transition ${
                  focusId === r.id ? "border-violet-400/70 bg-violet-500/10" : "border-white/10 bg-white/[0.03]"
                }`}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="text-sm font-medium leading-snug">{r.title}</div>
                  <Badge variant="secondary" className="shrink-0 text-[10px]">{KIND_LABEL[r.kind] ?? r.kind}</Badge>
                </div>
                <p className="mt-1 text-[11px] leading-snug text-muted-foreground">{r.detail}</p>
                <div className="mt-2">
                  <ImpactChips r={r} />
                </div>
                {r.narrative ? (
                  <p className="mt-2 rounded-md bg-violet-500/10 px-2 py-1.5 text-[11px] leading-snug text-violet-100">
                    <Sparkles className="mr-1 inline size-3 text-violet-300" />
                    {r.narrative}
                  </p>
                ) : llm?.available ? (
                  <p className="mt-2 flex items-center gap-1 text-[11px] text-muted-foreground">
                    <Loader2 className="size-3 animate-spin" /> Qwen is writing an explanation…
                  </p>
                ) : null}
                {r.status === "applied" ? (
                  <p className="mt-2 flex items-center gap-1 text-[11px] text-emerald-300">
                    <Loader2 className="size-3 animate-spin" /> {r.outcome ?? "Applied; measuring impact…"}
                  </p>
                ) : (
                <>
                {r.evidence ? (
                  <div className="mt-2 rounded-md bg-slate-950/40 p-2" data-testid="rec-evidence">
                    <ConfidenceMeter conf={r.evidence.confidence} />
                    <p className="mt-1 text-[10px] leading-snug text-muted-foreground">
                      <FlaskConical className="mr-1 inline size-3 text-cyan-300" />
                      {r.evidence.verdict}
                    </p>
                  </div>
                ) : null}
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {(() => {
                    const cleared = !r.evidence || r.evidence.status === "cleared";
                    const go = async (override: boolean) => {
                      setApplying(r.id);
                      try {
                        await onApply(r, override);
                      } finally {
                        setApplying(null);
                      }
                    };
                    return cleared ? (
                      <Button size="xs" onClick={() => go(false)} disabled={applying === r.id} data-testid="rec-apply">
                        {applying === r.id ? <Loader2 className="animate-spin" /> : <Check />} Apply
                      </Button>
                    ) : (
                      <>
                        <Button size="xs" disabled title="The Experiment Lab has not cleared this change yet" data-testid="rec-apply">
                          <Check /> Apply
                        </Button>
                        <Button
                          size="xs"
                          variant="ghost"
                          className="text-amber-200"
                          onClick={() => go(true)}
                          disabled={applying === r.id}
                          title="Cross the trust boundary without enough evidence (logged; costs mission points)"
                          data-testid="rec-override"
                        >
                          <ShieldAlert /> Override
                        </Button>
                        {onOpenLab ? (
                          <Button size="xs" variant="secondary" onClick={onOpenLab}>
                            <FlaskConical /> Evidence
                          </Button>
                        ) : null}
                      </>
                    );
                  })()}
                  {r.x != null ? (
                    <Button size="xs" variant="secondary" onClick={() => onLocate(r)}>
                      <Crosshair /> Locate
                    </Button>
                  ) : null}
                  <Button size="xs" variant="ghost" onClick={() => onDismiss(r)}>
                    <X /> Dismiss
                  </Button>
                </div>
                </>
                )}
              </div>
            ))}
          </div>
        )}
      </section>

      <section className="rounded-lg border border-white/10 bg-white/[0.03] p-3">
        <h3 className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">Ask the advisor</h3>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            ask(question);
          }}
          className="flex gap-1.5"
        >
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            maxLength={400}
            placeholder="Why is downtown slow?"
            aria-label="Question for the advisor"
            className="h-8 min-w-0 flex-1 rounded-md border border-white/10 bg-slate-950/60 px-2 text-xs outline-none focus:border-violet-400/60"
          />
          <Button type="submit" size="sm" disabled={asking || question.trim().length < 2} aria-label="Ask">
            {asking ? <Loader2 className="animate-spin" /> : <Send />}
          </Button>
        </form>
        <div className="mt-2 flex flex-wrap gap-1">
          {SUGGESTIONS.map((s) => (
            <button
              key={s}
              disabled={asking}
              onClick={() => ask(s)}
              className="rounded-full border border-white/10 px-2 py-0.5 text-[11px] text-muted-foreground hover:bg-white/10 disabled:opacity-50"
            >
              {s}
            </button>
          ))}
        </div>
        {asking ? (
          <p className="mt-3 flex items-center gap-1.5 text-[11px] text-muted-foreground">
            <Loader2 className="size-3 animate-spin" />
            {llm?.available
              ? "Thinking on the local model (this can take 10–60 s on a CPU)…"
              : useBrowser
                ? `Thinking with ${BROWSER_MODEL_LABEL} on your GPU…`
                : "Looking at the live network…"}
          </p>
        ) : answer ? (
          <div className="mt-3 space-y-1" data-testid="advisor-answer">
            <div className="text-[11px] text-muted-foreground">“{answer.q}”</div>
            <p className={`text-xs leading-relaxed ${answer.source === "error" ? "text-red-300" : ""}`}>{answer.text}</p>
            <div className="text-[10px] text-muted-foreground">
              {answer.source === "built-in"
                ? `Built-in analyst${answer.note ? ` (local LLM: ${answer.note})` : " (local LLM unavailable)"}`
                : answer.source === "error"
                  ? ""
                  : answer.source.includes("browser")
                    ? `Answered by ${answer.source}`
                    : `Answered by ${answer.source} on this machine`}
            </div>
          </div>
        ) : null}
      </section>

      <section>
        <h3 className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">Applied &amp; outcomes</h3>
        {history.length === 0 ? (
          <p className="text-xs text-muted-foreground">Applied recommendations and their measured results appear here.</p>
        ) : (
          <div className="space-y-1.5">
            {history.map((r) => (
              <div key={r.id} className="rounded-md border border-white/5 bg-white/[0.02] px-2.5 py-1.5 text-[11px]">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium">{r.title}</span>
                  <span className={r.status === "dismissed" ? "text-muted-foreground" : "text-emerald-300"}>
                    {r.status === "dismissed" ? "dismissed" : r.status === "done" ? "measured" : "applied"}
                  </span>
                </div>
                {r.outcome ? <div className="mt-0.5 text-muted-foreground">{r.outcome}</div> : null}
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
