"""Journey Recovery. No framework, clock, model or supplier dependencies."""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum


class Conflict(ValueError):
    """A traveler action that cannot be applied to the current revision."""


def instant(s):
    dt = datetime.fromisoformat(s)
    if not dt.tzinfo:
        raise ValueError("An explicit timezone is required.")
    return dt


@dataclass(frozen=True)
class Leg:
    mode: str
    origin: str
    destination: str
    depart: str
    arrive: str

    def __post_init__(self):
        if self.mode not in ("air", "rail") or instant(self.depart) >= instant(self.arrive):
            raise ValueError("Invalid leg")


@dataclass(frozen=True)
class Quote:
    id: str
    legs: tuple[Leg, ...]
    fare_cents: int
    fees_cents: int
    transfer_cents: int
    transfer_minutes: int
    version: int
    seats: int
    expires: str

    def __post_init__(self):
        instant(self.expires)
        if not self.id or not 1 <= len(self.legs) <= 2 or self.version < 1:
            raise ValueError("Invalid quote")
        for n in (
            self.fare_cents,
            self.fees_cents,
            self.transfer_cents,
            self.transfer_minutes,
            self.seats,
        ):
            if type(n) is not int or n < 0:
                raise ValueError("Incomplete quote")

    @property
    def total(self):
        return self.fare_cents + self.fees_cents + self.transfer_cents

    @property
    def venue(self):
        return instant(self.legs[-1].arrive) + timedelta(minutes=self.transfer_minutes)


@dataclass(frozen=True)
class Limits:
    now: str
    ready: str
    deadline: str | None
    cap_cents: int
    modes: tuple[str, ...]
    preference: str
    min_connect_minutes: int = 60

    def __post_init__(self):
        instant(self.now)
        instant(self.ready)
        if self.deadline:
            instant(self.deadline)
        if (
            type(self.cap_cents) is not int
            or not 0 <= self.cap_cents <= 10000000
            or not self.modes
            or not set(self.modes) <= {"air", "rail"}
            or self.preference not in ("fewest_changes", "cheapest", "earliest")
            or self.min_connect_minutes < 0
        ):
            raise ValueError("Invalid travel constraints")

    def exclude(self, q):
        first, last = q.legs[0], q.legs[-1]
        if not q.seats:
            return "Sold out"
        if instant(q.expires) <= instant(self.now):
            return "Expired"
        if first.origin != "BOS" or last.destination != "CHI":
            return "Wrong endpoints"
        if any(leg.mode not in self.modes for leg in q.legs):
            return "Mode excluded"
        if instant(first.depart) < max(instant(self.ready), instant(self.now)):
            return "Departed or too early"
        if len(q.legs) == 2:
            if first.destination != last.origin:
                return "Missing transfer"
            gap = instant(last.depart) - instant(first.arrive)
            if gap < timedelta(minutes=self.min_connect_minutes):
                return "Connection too short"
        if q.total > self.cap_cents:
            return f"${(q.total - self.cap_cents) / 100:,.2f} over budget"
        if not self.deadline:
            return "Deadline missing"
        if q.venue > instant(self.deadline):
            return f"{(q.venue - instant(self.deadline)).total_seconds() / 60:g} min late"
        return ""

    def rank(self, q):
        primary = {"fewest_changes": len(q.legs), "cheapest": q.total, "earliest": q.venue}
        return primary[self.preference], len(q.legs), q.total, q.venue, q.id


class Phase(StrEnum):
    SEARCH = "search"
    REVIEW = "review"
    CHECK = "check"
    SUBMIT = "submit"
    LOOKUP = "lookup"
    PENDING = "pending"
    DONE = "confirmed"
    DECLINED = "declined"
    EMPTY = "infeasible"
    PARTIAL = "incomplete"
    CLARIFY = "clarify"


