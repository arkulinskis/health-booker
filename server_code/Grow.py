"""Studio pack (one-time unlock, Lifetime.py): fill a quiet class, the schedule check-up, the schedule on the studio's
own website (PublicPages.embed_js). Everything the studio had before stays free.

The pack belongs to the studio's OWNER: once they have it, their front desk can use it too. Without it grow() still says
how many classes need a look and which quiet classes are coming, but not who to invite or what the numbers are.
"""
import datetime as dt

import anvil.server
from anvil.tables import app_tables
import anvil.tables.query as q

from . import common as C
from . import Lifetime
from . import Manage
from . import Model as Mo
from . import Weekly

WEEKS = 8            # the check-up looks at this many weeks
INVITE_GAP = 7       # days between invitations from one studio to one person
MAX_INVITES = 12     # per class
VERDICTS = {"grow": "Room for another", "keep": "Going well", "losing": "Losing people", "cost": "Costs more than it brings",
            "quiet": "Quiet", "ok": "Steady", "early": "Too early to say"}


def has_pack(s, me=None):
    """The owner's purchase covers the studio (and admins, and everyone while the gate is off)."""
    if not Lifetime.gate_on():
        return True
    if me is not None and Lifetime.unlocked(me):
        return True
    return s is not None and s["owner"] is not None and Lifetime.unlocked(s["owner"])


def _locked():
    return dict(C.fail("This is part of the Studio pack. Buy it once and it stays yours."), need="pack")


# ----------------------------------------------------------------------------------------------- schedule check-up

def _visit_values(s, bookings):
    """What one visit brings in, per pass: its price shared over its credits, or over the visits made with it (for
    memberships and packs still in use, at least what a full pack would give). An estimate, and the page says so."""
    uses = {}
    for b in bookings:
        if b["pass_used"] is not None:
            k = b["pass_used"].get_id()
            uses[k] = uses.get(k, 0) + 1
    out = {}
    for b in bookings:
        p = b["pass_used"]
        if p is None or p.get_id() in out:
            continue
        price = p["price"] or 0
        out[p.get_id()] = price / float(p["credits_total"]) if p["credits_total"] else price / float(max(1, uses[p.get_id()]))
    return out


def _verdict(n, fill, change, waiting, margin):
    if n < 3:
        return "early", "Fewer than three classes so far. Give it a few more weeks."
    if fill >= .85 and waiting >= 1:
        return "grow", "Full with people waiting. A second class near this time, or a bigger room, would fill."
    if fill >= .7:
        return "keep", "Well filled most weeks. Leave the time and the teacher alone."
    if change <= -.25 and fill < .7:
        return "losing", "Fewer people come than a month ago. Ask the ones who stopped before changing the time."
    if fill < .4 and margin < 0:
        return "cost", "The teacher costs more than these visits bring in. Try another time, or join it with a similar class."
    if fill < .4:
        return "quiet", "More than half the mats stay empty. Invite people who like this style, then decide in a month."
    return "ok", "Covers its cost with space to grow."


