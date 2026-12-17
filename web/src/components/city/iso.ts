export const COS = Math.cos(Math.PI / 6);
export const SIN = 0.5;
export const Z_SCALE = 1.15;

export interface Camera {
  x: number;
  y: number;
  zoom: number;
}

/** World metres (x east, y north, z up) to screen pixels. North points to the top-right. */
export function project(cam: Camera, worldH: number, x: number, y: number, z = 0): [number, number] {
  const u = x;
  const v = worldH - y;
  const sx = (u - v) * COS;
  const sy = (u + v) * SIN - z * Z_SCALE;
  return [sx * cam.zoom + cam.x, sy * cam.zoom + cam.y];
}

export function unproject(cam: Camera, worldH: number, px: number, py: number): [number, number] {
  const a = (px - cam.x) / cam.zoom / COS;
  const b = (py - cam.y) / cam.zoom / SIN;
  const u = (a + b) / 2;
  const v = (b - a) / 2;
  return [u, worldH - v];
}

export function depth(worldH: number, x: number, y: number): number {
  return x + (worldH - y);
}

export function fitCamera(w: number, h: number, worldW: number, worldH: number): Camera {
  const spanX = (worldW + worldH) * COS;
  const spanY = (worldW + worldH) * SIN + 160 * Z_SCALE;
  const zoom = Math.min(w / spanX, h / spanY) * 0.94;
  const cx = ((worldW - worldH) * COS) / 2;
  const cy = ((worldW + worldH) * SIN) / 2 - 60 * Z_SCALE;
  return { zoom, x: w / 2 - cx * zoom, y: h / 2 - cy * zoom };
}

export function sinrColor(sinr: number): [number, number, number] {
  const stops: [number, [number, number, number]][] = [
    [-12, [127, 29, 29]],
    [-5, [220, 38, 38]],
    [0, [249, 115, 22]],
    [6, [250, 204, 21]],
    [13, [132, 204, 22]],
    [20, [34, 197, 94]],
    [30, [6, 182, 212]],
  ];
  if (sinr <= stops[0][0]) return stops[0][1];
  for (let i = 1; i < stops.length; i++) {
    if (sinr <= stops[i][0]) {
      const [s0, c0] = stops[i - 1];
      const [s1, c1] = stops[i];
      const f = (sinr - s0) / (s1 - s0);
      return [0, 1, 2].map((k) => Math.round(c0[k] + (c1[k] - c0[k]) * f)) as [number, number, number];
    }
  }
  return stops[stops.length - 1][1];
}

export const CELL_COLORS: Record<string, string> = {
  macro: "#f97316",
  small: "#22d3ee",
  subthz: "#e879f9",
};

export const BAND_RGB: [number, number, number][] = [
  [249, 115, 22],
  [34, 211, 238],
  [232, 121, 249],
];

export function nightFactor(hour: number): number {
  if (hour >= 7 && hour <= 18) return 0;
  if (hour > 18 && hour < 21) return (hour - 18) / 3;
  if (hour > 4 && hour < 7) return (7 - hour) / 3;
  return 1;
}
