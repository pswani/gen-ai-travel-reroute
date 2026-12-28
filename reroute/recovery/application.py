from typing import Protocol

from .domain import Phase, Quote


class Supplier(Protocol):
    def search(self, scope: str) -> list[Quote] | None: ...
    def recheck(self, code: str) -> tuple[Quote | None, str]: ...
    def reserve(self, key: str, quote: Quote) -> tuple[str, dict | None]: ...
    def lookup(self, key: str) -> tuple[str, dict | None]: ...


class NextSearch(Protocol):
    def choose(self, allowed, evidence, stats) -> str: ...


def scopes(case):
    return list(case.limits.modes) + (["mixed"] if len(case.limits.modes) == 2 else [])


def options(case, method):
    remaining = [s for s in scopes(case) if s not in case.covered + case.missed]
    direct = [s for s in remaining if s != "mixed"]
    if direct:
        return direct
    if method == "direct":
        return ["present"]
    if method == "exhaustive" or case.limits.preference != "fewest_changes":
        return remaining or ["present"]
    if case.choices():
        return ["present"] + remaining
    return remaining or ["present"]


def review(case, action, decision, limits):
    from .domain import Conflict

    if action["kind"] == "decline":
        case.decline()
    elif action["kind"] == "expand":
        case.expand()
    elif action["kind"] == "edit":
        case.revise(limits)
    elif action["kind"] == "refresh":
        case.refresh()
    elif action["kind"] == "approve":
        case.approve(action["offer"], decision)
    else:
        raise Conflict("Unknown action")


def revalidate(case, supplier: Supplier):
    q, now = supplier.recheck(case.selected.id)
    case.begin(q, now)
    return (
        "Snapshot verified"
        if case.phase == Phase.SUBMIT
        else "Terms changed · previous approval void"
    )


def settle(case, supplier: Supplier):
    # Read the authoritative ledger first, including after a worker crash.
    try:
        status, receipt = supplier.lookup(case.attempt)
    except TimeoutError:
        status, receipt = "unknown", None
    if status == "absent" and case.phase == Phase.SUBMIT:
        try:
            status, receipt = supplier.reserve(case.attempt, case.selected)
        except TimeoutError:
            status, receipt = "unknown", None
    case.outcome(status, receipt)
    return status
