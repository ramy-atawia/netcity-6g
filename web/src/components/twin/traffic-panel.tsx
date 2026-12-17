"use client";

import { useMemo, useState } from "react";
import { Bike, Briefcase, Bus, Camera, Car, GraduationCap, Siren, Truck, Users } from "lucide-react";
import { Slider } from "@/components/ui/slider";
import { PERSONA_COLORS, VEHICLE_COLORS } from "@/components/city/sprites";
import type { Profile, TwinState, WorldInfo } from "@/lib/types";

const PRESET_ICONS: Record<string, React.ElementType> = {
  weekday: Briefcase,
  weekend: Bike,
  festival: Users,
  emergency: Siren,
};

const VEHICLE_ICONS: Record<string, React.ElementType> = {
  car: Car,
  bus: Bus,
  truck: Truck,
  ambulance: Siren,
  robotaxi: Car,
};

const PERSONA_ICONS: Record<string, React.ElementType> = {
  commuter: Briefcase,
  student: GraduationCap,
  tourist: Camera,
  office: Briefcase,
};

const KNOBS: { key: keyof Pick<Profile, "vehicleDensity" | "pedDensity" | "xrAdoption" | "iotDensity">; label: string; hint: string; max: number }[] = [
  { key: "vehicleDensity", label: "Vehicle density", hint: "SUMO demand multiplier", max: 3 },
  { key: "pedDensity", label: "Pedestrian density", hint: "people on the sidewalks", max: 3 },
  { key: "xrAdoption", label: "XR / hologram adoption", hint: "share of sessions that are immersive", max: 4 },
  { key: "iotDensity", label: "IoT sensor density", hint: "massive machine-type devices", max: 2 },
];

const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

