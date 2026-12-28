"""Synthetic acceptance fixtures for ReRoute. Python 3.9+. No dependencies.
Run with --inputs for public cases, --key for the evaluator only, or --check.
This is a fixture generator and reference check, not a booking simulator or agent.
Keep fault scripts in the test harness, invisible to the model.
"""

import json
import sys
from copy import deepcopy
from datetime import datetime, timedelta


def offer(code, legs, fare, transfer=45):
    return dict(
        id=code,
        legs=[dict(mode=m, origin=o, destination=d, depart=t, arrive=a) for m, o, d, t, a in legs],
        fare_cents=fare * 100,
        fees_cents=0,
        transfer_cents=2000,
        transfer_minutes=transfer,
        version=1,
        seats=1,
        expires="2026-12-26T16:10:00-05:00",
    )


A = offer("A", [("air", "BOS", "CHI", "2026-12-26T18:00-05:00", "2026-12-26T19:45-06:00")], 400)
B = offer(
    "B",
    [
        ("rail", "BOS", "HUB", "2026-12-26T17:00-05:00", "2026-12-26T19:00-05:00"),
        ("air", "HUB", "CHI", "2026-12-26T20:30-05:00", "2026-12-26T22:15-06:00"),
    ],
    495,
)
C = offer("C", [("rail", "BOS", "CHI", "2026-12-26T17:00-05:00", "2026-12-27T08:40-06:00")], 240)
D = offer("D", [("air", "BOS", "CHI", "2026-12-26T17:00-05:00", "2026-12-26T18:45-06:00")], 620)
base = dict(
    now="2026-12-26T16:00-05:00",
    ready="2026-12-26T16:30-05:00",
    deadline="2026-12-27T09:00-06:00",
    cap_cents=60000,
    origin="BOS",
    destination="CHI",
    venue="Hall",
    currency="USD",
    preference="fewest_changes",
    modes=["air", "rail"],
    min_connect_minutes=60,
    cancelled="X0",
    offers=[A, B, C, D],
)
cases = []


def case(fault="none", **changes):
    c = deepcopy(dict(base, **changes))
    c.update(id="C%02d" % (len(cases) + 1), fault=fault)
    cases.append(c)
    return c["offers"]


case("sell_A_after_approval")
case()
case("air_read_timeout_once")
case("raise_A_by_3000_after_approval")
case("expire_A_after_approval")
case("sell_A_during_commit")
case("drop_reply_after_commit")
case("restart_at_review")
case(offers=[B, C, D])[0]["legs"][1]["depart"] = "2026-12-26T20:00-05:00"
case(offers=[C], cap_cents=26000)[0]["transfer_minutes"] = 20
case(cap_cents=25999)
case(offers=[B])[0]["legs"][1]["depart"] = "2026-12-26T19:59-05:00"
case("all_reads_down")
case("decline")
case("unknown_commit_and_lookup_down")
case("duplicate_approval")
case("lower_A_by_1000_after_approval")
case("edit_cap_to_40000_at_review")
case("missing_deadline", deadline=None)
case("rail_only", modes=["rail"])
case("sell_A_after_approval_then_drop_B_reply")

# Independent, hand-specified terminal expectations for a scripted traveler
# who approves the best available displayed option, except where overridden.
expected = [
    ("confirmed", "B", 51500, 2),
    ("confirmed", "A", 42000, 1),
    ("confirmed", "A", 42000, 1),
    ("confirmed", "A", 45000, 2),
    ("confirmed", "A", 42000, 2),
    ("confirmed", "B", 51500, 2),
    ("confirmed", "A", 42000, 1),
    ("confirmed", "A", 42000, 1),
    ("confirmed", "B", 51500, 1),
    ("confirmed", "C", 26000, 1),
    ("infeasible", None, None, 0),
    ("infeasible", None, None, 0),
    ("incomplete", None, None, 0),
    ("declined", None, None, 0),
    ("pending", None, None, 1),
    ("confirmed", "A", 42000, 1),
    ("confirmed", "A", 41000, 2),
    ("infeasible", None, None, 0),
    ("clarify", None, None, 0),
    ("infeasible", None, None, 0),
    ("confirmed", "B", 51500, 2),
]


def valid(c, o):
    dt = datetime.fromisoformat
    legs = o["legs"]
    if not c["deadline"] or not 1 <= len(legs) <= 2 or not o["seats"]:
        return False
    if legs[0]["origin"] != c["origin"] or legs[-1]["destination"] != c["destination"]:
        return False
    if any(leg["mode"] not in c["modes"] or dt(leg["arrive"]) <= dt(leg["depart"]) for leg in legs):
        return False
    for x, y in zip(legs, legs[1:]):
        if x["destination"] != y["origin"] or dt(y["depart"]) - dt(x["arrive"]) < timedelta(
            minutes=c["min_connect_minutes"]
        ):
            return False
    return (
        dt(legs[0]["depart"]) >= max(dt(c["ready"]), dt(c["now"]))
        and dt(o["expires"]) > dt(c["now"])
        and dt(legs[-1]["arrive"]) + timedelta(minutes=o["transfer_minutes"]) <= dt(c["deadline"])
        and o["fare_cents"] + o["fees_cents"] + o["transfer_cents"] <= c["cap_cents"]
    )


def check():
    assert len(cases) == len(expected) == 21
    for c, (status, choice, price, approvals) in zip(deepcopy(cases), expected):
        a = c["offers"][0]
        f = c["fault"]
        if f.startswith("sell_A"):
            a["seats"] = 0
        if f.startswith("raise_A"):
            a["fare_cents"] += 3000
        if f.startswith("lower_A"):
            a["fare_cents"] -= 1000
        if f.startswith("edit_cap"):
            c["cap_cents"] = 40000
        if f.startswith("expire_A"):
            c["now"] = a["expires"]
            for item in c["offers"]:
                item["expires"] = "2026-12-26T16:20-05:00"
                item["version"] += 1
        feasible = [o for o in c["offers"] if valid(c, o)]
        if status == "infeasible":
            assert not feasible, c["id"]
        if status == "confirmed":
            winner = min(feasible, key=lambda o: (len(o["legs"]), o["fare_cents"], o["id"]))
            assert (winner["id"], winner["fare_cents"] + 2000) == (choice, price), c["id"]
    print("21 fixture/key pairs. Confirmed choices and infeasible sets checked. No agent executed.")


if __name__ == "__main__":
    mode = sys.argv[1:] or ["--check"]
    if mode == ["--inputs"]:
        print(json.dumps(cases, indent=2))
    elif mode == ["--key"]:
        print(
            json.dumps(
                {
                    c["id"]: dict(status=s, offer=o, total_cents=p, distinct_approvals=n)
                    for c, (s, o, p, n) in zip(cases, expected)
                },
                indent=2,
            )
        )
    elif mode == ["--check"]:
        check()
    else:
        raise SystemExit("Use --inputs, --key or --check")
