#!/usr/bin/env python3
"""Enumeration sizes and Campi–Garatti sample sizes for the declared formulation.

The curves are exact counts. They are not outputs of a network simulator.
Run from the repository root:

    python3 analysis/scalability_curve.py
"""

from __future__ import annotations

import math
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

ROOT = Path(__file__).resolve().parent
FIG = ROOT / "figures"
FIG.mkdir(parents=True, exist_ok=True)

# Declared discretization. Continuous boxes are replaced by these level counts.
# Linear constraints (power box, association simplex, spectrum pool) are enforced
# before an NDT evaluation. Only domain-feasible tuples are counted.
L_POWER = 5
L_POOL = 4  # spectrum quanta; sum of quanta across cells and slices is at most this
L_HO = 3  # levels for each of hysteresis, time-to-trigger, A3 offset
N_HO_PARAMS = 3
RHO = 10  # users per cell on the primary curve
BETA = 1e-2
N_SWEEP = list(range(1, 41))
BUDGETS = (10**4, 10**6, 10**8, 10**12)


def n_edges_tree(n: int) -> int:
    """Smallest connected neighbor graph."""
    return 0 if n <= 1 else n - 1


def n_edges_planar(n: int) -> int:
    """Maximal planar graph, an upper bound on a noncrossing cluster."""
    if n <= 1:
        return 0
    if n == 2:
        return 1
    return 3 * n - 6


def log10_comb(n: int, k: int) -> float:
    if k < 0 or k > n:
        return float("-inf")
    k = min(k, n - k)
    total = 0.0
    for i in range(k):
        total += math.log10(n - i) - math.log10(i + 1)
    return total


def log10_power(n: int, levels: int = L_POWER) -> float:
    return n * math.log10(levels)


def log10_association(n: int, rho: int = RHO) -> float:
    # Each of rho*n users picks one of n cells. At n=1 the count is 1.
    if n <= 1:
        return 0.0
    return rho * n * math.log10(n)


def log10_spectrum(n: int, quanta: int = L_POOL) -> float:
    # Nonnegative integers z_1+...+z_{2n} <= quanta. Upper bounds do not bind.
    # Count = C(quanta + 2n, 2n).
    m = 2 * n
    return log10_comb(quanta + m, m)


def log10_handover(n: int, edges) -> float:
    e = edges(n)
    # Three parameters per edge, L_HO levels each, all inside the box.
    return N_HO_PARAMS * e * math.log10(L_HO)


def log10_fast(n: int) -> float:
    """Power and spectrum. Re-solved every slot with association held fixed."""
    return log10_power(n) + log10_spectrum(n)


def log10_slow(n: int, rho: int = RHO, edges=n_edges_tree) -> float:
    """Association and handover. Held across many slots."""
    return log10_association(n, rho) + log10_handover(n, edges)


def log10_joint(n: int, rho: int = RHO, edges=n_edges_tree) -> float:
    """Product of the two timescales. Paid only if every fast candidate is crossed with every slow one."""
    return log10_fast(n) + log10_slow(n, rho, edges)


def largest_n(budget: float, log10_size, n_max: int = 200) -> int:
    cap = math.log10(budget)
    best = 0
    for n in range(1, n_max + 1):
        if log10_size(n) <= cap + 1e-9:
            best = n
        else:
            break
    return best


def log_binom(n: int, k: int) -> float:
    return math.lgamma(n + 1) - math.lgamma(k + 1) - math.lgamma(n - k + 1)


def logsumexp(values: list[float]) -> float:
    peak = max(values)
    return peak + math.log(sum(math.exp(v - peak) for v in values))


def log_scenario_tail(n_samples: int, n_vars: int, eps: float) -> float:
    """log P(Bin(n_samples, eps) <= n_vars-1), the Campi–Garatti 2008 tail."""
    if n_vars <= 0:
        return float("-inf")
    if n_samples < n_vars:
        return 0.0  # the sum covers the whole distribution or more; bound is 1
    log_eps = math.log(eps)
    log_one = math.log(1.0 - eps)
    logs = [
        log_binom(n_samples, i) + i * log_eps + (n_samples - i) * log_one
        for i in range(n_vars)
    ]
    return logsumexp(logs)


