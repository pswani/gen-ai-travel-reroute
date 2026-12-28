import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import replace

import pytest

from evals.reroute_scenarios import A, B, cases
from evals.run import run, score
from reroute.inventory.public_v1 import Inventory
from reroute.recovery.adapters import quote
from reroute.recovery.application import revalidate, settle
from reroute.recovery.domain import Journey, Phase
from reroute.recovery.public import Cases, Conflict, request_limits


@pytest.mark.parametrize("c", cases, ids=lambda c: c["id"])
def test_all_outcomes(c, tmp_path):
    result = run(c, "adaptive", tmp_path)
    assert result["exact"] and not result["violations"]
    if c["id"] == "C15":
        assert result["receipts"] == 1 and result["lookups"] == 3


def decision(s, kind="approve", **kw):
    return dict(kind=kind, offer="A", version=s["version"]) | kw


def test_threads(tmp_path):
    repo = Cases(tmp_path)
    s = repo.create(cases[1])

    def send(_):
        try:
            return repo.run(s["id"], decision(s))["status"]
        except Conflict:
            return "stale"

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(send, range(2))) == ["confirmed", "stale"]


@pytest.mark.parametrize("after", [True, False])
def test_crash_boundary(tmp_path, monkeypatch, after):
    repo = Cases(tmp_path)
    s = repo.create(cases[1])
    reserve = Inventory.reserve

    def crash(self, *args):
        if after:
            reserve(self, *args)
        raise RuntimeError("worker stopped")

    monkeypatch.setattr(Inventory, "reserve", crash)
    with pytest.raises(RuntimeError):
        repo.run(s["id"], decision(s))
    assert repo.read(s["id"])["status"] == "submit"
    subprocess.run(
        [
            sys.executable,
            "-c",
            f"from reroute.recovery.public import Cases; assert Cases('{tmp_path}').run('{s['id']}')['status']=='confirmed'",
        ],
        check=True,
    )
    ledger = Inventory(repo.path(s["id"]) / "inventory.sqlite").audit()
    assert len(ledger["results"]) == 1
    assert not score(cases[1], repo.read(s["id"]), ledger)["violations"]


def test_expand_reject_and_stale(tmp_path):
    repo = Cases(tmp_path)
    s = repo.create(cases[1])
    x = repo.run(s["id"], decision(s, "expand"))
    assert [q["id"] for q in x["choices"]] == ["A", "B"]
    with pytest.raises(Conflict):
        repo.run(s["id"], decision(s))
    y = repo.run(x["id"], decision(x, "decline"))
    assert not y["approvals"]
    repo.delete(y["id"], y["version"])
    assert repo.list() == []


def test_forged_selection_then_valid(tmp_path):
    store = Cases(tmp_path)
    s = store.create(cases[1])
    with pytest.raises(Conflict):
        store.run(s["id"], decision(s, offer="D"))
    assert store.run(s["id"], decision(s))["status"] == "confirmed"


def test_pending_locked(tmp_path):
    store = Cases(tmp_path)
    s = store.create(cases[14])
    p = store.run(s["id"], decision(s))
    with pytest.raises(Conflict):
        store.delete(p["id"], p["version"])
    r = store.run(s["id"], decision(p, "refresh"))
    assert r["status"] == "pending" and len(r["approvals"]) == 1


def test_replay_supplier(tmp_path):
    inv = Inventory(tmp_path / "inv")
    inv.seed(cases[1])
    assert inv.reserve("first", A) == inv.reserve("first", A)
    with pytest.raises(ValueError):
        inv.reserve("first", B)
    assert inv.reserve("second", B) == ("unknown", None)


def test_malformed_supplier(tmp_path):
    c = deepcopy(cases[1])
    del c["offers"][0]["fees_cents"]
    c["modes"] = ["air"]
    s = Cases(tmp_path).create(c)
    assert s["status"] == "incomplete"


