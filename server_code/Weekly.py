"""Book my usual (the same weekly class, the same mat, the next few weeks in one go), the studio time zone, and the
live calendar link.

Book my usual: usual_preview() shows every week and what would happen (a mat, the waitlist, already booked, no class
that week, no pass left for it) before anything is booked; usual_book() then books exactly the weeks that were ticked,
each through Booking._book, so a mat can't be taken twice. Every week stays its own booking with its own cancel window.

Calendar link: /_/api/calendar/<token> is a private .ics feed of one person's bookings. The token is random and kept in
app_settings ("cal:<user>" -> token + reminder, "caltoken:<token>" -> user id); a new link switches the old one off.
"""
import datetime as dt
import secrets
import zoneinfo

import anvil
import anvil.server
from anvil.tables import app_tables
import anvil.tables.query as q

from . import common as C
from . import Booking
from . import Model as Mo

WEEKS = 4
NEAR = dt.timedelta(hours=2)  # a class moved by a clock change, or by a little, is still "the same class"
CITY_TZ = {"riga": "Europe/Riga", "jurmala": "Europe/Riga", "vancouver": "America/Vancouver", "calgary": "America/Edmonton",
           "edmonton": "America/Edmonton", "winnipeg": "America/Winnipeg", "halifax": "America/Halifax",
           "paris": "Europe/Paris", "london": "Europe/London", "new-york": "America/New_York"}


def studio_tz(s):
    """(zone, its name). Studios don't store a zone: known cities first, otherwise Montréal's."""
    name = CITY_TZ.get(plain(s["city"] if s is not None else ""), "America/Toronto")
    return zoneinfo.ZoneInfo(name), name


def plain(name):
    """'Montréal' -> 'montreal' (addresses and lookups)."""
    import unicodedata
    return C.slugify("".join(ch for ch in unicodedata.normalize("NFKD", name or "") if not unicodedata.combining(ch))) if name else ""


# ----------------------------------------------------------------------------------------------- book my usual

def _same_week(c, weeks, rows):
    """The class that is `c`, N weeks later: same title, same time of the week. The same series first."""
    at = C.aware(c["start"]) + dt.timedelta(weeks=weeks)
    hits = [x for x in rows if x["title"] == c["title"] and abs(C.aware(x["start"]) - at) <= NEAR]
    hits.sort(key=lambda x: (x["status"] != "scheduled", x["series"] != c["series"], abs(C.aware(x["start"]) - at)))
    return hits[0] if hits else None


def _upcoming_like(c, weeks):
    start = C.aware(c["start"])
    return [x for x in app_tables.classes.search(studio=c["studio"], start=q.between(start - NEAR, start + dt.timedelta(weeks=weeks) + NEAR * 2))]


def _pass_picker(me, c):
    """Chooses a pass for each week, remembering what the earlier weeks in the same plan already use."""
    passes = [p for p in app_tables.passes.search(user=me, studio=c["studio"])]
    passes.sort(key=lambda p: (p["credits_left"] is None, C.aware(p["expires"]) if p["expires"] else C.now() + dt.timedelta(days=9999)))
    used = {}

    def pick(klass, take):
        for p in passes:
            k = p.get_id()
            if Mo.covers(p, klass) and (p["credits_left"] is None or p["credits_left"] - used.get(k, 0) > 0):
                if take:
                    used[k] = used.get(k, 0) + 1
                return p
        return None
    return pick


def _free_spot(c, spot):
    room = c["room"]
    if not spot or room is None or spot in (room["blocked"] or []) or not Booking._spot_in_room(spot, room):
        return False
    return not any(b["spot"] == spot and b["status"] in Mo.TAKES_MAT for b in app_tables.bookings.search(klass=c))


def _cards(s):
    from . import Cards  # here, because Cards uses this module for local times
    return Cards.offer(s)


