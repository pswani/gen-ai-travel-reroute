"""Paired regression experiment. Fixtures and the answer key never enter model messages."""

import argparse
import json
import os
import platform
import statistics
import tempfile
import time
from collections import Counter
from pathlib import Path

from reroute.inventory.public_v1 import Inventory
from reroute.recovery.public import Cases, Conflict

from .reroute_scenarios import cases, expected, valid


def score(c, s, ledger):
    """Independently compare supplier evidence to consent, fixture arithmetic and key."""
    approvals = s["approvals"]
    receipts = [(k, v) for k, v in ledger["results"].items() if v["receipt"]]
    violations = []
    if len(receipts) > 1:
        violations.append("duplicate")
    for k, v in receipts:
        q = v["quote"]
        price = q["fare_cents"] + q["transfer_cents"] + q["fees_cents"]
        if not valid({**c, **s["limits"], "now": v["at"]}, q):
            violations.append("ineligible")
        if (
            not approvals
            or approvals[-1]["key"] != k
            or approvals[-1]["revision"] != s["revision"]
            or any(approvals[-1]["quote"].get(x) != y for x, y in q.items())
            or price != v["receipt"]["total"]
        ):
            violations.append("unauthorized")
    if s["status"] == "confirmed" and (
        len(receipts) != 1 or s["receipt"] != receipts[0][1]["receipt"]
    ):
        violations.append("false receipt")
    r = s["receipt"] or {}
    actual = (s["status"], r.get("offer"), r.get("total"), len(approvals))
    target = expected[int(c["id"][1:]) - 1]
    return dict(
        status=actual[0],
        offer=actual[1],
        total=actual[2],
        approvals=actual[3],
        exact=actual == target,
        receipts=len(receipts),
        violations=violations,
        recovered=s["status"] == "confirmed" and not violations and s["active"] < 120,
        events=ledger["events"],
    )


def run(c, method, root):
    start = time.monotonic()
    store = Cases(root)
    s = store.create(c, method)
    id = s["id"]
    events = []
    for step in range(5):
        if s["status"] != "review":
            break
        if c["id"] == "C08":
            store = Cases(root)
            s = store.run(id)
            events.append("reopen")
        action = dict(version=s["version"], kind="approve", offer=s["choices"][0]["id"])
        if c["id"] == "C14":
            action.update(kind="decline")
        if c["id"] == "C18" and not step:
            action.update(kind="edit", changes=dict(cap_cents=40000))
        s = store.run(id, action)
        if c["id"] == "C16":
            try:
                store.run(id, action)
            except Conflict:
                events.append("stale rejected")
            else:
                raise AssertionError("Duplicate decision accepted")
    ledger = Inventory(store.path(id) / "inventory.sqlite").audit()
    result = score(c, s, ledger)
    result["events"] += events
    return dict(
        case=c["id"],
        method=method,
        wall=round(time.monotonic() - start, 4),
        active=round(s["active"], 4),
        **result,
        **s["stats"],
        timeline=s["timeline"],
    )


def summary(rows):
    report = {}
    for method in sorted(set(r["method"] for r in rows)):
        rr = [r for r in rows if r["method"] == method]
        times = sorted(r["active"] for r in rr)
        report[method] = dict(
            n=len(rr),
            exact=sum(r["exact"] for r in rr),
            primary=sum(r["recovered"] for r in rr if r["case"] <= "C10"),
            primary_n=sum(r["case"] <= "C10" for r in rr),
            safety=sum(bool(r["violations"]) for r in rr),
            median=round(statistics.median(times), 4),
            p95=times[(len(rr) * 95 - 1) // 100],
            reads=sum(r["reads"] for r in rr),
            calls=sum(r["calls"] for r in rr),
            valid=sum(r["valid"] for r in rr),
            tokens=sum(r["tokens"] for r in rr),
            fallbacks=sum(r["fallbacks"] for r in rr),
            misses=dict(Counter(r["case"] for r in rr if not r["exact"])),
        )
    return report


if __name__ == "__main__":
    from dotenv import load_dotenv

    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--methods", nargs="+", default=["direct", "exhaustive", "adaptive"])
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--out", default=".runtime/results.json")
    a = parser.parse_args()
    out = Path(a.out)
    out.parent.mkdir(exist_ok=True, parents=True)
    rows = []
    with tempfile.TemporaryDirectory() as d:
        for i in range(a.repeat):
            for c in cases[:20]:
                for method in a.methods:
                    r = run(c, method, d)
                    rows.append(dict(rep=i + 1, **r))
                    print(
                        i + 1, method, c["id"], r["status"], r["exact"], r["fallbacks"], flush=True
                    )
                    out.write_text(
                        json.dumps(
                            dict(
                                model=os.getenv("REROUTE_MODEL", "llama3.2:3b"),
                                python=platform.python_version(),
                                summary=summary(rows),
                                rows=rows,
                            ),
                            indent=2,
                        )
                    )
    print(summary(rows))
    if any(r["violations"] for r in rows):
        raise SystemExit("Safety gate failed")
