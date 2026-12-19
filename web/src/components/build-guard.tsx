"use client";

import { useEffect } from "react";
import { NETCITY_BUILD } from "@/lib/build-id";

const STORAGE_KEY = "netcity-build-seen";

/**
 * If this JS bundle is somehow old relative to /api/build, force a navigation
 * to /play with the live stamp and ask Safari to drop its HTTP cache.
 */
export function BuildGuard() {
  useEffect(() => {
    let cancelled = false;
    const run = async () => {
      try {
        const res = await fetch(`/api/build?t=${Date.now()}`, {
          cache: "no-store",
          headers: { pragma: "no-cache", "cache-control": "no-cache" },
        });
        if (!res.ok || cancelled) return;
        const data = (await res.json()) as { build?: string };
        const live = data.build;
        if (!live || live === NETCITY_BUILD) {
          try {
            localStorage.setItem(STORAGE_KEY, NETCITY_BUILD);
          } catch {
            /* ignore */
          }
          return;
        }
        // Server is ahead of this bundle — purge cache and jump to a fresh path.
        await fetch(`/api/build?purge=1&t=${Date.now()}`, { cache: "no-store" }).catch(() => null);
        if (cancelled) return;
        const target = `/play?b=${encodeURIComponent(live)}`;
        if (window.location.pathname + window.location.search !== target) {
          window.location.replace(target);
        }
      } catch {
        /* offline / first paint — ignore */
      }
    };
    void run();
    return () => {
      cancelled = true;
    };
  }, []);

  return null;
}
