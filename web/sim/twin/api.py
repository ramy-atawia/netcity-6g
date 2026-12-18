"""FastAPI service exposing the twin to the web UI."""

from __future__ import annotations

import asyncio
import json
import os
import time
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import bridge
from .engine import SCENARIOS, Twin
from .smo.agents import INTENTS

MAX_TICKS_PER_SECOND = 20
LAB_BUDGET_S = 0.06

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
        await asyncio.to_thread(tw.lab.work, LAB_BUDGET_S)


@asynccontextmanager
async def lifespan(_: FastAPI):
    global twin
    twin = Twin(seed=int(os.environ.get("TWIN_SEED", "7")), use_sumo=os.environ.get("TWIN_NO_SUMO") != "1")
    bridge.twin = twin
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


STREAM_INTERVAL_S = 0.2


@app.get("/api/stream")
async def stream(request: Request):
    async def gen():
        last_t = None
        idle = 0
        while not await request.is_disconnected():
            tw = get_twin()
            if tw.t != last_t or idle >= 10:
                last_t, idle = tw.t, 0
                payload = await asyncio.to_thread(lambda: json.dumps(tw.state(), separators=(",", ":")))
                yield f"data: {payload}\n\n"
            else:
                idle += 1
            await asyncio.sleep(STREAM_INTERVAL_S)

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"cache-control": "no-cache, no-transform", "x-accel-buffering": "no"})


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
        cell = get_twin().add_cell(body.type, body.x, body.y, construct=True)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return cell.to_json()


@app.patch("/api/cells/{cid}")
def patch_cell(cid: int, body: CellPatch):
    tw = get_twin()
    try:
        with tw.lock:
            c = tw.cell_by_id(cid)
            if c is not None and body.failed is False and c.failed and tw.economy is not None:
                tw.economy.repair_fee(c)
            cell = tw.set_cell(cid, body.sleeping, body.failed)
    except KeyError as exc:
        raise HTTPException(404, "no such cell") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return cell.to_json()


@app.delete("/api/cells/{cid}")
def delete_cell(cid: int):
    try:
        refund = get_twin().economy.sell(cid)
    except KeyError as exc:
        raise HTTPException(404, "no such cell") from exc
    return {"ok": True, "refund": refund}


@app.patch("/api/agents/{key}")
def patch_agent(key: str, body: AgentPatch):
    tw = get_twin()
    agent = next((a for a in tw.agents if a.key == key), None)
    if agent is None:
        raise HTTPException(404, "no such agent")
    try:
        with tw.lock:
            if body.enabled and tw.economy is not None:
                tw.economy.license_agent(agent)
            agent.enabled = body.enabled
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return agent.status()


@app.post("/api/scenario")
def scenario(body: ScenarioIn):
    try:
        msg = get_twin().trigger(body.name)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"message": msg, "label": SCENARIOS[body.name]}


class ProfileIn(BaseModel):
    key: Literal["weekday", "weekend", "festival", "emergency"] | None = None
    vehicleDensity: float | None = Field(default=None, ge=0.1, le=3)
    pedDensity: float | None = Field(default=None, ge=0.1, le=3)
    xrAdoption: float | None = Field(default=None, ge=0, le=4)
    iotDensity: float | None = Field(default=None, ge=0, le=2)


@app.post("/api/profile")
def profile(body: ProfileIn):
    tw = get_twin()
    try:
        prof = tw.set_profile(body.key, vehicleDensity=body.vehicleDensity, pedDensity=body.pedDensity,
                              xrAdoption=body.xrAdoption, iotDensity=body.iotDensity)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    return {"key": tw.profile_key, **{k: v for k, v in prof.items() if k != "diurnal"}}


class ApplyIn(BaseModel):
    override: bool = False


@app.post("/api/recommendations/{rid}/apply")
def apply_recommendation(rid: int, body: ApplyIn | None = None):
    tw = get_twin()
    try:
        with tw.lock:
            rec = tw.advisor.apply(rid, override=bool(body and body.override))
    except KeyError as exc:
        raise HTTPException(404, "recommendation no longer open") from exc
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from exc
    return rec.to_json()


async def _bridged(request: Request) -> JSONResponse:
    raw = (await request.body()).decode() if request.method != "GET" else None
    out = json.loads(await asyncio.to_thread(bridge.handle, request.method, request.url.path, raw or None))
    return JSONResponse(out["data"], status_code=out["status"])


# Lab, missions and planner context share one dispatcher with the in-browser engine (bridge.py).
for _path in ("/api/economy", "/api/economy/{rest:path}", "/api/cells/{cid}/upgrade", "/api/lab", "/api/lab/{rest:path}", "/api/missions", "/api/missions/{rest:path}", "/api/advisor/context"):
    app.add_api_route(_path, _bridged, methods=["GET", "POST"])


@app.post("/api/recommendations/{rid}/dismiss")
def dismiss_recommendation(rid: int):
    tw = get_twin()
    try:
        with tw.lock:
            tw.advisor.dismiss(rid)
    except KeyError as exc:
        raise HTTPException(404, "recommendation no longer open") from exc
    return {"ok": True}


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=400)


@app.get("/api/llm")
async def llm_status():
    return await asyncio.to_thread(get_twin().llm.status)


@app.post("/api/advisor/ask")
async def ask(body: AskIn):
    tw = get_twin()
    with tw.lock:
        context = tw.advisor.context()
        fallback = tw.advisor.fallback_answer()
    prompt = f"Context from the live twin:\n{context}\n\nOperator question: {body.question.strip()}"
    try:
        answer = await asyncio.to_thread(tw.llm.ask, prompt)
    except RuntimeError as exc:
        raise HTTPException(429, "The advisor is still answering the previous question") from exc
    if answer:
        return {"answer": answer, "source": tw.llm.model}
    return {"answer": fallback, "source": "built-in", "note": tw.llm.last_error}


@app.post("/api/reset")
async def reset():
    await asyncio.to_thread(get_twin().reset)
    return {"ok": True}
