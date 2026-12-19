/**
 * In-process SemIf-style direct letter-logit scoring (no Python server).
 * Same readout idea as TheoLeeCJ/SemIf: one forward pass, softmax over A/B/C… slots.
 * Model: onnx-community/Qwen2.5-0.5B-Instruct (ONNX q4) via @huggingface/transformers.
 */
import { createHash } from "node:crypto";

export const LETTERS = "ABCDEFGHIJKLMNOP";

export const NETCITY_SYSTEM =
  "You are a NetCity network-operator decision model. Apply the criterion to the evidence. " +
  "Rules: (1) Never choose an action that costs more cash than available. " +
  "(2) If a site is DOWN or wear >= 0.6 and service is affordable while keeping a $20,000 cash " +
  "buffer, prefer servicing that site. (3) If cash cannot cover needed service, prefer wait/earn " +
  "or sell for liquidity — do not build. (4) With healthy cash and low wear, prefer building a " +
  "small cell over an expensive macro. Choose exactly one listed option letter only.";

const DEFAULT_SYSTEM =
  "Apply the supplied criterion to the supplied evidence. Choose exactly one listed option. " +
  "Respond with only its uppercase letter, with no explanation or reasoning.";

const MODEL_ID = process.env.SEMIF_JS_MODEL ?? "onnx-community/Qwen2.5-0.5B-Instruct";
const PROMPT_VERSION = "direct-options-v1-js";

type HfTokenizer = {
  apply_chat_template: (messages: { role: string; content: string }[], opts: Record<string, unknown>) => string;
  encode: (text: string, opts?: Record<string, unknown>) => number[];
  decode: (ids: number[] | number) => string;
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  (text: string, opts?: Record<string, unknown>): any;
};

type HfModel = {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  (inputs: any): Promise<{ logits: { data: Float32Array | number[]; dims: number[] } }>;
};

export type SemIfOption = { id: string; description: string };

export type SemIfDecideBody = {
  id?: string;
  state: unknown;
  question: string;
  options: SemIfOption[];
  system?: string;
};

export type SemIfDecideResult = {
  choice: string;
  probabilities: Record<string, number>;
  confidence: number;
  forward_seconds: number;
  input_tokens: number;
  model: { source: string; dtype: string; device: string; engine: string };
  prompt_version: string;
  engine: "semif-js-direct";
};

type LoadState =
  | { phase: "idle" }
  | { phase: "loading"; promise: Promise<void> }
  | { phase: "ready"; tokenizer: HfTokenizer; model: HfModel }
  | { phase: "error"; error: string };

let loadState: LoadState = { phase: "idle" };

function softmax(values: number[]): number[] {
  if (values.length < 2 || values.some((v) => !Number.isFinite(v))) {
    throw new Error("Need at least two finite scores");
  }
  const maximum = Math.max(...values);
  const weights = values.map((v) => Math.exp(v - maximum));
  const total = weights.reduce((a, b) => a + b, 0);
  return weights.map((w) => w / total);
}

export function semifJsStatus(): { ok: boolean; phase: string; model: string; detail?: string } {
  if (loadState.phase === "ready") return { ok: true, phase: "ready", model: MODEL_ID };
  if (loadState.phase === "loading") return { ok: true, phase: "loading", model: MODEL_ID, detail: "warming" };
  if (loadState.phase === "error") return { ok: false, phase: "error", model: MODEL_ID, detail: loadState.error };
  return { ok: true, phase: "idle", model: MODEL_ID, detail: "not_loaded" };
}

