import json
import os
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Literal

from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from filelock import Timeout
from pydantic import BaseModel, ConfigDict, Field

from evals.reroute_scenarios import cases
from reroute.recovery.public import Cases, Conflict

from .calendar import CHICAGO, chicago_deadline, next_day, reschedule

load_dotenv()
root = Path(__file__).resolve().parents[2]
store = Cases(os.getenv("REROUTE_HOME", root / ".runtime/trips"))
app = FastAPI(title="ReRoute", docs_url=None, redoc_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])
app.mount("/assets", StaticFiles(directory=Path(__file__).parent / "assets"), name="assets")


@app.middleware("http")
async def guard(request, call_next):
    if request.method != "GET" and (
        request.headers.get("sec-fetch-site") == "cross-site"
        or not request.headers.get("content-type", "").startswith("application/json")
    ):
        return JSONResponse({"detail": "Use this application's controls."}, 403)
    res = await call_next(request)
    res.headers["Cache-Control"] = "no-store"
    res.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"
    )
    return res


@app.exception_handler(Conflict)
@app.exception_handler(Timeout)
async def conflict(request, e):
    return JSONResponse(
        {"detail": str(e) if isinstance(e, Conflict) else "Trip busy. Refresh in a moment."}, 409
    )


@app.exception_handler(KeyError)
async def gone(request, e):
    return JSONResponse({"detail": "Trip not found."}, 404)


@app.exception_handler(ValueError)
async def invalid(request, e):
    return JSONResponse({"detail": "Check your trip details and local times."}, 422)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Changes(Strict):
    cap_cents: int | None = Field(None, ge=0, le=10000000, strict=True)
    deadline: str | None = None
    local_deadline: str | None = None
    modes: list[Literal["air", "rail"]] | None = Field(None, min_length=1, max_length=2)
    preference: Literal["cheapest", "earliest", "fewest_changes"] | None = None

    def normalized(self):
        x = self.model_dump(exclude_none=True)
        if self.local_deadline is not None:
            if self.deadline is not None:
                raise ValueError()
            try:
                x["deadline"] = chicago_deadline(x.pop("local_deadline"))
            except ValueError as exc:
                raise HTTPException(
                    422,
                    "Choose an unambiguous Chicago time outside the daylight saving transition.",
                ) from exc
        if self.deadline is not None:
            dt = datetime.fromisoformat(self.deadline)
            if not dt.tzinfo or dt.astimezone(CHICAGO).isoformat() != dt.isoformat():
                raise ValueError()
        if self.modes and len(set(self.modes)) != len(self.modes):
            raise ValueError()
        return x


class Demo(Strict):
    demo_day: date | None = None

    def day(self):
        current = next_day()
        if self.demo_day is not None and self.demo_day != current:
            raise HTTPException(
                409, "The demo date has changed. Select Reset demo to reload the timetable."
            )
        return current


@app.get("/demo")
def demo():
    return {"day": next_day()}


class Start(Demo):
    scenario: int = Field(ge=1, le=21)
    method: Literal["adaptive", "model"] = "adaptive"
    changes: Changes = Field(default_factory=Changes)


class Action(Strict):
    kind: Literal["approve", "expand", "edit", "decline", "refresh", "delete", "recover"]
    version: int
    offer: str = ""
    changes: Changes = Field(default_factory=Changes)


class Request(Demo):
    text: str = Field(max_length=500)


@app.post("/interpret")
def interpret(r: Request):
    # Local, intentionally narrow grammar. Never send raw input to telemetry.
    t = r.text.lower()
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t)
    amounts = re.findall(
        r"(?:\$|budget(?: of)? |under |up to |max )\s*(\d{1,6}(?:\.\d{1,2})?)(?!\d|[.,]\d)", t
    )
    clocks = re.findall(r"\b(\d{1,2})(?::(\d{2}))?\s*([ap]m)\b", t)
    if (
        len(amounts) != 1
        or len(clocks) != 1
        or ("rail only" in t and "flight only" in t)
        or "tomorrow" not in t
        or not re.search(r"\b(chicago|central|ct)\b", t)
        or re.search(r"\b(est|et|pst|pacific|eastern)\b", t)
    ):
        raise HTTPException(
            422,
            "Include one dollar limit, tomorrow, a time with AM/PM and Chicago or Central. Or edit the fields directly.",
        )
    h, m, p = clocks[0]
    if not 1 <= int(h) <= 12 or int(m or 0) > 59:
        raise ValueError()
    return Changes(
        cap_cents=round(float(amounts[0]) * 100),
        local_deadline=f"{r.day() + timedelta(days=1)}T{int(h) % 12 + 12 * (p == 'pm'):02}:{m or '00'}:00",
        preference="cheapest"
        if "cheap" in t
        else "earliest"
        if "earliest" in t
        else "fewest_changes",
        modes=["rail"] if "rail only" in t else ["air"] if "flight only" in t else ["air", "rail"],
    ).normalized()


@app.get("/")
def index():
    return FileResponse(Path(__file__).parent / "assets/index.html")


@app.get("/results")
def results():
    path = root / "docs/results.json"
    return json.loads(path.read_text()) if path.exists() else {"rows": [], "summary": {}}


@app.get("/cases")
def history():
    store.purge()
    return store.list()


@app.post("/cases")
def start(r: Start):
    trip = reschedule(cases[r.scenario - 1], r.day())
    return store.create({**trip, **r.changes.normalized()}, r.method)


@app.get("/cases/{id}")
def read(id: str):
    return store.read(id)


@app.post("/cases/{id}")
def act(id: str, a: Action):
    if a.kind == "delete":
        store.delete(id, a.version)
        return {"deleted": True}
    if a.kind == "recover":
        return store.run(id)
    if a.kind != "edit" and a.changes.model_fields_set:
        raise ValueError()
    return store.run(id, {**a.model_dump(), "changes": a.changes.normalized()})