def min_scenarios(n_vars: int, eps: float, beta: float = BETA) -> int:
    """Smallest N such that the Campi–Garatti tail is at most beta."""
    if n_vars <= 0:
        return 0
    log_beta = math.log(beta)

    def ok(n_samples: int) -> bool:
        return log_scenario_tail(n_samples, n_vars, eps) <= log_beta

    lo = n_vars
    hi = max(n_vars + 1, math.ceil((2.0 / eps) * (n_vars + math.log(1.0 / beta))))
    guard = 0
    while not ok(hi):
        hi *= 2
        guard += 1
        if guard > 40:
            raise RuntimeError(f"scenario search did not bound n={n_vars}, eps={eps}")
    while lo < hi:
        mid = (lo + hi) // 2
        if ok(mid):
            hi = mid
        else:
            lo = mid + 1
    return lo


def decision_dimension(n: int, rho: int = RHO) -> dict[str, int]:
    """Free variables after linear equalities are removed."""
    users = rho * n
    association_free = users * (n - 1)  # one equality per user
    power = n
    spectrum = 2 * n
    handover = N_HO_PARAMS * n_edges_tree(n)
    return {
        "power": power,
        "association_free": association_free,
        "spectrum": spectrum,
        "handover": handover,
        "fast": power + spectrum,
        "slow": association_free + handover,
        "joint": power + association_free + spectrum + handover,
    }


def write_table(path: Path) -> str:
    columns = [3, 7, 19]
    blocks = [
        ("Fast: power, 5 levels", log10_power),
        ("Fast: spectrum, pool-feasible", log10_spectrum),
        ("Fast: power and spectrum", log10_fast),
        ("Slow: association, 10 users/cell", log10_association),
        ("Slow: handover, tree", lambda n: log10_handover(n, n_edges_tree)),
        ("Slow: association and handover", log10_slow),
        ("Product of the two timescales", log10_joint),
    ]
    lines = [
        r"\begin{tabular}{lrrrrrr}",
        r"\hline",
        r"Block & $\log_{10}|G(3)|$ & $\log_{10}|G(7)|$ & $\log_{10}|G(19)|$ & $N(10^{4})$ & $N(10^{6})$ & $N(10^{8})$ \\",
        r"\hline",
    ]
    plain = []
    for name, fn in blocks:
        logs = [fn(n) for n in columns]
        ns = [largest_n(b, fn) for b in (1e4, 1e6, 1e8)]
        cells = " & ".join(f"{v:.2f}" for v in logs)
        ncells = " & ".join(str(v) for v in ns)
        lines.append(f"{name} & {cells} & {ncells} \\\\")
        plain.append((name, logs, ns))
    lines += [r"\hline", r"\end{tabular}", ""]
    path.write_text("\n".join(lines))
    return "\n".join(
        f"{name}: log10@3,7,19={['%.3f' % v for v in logs]} largest@1e4,1e6,1e8={ns}"
        for name, logs, ns in plain
    )


def assert_counts() -> None:
    assert math.isclose(log10_power(5), math.log10(5**5))
    assert math.isclose(log10_association(2, 10), 20 * math.log10(2))
    assert largest_n(5**5, log10_power) == 5
    assert largest_n(5**5 - 1, log10_power) == 4
    # n=1: (1-eps)^N <= beta
    eps, beta = 0.05, 0.01
    expected = math.ceil(math.log(beta) / math.log(1 - eps) - 1e-12)
    got = min_scenarios(1, eps, beta)
    assert got == expected, (got, expected)
    # More variables require at least as many scenarios.
    assert min_scenarios(4, eps, beta) >= got
    # Tighter risk requires at least as many scenarios.
    assert min_scenarios(3, 0.01, beta) >= min_scenarios(3, 0.05, beta)
    assert math.isclose(log10_fast(1), math.log10(75))
    assert math.isclose(log10_fast(2), math.log10(1_750))
    assert math.isclose(log10_slow(1), 0.0)
    assert math.isclose(log10_slow(2), math.log10(28_311_552))
    assert math.isclose(log10_joint(1), math.log10(75))
    assert math.isclose(log10_joint(2), log10_fast(2) + log10_slow(2))
    assert math.isclose(log10_joint(2), math.log10(49_545_216_000))
    assert math.isclose(expected_attempts(0.5), 2.0)


