"""In-process request dispatcher used when the twin runs inside the browser (Pyodide).

Mirrors the routes of api.py without FastAPI so the web UI can talk to a twin that
lives in a Web Worker. Every call returns a JSON string: {"status": int, "data": ...}.
"""

from __future__ import annotations

import json

from .engine import SCENARIOS, Twin
from .missions import MISSIONS
from .smo.agents import INTENTS

PROFILE_KEYS = ("weekday", "weekend", "festival", "emergency")
PROFILE_LIMITS = {"vehicleDensity": (0.1, 3), "pedDensity": (0.1, 3), "xrAdoption": (0, 4), "iotDensity": (0, 2)}

twin: Twin | None = None


class HttpError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def boot(seed: int = 7) -> None:
    global twin
    twin = Twin(seed=seed, use_sumo=False)
    # state() carries the UE snapshot only after the first tick; the UI expects it.
    twin.tick()


def tick() -> float:
    assert twin is not None
    twin.tick()
    return twin.t


def work(budget_ms: float = 80.0) -> None:
    assert twin is not None
    twin.lab.work(budget_ms / 1000)


def clock() -> str:
    """Paused/speed state for the worker's tick loop, as JSON."""
    assert twin is not None
    return json.dumps({"paused": twin.paused, "speed": twin.speed, "t": twin.t})


def _num(body: dict, key: str, lo: float, hi: float) -> float | None:
    v = body.get(key)
    if v is None:
        return None
    if not isinstance(v, (int, float)) or isinstance(v, bool) or not lo <= v <= hi:
        raise HttpError(422, f"{key} must be between {lo} and {hi}")
    return float(v)


def _choice(body: dict, key: str, options) -> str | None:
    v = body.get(key)
    if v is not None and v not in options:
        raise HttpError(422, f"invalid {key}")
    return v


def _int(segment: str) -> int:
    try:
        return int(segment)
    except ValueError as exc:
        raise HttpError(404, "not found") from exc


