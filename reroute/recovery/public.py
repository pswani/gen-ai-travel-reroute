"""Local case facade and durable LangGraph orchestration."""

import json
import shutil
import sqlite3
import time
import uuid
from contextlib import closing
from dataclasses import asdict, fields
from pathlib import Path
from typing import TypedDict

from filelock import FileLock
from langchain.tools import tool
from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from reroute.inventory.public_v1 import Inventory

from .adapters import Gateway, Planner, decode, encode, limits, plain
from .application import options, revalidate, review, scopes, settle
from .domain import Conflict, Journey, Limits, Phase, instant


class Cursor(TypedDict):
    version: int
    node: str


PAUSED = {Phase.CLARIFY, Phase.REVIEW, Phase.EMPTY, Phase.PARTIAL, Phase.PENDING}


def uid():
    return uuid.uuid4().hex


def request_limits(c):
    return limits({f.name: c[f.name] for f in fields(Limits)})


def view(s):
    j = decode(s["journey"])

    def row(q):
        return {
            **plain(q),
            "total": q.total,
            "venue": q.venue.isoformat(),
            "reason": j.limits.exclude(q),
            "slack": int((instant(j.limits.deadline) - q.venue).total_seconds() / 60)
            if j.limits.deadline
            else None,
        }

    return {
        k: s[k]
        for k in (
            "id",
            "scenario",
            "method",
            "version",
            "stats",
            "timeline",
            "updated",
            "active",
            "fault",
        )
    } | dict(
        status=j.phase,
        limits=asdict(j.limits),
        revision=j.revision,
        receipt=j.receipt,
        choices=[row(q) for q in j.choices()],
        excluded=[row(q) for q in j.offers.values() if j.limits.exclude(q)],
        approvals=[dict(key=k, revision=v, quote=row(q)) for k, v, q in j.approvals],
        covered=j.covered,
        missed=j.missed,
    )