def style() -> None:
    plt.rcParams.update(
        {
            "font.family": "DejaVu Serif",
            "font.size": 11,
            "axes.labelsize": 12,
            "legend.fontsize": 8.5,
            "axes.spines.top": False,
            "axes.spines.right": False,
            "figure.dpi": 140,
            "savefig.bbox": "tight",
        }
    )


def save(fig: plt.Figure, stem: str) -> None:
    fig.savefig(FIG / f"{stem}.pdf")
    fig.savefig(FIG / f"{stem}.png")
    plt.close(fig)


def plot_grid_vs_cells() -> None:
    style()
    fig, axes = plt.subplots(1, 2, figsize=(9.6, 4.8), sharey=True)
    slow = [
        ("Association", log10_association, "#D55E00", 1.6),
        ("Handover", lambda n: log10_handover(n, n_edges_tree), "#E69F00", 1.6),
        ("Slow, both", log10_slow, "#D55E00", 2.6),
    ]
    fast = [
        ("Power", log10_power, "#0072B2", 1.6),
        ("Spectrum", log10_spectrum, "#56B4E9", 1.6),
        ("Fast, both", log10_fast, "#0072B2", 2.6),
    ]
    xs = N_SWEEP
    for ax, series, title in (
        (axes[0], slow, "Slow: association and handover"),
        (axes[1], fast, "Fast: power and spectrum"),
    ):
        for label, fn, color, width in series:
            ax.plot(xs, [fn(n) for n in xs], label=label, color=color, lw=width)
        ax.plot(xs, [log10_joint(n) for n in xs], label="Product of both timescales", color="#000000", lw=1.2, ls="--")
        for budget in (1e4, 1e8):
            ax.axhline(math.log10(budget), color="#666666", ls=":", lw=0.8)
        ax.set_xlim(1, 20)
        ax.set_ylim(0, 36)
        ax.set_xlabel("Cells $N$")
        ax.set_title(title, fontsize=11)
        ax.legend(
            loc="upper center",
            bbox_to_anchor=(0.5, -0.22),
            ncol=2,
            frameon=False,
            fontsize=8,
        )
    axes[0].set_ylabel(r"$\log_{10}$ of domain-feasible grid size")
    axes[1].text(12.5, math.log10(1e4) - 1.6, r"budget $10^{4}$", fontsize=8, color="#444444")
    axes[1].text(12.5, math.log10(1e8) + 0.45, r"budget $10^{8}$", fontsize=8, color="#444444")
    fig.tight_layout()
    fig.subplots_adjust(bottom=0.24)
    save(fig, "grid_vs_cells")


def plot_cells_vs_budget() -> None:
    style()
    fig, axes = plt.subplots(1, 2, figsize=(9.4, 4.4))
    budgets = [10 ** (e / 4) for e in range(8, 73)]  # 1e2 .. 1e18
    left = [
        ("Fast: power and spectrum", log10_fast, "#0072B2"),
        ("Slow: association and handover", log10_slow, "#D55E00"),
        ("Product of both timescales", log10_joint, "#000000"),
    ]
    ax = axes[0]
    for label, fn, color in left:
        ys = [largest_n(b, fn, n_max=80) for b in budgets]
        ax.plot(budgets, ys, label=label, color=color, lw=2)
    ax.set_xscale("log")
    ax.set_xlabel("High-fidelity evaluation budget")
    ax.set_ylabel("Largest feasibly enumerable $N$")
    ax.set_ylim(0, 28)
    ax.legend(loc="upper left", frameon=False)
    ax.set_title("Fast grid, slow grid, and their product")

    ax = axes[1]
    rhos = list(range(1, 21))
    for budget, color in (
        (1e4, "#0072B2"),
        (1e6, "#009E73"),
        (1e8, "#E69F00"),
        (1e12, "#D55E00"),
    ):
        ys = [largest_n(budget, lambda n, r=rho: log10_association(n, r)) for rho in rhos]
        ax.plot(rhos, ys, label=rf"$B=10^{{{int(math.log10(budget))}}}$", color=color, lw=2)
    ax.set_xlabel("Users per cell")
    ax.set_ylabel("Largest feasibly enumerable $N$")
    ax.set_xlim(1, 20)
    ax.legend(loc="upper right", frameon=False)
    ax.set_title("Slow association, sweep over load")
    fig.tight_layout()
    save(fig, "cells_vs_budget")


