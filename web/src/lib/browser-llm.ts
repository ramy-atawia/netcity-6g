"use client";

import { useSyncExternalStore } from "react";
import type { ChatCompletionMessageParam, WebWorkerMLCEngine } from "@mlc-ai/web-llm";

// Qwen3 1.7B running in this tab on WebGPU (WebLLM). Opt-in: weights (~1 GB) download
// from Hugging Face on first use and stay in the browser's Cache Storage afterwards.
const MODEL_F16 = "Qwen3-1.7B-q4f16_1-MLC";
const MODEL_F32 = "Qwen3-1.7B-q4f32_1-MLC";
export const BROWSER_MODEL_LABEL = "Qwen3 1.7B";
export const BROWSER_MODEL_SIZE = "about 1 GB";

export type LlmPhase = "checking" | "unsupported" | "idle" | "loading" | "ready" | "error";
export type BrowserLlmState = { phase: LlmPhase; progress: number; detail: string; cached: boolean; busy: boolean };

let state: BrowserLlmState = { phase: "checking", progress: 0, detail: "", cached: false, busy: false };
let engine: WebWorkerMLCEngine | null = null;
let modelId = MODEL_F16;
let probed = false;
const listeners = new Set<() => void>();

function set(patch: Partial<BrowserLlmState>) {
  state = { ...state, ...patch };
  listeners.forEach((fn) => fn());
}

async function probe() {
  if (probed) return;
  probed = true;
  const gpu = (navigator as Navigator & { gpu?: { requestAdapter(): Promise<{ features: Set<string> } | null> } }).gpu;
  if (!gpu) {
    set({ phase: "unsupported", detail: "This browser has no WebGPU; the built-in planner is used instead." });
    return;
  }
  try {
    const adapter = await gpu.requestAdapter();
    if (!adapter) {
      set({ phase: "unsupported", detail: "No WebGPU adapter is available on this device." });
      return;
    }
    modelId = adapter.features.has("shader-f16") ? MODEL_F16 : MODEL_F32;
    const { hasModelInCache } = await import("@mlc-ai/web-llm");
    const cached = await hasModelInCache(modelId).catch(() => false);
    set({ phase: "idle", cached, detail: cached ? "Already downloaded; loads in a few seconds" : "" });
  } catch (e) {
    set({ phase: "unsupported", detail: `WebGPU unavailable (${(e as Error).message})` });
  }
}

export async function loadBrowserLlm(): Promise<void> {
  if (engine || state.phase === "loading") return;
  set({ phase: "loading", progress: 0, detail: "Starting" });
  try {
    const { CreateWebWorkerMLCEngine } = await import("@mlc-ai/web-llm");
    engine = await CreateWebWorkerMLCEngine(
      new Worker(new URL("./llm.worker.ts", import.meta.url), { type: "module" }),
      modelId,
      { initProgressCallback: (r) => set({ progress: r.progress, detail: r.text }) },
    );
    set({ phase: "ready", progress: 1, detail: modelId, cached: true });
  } catch (e) {
    engine = null;
    set({ phase: "error", detail: (e as Error).message });
  }
}

export async function chatBrowserLlm(
  messages: ChatCompletionMessageParam[],
  opts: { maxTokens?: number; schema?: object } = {},
): Promise<string> {
  if (!engine) throw new Error("The in-browser model is not loaded");
  if (state.busy) throw new Error("The in-browser model is still answering the previous request");
  set({ busy: true });
  try {
    const r = await engine.chat.completions.create({
      messages,
      temperature: 0.3,
      max_tokens: opts.maxTokens ?? 256,
      extra_body: { enable_thinking: false },
      response_format: opts.schema ? { type: "json_object", schema: JSON.stringify(opts.schema) } : undefined,
    });
    return (r.choices[0]?.message?.content ?? "").replace(/<think>[\s\S]*?(<\/think>|$)/g, "").trim();
  } finally {
    set({ busy: false });
  }
}

function subscribe(fn: () => void) {
  listeners.add(fn);
  void probe();
  return () => void listeners.delete(fn);
}

const serverSnapshot: BrowserLlmState = { phase: "checking", progress: 0, detail: "", cached: false, busy: false };

export function useBrowserLlm(): BrowserLlmState {
  return useSyncExternalStore(subscribe, () => state, () => serverSnapshot);
}
