import { Z_SCALE } from "./iso";

export type Projector = (x: number, y: number, z?: number) => [number, number];
type Pt = [number, number];

/** Sprites are drawn larger than life so they read at city zoom levels. */
export const SPRITE_SCALE = 1.7;

export const VEHICLE_DIMS: Record<string, { L: number; W: number; H: number }> = {
  car: { L: 4.4, W: 1.9, H: 1.5 },
  bus: { L: 11, W: 2.5, H: 3.1 },
  truck: { L: 8, W: 2.4, H: 3.3 },
  ambulance: { L: 6, W: 2.2, H: 2.6 },
  robotaxi: { L: 4.8, W: 2, H: 1.7 },
};

const CAR_PAINT = ["#e2e8f0", "#1e293b", "#dc2626", "#2563eb", "#64748b", "#f8fafc", "#0f766e", "#a16207"];

export const PERSONA_COLORS: Record<string, string> = {
  commuter: "#6366f1",
  student: "#ec4899",
  tourist: "#14b8a6",
  office: "#475569",
};

export const VEHICLE_COLORS: Record<string, string> = {
  car: "#94a3b8",
  bus: "#facc15",
  truck: "#f97316",
  ambulance: "#f8fafc",
  robotaxi: "#22d3ee",
};

export function hashId(id: string): number {
  let h = 2166136261;
  for (let i = 0; i < id.length; i++) h = Math.imul(h ^ id.charCodeAt(i), 16777619);
  return h >>> 0;
}

function darken(hex: string, f: number): string {
  const n = parseInt(hex.slice(1), 16);
  const r = Math.round(((n >> 16) & 255) * f);
  const g = Math.round(((n >> 8) & 255) * f);
  const b = Math.round((n & 255) * f);
  return `rgb(${r},${g},${b})`;
}

function poly(ctx: CanvasRenderingContext2D, pts: Pt[], fill: string) {
  ctx.beginPath();
  ctx.moveTo(pts[0][0], pts[0][1]);
  for (let i = 1; i < pts.length; i++) ctx.lineTo(pts[i][0], pts[i][1]);
  ctx.closePath();
  ctx.fillStyle = fill;
  ctx.fill();
}

/**
 * Oriented box in world space. Only faces whose outward normal points toward the
 * viewer (world direction +x, -y) are drawn, so no depth sorting is needed within a box.
 */
function box(
  ctx: CanvasRenderingContext2D,
  P: Projector,
  cx: number,
  cy: number,
  fx: number,
  fy: number,
  L: number,
  W: number,
  z0: number,
  z1: number,
  color: string,
  night: number,
  band?: { color: string; z0: number; z1: number },
) {
  const rx = fy, ry = -fx;
  const hl = L / 2, hw = W / 2;
  const c: Pt[] = [
    [cx + fx * hl - rx * hw, cy + fy * hl - ry * hw],
    [cx + fx * hl + rx * hw, cy + fy * hl + ry * hw],
    [cx - fx * hl + rx * hw, cy - fy * hl + ry * hw],
    [cx - fx * hl - rx * hw, cy - fy * hl - ry * hw],
  ];
  const normals: Pt[] = [
    [fx, fy],
    [rx, ry],
    [-fx, -fy],
    [-rx, -ry],
  ];
  const lit = 1 - night * 0.45;
  for (let k = 0; k < 4; k++) {
    const n = normals[k];
    const facing = n[0] - n[1];
    if (facing <= 0) continue;
    const a = c[k], b = c[(k + 1) % 4];
    const tone = (0.62 + 0.18 * (n[0] > 0 ? 1 : 0)) * lit;
    poly(ctx, [P(a[0], a[1], z0), P(b[0], b[1], z0), P(b[0], b[1], z1), P(a[0], a[1], z1)], darken(color, tone));
    if (band) {
      poly(
        ctx,
        [P(a[0], a[1], band.z0), P(b[0], b[1], band.z0), P(b[0], b[1], band.z1), P(a[0], a[1], band.z1)],
        band.color,
      );
    }
  }
  poly(
    ctx,
    c.map(([x, y]) => P(x, y, z1)),
    darken(color, lit),
  );
}