# One-shot hit rates from published evaluations. Each rate is the fraction of
# instances on which the reported output matched that paper's reference.
# They are not measurements on G(N), and they are not a function of N.
PUBLISHED_HITS = (
    # option, table label, hit rate, what the paper counted
    ("B", r"GPT-5.1, NLCO small, direct exact", 0.909, "NLCO Set-S accuracy"),
    ("B", r"GPT-5.1, NLCO large, direct exact", 0.572, "NLCO Set-L accuracy"),
    ("B", r"GPT-5.2-pro, ConstraintBench, within 0.1\%", 0.305, "joint feasibility and 0.1% optimality"),
    ("C", r"Gemini 3 Flash, NLCO large, solver code", 0.8377, "Set-L solver-code accuracy"),
    ("C", r"GPT-5.2, OptiVerse average", 0.5520, "mean accuracy over 1,000 problems"),
    ("C", r"GPT-5.2, OptiVerse hard", 0.2533, "hard-split accuracy"),
)


def expected_attempts(hit_rate: float) -> float:
    """Geometric expectation of independent trials until the first hit."""
    if not 0.0 < hit_rate <= 1.0:
        raise ValueError(hit_rate)
    return 1.0 / hit_rate


def write_three_options_table(path: Path) -> str:
    lines = [
        r"\begin{tabular}{llrr}",
        r"\hline",
        r"Option & Published operating point & Hit rate & Expected attempts \\",
        r"\hline",
    ]
    plain = []
    for option, label, rate, _note in PUBLISHED_HITS:
        attempts = expected_attempts(rate)
        lines.append(f"{option} & {label} & {100 * rate:.1f}\\% & {attempts:.2f} \\\\")
        plain.append(f"{option} {label}: q={rate:.4f} E={attempts:.3f}")
    lines += [r"\hline", r"\end{tabular}", ""]
    path.write_text("\n".join(lines))
    return "\n".join(plain)


def plot_three_options() -> None:
    """One scatter of exact accuracy on the same NLCO instances.

    The horizontal axis is the benchmark tier, shared by all three options.
    Small, medium, and large are the three sizes of each combinatorial problem
    in Jiang et al., arXiv:2602.02188. A traveling-salesman instance in those
    tiers has 5-10, 11-15, and 16-25 cities. The other problems use the
    matching tier in items, jobs, or vertices.
    Circles: the model writes the decision. Squares: the same model writes
    solver code. Solver code was published only for the large tier.
    The reference line is the solver answer those accuracies are scored against.
    """
    from matplotlib.lines import Line2D

    style()
    # (small, medium, large) exact accuracy. Solver entry is large-tier code only.
    series = [
        ("GPT-5.1", "#0072B2", (90.9, 72.8, 57.2), 76.9),
        ("Claude Sonnet 4.5", "#D55E00", (89.0, 70.4, 53.0), 80.9),
        ("Gemini 3 Flash", "#009E73", (91.6, 76.8, 60.9), 83.8),
        ("o4-mini", "#CC79A7", (89.3, 70.7, 53.1), 56.5),
        ("DeepSeek-V3.2", "#E69F00", (72.1, 47.7, 31.1), None),
    ]
    tiers = (0, 1, 2)
    offsets = (-0.16, -0.08, 0.0, 0.08, 0.16)

    fig, ax = plt.subplots(figsize=(8.4, 5.4))
    ax.plot(tiers, (100, 100, 100), color="#000000", lw=1.4, zorder=1)
    ax.scatter(tiers, (100, 100, 100), s=42, color="#000000", zorder=2)

    for (name, color, acc, solver), shift in zip(series, offsets):
        xs = [t + shift for t in tiers]
        ax.plot(xs, acc, color=color, lw=1.8, zorder=2)
        ax.scatter(xs, acc, s=36, color=color, zorder=3)
        if solver is not None:
            ax.scatter(
                [2 + shift],
                [solver],
                s=70,
                marker="s",
                facecolors="none",
                edgecolors=color,
                linewidths=1.6,
                zorder=4,
            )

    ax.set_xlim(-0.45, 2.45)
    ax.set_ylim(0, 112)
    ax.set_xticks(list(tiers))
    ax.set_xticklabels(
        [
            "Small\n5–10 cities",
            "Medium\n11–15 cities",
            "Large\n16–25 cities",
        ]
    )
    ax.set_ylabel("Exact accuracy on the same instances (%)")
    ax.set_xlabel("Problem size")
    fig.legend(
        handles=[
            Line2D([0], [0], color="#000000", marker="o", lw=1.4, label="Reference solver"),
            Line2D(
                [0],
                [0],
                color="#444444",
                marker="s",
                lw=0,
                markerfacecolor="none",
                markeredgewidth=1.4,
                markersize=8,
                label="Solver code, large only",
            ),
            *[Line2D([0], [0], color=color, marker="o", lw=1.8, label=name) for name, color, _a, _s in series],
        ],
        loc="upper center",
        bbox_to_anchor=(0.5, 1.0),
        ncol=4,
        frameon=False,
        fontsize=8,
    )
    fig.tight_layout()
    fig.subplots_adjust(top=0.84)
    save(fig, "three_options")


