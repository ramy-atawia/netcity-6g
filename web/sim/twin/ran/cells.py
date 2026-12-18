"""Base-station (gNB / 6G sub-THz access point) definitions and power model."""

from __future__ import annotations

from dataclasses import dataclass, field

SLICES = ("eMBB", "URLLC", "mMTC")


@dataclass(frozen=True)
class CellType:
    key: str
    label: str
    band: str
    fc_ghz: float
    bw_mhz: float
    tx_dbm: float
    gain_dbi: float
    height: float
    scenario: int  # 0 UMa, 1 UMi
    max_se: float
    air_latency_ms: float
    min_sinr_db: float  # below this the band is not usable for access
    priority: int  # higher bands preferred when usable
    p0_w: float  # EARTH model static power
    dp: float  # EARTH model load slope
    pmax_w: float
    psleep_w: float
    capex: int
    nominal_radius: float


CELL_TYPES: dict[str, CellType] = {
    "macro": CellType("macro", "Macro gNB", "n78 3.5 GHz", 3.5, 100, 46, 17, 28, 0, 7.4, 2.5, -7, 0,
                      130.0, 4.7, 40.0, 75.0, 250_000, 650),
    "small": CellType("small", "mmWave small cell", "n257 28 GHz", 28.0, 400, 33, 26, 8, 1, 6.2, 1.0, -3, 1,
                      56.0, 2.6, 6.3, 39.0, 60_000, 220),
    "subthz": CellType("subthz", "6G sub-THz AP", "D-band 140 GHz", 140.0, 2000, 24, 32, 6, 1, 5.5, 0.25, 0, 2,
                       38.0, 2.0, 2.0, 22.0, 35_000, 90),
}


@dataclass
class Cell:
    cid: int
    ctype: CellType
    x: float
    y: float
    height: float
    name: str
    sleeping: bool = False
    failed: bool = False
    cio_db: float = 0.0
    tx_boost_db: float = 0.0
    slice_share: dict[str, float] = field(default_factory=lambda: {"eMBB": 0.7, "URLLC": 0.2, "mMTC": 0.1})
    prb_util: float = 0.0
    slice_util: dict[str, float] = field(default_factory=lambda: {s: 0.0 for s in SLICES})
    n_ues: int = 0
    throughput_mbps: float = 0.0
    demand_mbps: float = 0.0
    power_w: float = 0.0
    urllc_latency_ms: float = 0.0
    failed_for: float = 0.0
    sleep_since: float = 0.0
    history_util: list[float] = field(default_factory=list)
    build_left: float = 0.0

    @property
    def active(self) -> bool:
        return not self.sleeping and not self.failed and self.build_left <= 0

    def capacity_mbps(self, se: float = 4.0) -> float:
        return self.ctype.bw_mhz * se

    def compute_power(self) -> float:
        t = self.ctype
        if self.failed or self.build_left > 0:
            self.power_w = 0.0
        elif self.sleeping:
            self.power_w = t.psleep_w
        else:
            boost = 10 ** (self.tx_boost_db / 10)
            self.power_w = t.p0_w + t.dp * t.pmax_w * boost * max(self.prb_util, 0.05)
        return self.power_w

    def to_json(self) -> dict:
        return {
            "id": self.cid,
            "name": self.name,
            "type": self.ctype.key,
            "band": self.ctype.band,
            "x": round(self.x, 1),
            "y": round(self.y, 1),
            "height": round(self.height, 1),
            "sleeping": self.sleeping,
            "failed": self.failed,
            "buildLeft": round(self.build_left, 1),
            "cio": round(self.cio_db, 1),
            "txBoost": round(self.tx_boost_db, 1),
            "sliceShare": {k: round(v, 3) for k, v in self.slice_share.items()},
            "sliceUtil": {k: round(v, 3) for k, v in self.slice_util.items()},
            "util": round(self.prb_util, 3),
            "ues": self.n_ues,
            "thr": round(self.throughput_mbps, 1),
            "demand": round(self.demand_mbps, 1),
            "power": round(self.power_w, 1),
            "urllcLatency": round(self.urllc_latency_ms, 2),
        }
