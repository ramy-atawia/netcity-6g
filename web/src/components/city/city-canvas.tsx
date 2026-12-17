"use client";

import { useEffect, useRef } from "react";
import type { Cell, CellTypeKey, Heatmap, Overlay, Tool, TwinState, WorldInfo } from "@/lib/types";
import {
  BAND_RGB,
  CELL_COLORS,
  type Camera,
  depth,
  fitCamera,
  nightFactor,
  project,
  sinrColor,
  unproject,
} from "./iso";

export type Selection = { kind: "cell"; id: number } | { kind: "ue"; id: string } | null;

interface Props {
  world: WorldInfo;
  state: TwinState | null;
  heatmap: Heatmap | null;
  overlay: Overlay;
  tool: Tool;
  selection: Selection;
  showLinks: boolean;
  onSelect: (s: Selection) => void;
  onPlace: (type: CellTypeKey, x: number, y: number) => void;
  onBulldoze: (cell: Cell) => void;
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

function shade(hex: string, night: number): string {
  const n = parseInt(hex.slice(1), 16);
  const f = 1 - night * 0.55;
  const r = Math.round(((n >> 16) & 255) * f);
  const g = Math.round(((n >> 8) & 255) * f);
  const b = Math.round((n & 255) * (f + night * 0.12));
  return `rgb(${r},${g},${Math.min(255, b)})`;
}

export function CityCanvas(props: Props) {
  const containerRef = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const propsRef = useRef(props);
  const camRef = useRef<Camera | null>(null);
  const hoverRef = useRef<{ px: number; py: number } | null>(null);
  const motionRef = useRef<Map<string, Motion>>(new Map());
  const motionStart = useRef(0);
  const motionDur = useRef(500);
  const lastStateT = useRef(-1);
  const lastArrival = useRef(0);
  const groundCache = useRef<{ key: string; canvas: HTMLCanvasElement } | null>(null);

  useEffect(() => {
    propsRef.current = props;
  });

  // ingest new simulator snapshots into interpolation targets
  useEffect(() => {
    const s = props.state;
    if (!s || s.t === lastStateT.current) return;
    const now = performance.now();
    if (lastArrival.current) {
      const gap = now - lastArrival.current;
      motionDur.current = Math.max(120, Math.min(1200, motionDur.current * 0.7 + gap * 0.3));
    }
    lastArrival.current = now;
    const prevStart = motionStart.current;
    const f = Math.min(1, (now - prevStart) / motionDur.current);
    const next = new Map<string, Motion>();
    const old = motionRef.current;
    const jump = s.t - lastStateT.current > 5 || lastStateT.current < 0;
    for (let i = 0; i < s.ues.id.length; i++) {
      const id = s.ues.id[i];
      const tx = s.ues.x[i];
      const ty = s.ues.y[i];
      const m = old.get(id);
      if (m && !jump) {
        const cx = m.fx + (m.tx - m.fx) * f;
        const cy = m.fy + (m.ty - m.fy) * f;
        next.set(id, { fx: cx, fy: cy, tx, ty });
      } else {
        next.set(id, { fx: tx, fy: ty, tx, ty });
      }
    }
    motionRef.current = next;
    motionStart.current = now;
    lastStateT.current = s.t;
  }, [props.state]);

  useEffect(() => {
    const canvas = canvasRef.current!;
    const container = containerRef.current!;
    const ctx = canvas.getContext("2d")!;
    let raf = 0;
    let dpr = 1;

    const resize = () => {
      dpr = window.devicePixelRatio || 1;
      const { width, height } = container.getBoundingClientRect();
      canvas.width = Math.max(1, Math.floor(width * dpr));
      canvas.height = Math.max(1, Math.floor(height * dpr));
      canvas.style.width = `${width}px`;
      canvas.style.height = `${height}px`;
      const w = propsRef.current.world.world;
      if (!camRef.current) camRef.current = fitCamera(width, height, w.width, w.height);
      groundCache.current = null;
    };
    resize();
    const ro = new ResizeObserver(resize);
    ro.observe(container);

    const drawGround = (cam: Camera, W: number, H: number, night: number) => {
      const { world, heatmap, overlay } = propsRef.current;
      const key = `${cam.x.toFixed(1)}|${cam.y.toFixed(1)}|${cam.zoom.toFixed(4)}|${heatmap?.version}|${overlay}|${night.toFixed(2)}|${canvas.width}|${canvas.height}`;
      if (groundCache.current?.key === key) return groundCache.current.canvas;
      const off = groundCache.current?.canvas ?? document.createElement("canvas");
      off.width = canvas.width;
      off.height = canvas.height;
      const g = off.getContext("2d")!;
      g.setTransform(dpr, 0, 0, dpr, 0, 0);
      g.clearRect(0, 0, off.width, off.height);
      const P = (x: number, y: number, z = 0) => project(cam, H, x, y, z);
      const quad = (x0: number, y0: number, x1: number, y1: number, fill: string) => {
        const a = P(x0, y0), b = P(x1, y0), c = P(x1, y1), d = P(x0, y1);
        g.beginPath();
        g.moveTo(a[0], a[1]);
        g.lineTo(b[0], b[1]);
        g.lineTo(c[0], c[1]);
        g.lineTo(d[0], d[1]);
        g.closePath();
        g.fillStyle = fill;
        g.fill();
      };

      // terrain slab edge
      const pad = 24;
      const e0 = P(-pad, -pad), e1 = P(W + pad, -pad), e2 = P(W + pad, H + pad);
      const drop = 18 * cam.zoom;
      g.fillStyle = shade("#5b4636", night);
      g.beginPath();
      g.moveTo(e0[0], e0[1]);
      g.lineTo(e1[0], e1[1]);
      g.lineTo(e1[0], e1[1] + drop);
      g.lineTo(e0[0], e0[1] + drop);
      g.fill();
      g.fillStyle = shade("#4a3a2d", night);
      g.beginPath();
      g.moveTo(e1[0], e1[1]);
      g.lineTo(e2[0], e2[1]);
      g.lineTo(e2[0], e2[1] + drop);
      g.lineTo(e1[0], e1[1] + drop);
      g.fill();
      quad(-pad, -pad, W + pad, H + pad, shade("#86b25c", night));

      for (const z of world.world.zones) {
        if (z.kind === "park") {
          quad(z.x0, z.y0, z.x1, z.y1, shade("#5f9a46", night));
        } else if (z.kind === "stadium") {
          quad(z.x0, z.y0, z.x1, z.y1, shade("#9aa3ad", night));
          quad(z.x0 + 22, z.y0 + 22, z.x1 - 22, z.y1 - 22, shade("#3f8f3a", night));
          const cx = (z.x0 + z.x1) / 2;
          g.strokeStyle = "rgba(255,255,255,0.7)";
          g.lineWidth = 1;
          g.beginPath();
          const a = P(cx, z.y0 + 22), b = P(cx, z.y1 - 22);
          g.moveTo(a[0], a[1]);
          g.lineTo(b[0], b[1]);
          g.stroke();
        }
      }
      for (const b of world.world.buildings) {
        quad(b.x0 - 3, b.y0 - 3, b.x1 + 3, b.y1 + 3, shade("#c9c6b8", night));
      }

      // roads: sidewalks, asphalt, lane markings
      const roadQuad = (p0: [number, number], p1: [number, number], hw: number, fill: string, ext = 0) => {
        const dx = p1[0] - p0[0], dy = p1[1] - p0[1];
        const len = Math.hypot(dx, dy) || 1;
        const ux = dx / len, uy = dy / len;
        const nx = -uy * hw, ny = ux * hw;
        const a0 = [p0[0] - ux * ext, p0[1] - uy * ext], a1 = [p1[0] + ux * ext, p1[1] + uy * ext];
        const c = [P(a0[0] + nx, a0[1] + ny), P(a1[0] + nx, a1[1] + ny), P(a1[0] - nx, a1[1] - ny), P(a0[0] - nx, a0[1] - ny)];
        g.beginPath();
        g.moveTo(c[0][0], c[0][1]);
        for (let i = 1; i < 4; i++) g.lineTo(c[i][0], c[i][1]);
        g.closePath();
        g.fillStyle = fill;
        g.fill();
      };
      for (const r of world.world.roads) roadQuad(r.points[0], r.points[1], 11.5, shade("#d4d0c4", night), 11.5);
      for (const r of world.world.roads) roadQuad(r.points[0], r.points[1], 8, shade("#4b5058", night), 8);
      g.setLineDash([6 * cam.zoom, 6 * cam.zoom]);
      g.strokeStyle = `rgba(250, 220, 120, ${0.8 - night * 0.3})`;
      g.lineWidth = Math.max(0.6, 0.7 * cam.zoom);
      for (const r of world.world.roads) {
        const a = P(...r.points[0]), b = P(...r.points[1]);
        g.beginPath();
        g.moveTo(a[0], a[1]);
        g.lineTo(b[0], b[1]);
        g.stroke();
      }
      g.setLineDash([]);
      for (const [jx, jy] of world.world.junctions) quad(jx - 8, jy - 8, jx + 8, jy + 8, shade("#454a52", night));

      // trees in parks
      for (const z of world.world.zones) {
        if (z.kind !== "park") continue;
        let seed = Math.floor(z.x0 * 7 + z.y0 * 13);
        const rnd = () => ((seed = (seed * 9301 + 49297) % 233280) / 233280);
        for (let i = 0; i < 26; i++) {
          const tx = z.x0 + 8 + rnd() * (z.x1 - z.x0 - 16);
          const ty = z.y0 + 8 + rnd() * (z.y1 - z.y0 - 16);
          const [px, py] = P(tx, ty, 6);
          g.fillStyle = shade(i % 3 ? "#2f6b2a" : "#3d7d32", night);
          g.beginPath();
          g.arc(px, py, Math.max(1.5, 5 * cam.zoom), 0, Math.PI * 2);
          g.fill();
        }
      }

      if (heatmap && overlay !== "none") {
        const res = heatmap.res;
        for (let i = 0; i < heatmap.n; i++) {
          for (let j = 0; j < heatmap.n; j++) {
            const idx = i * heatmap.n + j;
            const s = heatmap.sinr[idx];
            if (s === null) continue;
            let rgb: [number, number, number];
            let alpha = 0.42;
            if (overlay === "sinr") {
              rgb = s <= -29 ? [60, 0, 0] : sinrColor(s);
              if (s <= -29) alpha = 0.5;
            } else {
              const band = heatmap.band[idx];
              if (band < 0) {
                rgb = [60, 0, 0];
                alpha = 0.5;
              } else rgb = BAND_RGB[band];
            }
            quad(i * res, j * res, (i + 1) * res, (j + 1) * res, `rgba(${rgb[0]},${rgb[1]},${rgb[2]},${alpha})`);
          }
        }
      }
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
      const cam = camRef.current;
      if (!cam) return;
      const { world, state, tool, selection, showLinks } = propsRef.current;
      const W = world.world.width, H = world.world.height;
      const hour = state?.hour ?? 12;
      const night = nightFactor(hour);
      const P = (x: number, y: number, z = 0) => project(cam, H, x, y, z);

      ctx.setTransform(1, 0, 0, 1, 0, 0);
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      ctx.drawImage(drawGround(cam, W, H, night), 0, 0);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

      const now = performance.now();
      const f = Math.min(1, (now - motionStart.current) / motionDur.current);
      const motion = motionRef.current;
      const cellsById = new Map<number, Cell>();
      state?.cells.forEach((c) => cellsById.set(c.id, c));

      type Item = { d: number; draw: () => void };
      const items: Item[] = [];

      for (const b of world.world.buildings) {
        items.push({
          d: depth(H, (b.x0 + b.x1) / 2, (b.y0 + b.y1) / 2),
          draw: () => {
            const col = BUILDING_COLORS[b.kind];
            const top = [P(b.x0, b.y0, b.h), P(b.x1, b.y0, b.h), P(b.x1, b.y1, b.h), P(b.x0, b.y1, b.h)];
            const base = [P(b.x0, b.y0), P(b.x1, b.y0), P(b.x1, b.y1), P(b.x0, b.y1)];
            const poly = (pts: [number, number][], fill: string) => {
              ctx.beginPath();
              ctx.moveTo(pts[0][0], pts[0][1]);
              for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
              ctx.closePath();
              ctx.fillStyle = fill;
              ctx.fill();
            };
            // faces toward the viewer: x = x1 (right) and y = y0 (left, since v = H - y)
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

      if (state) {
        const u = state.ues;
        const selCell = selection?.kind === "cell" ? selection.id : null;
        const selUe = selection?.kind === "ue" ? selection.id : null;
        for (let i = 0; i < u.id.length; i++) {
          const m = motion.get(u.id[i]);
          const x = m ? m.fx + (m.tx - m.fx) * f : u.x[i];
          const y = m ? m.fy + (m.ty - m.fy) * f : u.y[i];
          const active = u.a[i] >= 0;
          const sat = u.d[i] > 0 ? u.t[i] / u.d[i] : 1;
          const color = !active
            ? "rgba(241,245,249,0.85)"
            : u.c[i] < 0
              ? "#ef4444"
              : sat >= 0.95
                ? "#22c55e"
                : sat >= 0.5
                  ? "#f59e0b"
                  : "#ef4444";
          const kind = u.k[i];
          const linked = active && u.c[i] >= 0 && (showLinks || u.c[i] === selCell || u.id[i] === selUe);
          items.push({
            d: depth(H, x, y),
            draw: () => {
              if (linked) {
                const cell = cellsById.get(u.c[i]);
                if (cell) {
                  const a = P(x, y, 1.5), b = P(cell.x, cell.y, cell.height);
                  ctx.strokeStyle = CELL_COLORS[cell.type] + (u.id[i] === selUe ? "ff" : "66");
                  ctx.lineWidth = u.id[i] === selUe ? 1.5 : 0.8;
                  ctx.beginPath();
                  ctx.moveTo(a[0], a[1]);
                  ctx.lineTo(b[0], b[1]);
                  ctx.stroke();
                }
              }
              if (kind === 0) {
                const ang = (u.h[i] * Math.PI) / 180;
                const fx = Math.sin(ang), fy = Math.cos(ang);
                const L = 2.6, Wd = 1.2;
                const pts = [
                  [x + fx * L - fy * Wd, y + fy * L + fx * Wd],
                  [x + fx * L + fy * Wd, y + fy * L - fx * Wd],
                  [x - fx * L + fy * Wd, y - fy * L - fx * Wd],
                  [x - fx * L - fy * Wd, y - fy * L + fx * Wd],
                ].map(([px, py]) => P(px, py, 1));
                ctx.beginPath();
                ctx.moveTo(pts[0][0], pts[0][1]);
                for (let k = 1; k < 4; k++) ctx.lineTo(pts[k][0], pts[k][1]);
                ctx.closePath();
                ctx.fillStyle = color;
                ctx.fill();
                ctx.strokeStyle = "rgba(15,23,42,0.7)";
                ctx.lineWidth = 0.6;
                ctx.stroke();
                if (night > 0.3) {
                  const hl = P(x + fx * 6, y + fy * 6, 0.5);
                  ctx.fillStyle = `rgba(255,240,180,${0.35 * night})`;
                  ctx.beginPath();
                  ctx.arc(hl[0], hl[1], Math.max(1.5, 2.5 * cam.zoom), 0, Math.PI * 2);
                  ctx.fill();
                }
              } else if (kind === 1) {
                const [px, py] = P(x, y, 1.6);
                ctx.fillStyle = color;
                ctx.beginPath();
                ctx.arc(px, py, Math.max(1.4, 1.3 * cam.zoom), 0, Math.PI * 2);
                ctx.fill();
              } else {
                const [px, py] = P(x, y, 0.5);
                const s = Math.max(1.6, 1.4 * cam.zoom);
                ctx.fillStyle = "#a78bfa";
                ctx.fillRect(px - s / 2, py - s / 2, s, s);
              }
              if (u.id[i] === selUe) {
                const [px, py] = P(x, y, 1.5);
                ctx.strokeStyle = "#fff";
                ctx.lineWidth = 2;
                ctx.beginPath();
                ctx.arc(px, py, 7, 0, Math.PI * 2);
                ctx.stroke();
              }
            },
          });
        }

        for (const c of state.cells) {
          items.push({
            d: depth(H, c.x, c.y) + 0.5,
            draw: () => drawCell(c, c.id === selCell),
          });
        }
      }

      const drawRadius = (x: number, y: number, r: number, stroke: string, fill?: string) => {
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
        ctx.stroke();
      };

      const drawCell = (c: Cell, selected: boolean) => {
        const color = c.failed ? "#ef4444" : c.sleeping ? "#64748b" : CELL_COLORS[c.type];
        const base = P(c.x, c.y);
        const top = P(c.x, c.y, c.height);
        if (selected) {
          const r = world.cellTypes[c.type].radius;
          drawRadius(c.x, c.y, r, color, `${CELL_COLORS[c.type]}1a`);
        }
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
        // load bar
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
        if (c.failed && Math.floor(now / 400) % 2 === 0) {
          ctx.fillStyle = "#fecaca";
          ctx.fillText("!", 0, -size - 12);
        }
        if (selected || cam.zoom > 1.1) {
          ctx.fillStyle = "rgba(15,23,42,0.75)";
          const label = c.name;
          const tw = ctx.measureText(label).width + 8;
          ctx.fillRect(-tw / 2, size + 4, tw, 14);
          ctx.fillStyle = "#f8fafc";
          ctx.fillText(label, 0, size + 14);
        }
        ctx.restore();
      };

      items.sort((a, b) => a.d - b.d);
      for (const it of items) it.draw();

      // placement ghost
      const hover = hoverRef.current;
      if (hover && (tool === "macro" || tool === "small" || tool === "subthz")) {
        const [wx, wy] = unproject(cam, H, hover.px, hover.py);
        if (wx >= 0 && wy >= 0 && wx <= W && wy <= H) {
          const ct = world.cellTypes[tool];
          drawRadius(wx, wy, ct.radius, `${CELL_COLORS[tool]}cc`, `${CELL_COLORS[tool]}22`);
          const b = P(wx, wy), t = P(wx, wy, tool === "macro" ? 28 : tool === "small" ? 8 : 6);
          ctx.strokeStyle = `${CELL_COLORS[tool]}`;
          ctx.lineWidth = 2;
          ctx.setLineDash([3, 3]);
          ctx.beginPath();
          ctx.moveTo(b[0], b[1]);
          ctx.lineTo(t[0], t[1]);
          ctx.stroke();
          ctx.setLineDash([]);
        }
      }
    };
    raf = requestAnimationFrame(frame);
    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
    };
  }, []);

  // pointer interaction: pan, zoom, pick, place
  useEffect(() => {
    const canvas = canvasRef.current!;
    let drag: { x: number; y: number; cx: number; cy: number; moved: boolean; button: number } | null = null;

    const local = (e: PointerEvent | WheelEvent) => {
      const r = canvas.getBoundingClientRect();
      return { px: e.clientX - r.left, py: e.clientY - r.top };
    };

    const pickCell = (px: number, py: number): Cell | null => {
      const { state, world } = propsRef.current;
      const cam = camRef.current!;
      const H = world.world.height;
      let best: Cell | null = null;
      let bd = 16;
      for (const c of state?.cells ?? []) {
        for (const z of [c.height, 0]) {
          const [sx, sy] = project(cam, H, c.x, c.y, z);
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
      const H = world.world.height;
      if (!state) return null;
      let best: string | null = null;
      let bd = 9;
      const u = state.ues;
      for (let i = 0; i < u.id.length; i++) {
        const [sx, sy] = project(cam, H, u.x[i], u.y[i], 1.5);
        const d = Math.hypot(sx - px, sy - py);
        if (d < bd) {
          bd = d;
          best = u.id[i];
        }
      }
      return best;
    };

    const down = (e: PointerEvent) => {
      const { px, py } = local(e);
      const cam = camRef.current!;
      drag = { x: px, y: py, cx: cam.x, cy: cam.y, moved: false, button: e.button };
      canvas.setPointerCapture(e.pointerId);
    };
    const move = (e: PointerEvent) => {
      const { px, py } = local(e);
      hoverRef.current = { px, py };
      if (!drag) return;
      const dx = px - drag.x, dy = py - drag.y;
      if (Math.hypot(dx, dy) > 4) drag.moved = true;
      const tool = propsRef.current.tool;
      const panning = drag.button !== 0 || tool === "select" || tool === "bulldoze" || drag.moved;
      if (drag.moved && panning) {
        camRef.current = { ...camRef.current!, x: drag.cx + dx, y: drag.cy + dy };
      }
    };
    const up = (e: PointerEvent) => {
      const d = drag;
      drag = null;
      if (!d || d.moved || d.button !== 0) return;
      const { px, py } = local(e);
      const { tool, world, onPlace, onSelect, onBulldoze } = propsRef.current;
      const cam = camRef.current!;
      if (tool === "select") {
        const c = pickCell(px, py);
        if (c) return onSelect({ kind: "cell", id: c.id });
        const u = pickUe(px, py);
        onSelect(u ? { kind: "ue", id: u } : null);
      } else if (tool === "bulldoze") {
        const c = pickCell(px, py);
        if (c) onBulldoze(c);
      } else {
        const [wx, wy] = unproject(cam, world.world.height, px, py);
        onPlace(tool, wx, wy);
      }
    };
    const leave = () => {
      hoverRef.current = null;
    };
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      const { px, py } = local(e);
      const cam = camRef.current!;
      const factor = Math.exp(-e.deltaY * 0.0015);
      const zoom = Math.min(6, Math.max(0.25, cam.zoom * factor));
      const k = zoom / cam.zoom;
      camRef.current = { zoom, x: px - (px - cam.x) * k, y: py - (py - cam.y) * k };
    };
    const ctxMenu = (e: Event) => e.preventDefault();
    canvas.addEventListener("pointerdown", down);
    canvas.addEventListener("pointermove", move);
    canvas.addEventListener("pointerup", up);
    canvas.addEventListener("pointerleave", leave);
    canvas.addEventListener("wheel", wheel, { passive: false });
    canvas.addEventListener("contextmenu", ctxMenu);
    return () => {
      canvas.removeEventListener("pointerdown", down);
      canvas.removeEventListener("pointermove", move);
      canvas.removeEventListener("pointerup", up);
      canvas.removeEventListener("pointerleave", leave);
      canvas.removeEventListener("wheel", wheel);
      canvas.removeEventListener("contextmenu", ctxMenu);
    };
  }, []);

  const cursor =
    props.tool === "select" ? "cursor-grab" : props.tool === "bulldoze" ? "cursor-not-allowed" : "cursor-crosshair";

  return (
    <div ref={containerRef} className="absolute inset-0 overflow-hidden">
      <canvas ref={canvasRef} className={`block touch-none ${cursor}`} data-testid="city-canvas" />
    </div>
  );
}