def plot_scenarios() -> None:
    style()
    fig, axes = plt.subplots(1, 2, figsize=(9.4, 4.4))
    cells = [1, 2, 3, 5, 7, 10, 15, 19]
    ax = axes[0]
    for eps, color in ((0.10, "#0072B2"), (0.05, "#009E73"), (0.01, "#D55E00")):
        ys = [min_scenarios(decision_dimension(n)["fast"], eps) for n in cells]
        ax.plot(cells, ys, marker="o", ms=4, lw=2, color=color, label=rf"$\varepsilon={eps:.2f}$")
    ax.set_xlabel(r"Cells $N$ (fast variables, $3N$)")
    ax.set_ylabel("Scenarios required")
    ax.legend(loc="upper left")
    ax.set_title(r"Fast dimension, $\beta=10^{-2}$")

    ax = axes[1]
    epsilons = [0.1, 0.05, 0.02, 0.01, 0.005]
    for n, color in ((3, "#0072B2"), (7, "#E69F00"), (19, "#D55E00")):
        dim = decision_dimension(n)["fast"]
        ys = [min_scenarios(dim, eps) for eps in epsilons]
        ax.plot(
            epsilons,
            ys,
            marker="o",
            ms=4,
            lw=2,
            color=color,
            label=f"{n} cells, {dim} fast variables",
        )
    ax.set_xscale("log")
    ax.set_yscale("log")
    ax.set_xlabel(r"Violation level $\varepsilon$")
    ax.set_ylabel("Scenarios required")
    ax.legend(loc="upper right")
    ax.set_title(r"Fast dimension, $\beta=10^{-2}$")
    fig.tight_layout()
    save(fig, "scenario_samples")


def write_scenario_table(path: Path) -> str:
    rows = []
    lines = [
        r"\begin{tabular}{rrrr}",
        r"\hline",
        r"Cells & Fast vars & Slow vars & Scenarios (fast, $\varepsilon=0.05$) \\",
        r"\hline",
    ]
    plain = []
    for n in (3, 7, 19):
        dim = decision_dimension(n)
        sf = min_scenarios(dim["fast"], 0.05)
        lines.append(f"{n} & {dim['fast']} & {dim['slow']} & {sf} \\\\")
        plain.append(f"N={n} fast_vars={dim['fast']} slow_vars={dim['slow']} scen_fast={sf}")
    lines += [r"\hline", r"\end{tabular}", ""]
    path.write_text("\n".join(lines))
    return "\n".join(plain)


def main() -> None:
    assert_counts()
    print(write_table(ROOT / "grid_table.tex"))
    print(write_scenario_table(ROOT / "scenario_table.tex"))
    print(write_three_options_table(ROOT / "three_options_table.tex"))
    plot_grid_vs_cells()
    plot_cells_vs_budget()
    plot_scenarios()
    plot_three_options()
    print("wrote figures to", FIG)


if __name__ == "__main__":
    main()
