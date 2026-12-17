"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { Heatmap, HistoryPoint, TwinState, WorldInfo } from "@/lib/types";

const POLL_MS = 250;
const HISTORY_POLL_MS = 2000;

export type Transport = "stream" | "polling" | "connecting";

export function useTwin() {
  const [world, setWorld] = useState<WorldInfo | null>(null);
  const [state, setState] = useState<TwinState | null>(null);
  const [heatmap, setHeatmap] = useState<Heatmap | null>(null);
  const [history, setHistory] = useState<HistoryPoint[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [transport, setTransport] = useState<Transport>("connecting");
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
    let pollTimer: ReturnType<typeof setTimeout> | undefined;
    let source: EventSource | null = null;
    let gotMessage = false;

    const accept = (s: TwinState) => {
      if (cancelled) return;
      setState(s);
      setError(null);
      if (s.topologyVersion !== heatVersion.current) {
        heatVersion.current = s.topologyVersion;
        api.get<Heatmap>("/api/heatmap").then((h) => !cancelled && setHeatmap(h)).catch(() => {});
      }
    };

    const poll = async () => {
      try {
        accept(await api.get<TwinState>("/api/state"));
      } catch (e) {
        if (!cancelled) setError((e as Error).message);
      }
      if (!cancelled) pollTimer = setTimeout(poll, POLL_MS);
    };

    const startPolling = () => {
      if (cancelled || pollTimer) return;
      source?.close();
      setTransport("polling");
      poll();
    };

    if (typeof EventSource !== "undefined") {
      source = new EventSource("/api/stream");
      source.onmessage = (ev) => {
        gotMessage = true;
        setTransport("stream");
        accept(JSON.parse(ev.data) as TwinState);
      };
      source.onerror = () => {
        if (!gotMessage) startPolling();
      };
      setTimeout(() => {
        if (!gotMessage) startPolling();
      }, 3000);
    } else {
      startPolling();
    }

    return () => {
      cancelled = true;
      source?.close();
      clearTimeout(pollTimer);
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

  return { world, state, heatmap, history, error, transport, reloadWorld };
}
