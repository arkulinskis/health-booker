"""Shared rules and row -> dict helpers for ArviBook (no callables here).

Who can do what at a studio:
  - platform admins (users.is_admin) can manage every studio
  - staff rows: role "owner" or "desk" manage the studio; teachers (teaches=True) see their rosters
Passes: credits_left None = unlimited. A pass covers a class if it is active, not paused on that day,
starts before and expires after the class, and has a credit left (or is unlimited).
Bookings: booked -> checked_in | no_show | cancelled | late (late cancel keeps the credit used);
waitlist -> booked (promoted) | cancelled. classes.booked / classes.waiting are kept in step by recount().
Waitlist offers: someone who asked to be asked first gets a free mat held for OFFER_MINUTES (bookings.offer_until).
Nothing runs in the background: settle() decides what happened to an old offer whenever anybody opens the app.
Late-cancel terms (bookings.terms) are a copy of the studio's rule on the day of booking, so a later change never
touches a booking somebody already made. classes.online_link never leaves the server except through Online.py.
"""
import datetime as dt

import anvil.tables as tables
import anvil.tables.query as q
from anvil.tables import app_tables

from . import common as C

ACCENTS = ["sage", "clay", "lake", "plum", "sun", "moss"]
STYLES = ["Vinyasa", "Hatha", "Yin", "Restorative", "Hot", "Ashtanga", "Prenatal", "Pilates", "Breathwork",
          "Meditation", "Mobility", "Kids & family", "Chair", "Sound"]
LEVELS = ["all", "beginner", "intermediate", "advanced"]
# "Suits me" tags: set by the studio, filtered in the search. The words say what the class offers, never what it does to a body.
SUITS = [("Beginner-friendly", "Every pose is explained, and nobody needs experience."),
         ("Prenatal options", "The teacher offers other poses for pregnancy. Please ask your doctor or midwife first."),
         ("Chair-friendly", "A chair is ready for you, and the teacher shows each pose with it."),
         ("Seated options", "You can stay seated the whole class."),
         ("No kneeling needed", "Every kneeling pose has another version."),
         ("Slow pace", "Long pauses between poses, with time to get up and down."),
         ("Step-free room", "No steps between the street and the mats."),
         ("Quiet room", "Low light and no loud music.")]
SUIT_NAMES = [n for n, _ in SUITS]
OLD_TAGS = {"Prenatal-safe": "Prenatal options"}  # renamed Dec 2026: "safe" is a promise no studio can make
TAGS = SUIT_NAMES + ["Props provided", "Heated", "Trauma-informed", "Live music", "Candlelit", "En français", "Bilingual",
                     "Silent", "Bring a baby"]
OFFER_MINUTES = 20
TAKES_MAT = ("booked", "checked_in", "no_show")
ACTIVE = ("booked", "waitlist", "checked_in")
PRODUCT_KINDS = ["intro", "dropin", "pack", "unlimited"]


# ----------------------------------------------------------------------------------------------- permissions

def staff_row(studio, user):
    if studio is None or user is None:
        return None
    for s in app_tables.staff.search(studio=studio, user=user):
        if s["active"] is not False:
            return s
    return None


def can_manage(studio, user):
    if user is None or studio is None:
        return False
    if C.is_admin(user):
        return True
    s = staff_row(studio, user)
    return bool(s and s["role"] in ("owner", "desk"))


def is_staff(studio, user):
    return C.is_admin(user) or staff_row(studio, user) is not None


def studio_by_slug(slug):
    if not isinstance(slug, str) or not slug:
        return None
    return app_tables.studios.get(slug=slug.strip().lower()[:60])


def visible(studio, user):
    """Live studios are public; others only to their staff and admins (preview)."""
    if studio is None:
        return False
    return studio["status"] == "live" or is_staff(studio, user)


# ----------------------------------------------------------------------------------------------- columns the live database may not have yet

_COLS: dict = {}


def table(name):
    """A table, or None while the live database doesn't have it (Schema Mismatch not accepted yet)."""
    try:
        return getattr(app_tables, name)
    except AttributeError:
        return None


def has_col(name, col):
    """True if the live table has this column. A yes is remembered for good, a no for a minute."""
    hit = _COLS.get((name, col))
    now = C.now()
    if hit is True or (hit and (now - hit).total_seconds() < 60):
        return hit is True
    t = table(name)
    found = t is not None and any(c["name"] == col for c in t.list_columns())
    _COLS[(name, col)] = True if found else now
    return found


