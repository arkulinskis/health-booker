"""Teachers: my classes across studios, sub requests (ask, cover, withdraw) and a pay statement.

Subs are automatic: a sick teacher (or the desk for them) asks once, the teachers of that studio who teach the style and
are free at that time see it, and the first yes wins (_cover runs in a transaction). The class moves to them at once, so
the schedule and the pay follow; the owner, the original teacher and the booked students get a message in the app.
Pay = base per class + per_head for each student above pay_after + hourly rate x length (Manage.pay_cents).
"""
import datetime as dt

import anvil.server
import anvil.tables as tables
from anvil.tables import app_tables
import anvil.tables.query as q

from . import common as C
from . import Model as Mo
from . import Weekly
from .Manage import attended, pay_cents


def _my_staff(me):
    return [s for s in app_tables.staff.search(user=me) if s["active"] is not False and s["studio"] is not None]


@anvil.server.callable(require_user=True)
def teach_home(start_iso=None, end_iso=None):
    me = C.require_user()
    rows = _my_staff(me)
    if not rows:
        return {"teaching": False, "studios": [], "upcoming": [], "open_subs": [], "my_subs": [], "pay": {"lines": [], "total": 0}}
    now = C.now()
    staff, studios, rooms = (C.by_id(app_tables.staff.search()), C.by_id(app_tables.studios.search()), C.by_id(app_tables.rooms.search()))
    upcoming = []
    for st in rows:
        for c in app_tables.classes.search(teacher=st, start=q.between(now - dt.timedelta(hours=2), now + dt.timedelta(days=14))):
            if c["status"] == "scheduled":
                d = Mo.class_dict(c, staff, studios, rooms)
                d["first_timers"] = len([b for b in app_tables.bookings.search(klass=c) if b["first_visit"] and b["status"] in Mo.TAKES_MAT])
                upcoming.append(d)
    upcoming.sort(key=lambda d: d["start"])
    my_ids = set(st.get_id() for st in rows)
    studio_rows = [st["studio"] for st in rows]
    open_subs, my_subs = [], []
    for s in studio_rows:
        for x in app_tables.subs.search(studio=s):
            k = x["klass"]
            if k is None or C.aware(k["start"]) < now - dt.timedelta(days=7):
                continue
            d = _sub(x, staff, studios, rooms)
            if x["from_staff"] is not None and x["from_staff"].get_id() in my_ids:
                my_subs.append(d)
            elif x["status"] == "open" and C.aware(k["start"]) > now and k["status"] == "scheduled":
                st = next(r for r in rows if r["studio"] == s)
                if not why_not(st, x) and st.get_id() not in (Mo.flag(x, "replies", {}) or {}).get("no", []):
                    open_subs.append(d)
    start = C.parse_iso(start_iso) or now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = C.parse_iso(end_iso) or start + dt.timedelta(days=31)
    lines: list = []
    for st in rows:
        for c in app_tables.classes.search(teacher=st, start=q.between(start, min(end, now))):
            if c["status"] != "scheduled":
                continue
            n = attended(c)
            lines.append({"id": c.get_id(), "title": c["title"], "start": C.iso(c["start"]), "studio": st["studio"]["name"],
                          "heads": n, "cents": pay_cents(st, n, c["minutes"]), "pay": C.dollars(pay_cents(st, n, c["minutes"])), "base": st["pay_base"] or 0,
                          "per_hour": Mo.flag(st, "pay_hour", 0), "minutes": c["minutes"] or 60, "per_head": st["pay_per_head"] or 0,
                          "after": st["pay_after"] or 0})
    lines.sort(key=lambda x: x["start"])
    revs = []
    for st in rows:
        revs += [r for r in app_tables.reviews.search(teacher=st) if not r["hidden"]]
    revs.sort(key=lambda r: C.aware(r["created"]), reverse=True)
    return {"teaching": True,
            "studios": [{"slug": st["studio"]["slug"], "name": st["studio"]["name"], "role": st["role"], "accent": st["studio"]["accent"],
                         "pay_base": st["pay_base"] or 0, "pay_per_head": st["pay_per_head"] or 0, "pay_after": st["pay_after"] or 0, "pay_hour": Mo.flag(st, "pay_hour", 0)} for st in rows],
            "upcoming": upcoming, "open_subs": open_subs, "my_subs": my_subs,
            "pay": {"lines": lines, "total": C.dollars(sum(x["cents"] for x in lines)), "heads": sum(x["heads"] for x in lines),
                    "from": C.iso(start), "to": C.iso(end)},
            "reviews": [{"stars": r["stars"], "text": r["text"] or "", "class": r["klass"]["title"] if r["klass"] else "",
                         "created": C.iso(r["created"])} for r in revs[:6]],
            "rating": round(sum(r["stars"] for r in revs) / len(revs), 2) if revs else 0, "rating_n": len(revs)}


