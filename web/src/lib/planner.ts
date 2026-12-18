"use client";

import { api } from "./api";
import { BROWSER_MODEL_LABEL, chatBrowserLlm } from "./browser-llm";

const PLAN_SCHEMA = {
  type: "object",
  properties: {
    hypothesis: { type: "string" },
    experiments: {
      type: "array",
      maxItems: 3,
      items: {
        type: "object",
        properties: { id: { type: "integer" }, why: { type: "string" } },
        required: ["id", "why"],
      },
    },
  },
  required: ["hypothesis", "experiments"],
};

const PLANNER_SYSTEM =
  "You are the experiment planner of a 6G network digital twin. The lab can only test the listed candidate " +
  "actions (by id); a deterministic engine runs the simulations and decides what may touch the live network. " +
  "Pick at most 3 candidate ids whose experiments would most reduce uncertainty about the cause of the problem " +
  "or most likely fix it, preferring hypotheses that are still untested. Reply as JSON only.";

export type Plan = { hypothesis: string; experiments: { id: number; why: string }[]; prioritised: number[]; source: string };

export async function planWithBrowserLlm(): Promise<Plan> {
  const ctx = await api.get<{ context: string; lab: string }>("/api/advisor/context");
  if (!ctx.lab.includes("Candidate id=")) throw new Error("The lab has no candidates to plan yet");
  const text = await chatBrowserLlm(
    [
      { role: "system", content: PLANNER_SYSTEM },
      { role: "user", content: `${ctx.lab}\n\nNetwork right now:\n${ctx.context}` },
    ],
    { schema: PLAN_SCHEMA, maxTokens: 320 },
  );
  let parsed: { hypothesis?: unknown; experiments?: unknown };
  try {
    parsed = JSON.parse(text);
  } catch {
    throw new Error("The planner returned something that is not JSON");
  }
  const experiments = Array.isArray(parsed.experiments)
    ? parsed.experiments
        .filter((e): e is { id: number; why: string } => typeof e?.id === "number")
        .map((e) => ({ id: e.id, why: String(e.why ?? "").slice(0, 240) }))
    : [];
  const source = `${BROWSER_MODEL_LABEL} planner`;
  const r = await api.post<{ prioritised: number[] }>("/api/lab/plan", { experiments, source });
  return { hypothesis: String(parsed.hypothesis ?? "").slice(0, 400), experiments, prioritised: r.prioritised, source };
}

export async function askBrowserLlm(question: string): Promise<string> {
  const ctx = await api.get<{ context: string; lab: string }>("/api/advisor/context");
  return chatBrowserLlm(
    [
      {
        role: "system",
        content:
          "You are the Network Advisor of a 6G network digital twin (O-RAN, 3GPP). Answer in plain English for a " +
          "network operator, at most 3 short sentences, no markdown. Only use facts given in the context.",
      },
      { role: "user", content: `Context from the live twin:\n${ctx.context}\n\nExperiment lab:\n${ctx.lab}\n\nOperator question: ${question}` },
    ],
    { maxTokens: 220 },
  );
}