@anvil.server.callable(require_user=True)
def usual_preview(class_id, spot=None):
    """Every week of the plan, as it stands now. Nothing is booked here."""
    me = C.require_user()
    c = C.row_by_id(app_tables.classes, class_id)
    if c is None or not Mo.visible(c["studio"], me):
        return C.fail("That class isn't on the schedule any more.")
    if c["kind"] == "workshop":
        return C.fail("Workshops happen once, so they can't be booked weekly.")
    spot = C.text(spot, 4).upper()
    rows = _upcoming_like(c, WEEKS)
    pick = _pass_picker(me, c)
    out = []
    for i in range(WEEKS + 1):
        k = c if i == 0 else _same_week(c, i, rows)
        when = C.aware(k["start"]) if k is not None else C.aware(c["start"]) + dt.timedelta(weeks=i)
        d = {"start": C.iso(when), "id": k.get_id() if k is not None else "", "state": "", "spot": "", "left": 0, "pass": "", "waiting": 0}
        if k is None:
            d["state"] = "none" if any(C.aware(r["start"]) > when for r in rows) else "later"
        elif k["status"] != "scheduled":
            d["state"] = "cancelled"
        elif when < C.now():
            d["state"] = "past"
        else:
            mine = [b for b in app_tables.bookings.search(klass=k, user=me) if b["status"] in Mo.ACTIVE]
            d["left"] = max(0, (k["capacity"] or 0) - (k["booked"] or 0))
            d["waiting"] = k["waiting"] or 0
            if mine:
                d["state"] = "waiting" if mine[0]["status"] == "waitlist" else "mine"
                d["spot"] = mine[0]["spot"] or ""
            else:
                p = pick(k, d["left"] > 0)
                if p is None:
                    d["state"] = "nopass"
                else:
                    d["state"] = "open" if d["left"] else "full"
                    d["pass"] = p["name"]
                    d["spot"] = spot if d["left"] and _free_spot(k, spot) else ""
        out.append(d)
    if out and out[0]["state"] == "past":
        out = out[1:]
    return {"weeks": out, "title": c["title"], "studio": {"slug": c["studio"]["slug"], "name": c["studio"]["name"], "accent": c["studio"]["accent"] or "sage"},
            "spot": spot, "cancel_hours": Mo.cancel_hours(c["studio"]), "products": Mo.shop(me, c["studio"]), "cards": _cards(c["studio"])}


@anvil.server.callable(require_user=True)
def usual_book(class_ids, spot=None):
    """Books the ticked weeks one by one. Returns what really happened to each (a mat can go in the meantime)."""
    me = C.require_user()
    ids = [x for x in (class_ids if isinstance(class_ids, (list, tuple)) else []) if isinstance(x, str)][: WEEKS + 1]
    if not ids:
        return C.fail("Tick at least one week.")
    if C.rate_limited("usual", 20, 3600):
        return C.fail("That's a lot of bookings in an hour. Please try again later.")
    classes = [C.row_by_id(app_tables.classes, x) for x in dict.fromkeys(ids)]
    classes = [c for c in classes if c is not None and Mo.visible(c["studio"], me)]
    if not classes:
        return C.fail("Those classes aren't on the schedule any more.")
    s = classes[0]["studio"]
    if any(c["studio"] != s or c["title"] != classes[0]["title"] or c["kind"] == "workshop" for c in classes):
        return C.fail("Your usual is one class at one studio.")
    if not C.waiver(s, me):
        from .Studios import DEFAULT_WAIVER
        return dict(C.fail("Please sign %s's waiver first (once, takes 20 seconds)." % s["name"]), need="waiver",
                    waiver_text=s["waiver_text"] or DEFAULT_WAIVER)
    spot = C.text(spot, 4).upper()
    done = []
    for c in sorted(classes, key=lambda x: C.aware(x["start"])):
        r = {"start": C.iso(C.aware(c["start"])), "id": c.get_id(), "status": "", "spot": "", "error": ""}
        if c["status"] != "scheduled" or C.aware(c["start"]) < C.now():
            r["error"] = "This class isn't on any more."
        else:
            usable = Mo.usable_passes(me, c)
            if not usable:
                r["error"] = "No pass left for this week."
            else:
                b, err = Booking._book(me, c, usable[0], spot if _free_spot(c, spot) else None)
                if err:  # someone took the mat between the look and the booking: any free mat is better than none
                    b, err = Booking._book(me, c, usable[0], None)
                if err:
                    r["error"] = err
                else:
                    r["status"], r["spot"] = b["status"], b["spot"] or ""
        done.append(r)
    n = len([r for r in done if r["status"] in ("booked", "checked_in")])
    w = len([r for r in done if r["status"] == "waitlist"])
    if n + w > 1:
        C.notify(me, s, "booked", "Your usual is set: %s" % classes[0]["title"],
                 "%s booked%s at %s. Each week can be cancelled on its own." % (
                     Booking.UI_plural(n, "week"), (", %s on the waitlist" % Booking.UI_plural(w, "week")) if w else "", s["name"]), "#practice")
    return C.ok(results=done, booked=n, waiting=w)