def _sub(x, staff=None, studios=None, rooms=None):
    k = x["klass"]
    f = x["from_staff"]
    fb = x["filled_by"]
    r = Mo.flag(x, "replies", {}) or {}
    return {"id": x.get_id(), "asked": len(r.get("asked", [])), "said_no": len(r.get("no", [])), "status": x["status"], "reason": x["reason"] or "", "created": C.iso(x["created"]),
            "from": f["name"] if f else "", "filled_by": fb["name"] if fb else "",
            "class": Mo.class_dict(k, staff, studios, rooms) if k else None}


def _teacher_of(c, me):
    t = c["teacher"]
    return t if (t is not None and t["user"] == me and t["active"] is not False) else None


@anvil.server.callable(require_user=True)
def request_sub(class_id, reason=""):
    me = C.require_user()
    c = C.row_by_id(app_tables.classes, class_id)
    if c is None:
        return C.fail("That class doesn't exist.")
    t = _teacher_of(c, me)
    if t is None and Mo.can_manage(c["studio"], me):
        t = c["teacher"]  # they phoned in sick: the desk asks for them
    if t is None:
        return C.fail("You can only ask for a sub for your own classes.")
    if C.aware(c["start"]) < C.now() or c["status"] != "scheduled":
        return C.fail("That class isn't coming up any more.")
    reason = C.text(reason, 200)
    x = _ask(c, t, reason)
    if x is None:
        return C.fail("There's already an open sub request for this class.")
    asked = [st for st in app_tables.staff.search(studio=c["studio"], teaches=True) if not why_not(st, x)]
    if Mo.has_col("subs", "replies"):
        x["replies"] = {"asked": [st.get_id() for st in asked], "no": []}
    at = C.aware(c["start"]).astimezone(Weekly.studio_tz(c["studio"])[0]).strftime("%A %H:%M")
    for st in asked:
        C.notify(st["user"], c["studio"], "sub", "Can you cover %s?" % c["title"],
                 "%s, %s. %s asked for a sub%s. The first yes gets it." % (at, _pay_words(st, c), t["name"], (": " + reason) if reason else ""), "#teach/subs")
    owner = c["studio"]["owner"]
    if not asked and owner is not None and owner != me:
        C.notify(owner, c["studio"], "sub", "Nobody on the team can cover %s" % c["title"],
                 "%s needs a sub on %s, and no other teacher does %s and is free then. Change the teacher or cancel the class in the schedule." % (t["name"], at, c["style"] or "this style"),
                 "#manage/%s/schedule" % c["studio"]["slug"])
    return C.ok(asked=[st["name"] or "" for st in asked])


def _pay_words(st, c):
    """What it pays, so nobody has to ask."""
    pay = C.dollars(pay_cents(st, 0, c["minutes"]))
    more = " plus %s for each student above %d" % (Mo.money(st["pay_per_head"]), st["pay_after"] or 0) if st["pay_per_head"] else ""
    return "pays %s%s" % (Mo.money(pay), more) if pay or more else "your usual rate"


@tables.in_transaction
def _ask(c, t, reason):
    if any(x["status"] == "open" for x in app_tables.subs.search(klass=c)):
        return None
    return app_tables.subs.add_row(klass=c, studio=c["studio"], from_staff=t, reason=reason, status="open", filled_by=None,
                                   created=C.now(), filled_at=None, is_demo=False)


