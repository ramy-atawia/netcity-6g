interface Series {
  values: number[];
  color: string;
  label: string;
  fill?: boolean;
}

export function Sparkline({
  series,
  height = 64,
  min,
  max,
  format = (v: number) => v.toFixed(2),
}: {
  series: Series[];
  height?: number;
  min?: number;
  max?: number;
  format?: (v: number) => string;
}) {
  const w = 300;
  const all = series.flatMap((s) => s.values);
  if (all.length < 2) {
    return (
      <div className="flex items-center justify-center text-xs text-muted-foreground" style={{ height }}>
        Collecting samples…
      </div>
    );
  }
  const lo = min ?? Math.min(...all);
  const hi = Math.max(max ?? Math.max(...all), lo + 1e-6);
  const path = (vals: number[]) =>
    vals
      .map((v, i) => {
        const x = (i / Math.max(vals.length - 1, 1)) * w;
        const y = height - ((v - lo) / (hi - lo)) * (height - 4) - 2;
        return `${i ? "L" : "M"}${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");
  return (
    <div>
      <svg viewBox={`0 0 ${w} ${height}`} preserveAspectRatio="none" className="w-full" style={{ height }}>
        {series.map((s) =>
          s.fill ? (
            <path key={`${s.label}-f`} d={`${path(s.values)} L${w},${height} L0,${height} Z`} fill={s.color} opacity={0.15} />
          ) : null,
        )}
        {series.map((s) => (
          <path key={s.label} d={path(s.values)} fill="none" stroke={s.color} strokeWidth={1.8} vectorEffect="non-scaling-stroke" />
        ))}
      </svg>
      <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-[11px] text-muted-foreground">
        {series.map((s) => (
          <span key={s.label} className="inline-flex items-center gap-1">
            <span className="inline-block size-2 rounded-full" style={{ background: s.color }} />
            {s.label} <span className="font-mono text-foreground">{format(s.values[s.values.length - 1] ?? 0)}</span>
          </span>
        ))}
      </div>
    </div>
  );
}