def checkup(s):
    now = C.now()
    start = now - dt.timedelta(weeks=WEEKS)
    classes = [c for c in app_tables.classes.search(studio=s, start=q.between(start, now)) if c["status"] == "scheduled" and c["kind"] != "workshop"]
    bookings = [b for b in app_tables.bookings.search(studio=s, start=q.between(start, now)) if b["klass"] is not None]
    values = _visit_values(s, [b for b in bookings if b["status"] in Mo.TAKES_MAT])
    by_class = {}
    for b in bookings:
        by_class.setdefault(b["klass"].get_id(), []).append(b)
    tz, tz_name = Weekly.studio_tz(s)
    groups = {}
    for c in classes:
        at = C.aware(c["start"]).astimezone(tz)
        groups.setdefault((c["title"], at.weekday(), at.hour, at.minute), []).append((at, c))
    out = []
    for (title, wd, hh, mm), rows in groups.items():
        rows.sort(key=lambda r: r[0])
        heads, waits, income, pay, cap, people = [], 0, 0.0, 0.0, 0, {}
        for at, c in rows:
            bs = by_class.get(c.get_id(), [])
            came = [b for b in bs if b["status"] in ("checked_in", "booked")]
            heads.append(len(came))
            waits += len([b for b in bs if b["status"] == "waitlist"])
            cap += c["capacity"] or 0
            income += sum(values.get(b["pass_used"].get_id(), 0) for b in bs if b["status"] in Mo.TAKES_MAT and b["pass_used"] is not None)
            pay += Manage.pay_for(c["teacher"], len(came), c["minutes"]) if c["teacher"] is not None else 0
            for b in came:
                if b["user"] is not None:
                    people[b["user"].get_id()] = people.get(b["user"].get_id(), 0) + 1
        n, half = len(rows), len(rows) // 2
        fill = sum(heads) / float(cap) if cap else 0
        first = sum(heads[:half]) / float(half) if half else 0
        last = sum(heads[-half:]) / float(half) if half else 0
        change = (last - first) / first if first and n >= 4 else 0
        kind, advice = _verdict(n, fill, change, waits / float(n), (income - pay) / n)
        latest = rows[-1][1]
        out.append({"title": title, "day": rows[-1][0].strftime("%A"), "time": "%d:%02d" % (hh, mm), "start": C.iso(rows[-1][0].astimezone(dt.timezone.utc)),
                    "teacher": latest["teacher"]["name"] if latest["teacher"] is not None else "", "classes": n, "avg": round(sum(heads) / float(n), 1),
                    "capacity": int(round(cap / float(n))), "fill": int(round(fill * 100)), "heads": heads[-8:], "change": int(round(change * 100)),
                    "waiting": round(waits / float(n), 1), "income": int(round(income / n)), "pay": int(round(pay / n)),
                    "regulars": len([1 for v in people.values() if v >= 3]), "verdict": kind, "label": VERDICTS[kind], "advice": advice})
    order = ["cost", "losing", "grow", "quiet", "ok", "keep", "early"]
    out.sort(key=lambda r: (order.index(str(r["verdict"])), r["fill"]))
    return out


# ----------------------------------------------------------------------------------------------- fill a quiet class

def _invited(s, days):
    """{user id: the newest invitation} from this studio in the last `days` days."""
    since, out = C.now() - dt.timedelta(days=days), {}
    for n in app_tables.notices.search(studio=s, kind="fill"):
        if n["user"] is not None and C.aware(n["created"]) > since:
            out.setdefault(n["user"].get_id(), []).append(n)
    return out


def allows_invites(user):
    return not C.get_setting("noinvite:" + user.get_id())


def quiet_classes(s):
    now = C.now()
    out = []
    for c in app_tables.classes.search(studio=s, start=q.between(now + dt.timedelta(hours=1), now + dt.timedelta(days=4))):
        cap = c["capacity"] or 0
        if c["status"] == "scheduled" and cap - (c["booked"] or 0) >= 2 and (c["booked"] or 0) < cap * .6:
            out.append(c)
    out.sort(key=lambda c: C.aware(c["start"]))
    return out[:12]


def candidates(s, c):
    """Clients likely to want this class: they came to the same class, style or time lately, can pay for it with a pass
    they already have, aren't booked that day, weren't invited this week and haven't turned invitations off."""
    now = C.now()
    tz = Weekly.studio_tz(s)[0]
    at = C.aware(c["start"]).astimezone(tz)
    busy, seen, people = set(), {}, {}
    for b in app_tables.bookings.search(studio=s, start=q.between(now - dt.timedelta(days=90), C.aware(c["start"]) + dt.timedelta(days=1))):
        u, k = b["user"], b["klass"]
        if u is None or k is None:
            continue
        uid, st = u.get_id(), C.aware(b["start"]).astimezone(tz)
        people[uid] = u
        if st > now:
            if b["status"] in Mo.ACTIVE and st.date() == at.date():
                busy.add(uid)
            continue
        if b["status"] not in ("checked_in", "booked"):
            continue
        d = seen.setdefault(uid, {"same": 0, "style": 0, "slot": 0, "last": st})
        d["last"] = max(d["last"], st)
        d["same"] += k["title"] == c["title"]
        d["style"] += k["style"] == c["style"]
        d["slot"] += st.weekday() == at.weekday() and abs(st.hour - at.hour) <= 1
    invited = _invited(s, INVITE_GAP)
    out = []
    for uid, d in seen.items():
        if uid in busy or uid in invited or not (d["same"] or d["style"] or d["slot"]):
            continue
        u = people[uid]
        if u["enabled"] is False and not u["is_demo"]:
            continue
        p = Mo.usable_passes(u, c)
        if not p or not allows_invites(u):
            continue
        why = ("Came to this class %s" % _times(d["same"])) if d["same"] else ("Came to %s %s" % (c["style"] or "this style", _times(d["style"]))) if d["style"] \
            else "Often comes at this time"
        out.append({"id": uid, "name": C.name_of(u), "why": why, "last": C.iso(d["last"].astimezone(dt.timezone.utc)), "pass": p[0]["name"],
                    "score": d["same"] * 4 + d["style"] * 2 + d["slot"] * 2 + (3 if p[0]["credits_left"] is None else 0)})
    out.sort(key=lambda x: (-int(x["score"]), str(x["name"])))
    return out[:MAX_INVITES]