def tags_of(c):
    return [OLD_TAGS.get(x, x) for x in (c["tags"] or [])]


# ----------------------------------------------------------------------------------------------- dicts

def studio_card(s, intro=None):
    return {"slug": s["slug"], "name": s["name"], "tagline": s["tagline"] or "", "neighbourhood": s["neighbourhood"] or "",
            "address": s["address"] or "", "city": s["city"] or "", "styles": s["styles"] or [],
            "amenities": s["amenities"] or [], "languages": s["languages"] or [], "accent": s["accent"] or "sage",
            "status": s["status"], "featured": bool(s["featured"]), "rating": s["rating"] or 0,
            "rating_n": s["rating_n"] or 0, "intro": intro, "demo": bool(s["is_demo"])}


def staff_dict(st, private=False):
    d = {"id": st.get_id(), "name": st["name"] or C.name_of(st["user"]), "bio": st["bio"] or "", "role": st["role"],
         "teaches": bool(st["teaches"]), "styles": st["styles"] or [], "invited": st["user"] is None}
    if private:
        d.update(email=st["email"] or (st["user"]["email"] if st["user"] else ""), pay_base=st["pay_base"] or 0,
                 pay_per_head=st["pay_per_head"] or 0, pay_after=st["pay_after"] or 0, pay_hour=flag(st, "pay_hour", 0), active=st["active"] is not False)
    return d


def class_dict(c, staff=None, studios=None, rooms=None):
    """staff/studios/rooms: optional {id: row} caches so a long list doesn't fetch the same rows again."""
    t = _cached(c["teacher"], staff)
    o = _cached(c["orig_teacher"], staff)
    s = _cached(c["studio"], studios)
    r = _cached(c["room"], rooms)
    cap = c["capacity"] or 0
    booked = c["booked"] or 0
    return {"id": c.get_id(), "title": c["title"], "style": c["style"] or "", "level": c["level"] or "all",
            "intensity": c["intensity"] or 2, "heated": bool(c["heated"]), "tags": tags_of(c),
            "online": flag(c, "online", "") if flag(c, "online_link", "") else "",
            "about": c["about"] or "", "start": C.iso(c["start"]), "minutes": c["minutes"] or 60, "capacity": cap,
            "booked": booked, "waiting": c["waiting"] or 0, "left": max(0, cap - booked), "kind": c["kind"] or "class",
            "price": c["price"] or 0, "status": c["status"] or "scheduled", "cancel_note": c["cancel_note"] or "",
            "series": c["series"] or "",
            "teacher": {"id": t.get_id(), "name": t["name"] or C.name_of(t["user"])} if t else None,
            "sub": bool(o is not None and t is not None and o != t),
            "orig_teacher": (o["name"] or "") if (o is not None and t is not None and o != t) else "",
            "room": {"id": r.get_id(), "name": r["name"]} if r else None,
            "studio": {"slug": s["slug"], "name": s["name"], "accent": s["accent"] or "sage",
                       "neighbourhood": s["neighbourhood"] or "", "address": s["address"] or "",
                       "cancel_hours": cancel_hours(s), "refill_free": refill_free(s),
                       "rule": rule(s), "rule_text": rule_text(rule(s))} if s else None}


def _cached(row, cache):
    if row is None:
        return None
    if cache is not None:
        return cache.get(row.get_id(), row)
    return row


def flag(row, name, default=None):
    """A column that may not exist yet on the live database (before the user accepts the Schema Mismatch)."""
    if row is None:
        return default
    try:
        v = row[name]
    except tables.TransactionConflict:
        raise
    except Exception:
        return default
    return default if v is None else v


def refill_free(studio):
    """Late cancels are free when someone from the waitlist takes the mat (studio setting, on unless switched off)."""
    return bool(flag(studio, "refill_free", True))


WL_CHOICES = (0, 1, 2, 4, 12)  # "only move me in until N hours before class" (0 = right up to the start)


def wl_hours(b):
    """The waitlist cut-off a student chose for this booking, in hours before class (0 = any time)."""
    return float(flag(b, "wl_hours", 0) or 0)