def _route(method: str, parts: list[str], body: dict):
    tw = twin
    assert tw is not None
    route = (method, parts[0] if parts else "")

    if route == ("GET", "health"):
        return {"ok": True, "t": tw.t, "mobility": tw.vehicles.engine_name, "runtime": "browser"}
    if route == ("GET", "world"):
        return tw.static_info()
    if route == ("GET", "state"):
        return tw.state()
    if route == ("GET", "history"):
        return tw.history_json()
    if route == ("GET", "heatmap"):
        return tw.heatmap()
    if route == ("GET", "llm"):
        return {"enabled": False, "available": False, "model": tw.llm.model,
                "error": "Runs in your browser: answers come from the built-in analyst"}
    if route == ("POST", "control"):
        paused = body.get("paused")
        if paused is not None and not isinstance(paused, bool):
            raise HttpError(422, "paused must be a boolean")
        speed = _num(body, "speed", 0.25, 10)
        intent = _choice(body, "intent", INTENTS)
        with tw.lock:
            if paused is not None:
                tw.paused = paused
            if speed is not None:
                tw.speed = speed
            if intent is not None:
                tw.intent = intent
        return {"paused": tw.paused, "speed": tw.speed, "intent": tw.intent, "intentLabel": INTENTS[tw.intent]["label"]}
    if route == ("POST", "step"):
        tw.tick()
        return {"t": tw.t}
    if route == ("POST", "cells") and len(parts) == 1:
        ctype = _choice(body, "type", ("macro", "small", "subthz"))
        x, y = body.get("x"), body.get("y")
        if ctype is None or not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
            raise HttpError(422, "type, x and y are required")
        try:
            return tw.add_cell(ctype, float(x), float(y), construct=True).to_json()
        except ValueError as exc:
            raise HttpError(400, str(exc)) from exc
    if parts[:1] == ["cells"] and len(parts) == 2:
        cid = _int(parts[1])
        try:
            if method == "PATCH":
                sleeping, failed = body.get("sleeping"), body.get("failed")
                if any(v is not None and not isinstance(v, bool) for v in (sleeping, failed)):
                    raise HttpError(422, "sleeping and failed must be booleans")
                with tw.lock:
                    cell = tw.cell_by_id(cid)
                    if cell is not None and failed is False and cell.failed and tw.economy is not None:
                        tw.economy.repair_fee(cell)
                    return tw.set_cell(cid, sleeping, failed).to_json()
            if method == "DELETE":
                return {"ok": True, "refund": tw.economy.sell(cid)}
        except KeyError as exc:
            raise HttpError(404, "no such cell") from exc
        except ValueError as exc:
            raise HttpError(409, str(exc)) from exc
    if method == "POST" and parts[:1] == ["cells"] and len(parts) == 3 and parts[2] == "upgrade":
        try:
            with tw.lock:
                return tw.economy.upgrade(_int(parts[1]))
        except KeyError as exc:
            raise HttpError(404, "no such cell") from exc
        except ValueError as exc:
            raise HttpError(409, str(exc)) from exc
    if parts[:1] == ["economy"]:
        return _economy(method, parts[1:], body)
    if method == "PATCH" and parts[:1] == ["agents"] and len(parts) == 2:
        agent = next((a for a in tw.agents if a.key == parts[1]), None)
        if agent is None:
            raise HttpError(404, "no such agent")
        if not isinstance(body.get("enabled"), bool):
            raise HttpError(422, "enabled must be a boolean")
        try:
            with tw.lock:
                if body["enabled"] and tw.economy is not None:
                    tw.economy.license_agent(agent)
                agent.enabled = body["enabled"]
        except ValueError as exc:
            raise HttpError(409, str(exc)) from exc
        return agent.status()
    if route == ("POST", "scenario"):
        name = _choice(body, "name", SCENARIOS)
        if name is None:
            raise HttpError(422, "name is required")
        try:
            msg = tw.trigger(name)
        except ValueError as exc:
            raise HttpError(400, str(exc)) from exc
        return {"message": msg, "label": SCENARIOS[name]}
    if route == ("POST", "profile"):
        key = _choice(body, "key", PROFILE_KEYS)
        overrides = {k: _num(body, k, lo, hi) for k, (lo, hi) in PROFILE_LIMITS.items()}
        try:
            prof = tw.set_profile(key, **overrides)
        except ValueError as exc:
            raise HttpError(400, str(exc)) from exc
        return {"key": tw.profile_key, **{k: v for k, v in prof.items() if k != "diurnal"}}
    if method == "POST" and parts[:1] == ["recommendations"] and len(parts) == 3:
        rid = _int(parts[1])
        try:
            with tw.lock:
                if parts[2] == "apply":
                    return tw.advisor.apply(rid, override=body.get("override") is True).to_json()
                if parts[2] == "dismiss":
                    tw.advisor.dismiss(rid)
                    return {"ok": True}
        except KeyError as exc:
            raise HttpError(404, "recommendation no longer open") from exc
        except ValueError as exc:
            raise HttpError(409, str(exc)) from exc
    if method == "POST" and parts == ["advisor", "ask"]:
        q = body.get("question")
        if not isinstance(q, str) or not 2 <= len(q.strip()) <= 400:
            raise HttpError(422, "question must be 2-400 characters")
        with tw.lock:
            return {"answer": tw.advisor.fallback_answer(), "source": "built-in"}
    if parts[:1] == ["lab"]:
        return _lab(method, parts[1:], body)
    if route == ("GET", "missions"):
        return {"catalog": tw.missions.catalog(), "active": tw.missions.to_json(), "results": tw.missions.results[-10:]}
    if method == "POST" and parts[:1] == ["missions"] and len(parts) == 2:
        if parts[1] == "start":
            key = _choice(body, "key", MISSIONS)
            if key is None:
                raise HttpError(422, "key is required")
            return tw.missions.start(key)
        if parts[1] == "stop":
            tw.missions.stop()
            return {"ok": True}
    if route == ("GET", "advisor") and parts[1:] == ["context"]:
        with tw.lock:
            return {"context": tw.advisor.context(), "lab": tw.lab.planner_context()}
    if route == ("POST", "reset"):
        tw.reset()
        tw.tick()
        return {"ok": True}
    raise HttpError(404, "not found")