export function TrafficPanel({
  world,
  state,
  onProfile,
}: {
  world: WorldInfo;
  state: TwinState;
  onProfile: (body: Record<string, unknown>) => void;
}) {
  const profile = state.profile;
  const [draftState, setDraftState] = useState<{ key: string; values: Record<string, number> }>({ key: profile.key, values: {} });
  const draft = draftState.key === profile.key ? draftState.values : {};
  const setDraft = (k: string, v: number) => setDraftState({ key: profile.key, values: { ...draft, [k]: v } });

  const mix = useMemo(() => {
    const u = state.ues;
    const vehicles: Record<string, { n: number; active: number }> = {};
    const people: Record<string, { n: number; active: number }> = {};
    const apps: Record<string, number> = {};
    for (let i = 0; i < u.id.length; i++) {
      const active = u.a[i] >= 0;
      if (u.k[i] === 0) {
        const t = world.vehicleTypes[u.v[i]] ?? "car";
        vehicles[t] ??= { n: 0, active: 0 };
        vehicles[t].n++;
        if (active) vehicles[t].active++;
      } else if (u.k[i] === 1) {
        const p = world.personas[u.v[i]] ?? "commuter";
        people[p] ??= { n: 0, active: 0 };
        people[p].n++;
        if (active) people[p].active++;
      }
      if (active) {
        const app = state.apps[u.a[i]];
        apps[app] = (apps[app] ?? 0) + 1;
      }
    }
    return { vehicles, people, apps: Object.entries(apps).sort((a, b) => b[1] - a[1]) };
  }, [state.ues, state.apps, world.vehicleTypes, world.personas]);

  const totalVehicles = Object.values(mix.vehicles).reduce((a, b) => a + b.n, 0);
  const totalPeople = Object.values(mix.people).reduce((a, b) => a + b.n, 0);
  const totalSessions = mix.apps.reduce((a, b) => a + b[1], 0);

  return (
    <div className="space-y-4">
      <section>
        <h3 className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">Day profile</h3>
        <div className="grid grid-cols-2 gap-2">
          {Object.entries(world.profiles).map(([key, p]) => {
            const Icon = PRESET_ICONS[key] ?? Users;
            const active = profile.key === key;
            return (
              <button
                key={key}
                onClick={() => onProfile({ key })}
                data-testid={`profile-${key}`}
                className={`rounded-lg border p-2.5 text-left transition ${
                  active ? "border-cyan-400/60 bg-cyan-400/10" : "border-white/10 bg-white/[0.03] hover:bg-white/[0.06]"
                }`}
              >
                <div className="flex items-center gap-1.5 text-sm font-medium">
                  <Icon className={`size-4 ${active ? "text-cyan-300" : "text-muted-foreground"}`} />
                  {p.label}
                </div>
                <div className="mt-0.5 line-clamp-2 text-[11px] leading-snug text-muted-foreground">{p.description}</div>
              </button>
            );
          })}
        </div>
      </section>

      <section className="space-y-3 rounded-lg border border-white/5 bg-white/[0.03] p-3">
        {KNOBS.map((k) => {
          const value = draft[k.key] ?? profile[k.key];
          return (
            <div key={k.key}>
              <div className="mb-1.5 flex items-baseline justify-between text-xs">
                <span>
                  {k.label} <span className="text-[11px] text-muted-foreground">· {k.hint}</span>
                </span>
                <span className="font-mono">{value.toFixed(1)}×</span>
              </div>
              <Slider
                aria-label={k.label}
                min={k.key === "xrAdoption" || k.key === "iotDensity" ? 0 : 0.1}
                max={k.max}
                step={0.1}
                value={[value]}
                onValueChange={(v) => setDraft(k.key, Array.isArray(v) ? v[0] : v)}
                onValueCommitted={(v) => onProfile({ [k.key]: Array.isArray(v) ? v[0] : v })}
              />
            </div>
          );
        })}
      </section>

      <section>
        <h3 className="mb-2 flex items-baseline justify-between text-xs font-medium uppercase tracking-wide text-muted-foreground">
          <span>Vehicles on the road</span>
          <span className="font-mono normal-case">{totalVehicles}</span>
        </h3>
        <MixBars
          rows={world.vehicleTypes.map((t) => ({
            key: t,
            label: cap(t),
            icon: VEHICLE_ICONS[t] ?? Car,
            color: VEHICLE_COLORS[t],
            n: mix.vehicles[t]?.n ?? 0,
            active: mix.vehicles[t]?.active ?? 0,
          }))}
          total={totalVehicles}
        />
      </section>

      <section>
        <h3 className="mb-2 flex items-baseline justify-between text-xs font-medium uppercase tracking-wide text-muted-foreground">
          <span>People on the street</span>
          <span className="font-mono normal-case">{totalPeople}</span>
        </h3>
        <MixBars
          rows={world.personas.map((p) => ({
            key: p,
            label: cap(p),
            icon: PERSONA_ICONS[p] ?? Users,
            color: PERSONA_COLORS[p],
            n: mix.people[p]?.n ?? 0,
            active: mix.people[p]?.active ?? 0,
          }))}
          total={totalPeople}
        />
      </section>

      <section>
        <h3 className="mb-2 flex items-baseline justify-between text-xs font-medium uppercase tracking-wide text-muted-foreground">
          <span>Live sessions by app</span>
          <span className="font-mono normal-case">{totalSessions}</span>
        </h3>
        {mix.apps.length === 0 ? (
          <p className="text-xs text-muted-foreground">Nobody is online right now.</p>
        ) : (
          <div className="flex flex-wrap gap-1.5">
            {mix.apps.map(([app, n]) => (
              <span key={app} className="rounded-full border border-white/10 bg-white/[0.04] px-2 py-0.5 text-[11px]">
                {world.appLabels[app] ?? app} <span className="font-mono text-muted-foreground">{n}</span>
              </span>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

function MixBars({
  rows,
  total,
}: {
  rows: { key: string; label: string; icon: React.ElementType; color: string; n: number; active: number }[];
  total: number;
}) {
  return (
    <div className="space-y-1.5">
      {rows.map((r) => {
        const Icon = r.icon;
        return (
          <div key={r.key} className="flex items-center gap-2 text-xs">
            <Icon className="size-3.5 shrink-0" style={{ color: r.color }} />
            <span className="w-20 shrink-0">{r.label}</span>
            <div className="h-2 flex-1 overflow-hidden rounded-full bg-white/5">
              <div className="h-full rounded-full" style={{ width: `${total ? (r.n / total) * 100 : 0}%`, background: r.color }} />
            </div>
            <span className="w-16 shrink-0 text-right font-mono text-[11px] text-muted-foreground">
              {r.n} <span className="opacity-70">({r.active} on)</span>
            </span>
          </div>
        );
      })}
    </div>
  );
}
