import json
import os
from dataclasses import asdict

from langchain.tools import tool
from langchain_openai import ChatOpenAI

from .domain import Journey, Leg, Limits, Phase, Quote


def quote(x):
    return Quote(**{**x, "legs": tuple(Leg(**leg) for leg in x["legs"])})


def plain(q):
    return json.loads(json.dumps(asdict(q)))


def limits(x):
    return Limits(**{**x, "modes": tuple(x["modes"])})


def encode(j):
    return {
        **vars(j),
        "limits": asdict(j.limits),
        "offers": {k: plain(q) for k, q in j.offers.items()},
        "approvals": [(k, v, plain(q)) for k, v, q in j.approvals],
    }


def decode(x):
    j = Journey(limits(x["limits"]))
    j.phase = Phase(x["phase"])
    for k in ("revision", "attempt", "receipt", "covered", "missed", "replans"):
        setattr(j, k, x[k])
    j.offers = {k: quote(q) for k, q in x["offers"].items()}
    j.approvals = [(k, v, quote(q)) for k, v, q in x["approvals"]]
    return j


class Gateway:
    def __init__(self, inventory):
        self.inventory = inventory

    def search(self, scope):
        rows = self.inventory.search(scope)
        if rows is None:
            return None
        try:
            return [quote(o) for o in rows]
        except (TypeError, ValueError, KeyError):
            return None

    def recheck(self, code):
        row, now = self.inventory.recheck(code)
        return quote(row) if row else None, now

    def reserve(self, key, q):
        return self.inventory.reserve(key, plain(q))

    def lookup(self, key):
        return self.inventory.lookup(key)


class Planner:
    def __init__(self, gateway, method):
        self.method = method

        @tool
        def air() -> list:
            """Search nonstop flights from Boston to Chicago."""
            return gateway.search("air")

        @tool
        def rail() -> list:
            """Search direct trains to Chicago."""
            return gateway.search("rail")

        @tool
        def mixed() -> list:
            """Expand to a train and a connecting flight when direct options fail."""
            return gateway.search("mixed")

        @tool
        def present() -> str:
            """Present available valid direct choices to the traveler now."""
            return "present"

        self.tools = {t.name: t for t in (air, rail, mixed, present)}

    def choose(self, allowed, evidence, stats):
        if self.method != "model" or allowed == ["present"]:
            return allowed[0]
        for _ in range(2):
            if stats["calls"] >= 8:
                break
            stats["calls"] += 1
            try:
                model = ChatOpenAI(
                    model=os.getenv("REROUTE_MODEL", "llama3.2:3b"),
                    base_url=os.getenv("REROUTE_URL", "http://127.0.0.1:11434/v1"),
                    api_key=os.getenv("REROUTE_KEY", "ollama"),
                    temperature=0,
                    timeout=12,
                    max_retries=0,
                    max_tokens=100,
                )
                msg = model.bind_tools([self.tools[k] for k in allowed]).invoke(
                    [
                        (
                            "system",
                            "Call exactly one tool with no arguments. Check direct flights and rail first. If viable direct routes exist, present now. Otherwise expand to mixed when available.",
                        ),
                        ("user", json.dumps(evidence)),
                    ]
                )
                stats["tokens"] += (msg.usage_metadata or {}).get("total_tokens", 0)
                if (
                    len(msg.tool_calls) == 1
                    and msg.tool_calls[0]["name"] in allowed
                    and not msg.tool_calls[0]["args"]
                ):
                    stats["valid"] += 1
                    return msg.tool_calls[0]["name"]
                stats["error"] = "invalid tool selection"
            except Exception as e:
                stats["error"] = type(e).__name__
                if "Connection" in type(e).__name__ or "Timeout" in type(e).__name__:
                    break
        stats["fallbacks"] += 1
        return allowed[0]
