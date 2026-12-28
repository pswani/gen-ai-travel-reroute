"""One private supplier ledger per scenario. All state transitions are serialized in SQLite."""

import json
import sqlite3
from contextlib import closing, contextmanager
from datetime import datetime, timedelta


class Inventory:
    def __init__(self, path):
        self.path = path

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("begin immediate")
            row = db.execute("select snapshot from ledger").fetchone()
            state = json.loads(row[0])
            yield state
            db.execute("update ledger set snapshot=?", (json.dumps(state),))

    def seed(self, c):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("create table ledger(snapshot text)")
            state = dict(
                now=c["now"],
                offers={o["id"]: o for o in c["offers"]},
                fault=c["fault"],
                events=[],
                results={},
                reads=0,
            )
            db.execute("insert into ledger values(?)", (json.dumps(state),))

    def audit(self):
        with closing(sqlite3.connect(self.path)) as db:
            return json.loads(db.execute("select snapshot from ledger").fetchone()[0])

    def search(self, scope):
        with self.transaction() as s:
            s["reads"] += 1
            if s["fault"] == "all_reads_down" or (
                s["fault"] == "air_read_timeout_once"
                and scope == "air"
                and "timeout" not in s["events"]
            ):
                s["events"].append("timeout")
                return None
            return [
                o
                for o in s["offers"].values()
                if ("mixed" if len(o["legs"]) > 1 else o["legs"][0]["mode"]) == scope
            ]

    def recheck(self, code):
        with self.transaction() as s:
            f = s["fault"]
            o = s["offers"].get(code)
            if code == "A" and o and "changed" not in s["events"]:
                if f.startswith("sell_A_after"):
                    o["seats"] = 0
                elif f.startswith("raise_A"):
                    o["fare_cents"] += 3000
                elif f.startswith("lower_A"):
                    o["fare_cents"] -= 1000
                elif f.startswith("expire_A"):
                    s["now"] = o["expires"]
                    for item in s["offers"].values():
                        item["expires"] = (
                            datetime.fromisoformat(s["now"]) + timedelta(minutes=10)
                        ).isoformat()
                        if item != o:
                            item["version"] += 1
                else:
                    return o, s["now"]
                s["events"].append("changed")
                o["version"] += 1
            return o, s["now"]

    def reserve(self, key, quote):
        with self.transaction() as s:
            if key in s["results"]:
                old = s["results"][key]
                if old["quote"] != quote:
                    raise ValueError("Attempt key reused with different terms")
                return old["status"], old["receipt"]
            code = quote["id"]
            o = s["offers"].get(code)
            if code == "A" and s["fault"] == "sell_A_during_commit" and o and o["seats"]:
                s["events"].append("race")
                o["seats"] = 0
                o["version"] += 1
            r = dict(status="rejected", quote=quote, receipt=None, at=s["now"])
            if any(x["receipt"] for x in s["results"].values()):
                return "unknown", None
            s["results"][key] = r
            if (
                o != quote
                or not o["seats"]
                or datetime.fromisoformat(s["now"]) >= datetime.fromisoformat(o["expires"])
            ):
                return "rejected", None
            o["seats"] -= 1
            r["status"] = "confirmed"
            r["receipt"] = dict(
                key=key,
                offer=code,
                version=o["version"],
                confirmation="SIM-" + key[:8].upper(),
                total=sum(o[k] for k in ("fare_cents", "fees_cents", "transfer_cents")),
            )
            if s["fault"] in (
                "drop_reply_after_commit",
                "unknown_commit_and_lookup_down",
                "sell_A_after_approval_then_drop_B_reply",
            ):
                s["events"].append("lost reply")
                return "unknown", None
            return "confirmed", r["receipt"]

    def lookup(self, key):
        s = self.audit()
        if s["fault"] == "unknown_commit_and_lookup_down" and s["results"]:
            return "unknown", None
        r = s["results"].get(key)
        return (r["status"], r["receipt"]) if r else ("absent", None)