def _economy(method: str, parts: list[str], body: dict):
    tw = twin
    eco = tw.economy
    if method == "GET" and not parts:
        with tw.lock:
            return eco.to_json()
    if method == "POST" and parts == ["preview"]:
        x, y, cid = body.get("x"), body.get("y"), body.get("cellId")
        try:
            with tw.lock:
                return eco.preview(str(body.get("kind", "build")), body.get("type"), x if isinstance(x, (int, float)) else None,
                                   y if isinstance(y, (int, float)) else None, cid if isinstance(cid, int) else None)
        except KeyError as exc:
            raise HttpError(404, "no such cell") from exc
        except ValueError as exc:
            raise HttpError(422, str(exc)) from exc
    raise HttpError(404, "not found")


def _lab(method: str, parts: list[str], body: dict):
    tw = twin
    lab = tw.lab
    if method == "GET" and not parts:
        return lab.to_json()
    if method == "GET" and parts == ["dataset"]:
        with tw.lock:
            return {"jsonl": lab.dataset_jsonl(), "count": len(lab.records)}
    if method == "POST" and parts == ["enabled"]:
        if not isinstance(body.get("enabled"), bool):
            raise HttpError(422, "enabled must be a boolean")
        lab.enabled = body["enabled"]
        return {"enabled": lab.enabled}
    if method == "POST" and parts[:1] == ["candidates"] and len(parts) == 3:
        cid = _int(parts[1])
        try:
            with tw.lock:
                if parts[2] == "apply":
                    return lab.apply_candidate(cid, override=body.get("override") is True)
                if parts[2] == "escalate":
                    return lab.escalate(cid)
                if parts[2] == "falsify":
                    return lab.falsify(cid)
        except KeyError as exc:
            raise HttpError(404, "no such candidate") from exc
        except ValueError as exc:
            raise HttpError(409, str(exc)) from exc
    if method == "POST" and parts == ["branch"]:
        index = body.get("index")
        if not isinstance(index, int):
            raise HttpError(422, "index is required")
        cid = body.get("candidateId")
        horizon = body.get("horizon", 40)
        if not isinstance(horizon, int):
            raise HttpError(422, "horizon must be an integer")
        with tw.lock:
            if cid is None:
                action, label = None, "no change (replay)"
            else:
                c = next((c for c in lab.candidates.values() if c.id == cid), None)
                if c is None:
                    raise HttpError(404, "no such candidate")
                action, label = c.action, c.label
            try:
                return {"id": lab.branch(index, action, label, horizon)}
            except KeyError as exc:
                raise HttpError(404, "no such snapshot") from exc
    if method == "POST" and parts == ["plan"]:
        exps = body.get("experiments")
        if not isinstance(exps, list):
            raise HttpError(422, "experiments must be a list")
        with tw.lock:
            return {"prioritised": lab.plan([e for e in exps if isinstance(e, dict)], str(body.get("source", "planner"))[:40])}
    raise HttpError(404, "not found")


def handle(method: str, path: str, body_json: str | None = None) -> str:
    if twin is None:
        return json.dumps({"status": 503, "data": {"detail": "twin is still starting"}})
    parts = [p for p in path.split("?")[0].split("/") if p]
    if parts[:1] == ["api"]:
        parts = parts[1:]
    try:
        body = json.loads(body_json) if body_json else {}
        if not isinstance(body, dict):
            raise HttpError(422, "body must be a JSON object")
        data = _route(method.upper(), parts, body)
        return json.dumps({"status": 200, "data": data}, separators=(",", ":"))
    except HttpError as exc:
        return json.dumps({"status": exc.status, "data": {"detail": exc.detail}})
    except json.JSONDecodeError:
        return json.dumps({"status": 400, "data": {"detail": "invalid JSON body"}})
