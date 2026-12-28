"""Apply a rolling calendar to web demos only. Never mutate benchmark fixtures."""

from copy import deepcopy
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

BOSTON = ZoneInfo("America/New_York")
CHICAGO = ZoneInfo("America/Chicago")


def next_day() -> date:
    now = datetime.now(BOSTON)
    return now.date() + timedelta(days=int(now.hour >= 16))


def chicago_deadline(local: str) -> str:
    wall = datetime.fromisoformat(local)
    if wall.tzinfo or wall.time().isoformat()[:5] != local[11:16]:
        raise ValueError("Expected local date and time")
    first = wall.replace(tzinfo=CHICAGO)
    # Both skipped and repeated wall times require an explicit offset.
    if first.utcoffset() != first.replace(fold=1).utcoffset():
        raise ValueError("Ambiguous or missing Chicago time")
    return first.isoformat()


def reschedule(template: dict, day: date) -> dict:
    trip = deepcopy(template)
    shift = day - datetime.fromisoformat(trip["now"]).date()

    def move(timestamp, zone):
        wall = datetime.fromisoformat(timestamp).replace(tzinfo=None) + shift
        return wall.replace(tzinfo=zone).isoformat()

    for field in ("now", "ready"):
        trip[field] = move(trip[field], BOSTON)
    if trip["deadline"]:
        trip["deadline"] = move(trip["deadline"], CHICAGO)
    for offer in trip["offers"]:
        offer["expires"] = move(offer["expires"], BOSTON)
        for leg in offer["legs"]:
            leg["depart"] = move(leg["depart"], BOSTON)
            leg["arrive"] = move(leg["arrive"], CHICAGO if leg["destination"] == "CHI" else BOSTON)
    return trip
