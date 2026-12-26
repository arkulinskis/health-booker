"""Win-back list: clients who used to come about every week and stopped.

"Came weekly" = visits in at least 4 different weeks of some 6 weeks in a row. "Stopped" = no visit for 3 weeks or more
(up to a year), and nothing booked. Nobody is written to by the app: the studio gets a text to copy and decides.
People who turned studio invitations off are left out, and only counted.
"""
import datetime as dt

import anvil.server
from anvil.tables import app_tables

from . import common as C
from . import Grow
from . import Manage
from . import Model as Mo
from . import Weekly

GONE_AFTER = 21
GONE_MAX = 365


def _weekly(days):
    """days: visit dates. True if some 6 weeks in a row had a visit in at least 4 of them."""
    weeks = sorted({d.toordinal() // 7 for d in days})
    return any(weeks[i + 3] - weeks[i] <= 5 for i in range(len(weeks) - 3))


def stopped(s):
    now = C.now()
    seen = {}
    for b in app_tables.bookings.search(studio=s):
        if b["user"] is None or b["status"] not in ("checked_in", "booked", "waitlist"):
            continue
        d = seen.setdefault(b["user"].get_id(), {"user": b["user"], "days": [], "next": False, "titles": {}, "fr": 0})
        at = C.aware(b["start"])
        if at > now:
            d["next"] = True
        elif b["status"] != "waitlist":
            d["days"].append(at)
            k = b["klass"]
            if k is not None:
                d["titles"][k["title"]] = d["titles"].get(k["title"], 0) + 1
                d["fr"] += "En français" in (k["tags"] or [])
    out = []
    for d in seen.values():
        if d["next"] or not d["days"]:
            continue
        gone = (now - max(d["days"])).days
        if GONE_AFTER <= gone <= GONE_MAX and _weekly(d["days"]):
            d["gone"] = gone
            out.append(d)
    out.sort(key=lambda d: d["gone"])
    return out


@anvil.server.callable(require_user=True)
def win_back(slug):
    me = C.require_user()
    s = Manage._studio_for(slug, me)
    people, hidden = [], 0
    for d in stopped(s):
        u = d["user"]
        if not Grow.allows_invites(u):
            hidden += 1
            continue
        fav = max(d["titles"], key=lambda t: d["titles"][t]) if d["titles"] else ""
        good = [p for p in app_tables.passes.search(user=u, studio=s) if Mo.pass_state(p) == "active"]
        left = next((p["credits_left"] for p in good if p["credits_left"]), None)
        people.append({"id": u.get_id(), "name": C.name_of(u), "first": (u["display_name"] or "").split(" ")[0], "visits": len(d["days"]),
                       "last": C.iso(max(d["days"])), "weeks": d["gone"] // 7, "favourite": fav, "credits": left,
                       "lang": "fr" if d["fr"] * 2 > len(d["days"]) else "en"})
    tz = Weekly.studio_tz(s)[0]
    for p in people:  # the next class they liked, so the message can name a day
        nxt = sorted([c for c in app_tables.classes.search(studio=s, title=p["favourite"], status="scheduled") if C.aware(c["start"]) > C.now() + dt.timedelta(hours=12)],
                     key=lambda c: C.aware(c["start"]))[:1]
        p["next"] = C.aware(nxt[0]["start"]).astimezone(tz).strftime("%Y-%m-%dT%H:%M") if nxt else ""
    return {"people": people[:100], "hidden": hidden, "studio": s["name"]}
