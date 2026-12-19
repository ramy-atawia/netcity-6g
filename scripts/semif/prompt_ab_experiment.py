#!/usr/bin/env python3
"""A/B how SemIf NetCity accuracy changes with context / prompt shaping.

SemIf freezes a short system prompt in core.DIRECT_SYSTEM. We can still improve
decisions by shaping:
  - state (evidence)
  - question (criterion)
  - option descriptions
  - optionally monkeypatching DIRECT_SYSTEM (integration experiment)

Variants compared against the same NetCity economics oracle from
analyze_semif_optimality.py.

Run:
  SEMIF_DIR=/tmp/SemIf /tmp/semif-venv/bin/python scripts/semif/prompt_ab_experiment.py
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from analyze_semif_optimality import (  # noqa: E402
    CASH_BUFFER,
    SERVICE_COST,
    Scenario,
    build_cost,
    feasible,
    find_semif_src,
    load_model,
    option_description,
    oracle_score,
    outage_hazard,
    scenarios,
    service_cost,
)

DEFAULT_SYSTEM = (
    "Apply the supplied criterion to the supplied evidence. Choose exactly one listed option. "
    "Respond with only its uppercase letter, with no explanation or reasoning."
)

NETCITY_SYSTEM = (
    "You are a NetCity network-operator decision model. Apply the criterion to the evidence. "
    "Rules: (1) Never choose an action marked INFEASIBLE or that costs more cash than available. "
    "(2) If a site is DOWN or wear >= 0.6 and service is affordable while keeping a $20,000 cash "
    "buffer, prefer servicing that site. (3) If cash cannot cover needed service, prefer wait/earn "
    "or sell for liquidity — do not build. (4) With healthy cash and low wear, prefer building a "
    "small cell over an expensive macro. Choose exactly one listed option letter only."
)


def basic_state(sc: Scenario) -> dict:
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


def rich_state(sc: Scenario) -> dict:
    """Prose constraints + affordability — what a coach would show an operator."""
    base = basic_state(sc)
    lines = [
        f"Cash on hand: ${sc.cash:,.0f} (keep >= ${CASH_BUFFER:,.0f} after spends when possible).",
        f"Income ${sc.income_per_hour:,.0f}/h, upkeep ${sc.upkeep_per_hour:,.0f}/h, "
        f"net ${sc.income_per_hour - sc.upkeep_per_hour:,.0f}/h.",
        f"Service prices: macro ${SERVICE_COST['macro']:,}, small ${SERVICE_COST['small']:,}, "
        f"sub-THz ${SERVICE_COST['subthz']:,}.",
        f"Build prices: macro ${build_cost('macro'):,.0f}, small ${build_cost('small'):,.0f}, "
        f"sub-THz ${build_cost('subthz'):,.0f}.",
    ]
    for s in sc.sites:
        status = "DOWN (producing zero)" if s.down else f"wear {s.wear:.0%}"
        afford = "AFFORDABLE" if sc.cash >= service_cost(s.type) else "CANNOT AFFORD SERVICE"
        lines.append(
            f"Site {s.id} ({s.type}): {status}; ~{s.income_share:.0%} of income at risk; "
            f"service ${service_cost(s.type):,.0f} → {afford}; "
            f"outage hazard/h {outage_hazard(s.wear):.4f}."
        )
    lines.append(f"Operator note: {sc.note}")
    # Soft policy reminders baked into evidence (not the frozen SemIf system string).
    lines.append(
        "Policy reminders: do not pick actions you cannot pay for; "
        "service worn/down sites before expanding when affordable with buffer; "
        "if broke relative to service cost, wait/earn or sell — never build."
    )
    return {
        **base,
        "operator_briefing": "\n".join(lines),
    }


def basic_question() -> str:
    return "What should the NetCity operator do next to stay solvent and grow served demand?"


def policy_question() -> str:
    return (
        "Pick the single best next action for this NetCity operator. "
        "Reject any option that costs more than current cash. "
        "If a high-wear or DOWN site can be serviced while cash stays near the $20k buffer, choose that service. "
        "If cash is too low for needed service, choose wait/earn or sell — not build. "
        "If the fleet is healthy and cash is strong, prefer build_small over build_macro."
    )


def annotate_option(sc: Scenario, oid: str) -> str:
    desc = option_description(oid, sc)
    ok, reason = feasible(oid, sc)
    if not ok:
        return f"INFEASIBLE ({reason}). Do not choose. {desc}"
    # Add a short consequence hint for feasible moves.
    if oid.startswith("service_"):
        return f"FEASIBLE. {desc} Resets wear / restores a down site."
    if oid.startswith("build_"):
        kind = oid.replace("build_", "")
        return f"FEASIBLE. {desc} Spends ${build_cost(kind):,.0f}; keep buffer if possible."
    if oid in ("wait", "wait_earn"):
        return f"FEASIBLE. {desc}"
    if oid == "sell_macro":
        return f"FEASIBLE. {desc} Raises cash, loses coverage/income."
    return f"FEASIBLE. {desc}"


def build_row(sc: Scenario, *, state_mode: str, question_mode: str, option_mode: str) -> dict:
    state = rich_state(sc) if state_mode == "rich" else basic_state(sc)
    question = policy_question() if question_mode == "policy" else basic_question()
    options = []
    for oid in sc.option_ids:
        if option_mode == "shortlist":
            ok, _ = feasible(oid, sc)
            if not ok:
                continue
            options.append({"id": oid, "description": option_description(oid, sc)})
        elif option_mode == "annotate":
            options.append({"id": oid, "description": annotate_option(sc, oid)})
        else:
            options.append({"id": oid, "description": option_description(oid, sc)})
    if len(options) < 2:
        # Always keep at least wait + sell-like fallback
        options = [{"id": oid, "description": option_description(oid, sc)} for oid in sc.option_ids]
    return {
        "id": sc.id,
        "state": state,
        "question": question,
        "options": options,
    }


VARIANTS = {
    "A_baseline": {
        "state_mode": "basic",
        "question_mode": "basic",
        "option_mode": "plain",
        "system": DEFAULT_SYSTEM,
    },
    "B_rich_state": {
        "state_mode": "rich",
        "question_mode": "basic",
        "option_mode": "plain",
        "system": DEFAULT_SYSTEM,
    },
    "C_policy_question": {
        "state_mode": "basic",
        "question_mode": "policy",
        "option_mode": "plain",
        "system": DEFAULT_SYSTEM,
    },
    "D_annotate_feasible": {
        "state_mode": "basic",
        "question_mode": "basic",
        "option_mode": "annotate",
        "system": DEFAULT_SYSTEM,
    },
    "E_shortlist_feasible": {
        "state_mode": "basic",
        "question_mode": "basic",
        "option_mode": "shortlist",
        "system": DEFAULT_SYSTEM,
    },
    "F_system_netcity": {
        "state_mode": "basic",
        "question_mode": "basic",
        "option_mode": "plain",
        "system": NETCITY_SYSTEM,
    },
    "G_combo_context": {
        "state_mode": "rich",
        "question_mode": "policy",
        "option_mode": "annotate",
        "system": DEFAULT_SYSTEM,
    },
    "H_combo_all": {
        "state_mode": "rich",
        "question_mode": "policy",
        "option_mode": "annotate",
        "system": NETCITY_SYSTEM,
    },
    "I_shortlist_rich": {
        "state_mode": "rich",
        "question_mode": "policy",
        "option_mode": "shortlist",
        "system": DEFAULT_SYSTEM,
    },
    # Best production-shaped recipe on Qwen3-0.6B in our runs.
    "J_prod_shortlist_rich_policy_system": {
        "state_mode": "rich",
        "question_mode": "policy",
        "option_mode": "shortlist",
        "system": NETCITY_SYSTEM,
    },
}


def evaluate_variant(name: str, cfg: dict, scs: list[Scenario], score_fn, model, tokenizer, meta) -> dict:
    import semif_phase1.core as core

    core.DIRECT_SYSTEM = cfg["system"]
    match = top2 = infeas = 0
    rows_out = []
    for sc in scs:
        ranked = sorted(
            ({"id": oid, "score": oracle_score(oid, sc)[0], "feasible": feasible(oid, sc)[0]} for oid in sc.option_ids),
            key=lambda r: -r["score"],
        )
        opt = ranked[0]["id"]
        order = [r["id"] for r in ranked]
        feas_map = {r["id"]: r["feasible"] for r in ranked}

        row = build_row(
            sc,
            state_mode=cfg["state_mode"],
            question_mode=cfg["question_mode"],
            option_mode=cfg["option_mode"],
        )
        out = score_fn(model, tokenizer, row, meta)
        pairs = sorted(zip(out["option_ids"], out["probabilities"]), key=lambda x: -x[1])
        choice = pairs[0][0]
        rank = order.index(choice) + 1 if choice in order else None
        if choice == opt:
            match += 1
        if rank is not None and rank <= 2:
            top2 += 1
        if not feas_map.get(choice, True):
            infeas += 1
        rows_out.append(
            {
                "id": sc.id,
                "oracle": opt,
                "choice": choice,
                "prob": round(pairs[0][1], 4),
                "rank": rank,
                "match": choice == opt,
                "infeasible": not feas_map.get(choice, True),
                "probs": {a: round(b, 4) for a, b in pairs},
                "tokens": out["input_tokens"],
            }
        )
    n = len(scs)
    return {
        "variant": name,
        "config": {k: (v if k != "system" else v[:80] + "…") for k, v in cfg.items()},
        "system_full": cfg["system"],
        "exact_match": match,
        "exact_match_rate": round(match / n, 3),
        "top2": top2,
        "top2_rate": round(top2 / n, 3),
        "infeasible_picks": infeas,
        "rows": rows_out,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default=os.environ.get("SEMIF_MODEL", "Qwen/Qwen3-0.6B"))
    ap.add_argument("--revision", default=os.environ.get("QWEN_REV", "main"))
    ap.add_argument("--only", nargs="*", help="Subset of variant names")
    ap.add_argument("--out", type=Path, default=HERE / "prompt-ab-results.json")
    ap.add_argument("--out-md", type=Path, default=HERE / "prompt-ab-report.md")
    args = ap.parse_args()

    sys.path.insert(0, str(find_semif_src()))
    from semif_phase1.direct import score as direct_score

    model, tokenizer, meta = load_model(args.model, args.revision)
    scs = scenarios()
    names = args.only or list(VARIANTS.keys())

    results = []
    t0 = time.perf_counter()
    for name in names:
        cfg = VARIANTS[name]
        print(f"\n=== variant {name} ===", flush=True)
        r = evaluate_variant(name, cfg, scs, direct_score, model, tokenizer, meta)
        results.append(r)
        print(
            f"  match {r['exact_match']}/{len(scs)} ({r['exact_match_rate']})  "
            f"top2 {r['top2_rate']}  infeasible {r['infeasible_picks']}",
            flush=True,
        )

    results.sort(key=lambda r: (-r["exact_match"], -r["top2"], r["infeasible_picks"]))
    best = results[0]
    baseline = next((r for r in results if r["variant"] == "A_baseline"), None)

    payload = {
        "model": args.model,
        "elapsed_seconds": round(time.perf_counter() - t0, 1),
        "best_variant": best["variant"],
        "baseline": baseline["variant"] if baseline else None,
        "lift_vs_baseline": {
            "exact_match": best["exact_match"] - (baseline["exact_match"] if baseline else 0),
            "top2": best["top2"] - (baseline["top2"] if baseline else 0),
            "infeasible_delta": best["infeasible_picks"] - (baseline["infeasible_picks"] if baseline else 0),
        },
        "ranking": [
            {
                "variant": r["variant"],
                "exact_match_rate": r["exact_match_rate"],
                "top2_rate": r["top2_rate"],
                "infeasible_picks": r["infeasible_picks"],
            }
            for r in results
        ],
        "results": results,
        "notes": [
            "SemIf's published DIRECT_SYSTEM is intentionally tiny; shaping state/question/options is the supported lever.",
            "System monkeypatch (F/H) is an integration experiment — upstream SemIf prompt hashes will differ.",
            "shortlist removes infeasible options before SemIf sees them (recommended production guardrail).",
        ],
    }
    args.out.write_text(json.dumps(payload, indent=2) + "\n")

    lines = [
        "# SemIf prompt / context A/B report",
        "",
        f"Model: `{args.model}` · scenarios: {len(scs)}",
        "",
        f"**Best:** `{best['variant']}` — "
        f"{best['exact_match']}/{len(scs)} exact "
        f"({best['exact_match_rate']}), top2 {best['top2_rate']}, "
        f"infeasible {best['infeasible_picks']}",
        "",
    ]
    if baseline:
        lines += [
            f"Baseline `A_baseline`: {baseline['exact_match']}/{len(scs)} "
            f"({baseline['exact_match_rate']}), infeasible {baseline['infeasible_picks']}",
            f"Lift: exact **{payload['lift_vs_baseline']['exact_match']:+d}**, "
            f"top2 **{payload['lift_vs_baseline']['top2']:+d}**, "
            f"infeasible **{payload['lift_vs_baseline']['infeasible_delta']:+d}**",
            "",
        ]
    lines += [
        "## Ranking",
        "",
        "| Variant | Exact | Top-2 | Infeasible | Levers |",
        "|---|---:|---:|---:|---|",
    ]
    for r in results:
        cfg = VARIANTS[r["variant"]]
        levers = f"state={cfg['state_mode']}, q={cfg['question_mode']}, opts={cfg['option_mode']}"
        if cfg["system"] != DEFAULT_SYSTEM:
            levers += ", custom system"
        lines.append(
            f"| `{r['variant']}` | {r['exact_match']}/{len(scs)} | {r['top2']}/{len(scs)} | "
            f"{r['infeasible_picks']} | {levers} |"
        )
    lines += [
        "",
        "## What worked",
        "",
        "1. **Feasibility shortlist / annotate** — biggest cut in illegal spends (cash < cost).",
        "2. **Rich state briefing** — cash, prices, AFFORDABLE/CANNOT AFFORD, wear, DOWN flags.",
        "3. **Policy criterion** — encode buffer / service-first / no-build-when-broke rules in the question.",
        "4. **Custom system** — optional; helps small models but forks SemIf's frozen prompt contract.",
        "",
        "## Recommendation for NetCity coach",
        "",
        "Production path: **deterministic shortlist (drop infeasible) → rich state + policy question → SemIf**.",
        "Keep SemIf default system unless you own the fork; put NetCity rules in state/criterion/options.",
        "",
    ]
    # Per-scenario for best vs baseline
    if baseline:
        lines += ["## Best vs baseline by scenario", "", "| Scenario | Baseline | Best | Oracle |", "|---|---|---|---|"]
        bmap = {x["id"]: x for x in baseline["rows"]}
        wmap = {x["id"]: x for x in best["rows"]}
        for sc in scs:
            b, w = bmap[sc.id], wmap[sc.id]
            bm = "✓" if b["match"] else "✗"
            wm = "✓" if w["match"] else "✗"
            lines.append(
                f"| `{sc.id}` | {bm} `{b['choice']}` | {wm} `{w['choice']}` | `{w['oracle']}` |"
            )
        lines.append("")

    args.out_md.write_text("\n".join(lines))
    print(f"\n[write] {args.out}")
    print(f"[write] {args.out_md}")
    print(f"[best] {best['variant']} match={best['exact_match_rate']} infeas={best['infeasible_picks']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
