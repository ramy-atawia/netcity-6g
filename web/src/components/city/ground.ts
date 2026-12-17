import type { Heatmap, Overlay, WorldInfo } from "@/lib/types";
import { BAND_RGB, type Camera, project, sinrColor } from "./iso";

export function shade(hex: string, night: number): string {
  const n = parseInt(hex.slice(1), 16);
  const f = 1 - night * 0.55;
  const r = Math.round(((n >> 16) & 255) * f);
  const g = Math.round(((n >> 8) & 255) * f);
  const b = Math.round((n & 255) * (f + night * 0.12));
  return `rgb(${r},${g},${Math.min(255, b)})`;
}

/** Static layer: terrain, zones, lots, roads, trees and the coverage overlay. */
export function drawGround(
  g: CanvasRenderingContext2D,
  cam: Camera,
  world: WorldInfo,
  heatmap: Heatmap | null,
  overlay: Overlay,
  night: number,
) {
  const W = world.world.width, H = world.world.height;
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
      const cx = (z.x0 + z.x1) / 2, cy = (z.y0 + z.y1) / 2;
      quad(cx - 2, z.y0, cx + 2, z.y1, shade("#d8c9a3", night));
      quad(z.x0, cy - 2, z.x1, cy + 2, shade("#d8c9a3", night));
    } else if (z.kind === "stadium") {
      quad(z.x0, z.y0, z.x1, z.y1, shade("#9aa3ad", night));
      quad(z.x0 + 22, z.y0 + 22, z.x1 - 22, z.y1 - 22, shade("#3f8f3a", night));
      g.strokeStyle = "rgba(255,255,255,0.7)";
      g.lineWidth = 1;
      const cx = (z.x0 + z.x1) / 2;
      const a = P(cx, z.y0 + 22), b = P(cx, z.y1 - 22);
      g.beginPath();
      g.moveTo(a[0], a[1]);
      g.lineTo(b[0], b[1]);
      g.stroke();
    } else if (z.kind === "industrial") {
      quad(z.x0, z.y0, z.x1, z.y1, shade("#a59f92", night));
    }
  }
  for (const b of world.world.buildings) quad(b.x0 - 3, b.y0 - 3, b.x1 + 3, b.y1 + 3, shade("#c9c6b8", night));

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
  for (const [jx, jy] of world.world.junctions) {
    quad(jx - 8, jy - 8, jx + 8, jy + 8, shade("#454a52", night));
    if (cam.zoom > 1.2) {
      for (const [sx, sy, ex, ey] of [
        [-8, -9.5, 8, -11.5],
        [-8, 9.5, 8, 11.5],
        [-11.5, -8, -9.5, 8],
        [9.5, -8, 11.5, 8],
      ]) {
        const vertical = Math.abs(ex - sx) < 3;
        for (let k = 0; k < 4; k++) {
          const t0 = -6 + k * 3.4;
          if (vertical) quad(jx + sx, jy + t0, jx + ex, jy + t0 + 1.8, shade("#e5e7eb", night));
          else quad(jx + t0, jy + sy, jx + t0 + 1.8, jy + ey, shade("#e5e7eb", night));
        }
      }
    }
  }

  for (const z of world.world.zones) {
    if (z.kind !== "park") continue;
    let seed = Math.floor(z.x0 * 7 + z.y0 * 13);
    const rnd = () => ((seed = (seed * 9301 + 49297) % 233280) / 233280);
    for (let i = 0; i < 34; i++) {
      const tx = z.x0 + 8 + rnd() * (z.x1 - z.x0 - 16);
      const ty = z.y0 + 8 + rnd() * (z.y1 - z.y0 - 16);
      const [bx, by] = P(tx, ty, 0);
      const [px, py] = P(tx, ty, 7);
      g.strokeStyle = shade("#6b4f2a", night);
      g.lineWidth = Math.max(1, 0.8 * cam.zoom);
      g.beginPath();
      g.moveTo(bx, by);
      g.lineTo(px, py);
      g.stroke();
      g.fillStyle = shade(i % 3 ? "#2f6b2a" : "#3d7d32", night);
      g.beginPath();
      g.arc(px, py, Math.max(1.5, 4.5 * cam.zoom), 0, Math.PI * 2);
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
        let alpha = 0.34;
        if (overlay === "sinr") {
          rgb = s <= -29 ? [60, 0, 0] : sinrColor(s);
          if (s <= -29) alpha = 0.45;
        } else {
          const band = heatmap.band[idx];
          if (band < 0) {
            rgb = [60, 0, 0];
            alpha = 0.45;
          } else rgb = BAND_RGB[band];
        }
        quad(i * res, j * res, (i + 1) * res, (j + 1) * res, `rgba(${rgb[0]},${rgb[1]},${rgb[2]},${alpha})`);
      }
    }
  }
}