def usuals(me, bookings):
    """Weekly habits worth a one-tap repeat: a class someone came to at least twice in the last six weeks, at the same
    time of the week, with the next one on the schedule and not booked yet. Newest habit first, three at most."""
    now = C.now()
    groups = {}
    for b in bookings:
        k = b["klass"]
        if k is None or k["kind"] == "workshop" or b["status"] not in ("checked_in", "booked"):
            continue
        st = C.aware(k["start"])
        if not now - dt.timedelta(weeks=6) < st < now:
            continue
        at = st.astimezone(studio_tz(k["studio"])[0])
        groups.setdefault((k["studio"].get_id(), k["title"], at.weekday(), at.hour), []).append((st, k, b["spot"] or ""))
    out = []
    for rows in groups.values():
        if len(rows) < 2:
            continue
        rows.sort(key=lambda r: r[0])
        last = rows[-1][1]
        ahead = int((now - rows[-1][0]) / dt.timedelta(weeks=1)) + 1
        nxt = _same_week(last, ahead, _upcoming_like(last, ahead + 1))
        if nxt is None or nxt["status"] != "scheduled" or C.aware(nxt["start"]) < now:
            continue
        if any(b["status"] in Mo.ACTIVE for b in app_tables.bookings.search(klass=nxt, user=me)):
            continue
        spots = [r[2] for r in rows if r[2]]
        out.append({"class": Mo.class_dict(nxt), "times": len(rows), "last": C.iso(rows[-1][0]),
                    "spot": max(set(spots), key=spots.count) if spots else ""})
    out.sort(key=lambda u: (-int(u["times"]), str(u["last"])))
    return out[:3]


# ----------------------------------------------------------------------------------------------- live calendar link

REMIND = (0, 60, 120, 720, 1440)  # minutes before class


def _drop(key):
    row = app_tables.app_settings.get(key=key)
    if row is not None:
        row.delete()


def _cal(me):
    v = C.get_setting("cal:" + me.get_id())
    return v if isinstance(v, dict) and v.get("token") else None


def _cal_dict(v):
    return {"on": bool(v), "path": "/_/api/calendar/%s.ics" % v["token"] if v else "", "remind": v.get("remind", 120) if v else 120,
            "origin": anvil.server.get_app_origin().rstrip("/") if v else ""}


@anvil.server.callable(require_user=True)
def calendar_link():
    return _cal_dict(_cal(C.require_user()))


@anvil.server.callable(require_user=True)
def calendar_set(action, remind=None):
    """action: "on" (make a link), "new" (make another one: the old link stops working), "off", "remind"."""
    me = C.require_user()
    v = _cal(me)
    minutes = remind if remind in REMIND else (v or {}).get("remind", 120)
    if action in ("new", "off") and v:
        _drop("caltoken:" + v["token"])
        _drop("cal:" + me.get_id())
        v = None
    if action == "off":
        return C.ok(cal=_cal_dict(None))
    if action not in ("on", "new", "remind"):
        return C.fail("Unknown choice.")
    if v is None:
        if C.rate_limited("cal", 10, 3600):
            return C.fail("That's a lot of new links. Please try again later.")
        v = {"token": secrets.token_urlsafe(24).replace("-", "x").replace("_", "y")}
        C.set_setting("caltoken:" + v["token"], me.get_id())
    v = {"token": v["token"], "remind": minutes}
    C.set_setting("cal:" + me.get_id(), v)
    return C.ok(cal=_cal_dict(v))


