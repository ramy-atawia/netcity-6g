import type { TwinState, WorldInfo } from "@/lib/types";
import { type Camera, CELL_COLORS, fitCamera, project, unproject } from "./iso";

export function minimapCamera(w: number, h: number, world: WorldInfo): Camera {
  return fitCamera(w, h + 60, world.world.width, world.world.height);
}

export function drawMinimap(
  g: CanvasRenderingContext2D,
  w: number,
  h: number,
  world: WorldInfo,
  state: TwinState | null,
  main: Camera,
  mainW: number,
  mainH: number,
) {
  const W = world.world.width, H = world.world.height;
  const cam = minimapCamera(w, h, world);
  const P = (x: number, y: number) => project(cam, H, x, y, 0);
  g.clearRect(0, 0, w, h);
  const corners = [P(0, 0), P(W, 0), P(W, H), P(0, H)];
  g.fillStyle = "#3f6b35";
  g.beginPath();
  corners.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y)));
  g.closePath();
  g.fill();

  g.strokeStyle = "#64748b";
  g.lineWidth = 1;
  for (const r of world.world.roads) {
    const a = P(...r.points[0]), b = P(...r.points[1]);
    g.beginPath();
    g.moveTo(a[0], a[1]);
    g.lineTo(b[0], b[1]);
    g.stroke();
  }
  for (const z of world.world.zones) {
    const pts = [P(z.x0, z.y0), P(z.x1, z.y0), P(z.x1, z.y1), P(z.x0, z.y1)];
    g.fillStyle = z.kind === "park" ? "#4d9a3c" : z.kind === "stadium" ? "#94a3b8" : z.kind === "industrial" ? "#8b8579" : "rgba(147,197,253,0.25)";
    g.beginPath();
    pts.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y)));
    g.closePath();
    g.fill();
  }

  if (state) {
    const u = state.ues;
    for (let i = 0; i < u.id.length; i += 2) {
      if (u.k[i] > 1) continue;
      const [x, y] = P(u.x[i], u.y[i]);
      g.fillStyle = u.a[i] < 0 ? "rgba(226,232,240,0.5)" : u.c[i] < 0 ? "#ef4444" : u.k[i] === 0 ? "#fde68a" : "#a5b4fc";
      g.fillRect(x - 0.5, y - 0.5, 1.2, 1.2);
    }
    for (const c of state.cells) {
      const [x, y] = P(c.x, c.y);
      g.fillStyle = c.failed ? "#ef4444" : c.sleeping ? "#64748b" : CELL_COLORS[c.type];
      g.beginPath();
      g.arc(x, y, c.type === "macro" ? 2.6 : 1.8, 0, Math.PI * 2);
      g.fill();
    }
    for (const a of state.alerts) {
      const [x, y] = P(a.x, a.y);
      g.strokeStyle = a.severity === "critical" ? "#f87171" : "#fbbf24";
      g.lineWidth = 1.5;
      g.beginPath();
      g.arc(x, y, 4, 0, Math.PI * 2);
      g.stroke();
    }
    for (const r of state.advisor?.open ?? []) {
      if (r.x == null || r.y == null || r.status !== "open") continue;
      const [x, y] = P(r.x, r.y);
      g.strokeStyle = "#c4b5fd";
      g.lineWidth = 1.5;
      g.strokeRect(x - 3, y - 3, 6, 6);
    }
  }

  const view = [
    [0, 0],
    [mainW, 0],
    [mainW, mainH],
    [0, mainH],
  ].map(([sx, sy]) => {
    const [x, y] = unproject(main, H, sx, sy);
    return P(x, y);
  });
  g.strokeStyle = "rgba(255,255,255,0.85)";
  g.lineWidth = 1.2;
  g.beginPath();
  view.forEach(([x, y], i) => (i ? g.lineTo(x, y) : g.moveTo(x, y)));
  g.closePath();
  g.stroke();
}