def wl_closed(b, klass):
    """True once a waiting student's own cut-off has passed: they are never moved in after it."""
    h = wl_hours(b)
    return bool(h) and C.now() > C.aware(klass["start"]) - dt.timedelta(hours=h)


def set_wl_hours(b, hours):
    """Save the cut-off. False while the live database doesn't have the column yet (Schema Mismatch not accepted)."""
    try:
        b["wl_hours"] = hours
        return True
    except tables.TransactionConflict:
        raise
    except Exception as e:
        print("wl_hours not saved: %r" % (e,))
        return False


def kindness_table():
    """The kindness-requests table, or None while the live database doesn't have it yet."""
    try:
        return app_tables.kindness
    except AttributeError:
        return None


def kindness_rows(**kw):
    t = kindness_table()
    if t is None:
        return []
    return list(t.search(**kw))  # a real DB error raises: [] would read as "not asked yet" / "nothing to close"


def cancel_hours(studio):
    v = studio["cancel_hours"] if studio is not None else None
    return 12 if v is None else v


def rule(studio):
    """The studio's late-cancel rule today. No fee unless the studio sets one."""
    r = flag(studio, "late_rule", {}) or {}
    return {"hours": cancel_hours(studio), "late_fee": C.num(r.get("late_fee"), 0, 0, 100), "noshow_fee": C.num(r.get("noshow_fee"), 0, 0, 100),
            "refill_free": refill_free(studio)}


def money(v):
    return "$%d" % v if float(v or 0).is_integer() else "$%.2f" % v


def rule_text(r):
    """The rule in one plain paragraph: the same words before booking, on the booking and in the studio's settings."""
    h = r["hours"]
    first = "Free to cancel until %s before class." % ("%d hour%s" % (h, "" if h == 1 else "s")) if h else "Free to cancel until class starts."
    late = " After that the class credit is used" + (" and %s is owed" % money(r["late_fee"]) if r["late_fee"] else "") + "." if h else ""
    if h and r["refill_free"]:
        late += " If someone from the waitlist takes your mat, it costs nothing."
    show = " Not coming without a word uses the credit%s." % (" and %s is owed" % money(r["noshow_fee"])) if r["noshow_fee"] else ""
    pay = " A fee is paid at the studio. No card is ever charged by itself." if r["late_fee"] or r["noshow_fee"] else ""
    return first + late + show + pay


def terms_of(b):
    """What was agreed when this booking was made. Bookings from before fees existed can never owe one."""
    t = flag(b, "terms")
    if isinstance(t, dict) and "hours" in t:
        return t
    return dict(rule(b["studio"]), late_fee=0, noshow_fee=0)


def fee_of(b):
    """{amount, state, kind} of the fee on a booking, or None."""
    state = flag(b, "fee_state", "")
    if not state:
        return None
    w = flag(b, "waived", {}) or {}
    return {"amount": flag(b, "fee", 0), "state": state, "kind": flag(b, "fee_kind", ""), "reason": w.get("reason", ""), "by": w.get("by", "")}


def pass_state(p, at=None):
    at = at or C.now()
    if flag(p, "card_state") == "refunded":
        return "refunded"
    if p["credits_left"] is not None and p["credits_left"] <= 0:
        return "used"
    if p["expires"] is not None and C.aware(p["expires"]) < at:
        return "expired"
    if p["paused_until"] is not None and C.aware(p["paused_until"]) > at:
        return "paused"
    return "active"


def pass_dict(p):
    s = p["studio"]
    n = flag(p, "neighbour")
    return {"id": p.get_id(), "name": p["name"], "kind": p["kind"], "credits_left": p["credits_left"],
            "credits_total": p["credits_total"], "unlimited": p["credits_left"] is None and p["kind"] != "workshop",
            "starts": C.iso(p["starts"]), "expires": C.iso(p["expires"]), "paused_until": C.iso(p["paused_until"]),
            "state": pass_state(p), "paid": bool(p["paid"]), "price": p["price"] or 0, "source": p["source"] or "buy",
            "renews": bool(flag(p, "renews")), "card_state": flag(p, "card_state", ""),
            "neighbours": [m["studio"]["name"] for m in nb_members(n)] if n is not None else [],
            "can_pause": p["kind"] == "unlimited" and not flag(p, "renews") and p["paused_until"] is None and pass_state(p) == "active",
            "studio": {"slug": s["slug"], "name": s["name"], "accent": s["accent"] or "sage"} if s else None}