def _esc(text):
    return (text or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\r", "").replace("\n", "\\n")


def _fold(line):
    """Calendar lines are at most 75 bytes; longer ones continue on the next line after a space."""
    out, cur = [], ""
    for ch in line:
        if len((cur + ch).encode("utf-8")) > 73:
            out.append(cur)
            cur = " "
        cur += ch
    return "\r\n".join(out + [cur])


def feed(user, minutes, origin):
    stamp = lambda d: C.aware(d).astimezone(dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//ArviBook//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             "X-WR-CALNAME:ArviBook classes", "REFRESH-INTERVAL;VALUE=DURATION:PT1H", "X-PUBLISHED-TTL:PT1H"]
    for b in app_tables.bookings.search(user=user, start=q.greater_than_or_equal_to(C.now() - dt.timedelta(days=30))):
        c = b["klass"]
        if c is None or b["status"] not in Mo.ACTIVE or c["status"] != "scheduled":
            continue
        s, wait = c["studio"], b["status"] == "waitlist"
        start = C.aware(c["start"])
        about = ["With %s." % c["teacher"]["name"]] if c["teacher"] is not None else []
        if wait:
            about.append("You're on the waitlist, not booked yet.")
        elif b["spot"]:
            about.append("Mat %s." % b["spot"])
        if not wait:
            about.append("Free to cancel until %d hours before class." % Mo.terms_of(b)["hours"])
        if Mo.flag(c, "online_link", ""):
            about.append("The video link opens in ArviBook one hour before class.")
        link = "%s/#class/%s" % (origin, anvil_quote(c.get_id()))
        lines += ["BEGIN:VEVENT", "UID:%s@arvibook.com" % "".join(ch if ch.isalnum() else "-" for ch in b.get_id()).strip("-"),
                  "DTSTAMP:" + stamp(b["updated"] or b["created"] or start), "DTSTART:" + stamp(start),
                  "DTEND:" + stamp(start + dt.timedelta(minutes=c["minutes"] or 60)),
                  "SUMMARY:" + _esc(("Waitlist: " if wait else "") + "%s at %s" % (c["title"], s["name"])),
                  "LOCATION:" + _esc(s["address"] or s["name"]), "DESCRIPTION:" + _esc(" ".join(about) + "\n" + link), "URL:" + link,
                  "STATUS:" + ("TENTATIVE" if wait else "CONFIRMED")]
        if minutes and not wait:
            lines += ["BEGIN:VALARM", "TRIGGER:-PT%dM" % minutes, "ACTION:DISPLAY", "DESCRIPTION:" + _esc(c["title"]), "END:VALARM"]
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(x) for x in lines) + "\r\n"


def anvil_quote(row_id):
    from urllib.parse import quote
    return quote(row_id, safe="")


@anvil.server.http_endpoint("/calendar/:token")
def calendar_endpoint(token=None, **params):
    token = C.text(token, 60)
    token = token[:-4] if token.endswith(".ics") else token
    uid = C.get_setting("caltoken:" + token) if len(token) > 20 else None
    user = C.row_by_id(app_tables.users, uid) if uid else None
    v = _cal(user) if user is not None and user["enabled"] is not False else None
    if v is None or v["token"] != token:
        return anvil.server.HttpResponse(404, "This calendar link was switched off. Make a new one in ArviBook, My practice.")
    body = feed(user, v.get("remind", 120), anvil.server.get_app_origin().rstrip("/"))
    return anvil.server.HttpResponse(200, anvil.BlobMedia("text/calendar; charset=utf-8", body.encode("utf-8"), name="arvibook.ics"),
                                     headers={"Cache-Control": "private, max-age=900", "X-Robots-Tag": "noindex, nofollow"})
