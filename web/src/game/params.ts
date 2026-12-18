/**
 * Every tunable number of the world model lives here, so the model code holds no magic constants.
 * Values are game-scale assumptions; `scripts/calibrate.ts` searches this space against the design targets
 * (an idle operator fails, a sensible one thrives).
 */
export interface Params {
  startCash: number;
  /** Per-person demand grows with time as the market adopts heavier apps (fraction per day). */
  demandGrowthPerDay: number;
  /** Rival operator quality: starts at rivalStart and saturates at rivalMax with time constant rivalTauDays. */
  rivalStart: number;
  rivalMax: number;
  rivalTauDays: number;
  /** Width of the choice curve between us and the rival: how sharply people react to a quality gap. */
  choiceWidth: number;
  /** Fraction of the gap to the target market share closed per day when joining or leaving. */
  joinRatePerDay: number;
  leaveRatePerDay: number;
  /** People it takes in and around a block before word of mouth reaches full strength. */
  awarenessPeople: number;
  /** Satisfaction responds slowly to good experience and quickly to bad experience (hours). */
  satTauUpHours: number;
  satTauDownHours: number;
  /** City reputation follows average satisfaction with this time constant (days). */
  reputationTauDays: number;
  /** Fixed daily cost of holding the spectrum licence and running the company. */
  overheadPerDay: number;
  /** Energy cost as a fraction of upkeep at full load. */
  energyFactor: number;
  /** Maintenance cost as a fraction of upkeep at full wear. */
  maintenanceFactor: number;
  /** Days for an idle site to wear out, and how much faster a loaded one wears. */
  wearDaysIdle: number;
  wearLoadFactor: number;
  /** Chance per hour that a fully worn site goes down (scales with wear squared). */
  outageChancePerHour: number;
  /** Chance per hour of a crowd event (an outside shock). */
  crowdChancePerHour: number;
  /** Cost of servicing a site, as a fraction of its build cost. */
  serviceCostFraction: number;
  sellRefund: number;
  /** Scales what each person pays per day. */
  taxScale: number;
}

export const DEFAULT_PARAMS: Params = {
  startCash: 176_400,
  demandGrowthPerDay: 0.012,
  rivalStart: 0.45,
  rivalMax: 0.804,
  rivalTauDays: 26.931,
  choiceWidth: 0.16,
  joinRatePerDay: 0.386,
  leaveRatePerDay: 0.35,
  awarenessPeople: 150,
  satTauUpHours: 30,
  satTauDownHours: 10,
  reputationTauDays: 3,
  overheadPerDay: 3_000,
  energyFactor: 0.3,
  maintenanceFactor: 1.955,
  wearDaysIdle: 46.192,
  wearLoadFactor: 2,
  outageChancePerHour: 0.03,
  crowdChancePerHour: 0.03,
  serviceCostFraction: 0.25,
  sellRefund: 0.5,
  taxScale: 1.637,
};

export const params: Params = { ...DEFAULT_PARAMS };

export function setParams(p: Partial<Params>) {
  Object.assign(params, p);
}