class Journey:
    """Only this root grants permission to reserve. Persist immutable input facts per approval."""

    def __init__(self, limits):
        self.limits = limits
        self.phase = Phase.SEARCH if limits.deadline else Phase.CLARIFY
        self.revision = 1
        self.offers = {}
        self.approvals = []
        self.attempt = None
        self.receipt = None
        self.covered = []
        self.missed = []
        self.replans = 0

    def choices(self):
        return sorted(
            (q for q in self.offers.values() if not self.limits.exclude(q)), key=self.limits.rank
        )

    def observe(self, scope, quotes):
        if self.phase != Phase.SEARCH:
            raise Conflict("Search closed")
        if quotes is None:
            self.missed.append(scope)
        else:
            self.covered.append(scope)
            self.offers.update({q.id: q for q in quotes})

    def present(self, complete):
        if self.phase != Phase.SEARCH:
            raise Conflict("Review unavailable")
        self.phase = (
            Phase.REVIEW
            if self.choices()
            else Phase.EMPTY
            if complete and not self.missed
            else Phase.PARTIAL
        )

    def expand(self):
        if (
            self.phase != Phase.REVIEW
            or len(self.limits.modes) != 2
            or "mixed" in self.covered + self.missed
        ):
            raise Conflict("No further route types available.")
        self.phase = Phase.SEARCH

    def revise(self, limits):
        if self.phase not in (Phase.REVIEW, Phase.CLARIFY, Phase.EMPTY, Phase.PARTIAL):
            raise Conflict("Cannot edit now")
        self.revision += 1
        self.limits = limits
        self.phase = Phase.SEARCH if limits.deadline else Phase.CLARIFY
        self.offers = {}
        self.covered = []
        self.missed = []

    def decline(self):
        if self.phase not in (Phase.REVIEW, Phase.CLARIFY, Phase.EMPTY, Phase.PARTIAL):
            raise Conflict("Already submitted")
        self.phase = Phase.DECLINED

    def approve(self, offer_id, decision):
        q = self.offers.get(offer_id)
        if (
            self.phase != Phase.REVIEW
            or q not in self.choices()
            or not decision
            or any(a[0] == decision for a in self.approvals)
        ):
            raise Conflict("Stale or invalid selection")
        self.approvals.append((decision, self.revision, q))
        self.phase = Phase.CHECK

    @property
    def selected(self):
        return self.approvals[-1][2]

    def begin(self, current, now):
        if self.phase != Phase.CHECK:
            raise Conflict("Approval required")
        from dataclasses import replace

        self.limits = replace(self.limits, now=now)
        if current != self.selected or self.limits.exclude(current):
            self.invalidate()
            return
        self.attempt = self.approvals[-1][0]
        self.phase = Phase.SUBMIT

    def invalidate(self):
        if self.phase not in (Phase.CHECK, Phase.SUBMIT, Phase.LOOKUP):
            raise Conflict("No active quote")
        self.replans += 1
        self.attempt = None
        self.phase = Phase.SEARCH if self.replans <= 2 else Phase.PARTIAL
        self.offers = {}
        self.covered = []
        self.missed = []

    def outcome(self, status, receipt):
        if self.phase not in (Phase.SUBMIT, Phase.LOOKUP) or not self.attempt:
            raise Conflict("No attempt")
        if status == "rejected":
            self.invalidate()
        elif status == "confirmed":
            if (
                not receipt
                or not receipt.get("confirmation")
                or receipt.get("key") != self.attempt
                or receipt.get("total") != self.selected.total
                or receipt.get("offer") != self.selected.id
                or receipt.get("version") != self.selected.version
            ):
                self.phase = Phase.PENDING
            else:
                self.receipt = receipt
                self.phase = Phase.DONE
        else:
            self.phase = Phase.LOOKUP

    def pause_lookup(self):
        if self.phase != Phase.LOOKUP:
            raise Conflict("No lookup")
        self.phase = Phase.PENDING

    def refresh(self):
        if self.phase != Phase.PENDING:
            raise Conflict("No pending request")
        self.phase = Phase.LOOKUP