def why_not(st, x):
    """Why this teacher can't take the class, in words for them; "" if they can. Checked again when they say yes."""
    c = x["klass"]
    if st["active"] is False or not st["teaches"] or st["user"] is None or st["studio"] != x["studio"]:
        return "Only teachers at this studio can cover its classes."
    if x["from_staff"] == st or (x["from_staff"] is not None and x["from_staff"]["user"] == st["user"]):
        return "You asked for this sub yourself."
    if st["styles"] and c["style"] and c["style"] not in st["styles"]:
        return "The studio lists you for %s. Ask the owner to add %s to your styles first." % (", ".join(st["styles"]), c["style"])
    start, end = C.aware(c["start"]), C.aware(c["start"]) + dt.timedelta(minutes=c["minutes"] or 60)
    for mine in app_tables.staff.search(user=st["user"]):  # at any studio
        for k in app_tables.classes.search(teacher=mine, status="scheduled", start=q.between(start - dt.timedelta(hours=5), end)):
            if k != c and C.aware(k["start"]) + dt.timedelta(minutes=k["minutes"] or 60) > start:
                return "You teach %s at that time." % k["title"]
    return ""


@anvil.server.callable(require_user=True)
def withdraw_sub(sub_id):
    me = C.require_user()
    x = C.row_by_id(app_tables.subs, sub_id)
    if x is None or x["from_staff"] is None or x["from_staff"]["user"] != me:
        return C.fail("That isn't your sub request.")
    if x["status"] != "open":
        return C.fail("This request was already covered.")
    x["status"] = "withdrawn"
    return C.ok()


@anvil.server.callable(require_user=True)
def decline_sub(sub_id):
    """ "I can't": it leaves my list, and the teacher who asked sees how many said no."""
    me = C.require_user()
    x = C.row_by_id(app_tables.subs, sub_id)
    st = Mo.staff_row(x["studio"], me) if x is not None else None
    if x is None or st is None or x["status"] != "open":
        return C.fail("This request is closed already.")
    if not Mo.has_col("subs", "replies"):
        return C.fail("Your answer can't be saved yet. You can just leave it.")
    _decline(x, st)
    return C.ok()


@tables.in_transaction
def _decline(x, st):
    r = dict(x["replies"] or {})
    r["no"] = sorted(set(r.get("no", [])) | {st.get_id()})
    x["replies"] = r


@tables.in_transaction
def _cover(x, me):
    """The first yes wins: read, checked and written in one transaction. Returns (staff row, error)."""
    if x["status"] != "open":
        return None, "Someone already covered this class. Thank you anyway!"
    c = x["klass"]
    mine = [s for s in app_tables.staff.search(studio=x["studio"], user=me) if s["active"] is not False and s["teaches"]]
    if not mine:
        return None, "Only teachers at this studio can cover its classes."
    t = mine[0]
    why = why_not(t, x)
    if why:
        return None, why
    if C.aware(c["start"]) < C.now() or c["status"] != "scheduled":
        return None, "That class isn't coming up any more."
    if c["teacher"] != x["from_staff"]:
        return None, "The studio has already given this class to someone else."
    x.update(status="filled", filled_by=t, filled_at=C.now())
    if c["orig_teacher"] is None:
        c["orig_teacher"] = x["from_staff"]
    c["teacher"] = t
    return t, None


@anvil.server.callable(require_user=True)
def cover_sub(sub_id):
    me = C.require_user()
    x = C.row_by_id(app_tables.subs, sub_id)
    if x is None:
        return C.fail("Someone already covered this class. Thank you anyway!")
    t, err = _cover(x, me)
    if t is None:
        return C.fail(err)
    c = x["klass"]
    s = c["studio"]
    if x["from_staff"]["user"] is not None:
        C.notify(x["from_staff"]["user"], s, "sub", "%s is covering %s" % (t["name"], c["title"]), "Enjoy the time off.", "#teach")
    owner = s["owner"]
    if owner is not None and owner != me:
        C.notify(owner, s, "sub", "Sub sorted: %s" % c["title"], "%s covers for %s." % (t["name"], x["from_staff"]["name"]), "")
    for b in app_tables.bookings.search(klass=c):
        if b["status"] in ("booked", "waitlist"):
            C.notify(b["user"], s, "sub", "%s will teach %s" % (t["name"], c["title"]),
                     "%s is away, so %s is teaching this one. Your booking stays the same." % (x["from_staff"]["name"], t["name"]),
                     "#class/" + c.get_id())
    return C.ok()