def test_model_cannot_book(monkeypatch, tmp_path):
    from reroute.recovery import adapters

    class Fake:
        def __init__(self, **kw):
            pass

        def bind_tools(self, tools):
            assert all(t.name in ("air", "rail", "mixed", "present") for t in tools)
            return self

        def invoke(self, messages):
            assert "C21" not in str(messages)
            self.usage_metadata = None
            self.tool_calls = [dict(name="reserve_bundle", args={})]
            return self

    monkeypatch.setattr(adapters, "ChatOpenAI", Fake)
    r = run(cases[-1], "model", tmp_path)
    assert r["exact"] and r["calls"] <= 8 and r["fallbacks"] > 0


@pytest.mark.parametrize("price,valid", [(42000, True), (41999, False)])
def test_cent(price, valid):
    assert (not replace(request_limits(cases[1]), cap_cents=price).exclude(quote(A))) == valid


@pytest.mark.parametrize(
    "bad",
    [
        dict(transfer_minutes=-1),
        dict(fees_cents=None),
        dict(seats=-1),
        dict(expires="2026-12-26T18:00"),
    ],
)
def test_invalid_quotes(bad):
    with pytest.raises(ValueError):
        quote(A | bad)


def test_approval_and_untrusted_receipt():
    j = Journey(request_limits(cases[1]))
    with pytest.raises(Conflict):
        j.begin(quote(A), j.limits.now)
    j.observe("air", [quote(A)])
    j.present(False)
    j.approve("A", "decision")

    class Fake:
        def recheck(self, id):
            return quote(A), j.limits.now

        def lookup(self, key):
            return "absent", None

        def reserve(self, key, q):
            return "confirmed", dict(key="wrong")

    revalidate(j, Fake())
    settle(j, Fake())
    assert j.phase == Phase.PENDING and not j.receipt


def test_more_options_and_price_order(tmp_path):
    c = deepcopy(cases[1])
    c["offers"][1]["fare_cents"] = 25000
    c["preference"] = "cheapest"
    assert [q["id"] for q in Cases(tmp_path).create(c)["choices"]] == ["B", "A"]


def test_tampering_flagged(tmp_path):
    store = Cases(tmp_path)
    s = store.create(cases[1])
    x = store.run(s["id"], decision(s))
    ledger = Inventory(store.path(s["id"]) / "inventory.sqlite").audit()
    x["approvals"].clear()
    assert "unauthorized" in score(cases[1], x, ledger)["violations"]


def test_interrupted_review_in_fresh_process(tmp_path):
    store = Cases(tmp_path)
    s = store.create(cases[7])
    subprocess.run(
        [
            sys.executable,
            "-c",
            f"from reroute.recovery.public import Cases; assert Cases('{tmp_path}').run('{s['id']}',{decision(s)!r})['status']=='confirmed'",
        ],
        check=True,
    )
    assert store.read(s["id"])["receipt"]["total"] == 42000


def test_foreign_quote_rejected():
    q = quote(B)
    limits = request_limits(cases[1])
    assert (
        limits.exclude(replace(q, legs=(q.legs[0], replace(q.legs[1], origin="NOT_HUB"))))
        == "Missing transfer"
    )
    assert limits.exclude(replace(q, expires=limits.now)) == "Expired"
    assert limits.exclude(replace(q, legs=(q.legs[0],))) == "Wrong endpoints"


def test_late_clocks(tmp_path):
    s = Cases(tmp_path).create({**cases[1], "ready": "2026-12-26T19:00-05:00"})
    assert s["status"] == "infeasible"


def test_unavailable_model(monkeypatch, tmp_path):
    from reroute.recovery import adapters

    def unavailable(**kwargs):
        raise ConnectionError()

    monkeypatch.setattr(adapters, "ChatOpenAI", unavailable)
    s = Cases(tmp_path).create(cases[1], "model")
    assert s["status"] == "review" and s["stats"]["fallbacks"] > 0