export interface VehicleOpts {
  type: string;
  id: string;
  x: number;
  y: number;
  heading: number;
  zoom: number;
  night: number;
  now: number;
  halo: string | null;
  highlight: boolean;
}

export function drawVehicle(ctx: CanvasRenderingContext2D, P: Projector, o: VehicleOpts) {
  const dims = VEHICLE_DIMS[o.type] ?? VEHICLE_DIMS.car;
  const k = SPRITE_SCALE;
  const L = dims.L * k, W = dims.W * k, Hh = dims.H * k;
  const ang = (o.heading * Math.PI) / 180;
  const fx = Math.sin(ang), fy = Math.cos(ang);
  const { x, y, night } = o;

  if (o.halo || o.highlight) {
    const [hx, hy] = P(x, y, 0);
    ctx.fillStyle = o.highlight ? "rgba(255,255,255,0.55)" : o.halo!;
    ctx.beginPath();
    ctx.ellipse(hx, hy, L * 0.62 * o.zoom * 1.1, L * 0.62 * o.zoom * 0.62, 0, 0, Math.PI * 2);
    ctx.fill();
  }

  if (o.zoom < 0.9) {
    const pts = [
      [x + fx * L * 0.5 - fy * W * 0.5, y + fy * L * 0.5 + fx * W * 0.5],
      [x + fx * L * 0.5 + fy * W * 0.5, y + fy * L * 0.5 - fx * W * 0.5],
      [x - fx * L * 0.5 + fy * W * 0.5, y - fy * L * 0.5 - fx * W * 0.5],
      [x - fx * L * 0.5 - fy * W * 0.5, y - fy * L * 0.5 + fx * W * 0.5],
    ].map(([a, b]) => P(a, b, 1)) as Pt[];
    poly(ctx, pts, VEHICLE_COLORS[o.type] ?? "#94a3b8");
    return;
  }

  const glass = night > 0.4 ? "#fde68a" : "#1e3a5f";
  if (o.type === "bus") {
    box(ctx, P, x, y, fx, fy, L, W, 0.35 * k, Hh, "#facc15", night, { color: glass, z0: Hh * 0.55, z1: Hh * 0.85 });
  } else if (o.type === "truck") {
    const cab = L * 0.24;
    const cargo = () =>
      box(ctx, P, x - fx * cab * 0.5, y - fy * cab * 0.5, fx, fy, L - cab, W, 0.4 * k, Hh, "#e5e7eb", night);
    const front = () =>
      box(ctx, P, x + fx * (L - cab) * 0.5, y + fy * (L - cab) * 0.5, fx, fy, cab, W * 0.96, 0.4 * k, Hh * 0.78, "#ea580c", night, {
        color: glass,
        z0: Hh * 0.5,
        z1: Hh * 0.7,
      });
    // the part nearer the viewer (+x, -y) is painted last
    if (fx - fy > 0) {
      cargo();
      front();
    } else {
      front();
      cargo();
    }
  } else if (o.type === "ambulance") {
    box(ctx, P, x, y, fx, fy, L, W, 0.35 * k, Hh, "#f8fafc", night, { color: "#dc2626", z0: Hh * 0.35, z1: Hh * 0.5 });
    const blink = Math.floor(o.now / 250) % 2 === 0;
    const [lx, ly] = P(x + fx * L * 0.3, y + fy * L * 0.3, Hh + 0.3);
    ctx.save();
    ctx.shadowColor = blink ? "#ef4444" : "#3b82f6";
    ctx.shadowBlur = 14;
    ctx.fillStyle = blink ? "#ef4444" : "#3b82f6";
    ctx.beginPath();
    ctx.arc(lx, ly, Math.max(1.5, 0.9 * o.zoom), 0, Math.PI * 2);
    ctx.fill();
    ctx.restore();
  } else {
    const paint = o.type === "robotaxi" ? "#0e7490" : CAR_PAINT[hashId(o.id) % CAR_PAINT.length];
    box(ctx, P, x, y, fx, fy, L, W, 0.3 * k, Hh * 0.6, paint, night);
    box(ctx, P, x - fx * L * 0.06, y - fy * L * 0.06, fx, fy, L * 0.52, W * 0.84, Hh * 0.6, Hh, glass, night);
    if (o.type === "robotaxi") {
      const [dx, dy] = P(x, y, Hh + 0.35 * k);
      ctx.fillStyle = "#67e8f9";
      ctx.beginPath();
      ctx.arc(dx, dy, Math.max(1.2, 0.55 * k * o.zoom), 0, Math.PI * 2);
      ctx.fill();
      const spin = (o.now / 300) % (Math.PI * 2);
      ctx.strokeStyle = "rgba(103,232,249,0.5)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.ellipse(dx, dy, 3 * o.zoom, 1.6 * o.zoom, 0, spin, spin + 1.2);
      ctx.stroke();
    }
  }

  if (night > 0.3) {
    const head = P(x + fx * (L * 0.5 + 5), y + fy * (L * 0.5 + 5), 0.4);
    const grad = ctx.createRadialGradient(head[0], head[1], 0, head[0], head[1], 7 * o.zoom);
    grad.addColorStop(0, `rgba(255,240,190,${0.45 * night})`);
    grad.addColorStop(1, "rgba(255,240,190,0)");
    ctx.fillStyle = grad;
    ctx.beginPath();
    ctx.arc(head[0], head[1], 7 * o.zoom, 0, Math.PI * 2);
    ctx.fill();
    const tail = P(x - fx * L * 0.5, y - fy * L * 0.5, 0.8 * k);
    ctx.fillStyle = `rgba(239,68,68,${0.8 * night})`;
    ctx.beginPath();
    ctx.arc(tail[0], tail[1], Math.max(1, 0.5 * o.zoom), 0, Math.PI * 2);
    ctx.fill();
  }
}

