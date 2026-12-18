"""The intervention language shared by the advisor, the experiment lab and agents.

An action is a JSON-able dict with a "type" and its parameters, for example
{"type": "add_cell", "cellType": "small", "x": 480.0, "y": 400.0}.
The same dict is applied to the live twin or to a forked copy.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from .smo.agents import INTENTS

if TYPE_CHECKING:
    from .engine import Twin

ACTION_TYPES = {
    "add_cell": "Deploy a site",
    "sleep_cell": "Put a cell to sleep",
    "wake_cell": "Wake a cell",
    "repair": "Repair a failed cell",
    "enable_agent": "Turn on an SMO agent",
    "disable_agent": "Turn off an SMO agent",
    "set_intent": "Change operator intent",
    "set_mobility": "Retune handover hysteresis / time-to-trigger",
}

# Required decision confidence before an action may cross the trust boundary.
REQUIRED_CONFIDENCE = {
    "add_cell": 0.7,
    "sleep_cell": 0.75,
    "wake_cell": 0.55,
    "repair": 0.4,
    "enable_agent": 0.55,
    "disable_agent": 0.7,
    "set_intent": 0.6,
    "set_mobility": 0.65,
}
# Actions whose failure modes only show under stress must pass the stress battery.
NEEDS_STRESS = {"add_cell", "sleep_cell", "disable_agent", "set_mobility"}


def action_key(a: dict) -> str:
    t = a["type"]
    if t == "add_cell":
        return f"add:{a['cellType']}:{round(a['x'] / 20)}:{round(a['y'] / 20)}"
    if t in ("sleep_cell", "wake_cell", "repair"):
        return f"{t}:{a['cellId']}"
    if t in ("enable_agent", "disable_agent"):
        return f"{t}:{a['agent']}"
    if t == "set_intent":
        return f"intent:{a['intent']}"
    if t == "set_mobility":
        return f"mobility:{a['hysteresisDb']}:{a['tttS']}"
    if t == "combo":
        return "combo:" + "+".join(sorted(action_key(x) for x in a["actions"]))
    raise ValueError(f"unknown action type {t}")


def capex_of(tw: "Twin", a: dict) -> int:
    from .ran.cells import CELL_TYPES

    if a["type"] == "add_cell":
        return CELL_TYPES[a["cellType"]].capex
    if a["type"] == "repair":
        return 5_000
    if a["type"] == "combo":
        return sum(capex_of(tw, x) for x in a["actions"])
    return 0


def apply_action(tw: "Twin", a: dict):
    """Apply an action to a twin (live or forked). Raises ValueError/KeyError when it cannot apply."""
    t = a["type"]
    if t == "add_cell":
        return tw.add_cell(a["cellType"], float(a["x"]), float(a["y"]))
    if t in ("sleep_cell", "wake_cell"):
        return tw.set_cell(int(a["cellId"]), sleeping=(t == "sleep_cell"))
    if t == "repair":
        cell = tw.cell_by_id(int(a["cellId"]))
        if cell is not None and cell.failed and tw.economy is not None:
            tw.economy.repair_fee(cell)
        return tw.set_cell(int(a["cellId"]), failed=False)
    if t in ("enable_agent", "disable_agent"):
        agent = next((x for x in tw.agents if x.key == a["agent"]), None)
        if agent is None:
            raise KeyError(a["agent"])
        if t == "enable_agent" and tw.economy is not None:
            tw.economy.license_agent(agent)
        agent.enabled = t == "enable_agent"
        return agent
    if t == "set_intent":
        if a["intent"] not in INTENTS:
            raise ValueError("unknown intent")
        tw.intent = a["intent"]
        return tw.intent
    if t == "set_mobility":
        tw.hyst_db = float(min(6.0, max(0.0, a["hysteresisDb"])))
        tw.ttt_s = float(min(5.0, max(0.0, a["tttS"])))
        return tw.hyst_db, tw.ttt_s
    if t == "combo":
        return [apply_action(tw, x) for x in a["actions"]]
    raise ValueError(f"unknown action type {t}")


def is_radio_only(a: dict) -> bool:
    """True when a frozen-crowd re-solve of the radio can evaluate the action (no dynamics involved)."""
    if a["type"] == "combo":
        return all(is_radio_only(x) for x in a["actions"])
    return a["type"] in ("add_cell", "sleep_cell", "wake_cell", "repair")


def mutate_cells(tw: "Twin", a: dict, cells: list, tmp_id: int) -> None:
    """Apply a radio-only action to a list of copied cells (for the frozen-crowd re-solve)."""
    from .ran.cells import CELL_TYPES, Cell

    t = a["type"]
    if t == "combo":
        for i, x in enumerate(a["actions"]):
            mutate_cells(tw, x, cells, tmp_id - i)
        return
    if t == "add_cell":
        ct = CELL_TYPES[a["cellType"]]
        cells.append(Cell(tmp_id, ct, float(a["x"]), float(a["y"]), tw._rooftop_height(a["cellType"], a["x"], a["y"]), "candidate"))
        return
    for c in cells:
        if c.cid == a["cellId"]:
            if t == "sleep_cell":
                c.sleeping = True
            elif t == "wake_cell":
                c.sleeping = False
            elif t == "repair":
                c.failed = False
