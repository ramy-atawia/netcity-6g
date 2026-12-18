"use client";

import { type Ref, useEffect, useImperativeHandle, useMemo, useRef } from "react";
import type { Alert, Cell, CellTypeKey, Heatmap, Overlay, Recommendation, Tool, TwinState, WorldInfo } from "@/lib/types";
import { drawGround, shade } from "./ground";
import { type Camera, CELL_COLORS, depth, fitCamera, nightFactor, project, unproject } from "./iso";
import { drawMinimap, minimapCamera } from "./minimap";
import { drawBubble, drawPerson, drawSignalPole, drawVehicle, type HitRect, signalColor } from "./sprites";

export type Selection = { kind: "cell"; id: number } | { kind: "ue"; id: string } | null;

export interface CanvasControls {
  zoomBy: (factor: number) => void;
  fit: () => void;
  focus: (x: number, y: number, zoom?: number) => void;
}

interface Props {
  world: WorldInfo;
  state: TwinState | null;
  heatmap: Heatmap | null;
  overlay: Overlay;
  tool: Tool;
  selection: Selection;
  follow: string | null;
  showLinks: boolean;
  onSelect: (s: Selection) => void;
  onPlace: (type: CellTypeKey, x: number, y: number) => void;
  onBulldoze: (cell: Cell) => void;
  onHover?: (pt: { x: number; y: number } | null) => void;
  onAlertClick: (a: Alert) => void;
  onRecClick: (r: Recommendation) => void;
  ref?: Ref<CanvasControls>;
}

interface Motion {
  fx: number;
  fy: number;
  tx: number;
  ty: number;
}

const BUILDING_COLORS = {
  residential: { top: "#c8553d", left: "#e9d3b0", right: "#cdb48c" },
  commercial: { top: "#8fa6b3", left: "#d3dde4", right: "#aebfcb" },
  tower: { top: "#4f6f8c", left: "#86acd0", right: "#5f88ad" },
  industrial: { top: "#7c7c7c", left: "#b8a88f", right: "#98876f" },
} as const;

const PACKET_UES = 60;
const MAX_ZOOM = 7;
const MIN_ZOOM = 0.25;

function statusHalo(active: boolean, connected: boolean, sat: number): string | null {
  if (!active) return null;
  if (!connected || sat < 0.5) return "rgba(239,68,68,0.6)";
  if (sat < 0.95) return "rgba(245,158,11,0.55)";
  return "rgba(34,197,94,0.5)";
}

interface Pole {
  x: number;
  y: number;
  idx: number[];
}

interface StopBar {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
  idx: number;
}