def product_dict(p):
    return {"id": p.get_id(), "name": p["name"], "kind": p["kind"], "credits": p["credits"], "days": p["days"] or 30,
            "price": p["price"] or 0, "intro_only": bool(p["intro_only"]), "about": p["about"] or "",
            "active": p["active"] is not False, "order": p["order"] or 0, "renews": bool(flag(p, "renews")) and p["kind"] == "unlimited"}


# ----------------------------------------------------------------------------------------------- neighbour passes

def nb_members(n, state="agreed"):
    """The studios that take this neighbour pass right now (each one agreed itself)."""
    t = table("neighbour_members")
    if t is None or n is None:
        return []
    return sorted([m for m in t.search(neighbour=n, status=state) if m["studio"] is not None], key=lambda m: m["studio"]["name"])


def nb_takes(n, studio):
    t = table("neighbour_members")
    return bool(t is not None and n is not None and studio is not None and len(t.search(neighbour=n, studio=studio, status="agreed")))


def nb_for_sale(studio):
    """Neighbour passes this studio sells: it agreed, and at least one other studio did too."""
    t = table("neighbour_members")
    if t is None or studio is None:
        return []
    out = [m["neighbour"] for m in t.search(studio=studio, status="agreed") if m["neighbour"] is not None and m["neighbour"]["status"] == "open"]
    return [n for n in out if len(nb_members(n)) >= 2]


def paid_up(p):
    return p is not None and bool(p["paid"]) and pass_state(p) != "refunded"


# ----------------------------------------------------------------------------------------------- passes + bookings

def covers(p, klass):
    """True if pass p can pay for klass."""
    if p is None or klass is None or flag(p, "card_state") == "refunded":
        return False
    if p["studio"] != klass["studio"] or p["kind"] == "neighbour":
        if klass["kind"] == "workshop" or not nb_takes(flag(p, "neighbour"), klass["studio"]):
            return False
    if p["kind"] == "workshop" or klass["kind"] == "workshop":
        return (p["kind"] == "workshop" and klass["kind"] == "workshop" and p["name"] == "Workshop: " + klass["title"]
                and (p["credits_left"] or 0) > 0)
    start = C.aware(klass["start"])
    if p["credits_left"] is not None and p["credits_left"] <= 0:
        return False
    if p["starts"] is not None and C.aware(p["starts"]) > start + dt.timedelta(hours=12):
        return False
    if p["expires"] is not None and C.aware(p["expires"]) < start:
        return False
    if p["paused_until"] is not None and C.aware(p["paused_until"]) > start:
        return False
    return True


def usable_passes(user, klass):
    if user is None:
        return []
    rows = [p for p in app_tables.passes.search(user=user, studio=klass["studio"]) if covers(p, klass)]
    ids = {p.get_id() for p in rows}
    rows += [p for p in app_tables.passes.search(user=user, kind="neighbour") if p.get_id() not in ids and covers(p, klass)]
    # Spend what runs out first: soonest expiry, packs before unlimited.
    rows.sort(key=lambda p: (p["credits_left"] is None, C.aware(p["expires"]) if p["expires"] else C.now() + dt.timedelta(days=9999)))
    return rows


def visits(user, studio):
    return [b for b in app_tables.bookings.search(user=user, studio=studio) if b["status"] in ("checked_in", "booked", "no_show")]


def has_visited(user, studio):
    for b in app_tables.bookings.search(user=user, studio=studio):
        if b["status"] in ("checked_in", "booked", "no_show", "late"):
            return True
    return False


def offered(b):
    """Until when a free mat is held for this waiting person, or None."""
    at = flag(b, "offer_until") if b["status"] == "waitlist" else None
    return C.aware(at) if at is not None and C.aware(at) > C.now() else None


def recount(klass):
    """booked = mats taken, plus mats held for someone on the waitlist for a few minutes."""
    booked = waiting = 0
    for b in app_tables.bookings.search(klass=klass):
        if b["status"] in TAKES_MAT:
            booked += 1
        elif b["status"] == "waitlist":
            waiting += 1
            booked += 1 if offered(b) else 0
    klass.update(booked=booked, waiting=waiting)
    return booked, waiting


