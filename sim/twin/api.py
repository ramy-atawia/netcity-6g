"""FastAPI service exposing the twin to the web UI."""

from __future__ import annotations

import asyncio
import os
import time
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .engine import SCENARIOS, Twin
from .smo.agents import INTENTS

MAX_TICKS_PER_SECOND = 20

twin: Twin | None = None


def get_twin() -> Twin:
    assert twin is not None
    return twin


async def run_loop() -> None:
    carry = 0.0
    last = time.perf_counter()
    while True:
        await asyncio.sleep(0.05)
        now = time.perf_counter()
        elapsed, last = now - last, now
        tw = get_twin()
        if tw.paused:
            carry = 0.0
            continue
        carry = min(carry + elapsed * tw.speed, MAX_TICKS_PER_SECOND * 0.25)
        while carry >= 1.0:
            carry -= 1.0
            await asyncio.to_thread(tw.tick)


@asynccontextmanager
async def lifespan(_: FastAPI):
    global twin
    twin = Twin(seed=int(os.environ.get("TWIN_SEED", "7")), use_sumo=os.environ.get("TWIN_NO_SUMO") != "1")
    task = asyncio.create_task(run_loop())
    try:
        yield
    finally:
        task.cancel()
        twin.close()


app = FastAPI(title="6G Network Digital Twin", lifespan=lifespan)


@app.middleware("http")
async def same_origin_writes(request: Request, call_next):
    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        site = request.headers.get("sec-fetch-site")
        if site is not None and site not in ("same-origin", "none"):
            return JSONResponse({"detail": "cross-site request refused"}, status_code=403)
    return await call_next(request)


class ControlIn(BaseModel):
    paused: bool | None = None
    speed: float | None = Field(default=None, ge=0.25, le=10)
    intent: Literal["balanced", "green", "performance"] | None = None


class CellIn(BaseModel):
    type: Literal["macro", "small", "subthz"]
    x: float
    y: float


class CellPatch(BaseModel):
    sleeping: bool | None = None
    failed: bool | None = None


class AgentPatch(BaseModel):
    enabled: bool


class ScenarioIn(BaseModel):
    name: Literal["stadium", "rush_hour", "outage", "night", "morning"]


@app.get("/api/health")
def health():
    tw = get_twin()
    return {"ok": True, "t": tw.t, "mobility": tw.vehicles.engine_name}


@app.get("/api/world")
def world():
    return get_twin().static_info()


@app.get("/api/state")
def state():
    return get_twin().state()


@app.get("/api/history")
def history():
    return get_twin().history_json()


@app.get("/api/heatmap")
async def heatmap():
    return await asyncio.to_thread(get_twin().heatmap)


@app.post("/api/control")
def control(body: ControlIn):
    tw = get_twin()
    with tw.lock:
        if body.paused is not None:
            tw.paused = body.paused
        if body.speed is not None:
            tw.speed = body.speed
        if body.intent is not None:
            tw.intent = body.intent
    return {"paused": tw.paused, "speed": tw.speed, "intent": tw.intent, "intentLabel": INTENTS[tw.intent]["label"]}


@app.post("/api/step")
def step():
    tw = get_twin()
    tw.tick()
    return {"t": tw.t}


@app.post("/api/cells")
def add_cell(body: CellIn):
    try:
        cell = get_twin().add_cell(body.type, body.x, body.y)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return cell.to_json()


@app.patch("/api/cells/{cid}")
def patch_cell(cid: int, body: CellPatch):
    try:
        cell = get_twin().set_cell(cid, body.sleeping, body.failed)
    except KeyError as exc:
        raise HTTPException(404, "no such cell") from exc
    return cell.to_json()


@app.delete("/api/cells/{cid}")
def delete_cell(cid: int):
    try:
        get_twin().remove_cell(cid)
    except KeyError as exc:
        raise HTTPException(404, "no such cell") from exc
    return {"ok": True}


@app.patch("/api/agents/{key}")
def patch_agent(key: str, body: AgentPatch):
    tw = get_twin()
    agent = next((a for a in tw.agents if a.key == key), None)
    if agent is None:
        raise HTTPException(404, "no such agent")
    agent.enabled = body.enabled
    return agent.status()


@app.post("/api/scenario")
def scenario(body: ScenarioIn):
    try:
        msg = get_twin().trigger(body.name)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"message": msg, "label": SCENARIOS[body.name]}


@app.post("/api/reset")
async def reset():
    await asyncio.to_thread(get_twin().reset)
    return {"ok": True}