export function CityCanvas({ ref, ...props }: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const miniRef = useRef<HTMLCanvasElement>(null);
  const propsRef = useRef(props);
  const camRef = useRef<Camera | null>(null);
  const sizeRef = useRef({ w: 1, h: 1 });
  const hoverRef = useRef<{ px: number; py: number } | null>(null);
  const lastHoverSent = useRef(0);
  const motionRef = useRef<Map<string, Motion>>(new Map());
  const motionStart = useRef(0);
  const motionDur = useRef(500);
  const lastStateT = useRef(-1);
  const lastArrival = useRef(0);
  const packetIds = useRef<Set<string>>(new Set());
  const hitRects = useRef<HitRect[]>([]);
  const groundCache = useRef<{ key: string; canvas: HTMLCanvasElement } | null>(null);

  const signalGeo = useMemo(() => {
    const poles = new Map<string, Pole>();
    const bars: StopBar[] = [];
    const junctions = props.world.world.junctions;
    props.world.signals?.forEach((s, idx) => {
      const len = Math.hypot(s.dx, s.dy) || 1;
      const ux = s.dx / len, uy = s.dy / len;
      const rx = uy, ry = -ux;
      bars.push({ x0: s.x - rx * 1.5, y0: s.y - ry * 1.5, x1: s.x + rx * 1.5, y1: s.y + ry * 1.5, idx });
      let best = junctions[0], bd = Infinity;
      for (const j of junctions) {
        const d = Math.hypot(j[0] - s.x, j[1] - s.y);
        if (d < bd) {
          bd = d;
          best = j;
        }
      }
      if (!best || bd > 30) return;
      const along = (s.x - best[0]) * ux + (s.y - best[1]) * uy;
      const key = `${s.tls}|${Math.round(Math.atan2(uy, ux) * 2)}`;
      const pole = poles.get(key) ?? {
        x: best[0] + ux * along + rx * 10.5,
        y: best[1] + uy * along + ry * 10.5,
        idx: [],
      };
      pole.idx.push(idx);
      poles.set(key, pole);
    });
    return { poles: [...poles.values()], bars };
  }, [props.world]);
  const signalGeoRef = useRef(signalGeo);

  useEffect(() => {
    propsRef.current = props;
    signalGeoRef.current = signalGeo;
  });

  const controls = useMemo<CanvasControls>(() => {
    const H = props.world.world.height;
    const clampZoom = (z: number) => Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, z));
    return {
      zoomBy: (factor) => {
        const cam = camRef.current;
        if (!cam) return;
        const { w, h } = sizeRef.current;
        const zoom = clampZoom(cam.zoom * factor);
        const k = zoom / cam.zoom;
        camRef.current = { zoom, x: w / 2 - (w / 2 - cam.x) * k, y: h / 2 - (h / 2 - cam.y) * k };
      },
      fit: () => {
        const { w, h } = sizeRef.current;
        camRef.current = fitCamera(w, h, props.world.world.width, H);
      },
      focus: (x, y, zoom) => {
        const cam = camRef.current;
        if (!cam) return;
        const { w, h } = sizeRef.current;
        const z = clampZoom(zoom ?? cam.zoom);
        const base = project({ x: 0, y: 0, zoom: z }, H, x, y, 0);
        camRef.current = { zoom: z, x: w / 2 - base[0], y: h / 2 - base[1] };
      },
    };
  }, [props.world]);
  const controlsRef = useRef(controls);
  useEffect(() => {
    controlsRef.current = controls;
  }, [controls]);
  useImperativeHandle(ref, () => controls, [controls]);

  useEffect(() => {
    const s = props.state;
    if (!s || s.t === lastStateT.current) return;
    const now = performance.now();
    if (lastArrival.current) {
      const gap = now - lastArrival.current;
      motionDur.current = Math.max(120, Math.min(1200, motionDur.current * 0.7 + gap * 0.3));
    }
    lastArrival.current = now;
    const f = Math.min(1, (now - motionStart.current) / motionDur.current);
    const next = new Map<string, Motion>();
    const old = motionRef.current;
    const jump = s.t - lastStateT.current > 5 || lastStateT.current < 0;
    const u = s.ues;
    const ranked: [number, number][] = [];
    for (let i = 0; i < u.id.length; i++) {
      const id = u.id[i];
      const tx = u.x[i], ty = u.y[i];
      const m = old.get(id);
      if (m && !jump) {
        next.set(id, { fx: m.fx + (m.tx - m.fx) * f, fy: m.fy + (m.ty - m.fy) * f, tx, ty });
      } else {
        next.set(id, { fx: tx, fy: ty, tx, ty });
      }
      if (u.a[i] >= 0 && u.c[i] >= 0 && u.t[i] > 0) ranked.push([u.t[i], i]);
    }
    ranked.sort((a, b) => b[0] - a[0]);
    packetIds.current = new Set(ranked.slice(0, PACKET_UES).map(([, i]) => u.id[i]));
    motionRef.current = next;
    motionStart.current = now;
    lastStateT.current = s.t;
  }, [props.state]);

  useEffect(() => {
    const canvas = canvasRef.current!;
    const mini = miniRef.current!;
    const container = containerRef.current!;
    const ctx = canvas.getContext("2d")!;
    const mctx = mini.getContext("2d")!;
    let raf = 0;
    let dpr = 1;
    let lastMini = 0;

    const resize = () => {
      dpr = window.devicePixelRatio || 1;
      const { width, height } = container.getBoundingClientRect();
      sizeRef.current = { w: width, h: height };
      canvas.width = Math.max(1, Math.floor(width * dpr));
      canvas.height = Math.max(1, Math.floor(height * dpr));
      canvas.style.width = `${width}px`;
      canvas.style.height = `${height}px`;
      const mw = mini.clientWidth, mh = mini.clientHeight;
      mini.width = Math.max(1, Math.floor(mw * dpr));
      mini.height = Math.max(1, Math.floor(mh * dpr));
      const w = propsRef.current.world.world;
      if (!camRef.current && width > 0) {
        const fit = fitCamera(width, height, w.width, w.height);
        const zoom = Math.min(MAX_ZOOM, fit.zoom * (width < 640 ? 2.2 : 1.8));
        const base = project({ x: 0, y: 0, zoom }, w.height, 470, 480, 0);
        camRef.current = { zoom, x: width / 2 - base[0], y: height / 2 - base[1] };
      }
      groundCache.current = null;
    };
    resize();
    const ro = new ResizeObserver(resize);
    ro.observe(container);

    const ground = (cam: Camera, night: number) => {
      const { world, heatmap, overlay } = propsRef.current;
      const key = `${cam.x.toFixed(1)}|${cam.y.toFixed(1)}|${cam.zoom.toFixed(4)}|${heatmap?.version}|${overlay}|${night.toFixed(2)}|${canvas.width}|${canvas.height}`;
      if (groundCache.current?.key === key) return groundCache.current.canvas;
      const off = groundCache.current?.canvas ?? document.createElement("canvas");
      off.width = canvas.width;
      off.height = canvas.height;
      const g = off.getContext("2d")!;
      g.setTransform(dpr, 0, 0, dpr, 0, 0);
      g.clearRect(0, 0, off.width, off.height);
      drawGround(g, cam, world, heatmap, overlay, night);
      if (night > 0) {
        g.globalCompositeOperation = "source-atop";
        g.fillStyle = `rgba(8, 14, 40, ${0.35 * night})`;
        g.fillRect(0, 0, off.width, off.height);
        g.globalCompositeOperation = "source-over";
      }
      groundCache.current = { key, canvas: off };
      return off;
    };

    const frame = () => {
      raf = requestAnimationFrame(frame);
      const now = performance.now();
      const { world, state, tool, selection, showLinks, follow } = propsRef.current;
      const W = world.world.width, H = world.world.height;
      const f = Math.min(1, (now - motionStart.current) / motionDur.current);
      const motion = motionRef.current;
      const pos = (id: string, i: number, u: TwinState["ues"]) => {
        const m = motion.get(id);
        return m ? [m.fx + (m.tx - m.fx) * f, m.fy + (m.ty - m.fy) * f] : [u.x[i], u.y[i]];
      };

      if (follow && state && camRef.current) {
        const i = state.ues.id.indexOf(follow);
        if (i >= 0) {
          const [fx, fy] = pos(follow, i, state.ues);
          const cam = camRef.current;
          const targetZoom = Math.max(cam.zoom, 3);
          const zoom = cam.zoom + (targetZoom - cam.zoom) * 0.08;
          const base = project({ x: 0, y: 0, zoom }, H, fx, fy, 0);
          const tx = sizeRef.current.w / 2 - base[0], ty = sizeRef.current.h / 2 - base[1];
          camRef.current = { zoom, x: cam.x + (tx - cam.x) * 0.18, y: cam.y + (ty - cam.y) * 0.18 };
        }
      }
      const cam = camRef.current;
      if (!cam) return;
      const hour = state?.hour ?? 12;
      const night = nightFactor(hour);
      const P = (x: number, y: number, z = 0) => project(cam, H, x, y, z);
      const sw = sizeRef.current.w, sh = sizeRef.current.h;
      const onScreen = (sx: number, sy: number, m = 60) => sx > -m && sy > -m && sx < sw + m && sy < sh + m;

      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(ground(cam, night), 0, 0);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      const cellsById = new Map<number, Cell>();
      state?.cells.forEach((c) => cellsById.set(c.id, c));
      const sig = state?.signals ?? "";
      const geo = signalGeoRef.current;

      if (sig && cam.zoom > 0.9) {
        ctx.lineWidth = Math.max(1, 0.9 * cam.zoom);
        for (const b of geo.bars) {
          const a = P(b.x0, b.y0), c = P(b.x1, b.y1);
          if (!onScreen(a[0], a[1])) continue;
          ctx.strokeStyle = signalColor(sig[b.idx]);
          ctx.beginPath();
          ctx.moveTo(a[0], a[1]);
          ctx.lineTo(c[0], c[1]);
          ctx.stroke();
        }
      }

      type Item = { d: number; draw: () => void };
      const items: Item[] = [];

      for (const b of world.world.buildings) {
        items.push({
          d: depth(H, (b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2),
          draw: () => {
            const col = BUILDING_COLORS[b.kind];
            const top = [P(b.x0, b.y0, b.h), P(b.x1, b.y0, b.h), P(b.x1, b.y1, b.h), P(b.x0, b.y1, b.h)];
            const base = [P(b.x0, b.y0), P(b.x1, b.y0), P(b.x1, b.y1), P(b.x0, b.y1)];
            if (!onScreen(base[1][0], base[1][1], 200) && !onScreen(top[3][0], top[3][1], 200)) return;
            const poly = (pts: [number, number][], fill: string) => {
              ctx.beginPath();
              ctx.moveTo(pts[0][0], pts[0][1]);
              for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
              ctx.closePath();
              ctx.fillStyle = fill;
              ctx.fill();
            };
            poly([base[1], base[2], top[2], top[1]], shade(col.right, night));
            poly([base[0], base[1], top[1], top[0]], shade(col.left, night));
            poly(top, shade(col.top, night));
            if (b.kind === "tower" || b.kind === "commercial") {
              const floors = Math.floor(b.h / 4.5);
              ctx.lineWidth = Math.max(0.5, 0.6 * cam.zoom);
              ctx.strokeStyle = night > 0.3 ? `rgba(255, 214, 120, ${0.25 + 0.5 * night})` : "rgba(255,255,255,0.25)";
              for (let k = 1; k < floors; k++) {
                const z = k * 4.5;
                const a = P(b.x0, b.y0, z), c = P(b.x1, b.y0, z), e = P(b.x1, b.y1, z);
                ctx.beginPath();
                ctx.moveTo(a[0], a[1]);
                ctx.lineTo(c[0], c[1]);
                ctx.lineTo(e[0], e[1]);
                ctx.stroke();
              }
            } else if (night > 0.4) {
              const [wx, wy] = P((b.x0 + b.x1) / 2, b.y0, b.h * 0.5);
              ctx.fillStyle = `rgba(255, 210, 110, ${0.6 * night})`;
              ctx.fillRect(wx - 1.5 * cam.zoom, wy - 1.5 * cam.zoom, 3 * cam.zoom, 3 * cam.zoom);
            }
          },
        });
      }

      if (sig && cam.zoom > 1.1) {
        for (const p of geo.poles) {
          let ch = "r";
          for (const i of p.idx) {
            const c = sig[i];
            if (c === "G" || c === "g") {
              ch = "G";
              break;
            }
            if (c === "y" || c === "Y") ch = "y";
          }
          items.push({ d: depth(H, p.x, p.y), draw: () => drawSignalPole(ctx, P, p.x, p.y, ch, cam.zoom) });
        }
      }

      const packets: { x: number; y: number; cell: Cell; thr: number; sel: boolean }[] = [];
      if (state) {
        const u = state.ues;
        const selCell = selection?.kind === "cell" ? selection.id : null;
        const selUe = selection?.kind === "ue" ? selection.id : follow;
        for (let i = 0; i < u.id.length; i++) {
          const id = u.id[i];
          const [x, y] = pos(id, i, u);
          const [sx, sy] = P(x, y);
          if (!onScreen(sx, sy)) continue;
          const active = u.a[i] >= 0;
          const connected = u.c[i] >= 0;
          const sat = u.d[i] > 0 ? u.t[i] / u.d[i] : 1;
          const kind = u.k[i];
          const isSel = id === selUe;
          if (active && connected && (showLinks || u.c[i] === selCell || isSel || packetIds.current.has(id))) {
            const cell = cellsById.get(u.c[i]);
            if (cell) packets.push({ x, y, cell, thr: u.t[i], sel: isSel || u.c[i] === selCell });
          }
          const halo = statusHalo(active, connected, sat);
          items.push({
            d: depth(H, x, y),
            draw: () => {
              if (kind === 0) {
                drawVehicle(ctx, P, {
                  type: world.vehicleTypes?.[u.v?.[i] ?? 0] ?? "car",
                  id,
                  x,
                  y,
                  heading: u.h[i],
                  zoom: cam.zoom,
                  night,
                  now,
                  halo,
                  highlight: isSel,
                });
              } else if (kind === 1) {
                const m = motion.get(id);
                drawPerson(ctx, P, {
                  persona: world.personas?.[u.v?.[i] ?? 0] ?? "commuter",
                  id,
                  x,
                  y,
                  moving: !!m && Math.hypot(m.tx - m.fx, m.ty - m.fy) > 0.3,
                  zoom: cam.zoom,
                  night,
                  now,
                  halo,
                  highlight: isSel,
                });
              } else {
                const [px, py] = P(x, y, 0.5);
                const s = Math.max(1.6, 1.4 * cam.zoom);
                ctx.fillStyle = kind === 2 ? "#a78bfa" : "#f472b6";
                ctx.fillRect(px - s / 2, py - s / 2, s, s);
              }
              if (isSel) {
                const [px, py] = P(x, y, 2);
                const r = 9 + Math.sin(now / 200) * 2;
                ctx.strokeStyle = "#fff";
                ctx.lineWidth = 2;
                ctx.beginPath();
                ctx.arc(px, py, r, 0, Math.PI * 2);
                ctx.stroke();
              }
            },
          });
        }

        for (const c of state.cells) {
          items.push({ d: depth(H, c.x, c.y) + 0.5, draw: () => drawCell(c, c.id === selCell) });
        }
      }

      const drawRadius = (x: number, y: number, r: number, stroke: string, fill?: string, dash?: number[]) => {
        ctx.beginPath();
        for (let k = 0; k <= 48; k++) {
          const a = (k / 48) * Math.PI * 2;
          const [px, py] = P(x + Math.cos(a) * r, y + Math.sin(a) * r);
          if (k === 0) ctx.moveTo(px, py);
          else ctx.lineTo(px, py);
        }
        if (fill) {
          ctx.fillStyle = fill;
          ctx.fill();
        }
        ctx.strokeStyle = stroke;
        ctx.lineWidth = 1.2;
        if (dash) ctx.setLineDash(dash);
        ctx.stroke();
        ctx.setLineDash([]);
      };

      const drawCell = (c: Cell, selected: boolean) => {
        const color = c.buildLeft > 0 ? "#f59e0b" : c.failed ? "#ef4444" : c.sleeping ? "#64748b" : CELL_COLORS[c.type];
        const base = P(c.x, c.y);
        const top = P(c.x, c.y, c.height);
        if (selected) drawRadius(c.x, c.y, world.cellTypes[c.type].radius, color, `${CELL_COLORS[c.type]}1a`);
        if (c.ues > 0 && !c.sleeping && !c.failed) {
          const pulse = (now / 1000 + c.id * 0.37) % 1.6;
          const rr = 8 + pulse * 22 * (0.4 + c.util);
          ctx.strokeStyle = `${color}${Math.round((1 - pulse / 1.6) * 160).toString(16).padStart(2, "0")}`;
          ctx.lineWidth = 1.5;
          ctx.beginPath();
          ctx.ellipse(base[0], base[1], rr * cam.zoom * 1.2, rr * cam.zoom * 0.7, 0, 0, Math.PI * 2);
          ctx.stroke();
        }
        ctx.strokeStyle = "rgba(30,41,59,0.9)";
        ctx.lineWidth = Math.max(1.5, 1.6 * cam.zoom);
        ctx.beginPath();
        ctx.moveTo(base[0], base[1]);
        ctx.lineTo(top[0], top[1]);
        ctx.stroke();
        const size = (c.type === "macro" ? 7 : c.type === "small" ? 5.5 : 4.5) * Math.max(0.8, Math.min(1.6, cam.zoom * 1.3));
        ctx.save();
        ctx.translate(top[0], top[1]);
        ctx.shadowColor = color;
        ctx.shadowBlur = c.sleeping || c.failed ? 0 : 12;
        ctx.fillStyle = color;
        ctx.beginPath();
        if (c.type === "macro") {
          ctx.moveTo(0, -size);
          ctx.lineTo(size * 0.9, size * 0.6);
          ctx.lineTo(-size * 0.9, size * 0.6);
        } else if (c.type === "small") {
          ctx.rect(-size * 0.7, -size * 0.7, size * 1.4, size * 1.4);
        } else {
          ctx.moveTo(0, -size);
          ctx.lineTo(size, 0);
          ctx.lineTo(0, size);
          ctx.lineTo(-size, 0);
        }
        ctx.closePath();
        ctx.fill();
        ctx.shadowBlur = 0;
        ctx.lineWidth = selected ? 2.5 : 1.2;
        ctx.strokeStyle = selected ? "#ffffff" : "rgba(15,23,42,0.8)";
        ctx.stroke();
        if (!c.sleeping && !c.failed) {
          const bw = 16, bh = 3;
          ctx.fillStyle = "rgba(15,23,42,0.75)";
          ctx.fillRect(-bw / 2, -size - 8, bw, bh);
          ctx.fillStyle = c.util > 0.9 ? "#ef4444" : c.util > 0.7 ? "#f59e0b" : "#22c55e";
          ctx.fillRect(-bw / 2, -size - 8, bw * Math.min(1, c.util), bh);
        }
        ctx.font = "600 10px var(--font-geist-sans), system-ui";
        ctx.textAlign = "center";
        if (c.sleeping) {
          ctx.fillStyle = "#e2e8f0";
          ctx.fillText("z z", size + 6, -size);
        }
        if (selected || cam.zoom > 1.1) {
          ctx.fillStyle = "rgba(15,23,42,0.75)";
          const tw = ctx.measureText(c.name).width + 8;
          ctx.fillRect(-tw / 2, size + 4, tw, 14);
          ctx.fillStyle = "#f8fafc";
          ctx.fillText(c.name, 0, size + 14);
        }
        ctx.restore();
      };

      items.sort((a, b) => a.d - b.d);
      for (const it of items) it.draw();

      // radio links with downlink packets; packet speed and density follow the user's throughput
      for (const p of packets) {
        const a = P(p.cell.x, p.cell.y, p.cell.height), b = P(p.x, p.y, 2);
        const col = CELL_COLORS[p.cell.type];
        ctx.strokeStyle = col + (p.sel ? "dd" : showLinks ? "55" : "33");
        ctx.lineWidth = p.sel ? 1.6 : 0.8;
        ctx.beginPath();
        ctx.moveTo(a[0], a[1]);
        ctx.lineTo(b[0], b[1]);
        ctx.stroke();
        const rate = 0.35 + Math.log10(1 + p.thr) * 0.45;
        const n = p.thr > 200 ? 3 : p.thr > 20 ? 2 : 1;
        const seed = (p.x * 13.7 + p.y * 7.3) % 1;
        ctx.fillStyle = p.sel ? "#ffffff" : col;
        for (let k = 0; k < n; k++) {
          const t = ((now / 1000) * rate + seed + k / n) % 1;
          const px = a[0] + (b[0] - a[0]) * t, py = a[1] + (b[1] - a[1]) * t;
          ctx.beginPath();
          ctx.arc(px, py, p.sel ? 2.4 : 1.7, 0, Math.PI * 2);
          ctx.fill();
        }
      }

      // AI recommendation ghosts and alert bubbles (screen-space, always on top)
      const hits: HitRect[] = [];
      const compact = cam.zoom < 0.7;
      for (const r of state?.advisor?.open ?? []) {
        if (r.x == null || r.y == null || r.status !== "open") continue;
        const pulse = 0.5 + 0.5 * Math.sin(now / 350 + r.id);
        if (r.action.type === "add_cell" && r.action.cellType) {
          const ct = world.cellTypes[r.action.cellType];
          drawRadius(r.x, r.y, ct.radius, `rgba(167,139,250,${0.5 + 0.4 * pulse})`, "rgba(167,139,250,0.08)", [5, 4]);
          const mast = r.action.cellType === "macro" ? 28 : r.action.cellType === "small" ? 8 : 6;
          const b = P(r.x, r.y), t = P(r.x, r.y, mast);
          ctx.strokeStyle = `rgba(196,181,253,${0.6 + 0.3 * pulse})`;
          ctx.lineWidth = 2;
          ctx.setLineDash([3, 3]);
          ctx.beginPath();
          ctx.moveTo(b[0], b[1]);
          ctx.lineTo(t[0], t[1]);
          ctx.stroke();
          ctx.setLineDash([]);
        } else {
          drawRadius(r.x, r.y, 26 + pulse * 6, `rgba(167,139,250,${0.5 + 0.4 * pulse})`, undefined, [4, 3]);
        }
        const [ax, ay] = P(r.x, r.y, r.action.type === "add_cell" ? 32 : 40);
        if (!onScreen(ax, ay)) continue;
        const gain = r.impact.servedMbps ? `AI: +${Math.round(r.impact.servedMbps)} Mbps` : "AI suggestion";
        const rect = drawBubble(ctx, ax, ay, gain, "rgba(124,58,237,0.92)", "AI", compact);
        hits.push({ ...rect, kind: "rec", id: r.id });
      }
      const rank = { critical: 0, warning: 1, info: 2 } as const;
      const shown = [...(state?.alerts ?? [])].sort((a, b) => rank[a.severity] - rank[b.severity]).slice(0, 6);
      for (const a of shown) {
        const bob = Math.sin(now / 300 + a.id) * 2;
        const [ax, ay] = P(a.x, a.y, 48);
        if (!onScreen(ax, ay)) continue;
        const fill = a.severity === "critical" ? "rgba(220,38,38,0.94)" : a.severity === "warning" ? "rgba(217,119,6,0.94)" : "rgba(2,132,199,0.94)";
        const rect = drawBubble(ctx, ax, ay + bob, a.title, fill, "!", compact);
        hits.push({ ...rect, kind: "alert", id: a.id });
      }
      hitRects.current = hits;

      const hover = hoverRef.current;
      if (hover && (tool === "macro" || tool === "small" || tool === "subthz")) {
        const [wx, wy] = unproject(cam, H, hover.px, hover.py);
        if (wx >= 0 && wy >= 0 && wx <= W && wy <= H) {
          const ct = world.cellTypes[tool];
          drawRadius(wx, wy, ct.radius, `${CELL_COLORS[tool]}cc`, `${CELL_COLORS[tool]}22`);
          const b = P(wx, wy), t = P(wx, wy, tool === "macro" ? 28 : tool === "small" ? 8 : 6);
          ctx.strokeStyle = CELL_COLORS[tool];
          ctx.lineWidth = 2;
          ctx.setLineDash([3, 3]);
          ctx.beginPath();
          ctx.moveTo(b[0], b[1]);
          ctx.lineTo(t[0], t[1]);
          ctx.stroke();
          ctx.setLineDash([]);
        }
      }

      if (now - lastMini > 200 && mini.clientWidth > 0) {
        lastMini = now;
        mctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        drawMinimap(mctx, mini.clientWidth, mini.clientHeight, world, state, cam, sw, sh);
      }
    };
    raf = requestAnimationFrame(frame);
    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
    };
  }, []);

  useEffect(() => {
    const canvas = canvasRef.current!;
    const mini = miniRef.current!;
    let drag: { x: number; y: number; cx: number; cy: number; moved: boolean; button: number } | null = null;
    const pinch = new Map<number, { x: number; y: number }>();
    let pinchDist = 0;

    const local = (e: PointerEvent | WheelEvent) => {
      const r = canvas.getBoundingClientRect();
      return { px: e.clientX - r.left, py: e.clientY - r.top };
    };

    const pickCell = (px: number, py: number): Cell | null => {
      const { state, world } = propsRef.current;
      const cam = camRef.current!;
      let best: Cell | null = null;
      let bd = 16;
      for (const c of state?.cells ?? []) {
        for (const z of [c.height, 0]) {
          const [sx, sy] = project(cam, world.world.height, c.x, c.y, z);
          const d = Math.hypot(sx - px, sy - py);
          if (d < bd) {
            bd = d;
            best = c;
          }
        }
      }
      return best;
    };

    const pickUe = (px: number, py: number): string | null => {
      const { state, world } = propsRef.current;
      const cam = camRef.current!;
      if (!state) return null;
      let best: string | null = null;
      let bd = Math.max(10, 4 * cam.zoom);
      const u = state.ues;
      for (let i = 0; i < u.id.length; i++) {
        const m = motionRef.current.get(u.id[i]);
        const x = m ? m.tx : u.x[i], y = m ? m.ty : u.y[i];
        const [sx, sy] = project(cam, world.world.height, x, y, 1.5);
        const d = Math.hypot(sx - px, sy - py);
        if (d < bd) {
          bd = d;
          best = u.id[i];
        }
      }
      return best;
    };

    const zoomAt = (px: number, py: number, factor: number) => {
      const cam = camRef.current!;
      const zoom = Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, cam.zoom * factor));
      const k = zoom / cam.zoom;
      camRef.current = { zoom, x: px - (px - cam.x) * k, y: py - (py - cam.y) * k };
    };

    const down = (e: PointerEvent) => {
      const { px, py } = local(e);
      pinch.set(e.pointerId, { x: px, y: py });
      if (pinch.size === 2) {
        const [a, b] = [...pinch.values()];
        pinchDist = Math.hypot(a.x - b.x, a.y - b.y);
        drag = null;
        return;
      }
      const cam = camRef.current!;
      drag = { x: px, y: py, cx: cam.x, cy: cam.y, moved: false, button: e.button };
      canvas.setPointerCapture(e.pointerId);
    };
    const move = (e: PointerEvent) => {
      const { px, py } = local(e);
      hoverRef.current = { px, py };
      const pr = propsRef.current;
      if (pr.onHover && (pr.tool === "macro" || pr.tool === "small" || pr.tool === "subthz")) {
        const nowMs = performance.now();
        if (nowMs - lastHoverSent.current > 150) {
          lastHoverSent.current = nowMs;
          const [wx, wy] = unproject(camRef.current!, pr.world.world.height, px, py);
          pr.onHover({ x: wx, y: wy });
        }
      }
      if (pinch.has(e.pointerId)) pinch.set(e.pointerId, { x: px, y: py });
      if (pinch.size === 2) {
        const [a, b] = [...pinch.values()];
        const d = Math.hypot(a.x - b.x, a.y - b.y);
        if (pinchDist > 0) zoomAt((a.x + b.x) / 2, (a.y + b.y) / 2, d / pinchDist);
        pinchDist = d;
        return;
      }
      if (!drag) return;
      const dx = px - drag.x, dy = py - drag.y;
      if (Math.hypot(dx, dy) > 4) drag.moved = true;
      if (drag.moved) camRef.current = { ...camRef.current!, x: drag.cx + dx, y: drag.cy + dy };
    };
    const up = (e: PointerEvent) => {
      pinch.delete(e.pointerId);
      const d = drag;
      drag = null;
      if (!d || d.moved || d.button !== 0) return;
      const { px, py } = local(e);
      const p = propsRef.current;
      for (const h of hitRects.current) {
        if (px >= h.x && px <= h.x + h.w && py >= h.y && py <= h.y + h.h) {
          if (h.kind === "alert") {
            const a = p.state?.alerts.find((x) => x.id === h.id);
            if (a) return p.onAlertClick(a);
          } else {
            const r = p.state?.advisor.open.find((x) => x.id === h.id);
            if (r) return p.onRecClick(r);
          }
        }
      }
      const cam = camRef.current!;
      if (p.tool === "select") {
        const c = pickCell(px, py);
        if (c) return p.onSelect({ kind: "cell", id: c.id });
        const u = pickUe(px, py);
        p.onSelect(u ? { kind: "ue", id: u } : null);
      } else if (p.tool === "bulldoze") {
        const c = pickCell(px, py);
        if (c) p.onBulldoze(c);
      } else {
        const [wx, wy] = unproject(cam, p.world.world.height, px, py);
        p.onPlace(p.tool, wx, wy);
      }
    };
    const leave = () => {
      hoverRef.current = null;
      propsRef.current.onHover?.(null);
    };
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      const { px, py } = local(e);
      zoomAt(px, py, Math.exp(-e.deltaY * 0.0015));
    };
    const ctxMenu = (e: Event) => e.preventDefault();

    const keys = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (t?.closest?.("input, textarea, select, [role=slider], [contenteditable=true]")) return;
      const cam = camRef.current;
      if (!cam) return;
      const step = 80;
      const moves: Record<string, [number, number]> = {
        ArrowLeft: [step, 0],
        a: [step, 0],
        ArrowRight: [-step, 0],
        d: [-step, 0],
        ArrowUp: [0, step],
        w: [0, step],
        ArrowDown: [0, -step],
        s: [0, -step],
      };
      const mv = moves[e.key];
      if (mv) {
        e.preventDefault();
        camRef.current = { ...cam, x: cam.x + mv[0], y: cam.y + mv[1] };
      } else if (e.key === "+" || e.key === "=") {
        zoomAt(sizeRef.current.w / 2, sizeRef.current.h / 2, 1.25);
      } else if (e.key === "-" || e.key === "_") {
        zoomAt(sizeRef.current.w / 2, sizeRef.current.h / 2, 0.8);
      }
    };

    const miniJump = (e: PointerEvent) => {
      if (e.type === "pointermove" && e.buttons !== 1) return;
      const r = mini.getBoundingClientRect();
      const { world } = propsRef.current;
      const mcam = minimapCamera(r.width, r.height, world);
      const [wx, wy] = unproject(mcam, world.world.height, e.clientX - r.left, e.clientY - r.top);
      controlsRef.current.focus(
        Math.min(world.world.width, Math.max(0, wx)),
        Math.min(world.world.height, Math.max(0, wy)),
      );
    };

    canvas.addEventListener("pointerdown", down);
    canvas.addEventListener("pointermove", move);
    canvas.addEventListener("pointerup", up);
    canvas.addEventListener("pointercancel", up);
    canvas.addEventListener("pointerleave", leave);
    canvas.addEventListener("wheel", wheel, { passive: false });
    canvas.addEventListener("contextmenu", ctxMenu);
    mini.addEventListener("pointerdown", miniJump);
    mini.addEventListener("pointermove", miniJump);
    window.addEventListener("keydown", keys);
    return () => {
      canvas.removeEventListener("pointerdown", down);
      canvas.removeEventListener("pointermove", move);
      canvas.removeEventListener("pointerup", up);
      canvas.removeEventListener("pointercancel", up);
      canvas.removeEventListener("pointerleave", leave);
      canvas.removeEventListener("wheel", wheel);
      canvas.removeEventListener("contextmenu", ctxMenu);
      mini.removeEventListener("pointerdown", miniJump);
      mini.removeEventListener("pointermove", miniJump);
      window.removeEventListener("keydown", keys);
    };
  }, []);

  const cursor =
    props.tool === "select" ? "cursor-grab" : props.tool === "bulldoze" ? "cursor-not-allowed" : "cursor-crosshair";

  return (
    <div ref={containerRef} className="absolute inset-0 overflow-hidden">
      <canvas ref={canvasRef} className={`block touch-none ${cursor}`} data-testid="city-canvas" />
      <canvas
        ref={miniRef}
        aria-label="Minimap: click to jump"
        data-testid="minimap"
        className="absolute right-3 bottom-3 hidden h-[120px] w-[180px] cursor-pointer rounded-lg border border-white/10 bg-slate-950/80 shadow-xl backdrop-blur sm:block"
      />
    </div>
  );
}