def spend(p):
    if p is not None and p["credits_left"] is not None:
        p["credits_left"] = max(0, p["credits_left"] - 1)


def refund(p):
    if p is not None and p["credits_left"] is not None:
        p["credits_left"] = min(p["credits_total"] or 99, p["credits_left"] + 1)


def wait_order(b):
    return C.aware(b["wl_at"] or b["created"])


def _pass_for(b, klass):
    p = b["pass_used"]
    if p is None or not covers(p, klass):
        alt = usable_passes(b["user"], klass)
        p = alt[0] if alt else None
    return p


def refilled(late, tell=True):
    """Refilled = free: someone from the waitlist took the mat of a late cancel, so it costs nothing after all."""
    if late is None or late["status"] != "late" or not terms_of(late)["refill_free"]:
        return False
    refund(late["pass_used"])
    late.update(status="cancelled", updated=C.now())
    if flag(late, "fee_state") == "owed":
        late.update(fee=0, fee_state=None)
    if tell:
        C.notify(late["user"], late["studio"], "forgiven", "Your mat was taken, so your late cancel is free",
                 "Someone from the waitlist has your mat in %s. Your credit is back." % late["klass"]["title"], "#practice/wallet")
    return True


def _move_in(b, klass, p, chosen=False):
    """From the waitlist onto a mat. Moved in late without choosing it then and there = grace (free to cancel)."""
    late = C.aware(klass["start"]) - C.now() < dt.timedelta(hours=terms_of(b)["hours"])
    spend(p)
    b.update(status="booked", pass_used=p, grace=late and not chosen, updated=C.now())
    if flag(b, "offer_until") is not None:
        b.update(offer_until=None)
    return late


def promote(klass, lates=None, fresh=True):
    """Free mats go to the waitlist, oldest first. People who said "just move me in" are booked at once; people who
    said "ask me first" get the mat held for OFFER_MINUTES. lates: late cancels whose mats these are (refilled = free).
    fresh: a mat opened just now, so people who missed an earlier offer get another chance.
    Returns the bookings that were moved in. Call it inside a transaction."""
    promoted = []
    lates = list(lates or [])
    now, start = C.now(), C.aware(klass["start"])
    if klass["status"] != "scheduled" or start < now:
        return promoted
    booked, _ = recount(klass)
    if booked >= (klass["capacity"] or 0):
        return promoted
    asks = has_col("bookings", "wl_ask") and has_col("bookings", "offer_late")
    waiting = sorted(app_tables.bookings.search(klass=klass, status="waitlist"), key=wait_order)
    for b in waiting:
        if booked >= (klass["capacity"] or 0):
            break
        if wl_closed(b, klass) or (asks and offered(b)):
            continue  # their own cut-off passed, or they are thinking about a mat already
        p = _pass_for(b, klass)
        if p is None:
            continue
        if asks and b["wl_ask"]:
            if b["offers"] and not fresh:
                continue  # they let one go: it's someone else's turn, and any free mat is theirs to take in the app
            until = min(now + dt.timedelta(minutes=OFFER_MINUTES), start - dt.timedelta(hours=wl_hours(b)))
            if until - now < dt.timedelta(minutes=2):
                continue
            b.update(offer_until=until, offer_late=lates.pop(0) if lates else None, offers=0, updated=now)
            booked += 1
            from .Weekly import studio_tz
            C.notify(b["user"], klass["studio"], "offer", "A mat is free: %s" % klass["title"],
                     "It's held for you until %s. Take it, or pass it on to the next person." % until.astimezone(studio_tz(klass["studio"])[0]).strftime("%H:%M"),
                     "#class/" + klass.get_id())
            continue
        late = _move_in(b, klass, p)
        booked += 1
        promoted.append(b)
        if lates:
            refilled(lates.pop(0))
        C.notify(b["user"], klass["studio"], "waitlist", "You're in: %s" % klass["title"],
                 "A mat opened up and you moved off the waitlist. %s" % (
                     "It's close to class time, so you can still cancel for free if you can't make it." if late else "See you on the mat!"),
                 "#class/" + klass.get_id())
    recount(klass)
    return promoted