def _times(n):
    return "once" if n == 1 else "twice" if n == 2 else "%d times" % n


def _results(s):
    """Of the people invited in the last 30 days, how many then booked that class."""
    sent = came = 0
    for uid, notes in _invited(s, 30).items():
        for n in notes:
            sent += 1
            c = C.row_by_id(app_tables.classes, _class_id(n["link"]))
            if c is not None and any(b["status"] in Mo.ACTIVE and C.aware(b["created"]) >= C.aware(n["created"])
                                     for b in app_tables.bookings.search(klass=c, user=n["user"])):
                came += 1
    return {"sent": sent, "booked": came}


def _class_id(link):
    from urllib.parse import unquote
    return unquote((link or "").replace("#class/", "", 1))


@anvil.server.callable(require_user=True)
def grow(slug):
    me = C.require_user()
    s = Manage._studio_for(slug, me)
    pack = has_pack(s, me)
    rows = checkup(s)
    look = [r for r in rows if r["verdict"] in ("cost", "losing", "grow", "quiet")]
    o = anvil.server.get_app_origin().rstrip("/")
    return {"pack": pack, "rows": rows if pack else [], "look": len(look), "total": len(rows), "weeks": WEEKS,
            "quiet": [Mo.class_dict(c) for c in quiet_classes(s)], "results": _results(s) if pack else {"sent": 0, "booked": 0},
            "embed": '<script src="%s/embed/%s.js"></script>' % (o, s["slug"]) if pack else "",
            "page": "%s/schedule/%s" % (o, s["slug"]), "live": s["status"] == "live"}


@anvil.server.callable(require_user=True)
def fill_suggest(class_id):
    me = C.require_user()
    c = Manage._class_for(class_id, me)
    if c is None:
        return C.fail("That class doesn't exist.")
    s = c["studio"]
    if not has_pack(s, me):
        return _locked()
    if c["status"] != "scheduled" or C.aware(c["start"]) < C.now():
        return C.fail("That class isn't coming up any more.")
    return {"people": candidates(s, c), "class": Mo.class_dict(c)}


@anvil.server.callable(require_user=True)
def fill_invite(class_id, user_ids, note=""):
    """A personal note in the inbox of each ticked person. The list is worked out again here, so nobody can be messaged
    who isn't a likely client of this studio, was invited this week or turned invitations off."""
    me = C.require_user()
    c = Manage._class_for(class_id, me)
    if c is None:
        return C.fail("That class doesn't exist.")
    s = c["studio"]
    if not has_pack(s, me):
        return _locked()
    if c["status"] != "scheduled" or C.aware(c["start"]) < C.now():
        return C.fail("That class isn't coming up any more.")
    left = (c["capacity"] or 0) - (c["booked"] or 0)
    if left <= 0:
        return C.fail("The class filled up. No need to invite anyone.")
    ok = {p["id"] for p in candidates(s, c)}
    ids = [x for x in dict.fromkeys(user_ids if isinstance(user_ids, (list, tuple)) else []) if x in ok]
    if not ids:
        return C.fail("Tick at least one person.")
    if C.rate_limited("fill", 20, 3600):
        return C.fail("That's a lot of invitations in an hour. Please try again later.")
    at = C.aware(c["start"]).astimezone(Weekly.studio_tz(s)[0])
    note = C.text(note, 300, multiline=True) or "There's space on the mats and we thought of you."
    for uid in ids:
        C.notify(C.row_by_id(app_tables.users, uid), s, "fill", "%s has space on %s" % (c["title"], at.strftime("%A")),
                 "%s Your pass covers it. (Invitations can be turned off in Your profile.)" % note, "#class/" + Weekly.anvil_quote(c.get_id()))
    return C.ok(sent=len(ids))


@anvil.server.callable(require_user=True)
def invites_allowed(on=None):
    """Whether studios may invite me to quiet classes. on=True/False changes it."""
    me = C.require_user()
    if on is not None:
        if on:
            Weekly._drop("noinvite:" + me.get_id())
        else:
            C.set_setting("noinvite:" + me.get_id(), True)
    return allows_invites(me)
