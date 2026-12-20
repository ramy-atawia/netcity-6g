#!/usr/bin/env python3
"""Slot-twin graphs for A+, B+, and C. Letter tables are not written."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from twin.campaign import load_cfg, slot_sets
from twin.model import Twin

ROOT = Path(__file__).resolve().parent
FREEZE = ROOT / "campaign_freeze.json"
FIG = ROOT / "figures"

GREEN = "#1B7F4E"
AMBER = "#C47B2B"
GREY = "#B4B4B4"
INK = "#1A1A1A"


def collect(n_runs: int, seed_base: int) -> dict:
    cfg = load_cfg(FREEZE, "S1_short_list")
    twin = Twin(cfg)
    q_min = float(cfg["caps"]["q_min"])
    names = ("A", "A+", "B", "B+", "C")
    buckets = {name: {"q": [], "k": []} for name in names}
    clouds = {
        "a_miss": {"q": [], "k": []},
        "b_miss": {"q": [], "k": []},
        "ap_miss": {"q": [], "k": []},
        "bp_miss": {"q": [], "k": []},
        "green": {"q": [], "k": []},
    }
    cov_mean = []
    cov_sat = []
    snr_gap = []
    tallies = {
        name: {"n": 0, "cash_fail": 0, "demand_fail": 0, "tech_fail": 0, "q_sum": 0.0, "k_sum": 0.0}
        for name in names
    }

    for i in range(n_runs):
        seed = seed_base + i
        high = twin.evaluate(seed, "slot")
        sets = slot_sets(high)
        q = high["q_mean"]
        k = high["k_h"]
        cash_ok = high["cash_ok"]
        cov_mean.append(float(high["q_cov"].mean()))
        cov_sat.append(float((high["q_cov"] >= 0.999).mean()))
        both = sets["C"]
        if int(both.sum()) > 0:
            snr_gap.append(float((high["q_snr"][both] - q[both]).mean()))
        a_miss = sets["A"] & ~sets["C"]
        b_miss = sets["B"] & ~sets["C"] & ~a_miss
        ap_miss = sets["A+"] & ~sets["C"]
        bp_miss = sets["B+"] & ~sets["C"] & ~ap_miss
        for name in names:
            mask = sets[name]
            n = int(mask.sum())
            tallies[name]["n"] += n
            if n == 0:
                continue
            tallies[name]["cash_fail"] += int((~cash_ok[mask]).sum())
            tallies[name]["demand_fail"] += int((q[mask] < q_min).sum())
            tallies[name]["tech_fail"] += int((~high["tech_ok"][mask]).sum())
            tallies[name]["q_sum"] += float(q[mask].sum())
            tallies[name]["k_sum"] += float(k[mask].sum())
            buckets[name]["q"].append(q[mask])
            buckets[name]["k"].append(k[mask])
        for key, mask in (
            ("a_miss", a_miss),
            ("b_miss", b_miss),
            ("ap_miss", ap_miss),
            ("bp_miss", bp_miss),
        ):
            if int(mask.sum()):
                clouds[key]["q"].append(q[mask])
                clouds[key]["k"].append(k[mask])
        if int(both.sum()):
            clouds["green"]["q"].append(q[both])
            clouds["green"]["k"].append(k[both])
        print(f"seed {seed} done", flush=True)

    def cat(parts: list[np.ndarray]) -> np.ndarray:
        if not parts:
            return np.zeros(0)
        return np.concatenate(parts)

    series = {name: {"q": cat(buckets[name]["q"]), "k": cat(buckets[name]["k"])} for name in names}
    cloud = {key: {"q": cat(clouds[key]["q"]), "k": cat(clouds[key]["k"])} for key in clouds}
    summary = {
        "scenario": "S1_short_list",
        "fidelity": "slot",
        "n_runs": n_runs,
        "seed_base": seed_base,
        "n_candidates": twin.n,
        "q_min": q_min,
        "q_cov_mean": float(np.mean(cov_mean)) if cov_mean else None,
        "q_cov_saturated_share": float(np.mean(cov_sat)) if cov_sat else None,
        "mean_q_snr_minus_q_on_C": float(np.mean(snr_gap)) if snr_gap else None,
        "definitions": cfg.get("smarter_baselines", {}),
    }
    for name, row in tallies.items():
        n = row["n"]
        summary[name] = {
            "n_accepted_plans": n,
            "cash_fail_share": (row["cash_fail"] / n) if n else None,
            "demand_fail_share": (row["demand_fail"] / n) if n else None,
            "tech_fail_share": (row["tech_fail"] / n) if n else None,
            "mean_q": (row["q_sum"] / n) if n else None,
            "mean_K_H": (row["k_sum"] / n) if n else None,
        }
    return {"summary": summary, "series": series, "cloud": cloud, "q_min": q_min}


def _style() -> None:
    plt.rcParams.update(
        {
            "font.size": 11,
            "axes.titlesize": 13,
            "axes.labelsize": 12,
            "figure.facecolor": "white",
            "axes.facecolor": "white",
            "axes.edgecolor": INK,
            "text.color": INK,
            "axes.labelcolor": INK,
            "xtick.color": INK,
            "ytick.color": INK,
        }
    )


def _pct(share: float | None) -> str:
    if share is None:
        return "n/a"
    return f"{100.0 * share:.1f}%"


def draw(payload: dict, out_dir: Path) -> None:
    _style()
    summary = payload["summary"]
    series = payload["series"]
    cloud = payload["cloud"]
    q_min = payload["q_min"]
    out_dir.mkdir(parents=True, exist_ok=True)

    a_fail = summary["A+"]["cash_fail_share"]
    b_fail = summary["B+"]["demand_fail_share"]

    fig, ax = plt.subplots(figsize=(7.2, 4.4))
    k_a = series["A"]["k"]
    k_ap = series["A+"]["k"]
    same_cash = (
        summary["A+"]["n_accepted_plans"] == summary["C"]["n_accepted_plans"]
        and summary["A+"]["mean_K_H"] == summary["C"]["mean_K_H"]
    )
    present = [arr for arr in (k_a, k_ap) if len(arr)]
    lo = min([float(arr.min()) for arr in present] + [0.0])
    hi = max([float(arr.max()) for arr in present] + [1.0])
    bins = np.linspace(lo, hi, 28)
    if len(k_a):
        ax.hist(k_a, bins=bins, color="#D9D9D9", label="A ignores cash", zorder=1)
    if len(k_ap):
        label = "A+ and C, same plans" if same_cash else "A+ static reserve"
        ax.hist(k_ap, bins=bins, color=GREEN, label=label, zorder=2)
    ax.axvline(0.0, color=INK, linewidth=1.0, zorder=4)
    ax.set_xlabel("End cash")
    ax.set_ylabel("Plans")
    ax.set_title(
        f"A cash misses: {_pct(summary['A']['cash_fail_share'])}.  A+ cash misses: {_pct(a_fail)}"
    )
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(out_dir / "aplus_cash.png", dpi=160)
    fig.savefig(out_dir / "aplus_cash.pdf")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(7.2, 4.4))
    q_b = series["B"]["q"]
    q_bp = series["B+"]["q"]
    q_c = series["C"]["q"]
    bins = np.linspace(0.0, 1.0, 21)
    if len(q_b):
        ax.hist(q_b, bins=bins, color="#D9D9D9", label="B fixed quality score", zorder=1)
    if len(q_bp):
        ax.hist(q_bp, bins=bins, color="#4C5C6B", label="B+ noise-limited score", zorder=2)
    if len(q_c):
        counts, edges = np.histogram(q_c, bins=bins)
        start = int(np.argmax(counts > 0))
        ax.step(
            edges[start:],
            np.r_[counts[start:], counts[-1]],
            where="post",
            color=GREEN,
            linewidth=1.8,
            label="C joint",
            zorder=3,
        )
    ax.axvline(q_min, color=INK, linestyle="--", linewidth=1.0, zorder=4)
    ax.set_xlabel("Served demand")
    ax.set_ylabel("Plans")
    ax.set_xlim(0.0, 1.0)
    ax.set_title(
        f"B demand misses: {_pct(summary['B']['demand_fail_share'])}.  B+ demand misses: {_pct(b_fail)}"
    )
    ax.legend(frameon=False, loc="upper left")
    fig.tight_layout()
    fig.savefig(out_dir / "bplus_demand.png", dpi=160)
    fig.savefig(out_dir / "bplus_demand.pdf")
    plt.close(fig)

    fig, ax = plt.subplots(figsize=(7.6, 4.8))
    if len(cloud["b_miss"]["k"]):
        ax.scatter(cloud["b_miss"]["k"], cloud["b_miss"]["q"], s=10, c=GREY, alpha=0.28, linewidths=0, label="B only — fixed score", zorder=2)
    if len(cloud["a_miss"]["k"]):
        ax.scatter(cloud["a_miss"]["k"], cloud["a_miss"]["q"], s=16, c=AMBER, alpha=0.75, linewidths=0, label="A only — cash ignored", zorder=3)
    if len(cloud["green"]["k"]):
        ax.scatter(cloud["green"]["k"], cloud["green"]["q"], s=14, c=GREEN, alpha=0.4, linewidths=0, label="C — both real maps", zorder=3)
    if len(cloud["bp_miss"]["k"]):
        ax.scatter(cloud["bp_miss"]["k"], cloud["bp_miss"]["q"], s=28, c="#1F2A33", alpha=0.9, linewidths=0, label="B+ only", zorder=5)
    if len(cloud["ap_miss"]["k"]):
        ax.scatter(cloud["ap_miss"]["k"], cloud["ap_miss"]["q"], s=28, c="#8C3B00", alpha=0.9, linewidths=0, label="A+ only", zorder=6)
    ax.axvline(0.0, color=INK, linewidth=1.0, zorder=1)
    ax.axhline(q_min, color=INK, linestyle="--", linewidth=1.0, zorder=1)
    ax.set_xlabel("End cash")
    ax.set_ylabel("Served demand")
    ax.set_title(
        f"Outside C: A+ {len(cloud['ap_miss']['k'])} plans, B+ {len(cloud['bp_miss']['k'])} plans"
    )
    ax.legend(frameon=False, ncol=2, loc="upper center", bbox_to_anchor=(0.5, -0.16))
    fig.tight_layout()
    fig.subplots_adjust(bottom=0.22)
    fig.savefig(out_dir / "c_vs_smarter.png", dpi=160)
    fig.savefig(out_dir / "c_vs_smarter.pdf")
    plt.close(fig)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--seeds", type=int, default=None)
    args = parser.parse_args()
    freeze = json.loads(FREEZE.read_text())
    n_runs = args.seeds if args.seeds is not None else int(freeze["n_runs"])
    payload = collect(n_runs, int(freeze["seed_base"]))
    draw(payload, FIG)
    out = ROOT / "pinned_runs" / "smarter_S1_slot.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload["summary"], indent=2))
    print(json.dumps(payload["summary"], indent=2))


if __name__ == "__main__":
    main()
