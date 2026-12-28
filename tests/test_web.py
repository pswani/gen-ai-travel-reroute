import ast
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from reroute.recovery.public import Cases
from reroute.web import app


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setattr(app, "store", Cases(tmp_path))
    return TestClient(app.app)


def test_web(client):
    assert client.get("/").status_code == 200
    s = client.post("/cases", json={"scenario": 21}).json()
    path = "/cases/" + s["id"]
    assert client.get(path).json() == s
    assert client.get("/cases").json()[0]["id"] == s["id"]
    assert (
        client.post(path, json=dict(kind="approve", version=s["version"], offer="D")).status_code
        == 409
    )
    assert (
        client.post(
            path,
            json=dict(
                kind="approve", version=s["version"], offer="A", changes=dict(cap_cents=90000)
            ),
        ).status_code
        == 422
    )
    assert (
        client.post(
            path, json=dict(kind="edit", version=s["version"], changes=dict(cap_cents=40000))
        ).json()["status"]
        == "infeasible"
    )
    assert (
        client.post(path, json=dict(kind="approve", version=s["version"], offer="A")).status_code
        == 409
    )
    assert client.get("/cases/other").status_code == 404
    assert (
        client.post(
            "/cases", json={"scenario": 1}, headers={"Sec-Fetch-Site": "cross-site"}
        ).status_code
        == 403
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"cap_cents": -1},
        {"modes": []},
        {"modes": ["rail", "rail"]},
        {"deadline": "2026-03-08T02:30:00-06:00"},
        {"deadline": "2026-11-01T01:30"},
        {"now": "2000"},
    ],
)
def test_illegal_inputs(client, changes):
    assert client.post("/cases", json=dict(scenario=1, changes=changes)).status_code == 422


def test_parse(client):
    t = "Chicago tomorrow by 9 am, $600"
    assert client.post("/interpret", json=dict(text=t)).json()["cap_cents"] == 60000
    for text in (t + " or $700", t + " Eastern", t.replace(" am", ""), "book now"):
        assert client.post("/interpret", json={"text": text}).status_code == 422


def test_layer_dependencies():
    for path in Path("reroute").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text())):
            if isinstance(node, ast.ImportFrom):
                modules = [node.module or ""]
            elif isinstance(node, ast.Import):
                modules = [n.name for n in node.names]
            else:
                continue
            for name in modules:
                if path.stem in ("application", "domain"):
                    assert name in ("dataclasses", "datetime", "enum", "typing", "domain")
                if path.parent.name == "inventory":
                    assert not name.startswith("reroute.recovery")
                if path.parent.name == "web":
                    assert not name.startswith("reroute.inventory") and (
                        not name.startswith("reroute.recovery") or name == "reroute.recovery.public"
                    )


@pytest.mark.parametrize("amount,cents", [("$600.", 60000), ("$1,000", 100000), ("$512.78", 51278)])
def test_intake_currency(client, amount, cents):
    assert (
        client.post(
            "/interpret", json={"text": f"Get me to Chicago tomorrow by 9 AM for up to {amount}"}
        ).json()["cap_cents"]
        == cents
    )


@pytest.mark.parametrize(
    ("day", "arrival", "offset"),
    [
        ("2026-12-31", "2027-01-01", "-06:00"),
        ("2027-07-10", "2027-07-11", "-05:00"),
        ("2027-03-13", "2027-03-14", "-05:00"),
        ("2027-11-06", "2027-11-07", "-06:00"),
    ],
)
def test_demo_calendar(client, monkeypatch, day, arrival, offset):
    from datetime import date

    monkeypatch.setattr(app, "next_day", lambda: date.fromisoformat(day))
    assert client.get("/demo").json() == {"day": day}
    answer = client.post(
        "/interpret", json={"text": "Chicago tomorrow by 9 am, $600", "demo_day": day}
    ).json()
    assert answer["deadline"] == arrival + "T09:00:00" + offset
    s = client.post(
        "/cases",
        json={"scenario": 21, "demo_day": day, "changes": {"local_deadline": arrival + "T09:00"}},
    ).json()
    assert s["choices"][0]["expires"].startswith(day)
    assert s["limits"]["deadline"] == answer["deadline"]
    assert s["limits"]["now"].startswith(day + "T16:00")
    assert s["choices"][0]["legs"][0]["depart"].startswith(day + "T18:00")
    assert next(x for x in s["excluded"] if x["id"] == "C")["reason"] == "25 min late"
    for offer in ("A", "B"):
        s = client.post(
            "/cases/" + s["id"], json={"kind": "approve", "offer": offer, "version": s["version"]}
        ).json()
    assert s["status"] == "confirmed" and s["receipt"]["total"] == 51500
    assert app.cases[20]["now"].startswith("2026-12-26")


def test_demo_reset_preserves_saved_trips(client, monkeypatch):
    from datetime import date

    monkeypatch.setattr(app, "next_day", lambda: date(2027, 1, 1))
    old = client.post("/cases", json={"scenario": 1}).json()
    monkeypatch.setattr(app, "next_day", lambda: date(2027, 1, 2))
    assert client.post("/cases", json={"scenario": 1, "demo_day": "2027-01-01"}).status_code == 409
    assert (
        client.post("/cases", json={"scenario": 1}).json()["limits"]["now"].startswith("2027-01-02")
    )
    assert client.get("/cases/" + old["id"]).json() == old


@pytest.mark.parametrize("local", ["2027-03-14T02:30", "2027-11-07T01:30"])
def test_demo_transition_requires_clear_time(client, local):
    assert (
        client.post(
            "/cases", json={"scenario": 1, "changes": {"local_deadline": local}}
        ).status_code
        == 422
    )
