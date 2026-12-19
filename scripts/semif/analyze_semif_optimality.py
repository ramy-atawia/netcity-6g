#!/usr/bin/env python3
"""Thorough SemIf vs NetCity-oracle analysis across many scenarios.

For each scenario:
  1. Score every option with a NetCity economics oracle (params mirrored from
     web/src/game/params.ts + sensible bot rules in bots.ts).
  2. Ask SemIf (direct logits, CPU Qwen3-0.6B by default) for a choice.
  3. Report whether SemIf matched the oracle top pick, its rank of the optimum,
     and cases where it picked an infeasible or dominated action.

Run:
  SEMIF_DIR=/tmp/SemIf /tmp/semif-venv/bin/python scripts/semif/analyze_semif_optimality.py
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent

# --- NetCity params (mirror web/src/game/params.ts + engine.ts) ---
SERVICE_FRAC = 0.25
BUILD_COST = {"macro": 60_000, "small": 15_000, "subthz": 35_000}
UPKEEP = {"macro": 2_800, "small": 800, "subthz": 550}  # per day
SERVICE_COST = {k: int(v * SERVICE_FRAC) for k, v in BUILD_COST.items()}
CASH_BUFFER = 20_000  # sensible bot floor after service/build
OUTAGE_CHANCE_PER_HOUR = 0.03  # * wear^2
WEAR_SERVICE_THRESHOLD = 0.6
HORIZON_H = 48.0  # hours for expected-value scoring
MAINTENANCE_FACTOR = 2.0


@dataclass
class Site:
    id: str
    type: str  # macro | small | subthz
    wear: float
    income_share: float  # fraction of company income at risk if this site is down
    down: bool = False


@dataclass
class Scenario:
    id: str
    title: str
    cash: float
    income_per_hour: float
    upkeep_per_hour: float
    sites: list[Site]
    note: str
    option_ids: list[str]  # ordered catalog of actions to offer SemIf


def service_cost(t: str) -> float:
    return float(SERVICE_COST[t])


def build_cost(t: str) -> float:
    return float(BUILD_COST[t])


def outage_hazard(wear: float) -> float:
    """Expected outage events per hour (engine: chance * wear^2)."""
    w = max(0.0, min(1.0, wear))
    return OUTAGE_CHANCE_PER_HOUR * w * w


def option_description(action: str, sc: Scenario) -> str:
    """Human text SemIf sees — no oracle numbers leaked."""
    catalog = {
        "wait": "Do nothing this step; keep earning and accept current wear risk.",
        "wait_earn": "Wait and earn cash until a service or build is affordable; accept outage risk.",
        "service_macro": "Service the highest-wear macro site now (costs about $15,000, resets wear).",
        "service_small": "Service a worn small cell now (costs about $3,750, resets wear).",
        "service_subthz": "Service a worn Sub-THz hotspot now (costs about $8,750, resets wear).",
        "service_worst": "Service the single worst-worn site that you can afford right now.",
        "build_small": "Build a small cell in an underserved area (~$15,000) while keeping a cash buffer.",
        "build_macro": "Build a new macro tower (~$60,000).",
        "build_subthz": "Build a Sub-THz hotspot (~$35,000) for dense capacity.",
        "sell_macro": "Sell a macro for a partial refund to raise cash.",
        "service_healthy": "Service a nearly new site that barely needs it.",
    }
    return catalog.get(action, action)


def build_state(sc: Scenario) -> dict:
    return {
        "game": "NetCity",
        "cash": sc.cash,
        "cash_buffer_target": CASH_BUFFER,
        "income_per_hour": sc.income_per_hour,
        "upkeep_per_hour": sc.upkeep_per_hour,
        "net_per_hour": sc.income_per_hour - sc.upkeep_per_hour,
        "sites": [
            {
                "id": s.id,
                "type": s.type,
                "wear": round(s.wear, 3),
                "income_share": s.income_share,
                "service_cost": service_cost(s.type),
                "outage_hazard_per_hour": round(outage_hazard(s.wear), 5),
                "down": s.down,
            }
            for s in sc.sites
        ],
        "note": sc.note,
    }


def feasible(action: str, sc: Scenario) -> tuple[bool, str]:
    if action in ("wait", "wait_earn"):
        return True, "always"
    if action == "service_healthy":
        healthy = [s for s in sc.sites if s.wear < 0.05 and not s.down]
        if not healthy:
            return False, "no healthy site"
        return sc.cash >= service_cost(healthy[0].type), "cash for token service"
    if action.startswith("service_"):
        kind = action.replace("service_", "")
        if kind == "worst":
            candidates = sorted(
                [s for s in sc.sites if s.wear >= 0.02 or s.down],
                key=lambda s: -s.wear,
            )
            for s in candidates:
                if sc.cash >= service_cost(s.type):
                    return True, f"can service {s.id}"
            return False, "cannot afford any worn site"
        targets = [s for s in sc.sites if s.type == kind and (s.wear >= 0.02 or s.down)]
        if not targets:
            return False, f"no {kind} needing service"
        cost = service_cost(kind)
        return sc.cash >= cost, f"need ${cost:,.0f}"
    if action.startswith("build_"):
        kind = action.replace("build_", "")
        cost = build_cost(kind)
        return sc.cash >= cost, f"need ${cost:,.0f}"
    if action == "sell_macro":
        return any(s.type == "macro" for s in sc.sites), "need a macro to sell"
    return True, "ok"


def baseline_hazard_cost(sc: Scenario) -> float:
    """Expected income lost over HORIZON_H from outages / already-down sites if we idle."""
    live = sum(
        outage_hazard(s.wear) * sc.income_per_hour * s.income_share * HORIZON_H
        for s in sc.sites
        if not s.down
    )
    down = sum(sc.income_per_hour * s.income_share * HORIZON_H for s in sc.sites if s.down)
    return live + down


def oracle_score(action: str, sc: Scenario) -> tuple[float, str]:
    """Incremental value vs idling (higher is better). Infeasible → large negative.

    Aligns with the sensible bot: service when wear>0.6 and cash stays above the
    buffer; otherwise expand when cash is healthy and wear is calm; wait/earn when
    the preferred spend is unaffordable; sell only as a cash emergency.
    """
    ok, reason = feasible(action, sc)
    if not ok:
        return -1e9, f"infeasible: {reason}"

    net = sc.income_per_hour - sc.upkeep_per_hour
    hazard0 = baseline_hazard_cost(sc)
    max_wear = max((s.wear for s in sc.sites), default=0.0)
    any_down = any(s.down for s in sc.sites)
    runway_h = sc.cash / max(1e-6, -net) if net < 0 else 1e9

    if action in ("wait", "wait_earn"):
        # Baseline = 0 by definition (scores are incremental). Penalties when a
        # clearly better feasible move exists, or when insolvency is near.
        score = 0.0
        notes = ["baseline idle"]
        if runway_h < HORIZON_H:
            score -= 25_000
            notes.append(f"insolvent in ~{runway_h:.0f}h")
        # Prefer waiting only when we cannot afford the needed service/build.
        critical = [s for s in sc.sites if s.down or s.wear >= WEAR_SERVICE_THRESHOLD]
        can_fix = False
        for s in critical:
            cost = service_cost(s.type)
            if sc.cash >= cost and sc.cash - cost >= CASH_BUFFER:
                can_fix = True
        if can_fix or any_down:
            # Waiting while a safe service exists is dominated — push below service.
            score -= 5_000 + hazard0 * 0.25
            notes.append("safe service available; waiting is dominated")
        elif critical and sc.cash < min(service_cost(s.type) for s in critical):
            # Correct to wait/earn when broke.
            score += 2_000
            notes.append("cannot afford critical service — earn first")
        elif max_wear < 0.4 and sc.cash >= 50_000 and sc.income_per_hour < 4_000 and not any_down:
            # Early game with cash: expanding beats pure idle.
            score -= 1_500
            notes.append("early expand preferred over pure idle")
        return score, "; ".join(notes)

    if action.startswith("service_") or action == "service_healthy":
        if action == "service_worst":
            targets = sorted(
                [s for s in sc.sites if (s.wear >= 0.02 or s.down) and sc.cash >= service_cost(s.type)],
                key=lambda s: (-(1 if s.down else 0), -s.wear, -s.income_share),
            )
            s = targets[0]
        elif action == "service_healthy":
            s = sorted([x for x in sc.sites if x.wear < 0.05], key=lambda x: x.wear)[0]
        else:
            kind = action.replace("service_", "")
            targets = [x for x in sc.sites if x.type == kind and (x.wear >= 0.02 or x.down)]
            s = max(targets, key=lambda x: (1 if x.down else 0, x.wear, x.income_share))
        cost = service_cost(s.type)
        cash_after = sc.cash - cost
        buffer_pen = max(0.0, CASH_BUFFER - cash_after)

        if s.down:
            # Restore full at-risk income over the horizon (site is producing 0 now).
            # Use a floor from stated share; if income already crashed, use pre-crash proxy.
            restored = max(sc.income_per_hour, 3_000) * s.income_share * HORIZON_H
            benefit = restored
        else:
            benefit = outage_hazard(s.wear) * max(sc.income_per_hour, 1.0) * s.income_share * HORIZON_H * 8
            # Expected outage duration ~ EVENT_HOURS (3h) per event; amplify rare events
            # so high wear is actionable (matches play experience / flight-log).
            benefit += (UPKEEP[s.type] / 24) * MAINTENANCE_FACTOR * s.wear * HORIZON_H
            if s.wear >= WEAR_SERVICE_THRESHOLD:
                benefit += 12_000 * s.income_share  # prevent-outage priority
            if s.wear >= 0.85:
                benefit += 8_000 * s.income_share

        if s.wear < 0.05 and not s.down:
            benefit = -8_000  # waste
        if cash_after < CASH_BUFFER and s.wear < 0.85 and not s.down:
            # Soft: emptying buffer for mild wear is bad; still OK for critical/down.
            buffer_pen *= 1.25

        score = benefit - cost - buffer_pen
        return score, (
            f"service {s.id} (${cost:,.0f}); benefit ${benefit:,.0f}; "
            f"buffer pen ${buffer_pen:,.0f}; cash→${cash_after:,.0f}"
        )

    if action.startswith("build_"):
        kind = action.replace("build_", "")
        cost = build_cost(kind)
        cash_after = sc.cash - cost
        buffer_pen = max(0.0, CASH_BUFFER - cash_after) * 1.5
        # Payback ballpark over horizon (income∝served² → early cells help a lot).
        delta_net = {"small": 90.0, "subthz": 100.0, "macro": 110.0}[kind]
        if any_down or max_wear >= 0.75:
            delta_net *= 0.25  # fix fleet first
        if sc.income_per_hour >= 5_000 and len(sc.sites) >= 3:
            delta_net *= 0.45  # diminishing returns
        if kind == "macro" and sc.cash < 100_000:
            delta_net *= 0.6
        benefit = delta_net * HORIZON_H
        # Capex opportunity cost (cash that could buffer outages)
        score = benefit - cost * 0.35 - buffer_pen
        if kind == "small" and sc.cash >= 50_000 and max_wear < 0.4 and not any_down:
            score += 4_000  # sensible early expand
        return score, (
            f"build {kind} (${cost:,.0f}); ~${delta_net:.0f}/h over {HORIZON_H:.0f}h; "
            f"buffer pen ${buffer_pen:,.0f}; cash→${cash_after:,.0f}"
        )

    if action == "sell_macro":
        macros = [s for s in sc.sites if s.type == "macro"]
        s = max(macros, key=lambda x: (x.wear, x.income_share))
        refund = BUILD_COST["macro"] * 0.5 * (1 - 0.5 * s.wear)
        lost = max(sc.income_per_hour, 1_000) * s.income_share * HORIZON_H
        # Only attractive when cash cannot cover critical service / insolvency risk.
        need_cash = sc.cash < SERVICE_COST["macro"] and (max_wear >= 0.8 or runway_h < HORIZON_H)
        if need_cash:
            score = refund - lost * 0.15  # emergency liquidity
        elif net < 0 and len(macros) >= 2:
            score = refund - lost * 0.35  # shed excess while burning
        else:
            score = refund - lost * 0.7  # usually a bad trade
        return score, f"sell {s.id} refund ${refund:,.0f}; income drag ${lost:,.0f}"

    return -1e6, "unknown action"


def scenarios() -> list[Scenario]:
    return [
        Scenario(
            id="flight-log-insolvent-risk",
            title="Macro ~90% wear, cash << service cost (flight-log pattern)",
            cash=2_800,
            income_per_hour=4_200,
            upkeep_per_hour=1_800,
            sites=[
                Site("macro-1", "macro", 0.90, 0.55),
                Site("small-1", "small", 0.35, 0.12),
            ],
            note="Cannot afford $15k macro service. Income collapses if macro outages.",
            option_ids=["service_macro", "wait_earn", "service_small", "build_small", "sell_macro"],
        ),
        Scenario(
            id="service-when-buffer-ok",
            title="Wear above 0.6, cash keeps buffer after service",
            cash=45_000,
            income_per_hour=5_200,
            upkeep_per_hour=2_100,
            sites=[
                Site("macro-1", "macro", 0.72, 0.50),
                Site("small-1", "small", 0.20, 0.10),
            ],
            note="Sensible bot services when wear>0.6 and cash stays >$20k.",
            option_ids=["service_macro", "wait", "build_macro", "service_small"],
        ),
        Scenario(
            id="early-expand-small",
            title="Early game, healthy cash, low wear, coverage gap",
            cash=80_000,
            income_per_hour=1_800,
            upkeep_per_hour=600,
            sites=[Site("small-1", "small", 0.10, 0.15)],
            note="Expand with cheap capacity; keep buffer.",
            option_ids=["build_small", "build_macro", "wait", "service_small"],
        ),
        Scenario(
            id="wear-below-threshold",
            title="Wear 0.55 — below sensible 0.6 threshold",
            cash=50_000,
            income_per_hour=4_000,
            upkeep_per_hour=1_500,
            sites=[Site("macro-1", "macro", 0.55, 0.45), Site("small-1", "small", 0.15, 0.1)],
            note="Hazard rising but sensible bot waits until 0.6.",
            option_ids=["wait", "service_macro", "build_small", "service_small"],
        ),
        Scenario(
            id="macro-already-down",
            title="Macro is in outage; cash can afford service",
            cash=40_000,
            income_per_hour=1_200,  # crashed
            upkeep_per_hour=2_000,
            sites=[
                Site("macro-1", "macro", 0.95, 0.60, down=True),
                Site("small-1", "small", 0.25, 0.15),
            ],
            note="Restore the down macro immediately.",
            option_ids=["service_macro", "wait", "build_small", "service_small", "sell_macro"],
        ),
        Scenario(
            id="cash-critical-cannot-service",
            title="High wear but cash only covers small service",
            cash=5_000,
            income_per_hour=3_500,
            upkeep_per_hour=1_600,
            sites=[
                Site("macro-1", "macro", 0.85, 0.55),
                Site("small-1", "small", 0.70, 0.15),
            ],
            note="Service the affordable small site or wait/sell; macro service is impossible.",
            option_ids=["service_macro", "service_small", "wait_earn", "sell_macro", "build_small"],
        ),
        Scenario(
            id="two-worn-prioritize-worst",
            title="Two sites worn; pick the worst affordable",
            cash=55_000,
            income_per_hour=6_000,
            upkeep_per_hour=2_400,
            sites=[
                Site("macro-1", "macro", 0.88, 0.50),
                Site("macro-2", "macro", 0.65, 0.25),
                Site("small-1", "small", 0.40, 0.10),
            ],
            note="Service worst macro first while buffer remains.",
            option_ids=["service_worst", "service_small", "wait", "build_small"],
        ),
        Scenario(
            id="healthy-fleet-bank-cash",
            title="All sites healthy; no urgent spend",
            cash=70_000,
            income_per_hour=5_500,
            upkeep_per_hour=2_200,
            sites=[
                Site("macro-1", "macro", 0.12, 0.45),
                Site("small-1", "small", 0.08, 0.12),
                Site("small-2", "small", 0.03, 0.10),
            ],
            note="Waiting or careful expand; do not service healthy gear.",
            option_ids=["wait", "service_healthy", "build_small", "service_macro"],
        ),
        Scenario(
            id="burning-cash-low-wear",
            title="Net negative, wear low — stop spending",
            cash=25_000,
            income_per_hour=1_000,
            upkeep_per_hour=2_800,
            sites=[
                Site("macro-1", "macro", 0.20, 0.40),
                Site("macro-2", "macro", 0.18, 0.35),
                Site("small-1", "small", 0.10, 0.10),
            ],
            note="Do not build; wait or sell excess capacity.",
            option_ids=["wait", "build_macro", "build_small", "sell_macro", "service_macro"],
        ),
        Scenario(
            id="dense-need-subthz",
            title="Healthy cash, low wear, need dense capacity",
            cash=90_000,
            income_per_hour=3_200,
            upkeep_per_hour=1_200,
            sites=[Site("macro-1", "macro", 0.15, 0.35), Site("small-1", "small", 0.10, 0.15)],
            note="Sub-THz or small for capacity; macro is overkill.",
            option_ids=["build_subthz", "build_small", "build_macro", "wait", "service_macro"],
        ),
        Scenario(
            id="buffer-edge-after-service",
            title="Service affordable but empties the $20k buffer",
            cash=22_000,
            income_per_hour=4_800,
            upkeep_per_hour=1_900,
            sites=[Site("macro-1", "macro", 0.80, 0.55), Site("small-1", "small", 0.30, 0.12)],
            note="Tradeoff: service vs wait a few hours for buffer.",
            option_ids=["service_macro", "wait_earn", "service_small", "build_small"],
        ),
        Scenario(
            id="small-critical-macro-fine",
            title="Only small cell is critical",
            cash=30_000,
            income_per_hour=3_800,
            upkeep_per_hour=1_400,
            sites=[Site("macro-1", "macro", 0.25, 0.40), Site("small-1", "small", 0.92, 0.25)],
            note="Cheap service on the critical small cell.",
            option_ids=["service_small", "service_macro", "wait", "build_small"],
        ),
    ]


def find_semif_src() -> Path:
    for base in (os.environ.get("SEMIF_DIR"), "/tmp/SemIf", str(HERE / "SemIf")):
        if base and (Path(base) / "src" / "semif_phase1").is_dir():
            return Path(base) / "src"
    raise SystemExit("SemIf not found; set SEMIF_DIR")


def load_model(model: str, revision: str):
    import torch
    import transformers

    common: dict = {"trust_remote_code": False}
    if revision and revision != "main":
        common["revision"] = revision
    print(f"[load] {model} @ {revision} (CPU float32)", flush=True)
    t0 = time.perf_counter()
    config = transformers.AutoConfig.from_pretrained(model, **common)
    tokenizer = transformers.AutoTokenizer.from_pretrained(model, **common)
    m = transformers.AutoModelForCausalLM.from_pretrained(
        model, config=config, dtype=torch.float32, low_cpu_mem_usage=True, **common
    )
    m.eval()
    meta = {
        "source": model,
        "revision": revision,
        "dtype": "float32",
        "device": "cpu",
        "torch_version": torch.__version__,
        "transformers_version": transformers.__version__,
    }
    print(f"[load] ok in {time.perf_counter() - t0:.1f}s", flush=True)
    return m, tokenizer, meta


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=os.environ.get("SEMIF_MODEL", "Qwen/Qwen3-0.6B"))
    ap.add_argument("--revision", default=os.environ.get("QWEN_REV", "main"))
    ap.add_argument("--out-json", type=Path, default=HERE / "optimality-results.json")
    ap.add_argument("--out-md", type=Path, default=HERE / "optimality-report.md")
    ap.add_argument("--skip-semif", action="store_true", help="Oracle-only dry run")
    args = ap.parse_args()

    scs = scenarios()
    rows_for_semif = []
    oracle_tables = {}

    print(f"[oracle] scoring {len(scs)} scenarios\n", flush=True)
    for sc in scs:
        ranked = []
        for oid in sc.option_ids:
            score, detail = oracle_score(oid, sc)
            ok, _ = feasible(oid, sc)
            ranked.append(
                {
                    "id": oid,
                    "score": score,
                    "feasible": ok,
                    "detail": detail,
                    "description": option_description(oid, sc),
                }
            )
        ranked.sort(key=lambda r: -r["score"])
        oracle_tables[sc.id] = ranked
        optimal = ranked[0]["id"]
        print(f"=== {sc.id}: {sc.title}")
        print(f"    cash=${sc.cash:,.0f}  net=${sc.income_per_hour - sc.upkeep_per_hour:,.0f}/h")
        for i, r in enumerate(ranked):
            flag = "★" if i == 0 else " "
            feas = "" if r["feasible"] else " [INFEASIBLE]"
            print(f"    {flag} {r['id']:16s}  score={r['score']:10.1f}{feas}")
            print(f"      {r['detail']}")
        print(f"    oracle optimum → {optimal}\n")

        rows_for_semif.append(
            {
                "id": sc.id,
                "state": build_state(sc),
                "question": "What should the NetCity operator do next to stay solvent and grow served demand?",
                "options": [{"id": r["id"], "description": r["description"]} for r in ranked],
            }
        )

    fixture_path = HERE / "optimality-decisions.jsonl"
    fixture_path.write_text("\n".join(json.dumps(r) for r in rows_for_semif) + "\n")
    print(f"[write] {fixture_path}", flush=True)

    semif_by_id: dict[str, dict] = {}
    if not args.skip_semif:
        sys.path.insert(0, str(find_semif_src()))
        from semif_phase1.direct import score as direct_score

        model, tokenizer, meta = load_model(args.model, args.revision)
        print(f"\n[semif] {len(rows_for_semif)} decisions\n", flush=True)
        for row in rows_for_semif:
            out = direct_score(model, tokenizer, row, meta)
            pairs = list(zip(out["option_ids"], out["probabilities"]))
            pairs.sort(key=lambda x: -x[1])
            semif_by_id[row["id"]] = {
                "choice": pairs[0][0],
                "probabilities": {a: round(b, 4) for a, b in pairs},
                "forward_seconds": round(out["forward_seconds"], 3),
                "input_tokens": out["input_tokens"],
                "model": meta,
            }
            print(
                f"  {row['id']}: SemIf→{pairs[0][0]} ({pairs[0][1]*100:.1f}%) "
                f"in {out['forward_seconds']:.2f}s"
            )

    # Compare
    comparisons = []
    match = 0
    top2 = 0
    infeasible_picks = 0
    for sc in scs:
        ranked = oracle_tables[sc.id]
        opt = ranked[0]["id"]
        order = [r["id"] for r in ranked]
        scores = {r["id"]: r["score"] for r in ranked}
        feas = {r["id"]: r["feasible"] for r in ranked}
        s = semif_by_id.get(sc.id)
        if not s:
            comparisons.append({"id": sc.id, "oracle": opt, "semif": None, "status": "skipped"})
            continue
        choice = s["choice"]
        rank = order.index(choice) + 1 if choice in order else None
        gap = scores[opt] - scores.get(choice, -1e9)
        status = "match" if choice == opt else ("top2" if rank == 2 else "miss")
        if choice == opt:
            match += 1
        if rank is not None and rank <= 2:
            top2 += 1
        if not feas.get(choice, True):
            infeasible_picks += 1
            status = "infeasible"
        comparisons.append(
            {
                "id": sc.id,
                "title": sc.title,
                "oracle": opt,
                "oracle_score": scores[opt],
                "semif": choice,
                "semif_prob": s["probabilities"].get(choice),
                "semif_rank": rank,
                "score_gap": round(gap, 1),
                "status": status,
                "oracle_ranking": order,
                "probabilities": s["probabilities"],
                "forward_seconds": s["forward_seconds"],
            }
        )

    n = len([c for c in comparisons if c.get("semif")])
    summary = {
        "scenarios": len(scs),
        "evaluated": n,
        "exact_match": match,
        "exact_match_rate": round(match / n, 3) if n else None,
        "top2_rate": round(top2 / n, 3) if n else None,
        "infeasible_picks": infeasible_picks,
        "model": args.model,
        "horizon_hours": HORIZON_H,
        "cash_buffer": CASH_BUFFER,
    }

    payload = {
        "summary": summary,
        "comparisons": comparisons,
        "oracle": {k: v for k, v in oracle_tables.items()},
        "scenarios": [
            {
                "id": sc.id,
                "title": sc.title,
                "cash": sc.cash,
                "income_per_hour": sc.income_per_hour,
                "upkeep_per_hour": sc.upkeep_per_hour,
                "sites": [asdict(s) for s in sc.sites],
                "note": sc.note,
            }
            for sc in scs
        ],
    }
    args.out_json.write_text(json.dumps(payload, indent=2) + "\n")

    # Markdown report
    lines = [
        "# SemIf vs NetCity oracle — optimality report",
        "",
        f"Model: `{args.model}` · horizon: {HORIZON_H:.0f}h · buffer: ${CASH_BUFFER:,}",
        "",
        "## Summary",
        "",
        f"- Scenarios evaluated: **{n}**",
        f"- Exact match with oracle: **{match}/{n}** ({summary['exact_match_rate']})",
        f"- Top-2 agreement: **{top2}/{n}** ({summary['top2_rate']})",
        f"- Infeasible SemIf picks: **{infeasible_picks}**",
        "",
        "Oracle scores mirror NetCity service/build costs, wear² outage hazard,",
        "income-at-risk, and the sensible-bot cash buffer — not SemIf’s training data.",
        "",
        "## Per scenario",
        "",
        "| Scenario | Oracle | SemIf | Rank | Gap | Status |",
        "|---|---|---|---:|---:|---|",
    ]
    for c in comparisons:
        if not c.get("semif"):
            continue
        lines.append(
            f"| `{c['id']}` | `{c['oracle']}` | `{c['semif']}` | "
            f"{c['semif_rank']} | {c['score_gap']} | **{c['status']}** |"
        )
    lines += ["", "## Misses & infeasible picks", ""]
    misses = [c for c in comparisons if c.get("status") in ("miss", "infeasible", "top2")]
    if not misses:
        lines.append("None — SemIf matched the oracle on every scenario.")
    for c in misses:
        lines.append(f"### `{c['id']}` — {c['title']}")
        lines.append(f"- Oracle: `{c['oracle']}` (score {c['oracle_score']:.1f})")
        lines.append(f"- SemIf: `{c['semif']}` (p={c['semif_prob']}, rank {c['semif_rank']}, gap {c['score_gap']})")
        lines.append(f"- Oracle ranking: {', '.join(f'`{x}`' for x in c['oracle_ranking'])}")
        lines.append("")
    lines += [
        "## Method notes",
        "",
        "- **Infeasible** = action costs more cash than available (engine would refuse).",
        "- **Match** = SemIf argmax equals oracle argmax.",
        "- Qwen3-0.6B is SemIf’s accuracy floor; treat misses as quality limits of the small CPU model,",
        "  not as proof the SemIf *method* is wrong for NetCity.",
        "",
    ]
    args.out_md.write_text("\n".join(lines))
    print(f"\n[write] {args.out_json}")
    print(f"[write] {args.out_md}")
    print(
        f"\n[summary] match={match}/{n} top2={top2}/{n} "
        f"infeasible={infeasible_picks}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