export interface PersonOpts {
  persona: string;
  id: string;
  x: number;
  y: number;
  moving: boolean;
  zoom: number;
  night: number;
  now: number;
  halo: string | null;
  highlight: boolean;
}

export function drawPerson(ctx: CanvasRenderingContext2D, P: Projector, o: PersonOpts) {
  const [bx, by] = P(o.x, o.y, 0);
  const shirt = PERSONA_COLORS[o.persona] ?? "#64748b";
  if (o.zoom < 1.4) {
    if (o.halo) {
      ctx.fillStyle = o.halo;
      ctx.beginPath();
      ctx.arc(bx, by - 1, Math.max(2.2, 1.6 * o.zoom), 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.fillStyle = o.highlight ? "#ffffff" : shirt;
    ctx.beginPath();
    ctx.arc(bx, by - 1, Math.max(1.2, 0.9 * o.zoom), 0, Math.PI * 2);
    ctx.fill();
    return;
  }
  const u = Z_SCALE * o.zoom * 1.9;
  if (o.halo || o.highlight) {
    ctx.fillStyle = o.highlight ? "rgba(255,255,255,0.6)" : o.halo!;
    ctx.beginPath();
    ctx.ellipse(bx, by, 0.7 * u, 0.38 * u, 0, 0, Math.PI * 2);
    ctx.fill();
  }
  const h = hashId(o.id);
  const phase = o.moving ? Math.sin(o.now / 140 + (h % 100)) : 0;
  const hip = by - 0.9 * u;
  ctx.strokeStyle = o.night > 0.5 ? "#1f2937" : "#334155";
  ctx.lineWidth = Math.max(1, 0.16 * u);
  ctx.lineCap = "round";
  ctx.beginPath();
  ctx.moveTo(bx, hip);
  ctx.lineTo(bx + phase * 0.28 * u, by);
  ctx.moveTo(bx, hip);
  ctx.lineTo(bx - phase * 0.28 * u, by);
  ctx.stroke();
  const bw = 0.42 * u;
  ctx.fillStyle = shirt;
  ctx.beginPath();
  ctx.roundRect(bx - bw / 2, hip - 0.62 * u, bw, 0.7 * u, 0.12 * u);
  ctx.fill();
  const skins = ["#f1c27d", "#e0ac69", "#c68642", "#8d5524", "#ffdbac"];
  ctx.fillStyle = skins[h % skins.length];
  ctx.beginPath();
  ctx.arc(bx, hip - 0.82 * u, 0.2 * u, 0, Math.PI * 2);
  ctx.fill();
  if (o.persona === "tourist") {
    ctx.fillStyle = "#fbbf24";
    ctx.fillRect(bx - 0.24 * u, hip - 1.02 * u, 0.48 * u, 0.08 * u);
  }
  if (o.halo && o.zoom > 2.2) {
    ctx.fillStyle = "#f8fafc";
    ctx.fillRect(bx + 0.22 * u, hip - 0.5 * u, 0.14 * u, 0.24 * u);
  }
  ctx.lineCap = "butt";
}

export function signalColor(ch: string | undefined): string {
  if (ch === "G" || ch === "g") return "#22c55e";
  if (ch === "y" || ch === "Y" || ch === "u") return "#facc15";
  if (ch === "r" || ch === "R" || ch === "s") return "#ef4444";
  return "#64748b";
}

export function drawSignalPole(ctx: CanvasRenderingContext2D, P: Projector, x: number, y: number, ch: string, zoom: number) {
  const base = P(x, y, 0), top = P(x, y, 5.5);
  ctx.strokeStyle = "#1f2937";
  ctx.lineWidth = Math.max(1, 0.5 * zoom);
  ctx.beginPath();
  ctx.moveTo(base[0], base[1]);
  ctx.lineTo(top[0], top[1]);
  ctx.stroke();
  const col = signalColor(ch);
  const r = Math.max(1.6, 0.9 * zoom);
  ctx.fillStyle = "#111827";
  ctx.fillRect(top[0] - r * 1.2, top[1] - r * 1.4, r * 2.4, r * 2.8);
  ctx.save();
  ctx.shadowColor = col;
  ctx.shadowBlur = 8;
  ctx.fillStyle = col;
  ctx.beginPath();
  ctx.arc(top[0], top[1], r, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
}

export type HitRect = { x: number; y: number; w: number; h: number; kind: "alert" | "rec"; id: number };

export function drawBubble(
  ctx: CanvasRenderingContext2D,
  ax: number,
  ay: number,
  text: string,
  fill: string,
  icon: string,
  compact: boolean,
): { x: number; y: number; w: number; h: number } {
  ctx.font = "600 11px var(--font-geist-sans), system-ui";
  const label = compact ? "" : text;
  const tw = label ? ctx.measureText(label).width : 0;
  const h = 20;
  const w = 20 + (label ? tw + 8 : 0);
  const x = ax - w / 2, y = ay - h - 6;
  ctx.save();
  ctx.shadowColor = "rgba(0,0,0,0.35)";
  ctx.shadowBlur = 6;
  ctx.fillStyle = fill;
  ctx.beginPath();
  ctx.roundRect(x, y, w, h, 10);
  ctx.fill();
  ctx.beginPath();
  ctx.moveTo(ax - 5, y + h);
  ctx.lineTo(ax + 5, y + h);
  ctx.lineTo(ax, y + h + 6);
  ctx.closePath();
  ctx.fill();
  ctx.restore();
  ctx.fillStyle = "rgba(255,255,255,0.95)";
  ctx.beginPath();
  ctx.arc(x + 10, y + 10, 7, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillStyle = fill;
  ctx.font = "800 10px var(--font-geist-sans), system-ui";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(icon, x + 10, y + 10.5);
  if (label) {
    ctx.fillStyle = "#ffffff";
    ctx.font = "600 11px var(--font-geist-sans), system-ui";
    ctx.textAlign = "left";
    ctx.fillText(label, x + 20, y + 10.5);
  }
  ctx.textBaseline = "alphabetic";
  return { x, y, w, h: h + 6 };
}
