import { Badge } from "@/components/ui/badge";
import { Switch } from "@/components/ui/switch";
import { AGENT_COLORS } from "@/lib/format";
import type { AgentStatus, Decision } from "@/lib/types";

const INTENT_HELP: Record<string, string> = {
  balanced: "Weigh energy and user experience equally.",
  green: "Favour sleeping cells; relax URLLC latency target to 8 ms.",
  performance: "Keep capacity on; tighten URLLC latency target to 3 ms.",
};

export function AgentsPanel({
  agents,
  intent,
  intents,
  onToggle,
  onIntent,
}: {
  agents: AgentStatus[];
  intent: string;
  intents: Record<string, string>;
  onToggle: (key: string, enabled: boolean) => void;
  onIntent: (intent: string) => void;
}) {
  const groups = ["Non-RT RIC", "Near-RT RIC"];
  return (
    <div className="space-y-4">
      <div className="rounded-lg border border-white/5 bg-white/[0.03] p-3">
        <div className="mb-1 flex items-center justify-between">
          <div className="text-xs font-medium">Operator intent</div>
          <Badge variant="outline" className="font-mono text-[10px]">A1 policy</Badge>
        </div>
        <div className="grid grid-cols-3 gap-1">
          {Object.entries(intents).map(([k, label]) => (
            <button
              key={k}
              onClick={() => onIntent(k)}
              className={`rounded-md px-2 py-1.5 text-xs transition ${
                intent === k ? "bg-primary text-primary-foreground" : "bg-white/5 hover:bg-white/10"
              }`}
            >
              {label}
            </button>
          ))}
        </div>
        <p className="mt-2 text-[11px] text-muted-foreground">{INTENT_HELP[intent]}</p>
      </div>
      {groups.map((g) => (
        <div key={g} className="space-y-2">
          <div className="flex items-center gap-2 text-xs font-medium text-muted-foreground">
            {g}
            <span className="text-[10px] font-normal">{g === "Non-RT RIC" ? "rApps · >1 s loop · in SMO" : "xApps · 10 ms–1 s loop"}</span>
          </div>
          {agents
            .filter((a) => a.ric === g)
            .map((a) => (
              <div key={a.key} className="rounded-lg border border-white/5 bg-white/[0.03] p-3">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span className="size-2.5 rounded-full" style={{ background: AGENT_COLORS[a.name] }} />
                    <span className="text-sm font-medium">{a.name}</span>
                    <Badge variant="secondary" className="text-[10px]">{a.kind}</Badge>
                    <Badge variant="outline" className="font-mono text-[10px]">{a.interface}</Badge>
                  </div>
                  <Switch checked={a.enabled} onCheckedChange={(v) => onToggle(a.key, v)} aria-label={`Toggle ${a.name}`} />
                </div>
                <p className="mt-1.5 text-xs text-muted-foreground">{a.description}</p>
                <div className="mt-1.5 flex items-center justify-between text-[11px] text-muted-foreground">
                  <span className="truncate">{a.algorithm}</span>
                </div>
                <div className="mt-1 flex gap-3 font-mono text-[11px]">
                  <span>{a.decisions} actions</span>
                  {a.reward !== null ? <span>reward {a.reward.toFixed(2)}</span> : null}
                </div>
              </div>
            ))}
        </div>
      ))}
    </div>
  );
}

export function DecisionFeed({ decisions, onFocus }: { decisions: Decision[]; onFocus: (target: string) => void }) {
  if (!decisions.length) {
    return (
      <div className="rounded-lg border border-dashed border-white/10 p-6 text-center text-sm text-muted-foreground">
        No agent actions yet. The RIC applications act as soon as they see congestion, idle capacity or faults.
      </div>
    );
  }
  return (
    <ol className="space-y-2">
      {decisions.map((d, i) => (
        <li key={`${d.t}-${d.agent}-${d.target}-${i}`} className="rounded-lg border border-white/5 bg-white/[0.03] p-2.5">
          <div className="flex items-center justify-between gap-2 text-[11px]">
            <span className="flex items-center gap-1.5 font-medium" style={{ color: AGENT_COLORS[d.agent] }}>
              <span className="size-2 rounded-full" style={{ background: AGENT_COLORS[d.agent] }} />
              {d.agent}
            </span>
            <span className="flex items-center gap-1.5 text-muted-foreground">
              <Badge variant="outline" className="h-4 px-1 font-mono text-[10px]">{d.interface}</Badge>
              <span className="font-mono">{d.clock}</span>
            </span>
          </div>
          <div className="mt-1 text-sm">
            <button className="font-mono text-cyan-300 hover:underline" onClick={() => onFocus(d.target)}>
              {d.target}
            </button>{" "}
            · {d.action}
          </div>
          <div className="mt-0.5 text-[11px] text-muted-foreground">{d.reason}</div>
        </li>
      ))}
    </ol>
  );
}
