"use client";

import type { TwinState } from "./types";

// "server": ./dev.sh runs the Python engine natively (SUMO, local LLM) behind /api.
// "browser": no engine behind /api (e.g. the published app), so the same Python
// package runs in a Pyodide Web Worker inside this tab.
export type TwinMode = "server" | "browser";

export type BootStatus = { phase: "loading" | "ready" | "error"; detail: string };

type Reply = { status: number; data: unknown };
type Pending = { resolve: (v: unknown) => void; reject: (e: Error) => void };

const PROBE_TIMEOUT_MS = 2500;

let modePromise: Promise<TwinMode> | null = null;

export function twinMode(): Promise<TwinMode> {
  modePromise ??= (async () => {
    try {
      const res = await fetch("/api/health", { cache: "no-store", signal: AbortSignal.timeout(PROBE_TIMEOUT_MS) });
      if (res.ok && (await res.json())?.ok === true) return "server";
    } catch {}
    return "browser";
  })();
  return modePromise;
}

class BrowserTwin {
  private worker: Worker;
  private nextId = 1;
  private pending = new Map<number, Pending>();
  private stateListeners = new Set<(s: TwinState) => void>();
  private statusListeners = new Set<(s: BootStatus) => void>();
  status: BootStatus = { phase: "loading", detail: "Starting the in-browser engine" };

  constructor() {
    this.worker = new Worker("/twin/worker.js", { type: "module" });
    this.worker.onmessage = (e: MessageEvent) => {
      const msg = e.data;
      if (msg.type === "reply") {
        const p = this.pending.get(msg.id);
        if (!p) return;
        this.pending.delete(msg.id);
        const r = JSON.parse(msg.payload) as Reply;
        if (r.status >= 400) {
          const detail = (r.data as { detail?: unknown })?.detail;
          p.reject(new Error(typeof detail === "string" ? detail : `Request failed (${r.status})`));
        } else {
          p.resolve(r.data);
        }
      } else if (msg.type === "state") {
        const s = JSON.parse(msg.payload).data as TwinState;
        this.stateListeners.forEach((fn) => fn(s));
      } else if (msg.type === "status") {
        this.setStatus({ phase: msg.phase, detail: msg.detail });
      }
    };
    this.worker.onerror = (e) => this.setStatus({ phase: "error", detail: e.message || "the engine worker crashed" });
  }

  private setStatus(s: BootStatus) {
    this.status = s;
    if (s.phase === "error") {
      this.pending.forEach((p) => p.reject(new Error(s.detail)));
      this.pending.clear();
    }
    this.statusListeners.forEach((fn) => fn(s));
  }

  call<T>(method: string, path: string, body?: unknown): Promise<T> {
    if (this.status.phase === "error") return Promise.reject(new Error(this.status.detail));
    const id = this.nextId++;
    return new Promise<T>((resolve, reject) => {
      this.pending.set(id, { resolve: resolve as (v: unknown) => void, reject });
      this.worker.postMessage({ id, method, path, body: body === undefined ? null : JSON.stringify(body) });
    });
  }

  onState(fn: (s: TwinState) => void) {
    this.stateListeners.add(fn);
    return () => void this.stateListeners.delete(fn);
  }

  onStatus(fn: (s: BootStatus) => void) {
    this.statusListeners.add(fn);
    fn(this.status);
    return () => void this.statusListeners.delete(fn);
  }
}

let browserTwin: BrowserTwin | null = null;

export function getBrowserTwin(): BrowserTwin {
  browserTwin ??= new BrowserTwin();
  return browserTwin;
}