class Cases:
    def __init__(self, root):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def path(self, id):
        if len(id) != 32 or not all(c in "0123456789abcdef" for c in id):
            raise KeyError(id)
        return self.root / id

    def load(self, id):
        file = self.path(id) / "case.sqlite"
        if not file.exists():
            raise KeyError(id)
        with closing(sqlite3.connect(file)) as db:
            return json.loads(db.execute("select body from recovery").fetchone()[0])

    def save(self, s):
        with closing(sqlite3.connect(self.path(s["id"]) / "case.sqlite")) as db, db:
            s["updated"] = time.time()
            db.execute("create table if not exists recovery(body text)")
            db.execute("delete from recovery")
            db.execute("insert into recovery values(?)", (json.dumps(s),))

    def read(self, id):
        return view(self.load(id))

    def list(self):
        rows = []
        for path in self.root.glob("*/case.sqlite"):
            try:
                s = self.load(path.parent.name)
                rows.append(
                    {k: s[k] for k in ("id", "scenario", "updated", "version")}
                    | dict(status=s["journey"]["phase"])
                )
            except (KeyError, sqlite3.Error, TypeError):
                continue
        return sorted(rows, key=lambda x: -x["updated"])

    def delete(self, id, version):
        path = self.path(id)
        with FileLock(str(path) + ".lock", timeout=5):
            s = self.load(id)
            if s["version"] != version or s["journey"]["phase"] in (
                "pending",
                "submit",
                "lookup",
                "check",
            ):
                raise Conflict("Refresh or reconcile before deleting.")
            shutil.rmtree(path)

    def purge(self):
        for row in self.list():
            if row["status"] in ("confirmed", "declined") and time.time() - row["updated"] > 604800:
                self.delete(row["id"], row["version"])

    def create(self, c, method="adaptive"):
        if method not in ("model", "adaptive", "exhaustive", "direct"):
            raise ValueError("Unknown planner")
        id = uid()
        path = self.path(id)
        path.mkdir()
        Inventory(path / "inventory.sqlite").seed(c)

        @tool
        def inspect_trip() -> dict:
            """Inspect cancelled itinerary and travel constraints."""
            return asdict(request_limits(c))

        j = Journey(limits(inspect_trip.invoke({})))
        s = dict(
            id=id,
            scenario=c["id"],
            fault=c["fault"],
            method=method,
            version=0,
            journey=encode(j),
            stats=dict(calls=0, tokens=0, valid=0, fallbacks=0, reads=0, lookups=0),
            active=0,
            timeline=[f"Cancellation {c['cancelled']} verified · Boston to Chicago"],
        )
        self.save(s)
        return self.run(id)

    def run(self, id, action=None):
        path = self.path(id)
        if not path.is_dir():
            raise KeyError(id)
        with (
            FileLock(str(path) + ".lock", timeout=45),
            closing(sqlite3.connect(path / "graph.sqlite", check_same_thread=False)) as db,
        ):
            s = self.load(id)
            j = decode(s["journey"])
            if action and action.get("kind") == "approve" and s["active"] >= 110:
                raise Conflict("Time limit reached. Start a fresh search.")
            if action and (action["version"] != s["version"] or j.phase not in PAUSED):
                raise Conflict("This decision is stale. Reopen the trip.")

            # Command(resume=...) persists its value before a node runs. Reject
            # malformed/stale decisions on a detached root first, under the same lock.
            def validate_and_apply(target, a):
                updated = (
                    limits({**asdict(target.limits), **a["changes"]})
                    if a["kind"] == "edit"
                    else None
                )
                review(target, a, uid(), updated)

            if action:
                validate_and_apply(decode(s["journey"]), action)
            supplier = Gateway(Inventory(path / "inventory.sqlite"))
            planner = Planner(supplier, s["method"])
            stats = s["stats"]
            log = s["timeline"].append

            def save(start):
                s["version"] += 1
                s["active"] += time.monotonic() - start
                s["journey"] = encode(j)
                self.save(s)
                return cursor()

            def cursor():
                node = (
                    "human"
                    if j.phase in PAUSED
                    else {
                        Phase.SEARCH: "search",
                        Phase.CHECK: "check",
                        Phase.SUBMIT: "reserve",
                        Phase.LOOKUP: "lookup",
                    }.get(j.phase, END)
                )
                return dict(version=s["version"], node=node)

            def human(state):
                a = interrupt({"version": s["version"], "phase": j.phase.value})
                start = time.monotonic()
                if a["version"] != s["version"]:
                    raise Conflict("Expired approval")
                validate_and_apply(j, a)
                s["expand"] = a["kind"] == "expand"
                if a["kind"] == "refresh":
                    stats["lookups"] = 0
                if a["kind"] == "approve":
                    log(
                        f"Traveler approved {j.selected.id} v{j.selected.version} · ${j.selected.total / 100:.2f}"
                    )
                else:
                    log(
                        {
                            "expand": "Traveler requested all routes",
                            "edit": "Traveler revised trip",
                            "decline": "Traveler declined",
                            "refresh": "Traveler requested status",
                        }[a["kind"]]
                    )
                return save(start)

            def search(state):
                start = time.monotonic()
                allowed = options(j, "exhaustive" if s.get("expand") else s["method"])
                before = stats["fallbacks"]
                evidence = dict(
                    allowed=allowed,
                    checked=j.covered,
                    valid=len(j.choices()),
                    reasons=[j.limits.exclude(q) for q in j.offers.values()],
                    changes=j.replans,
                )
                choice = (
                    planner.choose(allowed, evidence, stats)
                    if s["active"] < 110 and stats["reads"] < 12
                    else "present"
                )
                if stats["fallbacks"] > before:
                    log("Local policy fallback · " + stats.get("error", "model budget"))
                if choice == "present":
                    j.present(set(j.covered) == set(scopes(j)))
                    log(f"Comparison complete · {len(j.choices())} eligible · {j.phase.value}")
                else:
                    log(
                        (
                            "Model"
                            if s["method"] == "model" and stats["fallbacks"] == before
                            else "Policy"
                        )
                        + f" chose {choice} · "
                        + (
                            "expand after direct checks"
                            if choice == "mixed"
                            else "check direct inventory"
                        )
                    )
                    rows = None
                    for delay in (0, 0.5, 1):
                        if stats["reads"] >= 12 or s["active"] + time.monotonic() - start >= 110:
                            break
                        if delay:
                            time.sleep(delay)
                        stats["reads"] += 1
                        try:
                            rows = planner.tools[choice].invoke({})
                        except TimeoutError:
                            rows = None
                        if rows is not None:
                            break
                        log(f"{choice.title()} unavailable · read {stats['reads']}")
                    j.observe(choice, rows)
                    if rows is not None:
                        log(f"{choice.title()} · {len(rows)} bundles checked")
                return save(start)

            def check(state):
                start = time.monotonic()
                log(revalidate(j, supplier))
                return save(start)

            def commit(state):
                start = time.monotonic()
                lookup = j.phase == Phase.LOOKUP
                if lookup:
                    stats["lookups"] += 1
                result = settle(j, supplier)
                log(("Ledger lookup" if lookup else "Reservation") + " · " + result)
                if j.phase == Phase.LOOKUP and stats["lookups"] >= 3:
                    j.pause_lookup()
                return save(start)

            graph = StateGraph(Cursor)
            graph.add_edge(START, "route")
            graph.add_node("route", lambda state: cursor())
            for name, fn in dict(
                human=human, search=search, check=check, reserve=commit, lookup=commit
            ).items():
                graph.add_node(name, fn)
                graph.add_edge(name, "route")
            graph.add_conditional_edges("route", lambda state: state["node"])
            app = graph.compile(checkpointer=SqliteSaver(db))
            cfg = {
                "configurable": {"thread_id": id},
                "recursion_limit": 90,
                "run_name": "ReRoute recovery",
            }
            checkpoint = app.get_state(cfg)
            if not checkpoint.interrupts or checkpoint.values.get("version") != s["version"]:
                app.invoke(cursor(), cfg)
            if action:
                app.invoke(Command(resume=action), cfg)
            return view(s)