def settle(klass):
    """Offers whose time ran out: that person goes to the end of the line and the mat to the next one. Call it inside
    a transaction. True if anything changed."""
    if not has_col("bookings", "offer_until"):
        return False
    now, lates, hit = C.now(), [], False
    for b in app_tables.bookings.search(klass=klass, status="waitlist"):
        if b["offer_until"] is None or C.aware(b["offer_until"]) > now:
            continue
        hit = True
        if b["offer_late"] is not None:
            lates.append(b["offer_late"])
        b.update(offer_until=None, offer_late=None, offers=(b["offers"] or 0) + 1, wl_at=now, updated=now)
    if hit:
        promote(klass, lates, fresh=False)
        recount(klass)
    return hit


@tables.in_transaction
def _settle(klass):
    return settle(klass)


@tables.in_transaction
def promote_now(klass):
    return len(promote(klass))


def settle_due(limit=20):
    """Called when anybody opens the app: every offer that ran out anywhere is decided now."""
    if not has_col("bookings", "offer_until"):
        return 0
    seen = {}
    for b in app_tables.bookings.search(status="waitlist", offer_until=q.less_than(C.now())):
        if b["klass"] is not None:
            seen[b["klass"].get_id()] = b["klass"]
        if len(seen) >= limit:
            break
    for klass in seen.values():
        _settle(klass)
    return len(seen)


def booking_dict(b, klass_d=None):
    k = b["klass"]
    s = k["studio"] if k else None
    start = C.aware(k["start"]) if k else None
    terms = terms_of(b)
    cutoff = start - dt.timedelta(hours=terms["hours"]) if start else None
    pos = None
    until = offered(b) if k is not None else None
    if b["status"] == "waitlist" and k is not None:
        ahead = [w for w in app_tables.bookings.search(klass=k, status="waitlist")
                 if C.aware(w["wl_at"] or w["created"]) < C.aware(b["wl_at"] or b["created"]) and not wl_closed(w, k)]
        pos = 1 if until else len(ahead) + 1
    p = b["pass_used"]
    return {"id": b.get_id(), "status": b["status"], "spot": b["spot"] or "", "first_visit": bool(b["first_visit"]),
            "class": klass_d or (class_dict(k) if k else None), "pass_name": p["name"] if p else "",
            "mood": b["mood"], "note": b["note"] or "", "reviewed": bool(b["reviewed"]), "waitlist_pos": pos,
            "grace": bool(b["grace"]), "wl_hours": wl_hours(b), "wl_ask": bool(flag(b, "wl_ask")),
            "offer_until": C.iso(until), "offer_missed": bool(flag(b, "offers", 0)) and not until,
            "can_take": bool(b["status"] == "waitlist" and k is not None and k["status"] == "scheduled" and start > C.now() and (
                until or (k["booked"] or 0) < (k["capacity"] or 0))),
            "terms": terms, "terms_text": rule_text(terms), "fee": fee_of(b), "unpaid": bool(p is not None and not p["paid"]),
            "wl_closed": bool(b["status"] == "waitlist" and k is not None and wl_closed(b, k)), "cancel_by": C.iso(cutoff),
            "late_if_cancel": bool(cutoff and C.now() > cutoff and not b["grace"] and b["status"] == "booked")}


def shop(user, studio):
    """The studio's passes for sale, with eligible=False on intro offers for people who've been before."""
    visited = bool(user and has_visited(user, studio))
    had_intro = bool(user and any(p["kind"] in ("intro", "friend") for p in app_tables.passes.search(user=user, studio=studio)))
    out = []
    for p in app_tables.products.search(studio=studio):
        if p["active"] is False or p["kind"] not in PRODUCT_KINDS:
            continue
        d = product_dict(p)
        d["eligible"] = not d["intro_only"] or not (visited or had_intro)
        out.append(d)
    out.sort(key=lambda d: d["order"])
    for n in nb_for_sale(studio):
        names = [m["studio"]["name"] for m in nb_members(n)]
        out.append({"id": "nb:" + n.get_id(), "name": n["name"], "kind": "neighbour", "credits": int(n["credits"] or 1), "days": int(n["days"] or 90),
                    "price": n["price"] or 0, "intro_only": False, "about": "One pass for %s." % (", ".join(names[:-1]) + " and " + names[-1]),
                    "active": True, "order": 999, "renews": False, "eligible": True})
    return out
