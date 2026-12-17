"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { Heatmap, HistoryPoint, TwinState, WorldInfo } from "@/lib/types";

const STATE_POLL_MS = 250;
const HISTORY_POLL_MS = 2000;

export function useTwin() {
  const [world, setWorld] = useState<WorldInfo | null>(null);
  const [state, setState] = useState<TwinState | null>(null);
  const [heatmap, setHeatmap] = useState<Heatmap | null>(null);
  const [history, setHistory] = useState<HistoryPoint[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [worldVersion, setWorldVersion] = useState(0);
  const heatVersion = useRef(-1);

  useEffect(() => {
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    const load = async () => {
      try {
        const w = await api.get<WorldInfo>("/api/world");
        if (!cancelled) {
          setWorld(w);
          setError(null);
        }
      } catch (e) {
        if (!cancelled) {
          setError((e as Error).message);
          timer = setTimeout(load, 2000);
        }
      }
    };
    load();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [worldVersion]);

  useEffect(() => {
    if (!world) return;
    let cancelled = false;
    let timer: ReturnType<typeof setTimeout>;
    const poll = async () => {
      try {
        const s = await api.get<TwinState>("/api/state");
        if (cancelled) return;
        setState(s);
        setError(null);
        if (s.topologyVersion !== heatVersion.current) {
          heatVersion.current = s.topologyVersion;
          api.get<Heatmap>("/api/heatmap").then((h) => !cancelled && setHeatmap(h)).catch(() => {});
        }
      } catch (e) {
        if (!cancelled) setError((e as Error).message);
      }
      if (!cancelled) timer = setTimeout(poll, STATE_POLL_MS);
    };
    poll();
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [world]);

  useEffect(() => {
    if (!world) return;
    let cancelled = false;
    const tick = () =>
      api
        .get<HistoryPoint[]>("/api/history")
        .then((h) => !cancelled && setHistory(h))
        .catch(() => {});
    tick();
    const id = setInterval(tick, HISTORY_POLL_MS);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [world]);

  const reloadWorld = useCallback(() => {
    heatVersion.current = -1;
    setState(null);
    setHistory([]);
    setWorldVersion((v) => v + 1);
  }, []);

  return { world, state, heatmap, history, error, reloadWorld };
}