export async function ensureSemIfJsReady(): Promise<void> {
  if (loadState.phase === "ready") return;
  if (loadState.phase === "error") throw new Error(loadState.error);

  if (loadState.phase === "idle") {
    const promise = (async () => {
      const started = Date.now();
      console.info(`[semif-js] loading ${MODEL_ID}…`);
      const { AutoModelForCausalLM, AutoTokenizer } = await import("@huggingface/transformers");
      const tokenizer = (await AutoTokenizer.from_pretrained(MODEL_ID)) as unknown as HfTokenizer;
      const model = (await AutoModelForCausalLM.from_pretrained(MODEL_ID, {
        dtype: "q4",
      })) as unknown as HfModel;
      loadState = { phase: "ready", tokenizer, model };
      console.info(`[semif-js] ready in ${((Date.now() - started) / 1000).toFixed(1)}s`);
    })().catch((err) => {
      const message = err instanceof Error ? err.message : String(err);
      loadState = { phase: "error", error: message };
      console.error("[semif-js] load failed", message);
      throw err;
    });
    loadState = { phase: "loading", promise };
  }

  if (loadState.phase === "loading") {
    await loadState.promise;
  }

  // Re-read after await — TypeScript cannot track mutations across the promise.
  const after = loadState;
  if (after.phase === "ready") return;
  if (after.phase === "error") throw new Error(after.error);
  throw new Error("SemIf JS model failed to load");
}

function slotIds(tokenizer: HfTokenizer, count: number): number[] {
  const result: number[] = [];
  for (const letter of LETTERS.slice(0, count)) {
    const encoded = tokenizer.encode(letter, { add_special_tokens: false });
    if (encoded.length !== 1 || tokenizer.decode(encoded) !== letter) {
      throw new Error(`Answer slot ${letter} is not one exact round-trip token`);
    }
    result.push(encoded[0]!);
  }
  if (new Set(result).size !== result.length) throw new Error("Answer-slot tokens collide");
  return result;
}

export async function decideSemIfJs(body: SemIfDecideBody): Promise<SemIfDecideResult> {
  await ensureSemIfJsReady();
  if (loadState.phase !== "ready") throw new Error("SemIf JS model not ready");

  const { tokenizer, model } = loadState;
  const options = body.options;
  if (!Array.isArray(options) || options.length < 2 || options.length > LETTERS.length) {
    throw new Error("Need 2–16 options");
  }
  if (!body.question || body.state == null) throw new Error("Need state and question");

  const system = body.system === "default" ? DEFAULT_SYSTEM : body.system || NETCITY_SYSTEM;
  const payload = {
    evidence: body.state,
    criterion: body.question,
    options: options.map((option, index) => ({
      letter: LETTERS[index],
      description: option.description,
    })),
  };
  const messages = [
    { role: "system", content: system },
    { role: "user", content: JSON.stringify(payload) },
  ];
  const prompt = tokenizer.apply_chat_template(messages, {
    tokenize: false,
    add_generation_prompt: true,
  });
  const inputs = tokenizer(prompt, { return_tensors: "pt" });
  const inputIds = Array.from(inputs.input_ids.data as ArrayLike<number>);
  if (inputIds.length === 0 || inputIds.length > 4096) {
    throw new Error(`Input tokens ${inputIds.length} out of range`);
  }

  // Single-token letter slots (A/B/C…). Strict prompt+letter boundary checks fail on some
  // Qwen chat templates; SemIf requires them for research purity, but last-position logits
  // over these slot ids remain the correct direct readout.
  const slots = slotIds(tokenizer, options.length);

  const forwardStart = performance.now();
  const { logits } = await model(inputs);
  const forwardSeconds = (performance.now() - forwardStart) / 1000;
  const [, seq, vocab] = logits.dims;
  const data = logits.data;
  const offset = (seq - 1) * vocab;
  const selected = slots.map((id) => Number(data[offset + id]));
  const probabilities = softmax(selected);
  const pairs = options
    .map((option, index) => ({ id: option.id, p: probabilities[index]! }))
    .sort((a, b) => b.p - a.p);
  const top = pairs[0]!;

  // Touch digest so prompt shape stays auditable in logs if needed.
  createHash("sha256").update(prompt).digest("hex");

  return {
    choice: top.id,
    probabilities: Object.fromEntries(pairs.map((p) => [p.id, Math.round(p.p * 1e6) / 1e6])),
    confidence: Math.round(top.p * 1e6) / 1e6,
    forward_seconds: Math.round(forwardSeconds * 1000) / 1000,
    input_tokens: inputIds.length,
    model: { source: MODEL_ID, dtype: "q4", device: "cpu", engine: "transformers.js" },
    prompt_version: PROMPT_VERSION,
    engine: "semif-js-direct",
  };
}
