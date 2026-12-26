"""Students: book, waitlist, cancel, buy passes, sign waivers, the practice journal, reviews, inbox, friend passes.

Payments: a pass chosen here is "pay at the studio" (paid=False) and the front desk marks it paid; free offers are
paid at once. Paying by card is Cards.py: that money goes straight to the studio's own Stripe account.
"""
import datetime as dt
import hashlib
import secrets

import anvil.server
from anvil.tables import app_tables

from . import common as C
from . import Model as Mo

MOODS = {1: "Heavy", 2: "Tired", 3: "Okay", 4: "Light", 5: "Glowing"}


def _own_booking(booking_id, me):
    b = C.row_by_id(app_tables.bookings, booking_id)
    if b is None or b["user"] != me:
        return None
    return b


@C.atomic
def _book(me, c, p, spot, ask=False):
    """Returns (booking, None) or (None, error). Inside a transaction so two people can't take the last mat.
    ask: if the class is full, hold a free mat for this person and ask, instead of moving them in at once."""
    Mo.settle(c)
    for b in app_tables.bookings.search(klass=c, user=me):
        if b["status"] in Mo.ACTIVE:
            return b, None
    if c["status"] != "scheduled":
        return None, "That class isn't on the schedule any more."
    if not Mo.covers(p, c):  # another phone used the last credit a moment ago
        return None, "That pass has no classes left. Choose another one."
    booked, _ = Mo.recount(c)
    first = not Mo.has_visited(me, c["studio"])
    if spot:
        taken = set(b["spot"] for b in app_tables.bookings.search(klass=c) if b["status"] in Mo.TAKES_MAT and b["spot"])
        room = c["room"]
        valid = room is not None and spot not in (room["blocked"] or []) and _spot_in_room(spot, room)
        if not valid:
            return None, "That mat isn't in this room."
        if spot in taken:
            return None, "Someone just took that mat. Pick another one."
    now = C.now()
    if booked >= (c["capacity"] or 0):
        b = app_tables.bookings.add_row(klass=c, user=me, studio=c["studio"], pass_used=p, start=c["start"], spot=None,
                                        status="waitlist", wl_at=now, first_visit=first, grace=False, forgiven=False,
                                        reviewed=False, created=now, updated=now, is_demo=False)
    else:
        Mo.spend(p)
        b = app_tables.bookings.add_row(klass=c, user=me, studio=c["studio"], pass_used=p, start=c["start"], spot=spot or None,
                                        status="booked", wl_at=None, first_visit=first, grace=False, forgiven=False,
                                        reviewed=False, created=now, updated=now, is_demo=False)
    if Mo.has_col("bookings", "terms"):
        b["terms"] = Mo.rule(c["studio"])  # frozen: a later change of the studio's rule never touches this booking
    if b["status"] == "waitlist" and ask and Mo.has_col("bookings", "wl_ask"):
        b["wl_ask"] = True
    Mo.recount(c)
    return b, None


def _spot_in_room(spot, room):
    if not isinstance(spot, str) or len(spot) < 2:
        return False
    r = ord(spot[0].upper()) - 64
    try:
        col = int(spot[1:])
    except ValueError:
        return False
    return 1 <= r <= (room["rows"] or 0) and 1 <= col <= (room["cols"] or 0)


@C.atomic
def _move(b, spot):
    """Another free mat for a booking that stays as it is. Inside a transaction, so two people can't end up on one mat."""
    c = b["klass"]
    room = c["room"]
    if room is None or spot in (room["blocked"] or []) or not _spot_in_room(spot, room):
        return "That mat isn't in this room."
    for x in app_tables.bookings.search(klass=c, spot=spot):
        if x["status"] in Mo.TAKES_MAT and x != b:
            return "Someone just took that mat. Pick another one."
    b.update(spot=spot, updated=C.now())
    return None


@anvil.server.callable(require_user=True)
def change_mat(booking_id, spot):
    """Move your own booking to another free mat, until class starts. Nothing else about the booking changes."""
    me = C.require_user()
    b = _own_booking(booking_id, me)
    if b is None or b["status"] != "booked":
        return C.fail("You don't have a mat in this class any more.")
    if b["klass"]["status"] != "scheduled" or C.aware(b["start"]) < C.now():
        return C.fail("This class has started, so mats can't be changed here.")
    if b["klass"]["kind"] == "workshop":
        return C.fail("Workshops don't have chosen mats.")
    err = _move(b, C.text(spot, 4).upper())
    return C.fail(err) if err else C.ok(booking=Mo.booking_dict(b))


@anvil.server.callable(require_user=True)
def book_class(class_id, pass_id=None, spot=None, wl_hours=0, wl_ask=False):
    """Book a mat, or join the waitlist when the class is full (wl_hours: the student's own cut-off;
    wl_ask: hold a free mat for me for 20 minutes and ask, instead of moving me in)."""
    me = C.require_user()
    c = C.row_by_id(app_tables.classes, class_id)
    if c is None or c["status"] != "scheduled" or not Mo.visible(c["studio"], me):
        return C.fail("That class isn't on the schedule any more.")
    if C.aware(c["start"]) + dt.timedelta(minutes=10) < C.now():
        return C.fail("This class has already started.")
    s = c["studio"]
    if not C.waiver(s, me):
        from .Studios import DEFAULT_WAIVER
        return dict(C.fail("Please sign %s's waiver first (once, takes 20 seconds)." % s["name"]), need="waiver",
                    waiver_text=s["waiver_text"] or DEFAULT_WAIVER)
    if c["kind"] == "workshop":
        p = _workshop_ticket(me, c)
    elif pass_id:
        p = C.row_by_id(app_tables.passes, pass_id)
        if p is None or p["user"] != me or not Mo.covers(p, c):
            return C.fail("That pass can't be used for this class.")
    else:
        usable = Mo.usable_passes(me, c)
        if not usable:
            return dict(C.fail("You need a pass for %s first." % s["name"]), need="pass", products=Mo.shop(me, s), cards=_cards(s))
        p = usable[0]
    spot = C.text(spot, 4).upper() or None
    if Mo.flag(c, "online", "") == "only":
        spot = None
    b, err = _book(me, c, p, spot, bool(wl_ask))
    if err:
        return C.fail(err)
    if b["status"] == "waitlist" and wl_hours in Mo.WL_CHOICES and wl_hours and not Mo.set_wl_hours(b, wl_hours):
        return C.ok(booking=Mo.booking_dict(b), note="You're on the waitlist, but the cut-off couldn't be saved yet.")
    return C.ok(booking=Mo.booking_dict(b))


@anvil.server.callable(require_user=True)
def waitlist_cutoff(booking_id, hours):
    """The student's own rule for one waitlist: "only move me in until N hours before class"."""
    me = C.require_user()
    b = _own_booking(booking_id, me)
    if b is None or b["status"] != "waitlist":
        return C.fail("You're not on this waitlist any more.")
    if hours not in Mo.WL_CHOICES:
        return C.fail("Choose one of the times in the list.")
    if not Mo.set_wl_hours(b, hours):
        return C.fail("The cut-off can't be saved yet. Leave the waitlist if you can't make a late move.")
    Mo.promote_now(b["klass"])  # a longer window can open a mat that is free right now
    return C.ok(booking=Mo.booking_dict(b))


@C.atomic
def _take(b):
    """The mat held for this person (or any mat that is free right now) becomes theirs."""
    c = b["klass"]
    Mo.settle(c)
    if b["status"] == "booked":
        return None
    if b["status"] != "waitlist":
        return "You're not on this waitlist any more."
    if c["status"] != "scheduled" or C.aware(c["start"]) < C.now():
        return "This class isn't open any more."
    held = Mo.offered(b)
    booked, _ = Mo.recount(c)
    if not held and booked >= (c["capacity"] or 0):
        return "The 20 minutes ran out and the mat went to the next person. You're still on the waitlist."
    p = Mo._pass_for(b, c)
    if p is None:
        return "Your pass for this class has run out. Get a pass first, then take the mat."
    late = Mo.flag(b, "offer_late")
    Mo._move_in(b, c, p, chosen=True)
    if late is not None:
        b["offer_late"] = None
        Mo.refilled(late)
    Mo.recount(c)
    return None


@C.atomic
def _pass_on(b):
    c = b["klass"]
    if not Mo.offered(b):
        return "That offer is over already."
    late = b["offer_late"]
    b.update(offer_until=None, offer_late=None, offers=(b["offers"] or 0) + 1, wl_at=C.now(), updated=C.now())
    Mo.promote(c, [late] if late is not None else [], fresh=False)
    Mo.recount(c)
    return None


@anvil.server.callable(require_user=True)
def offer_answer(booking_id, take):
    """The answer to "a mat is free, it's held for you for 20 minutes": take it, or pass it on."""
    me = C.require_user()
    b = _own_booking(booking_id, me)
    if b is None:
        return C.fail("That booking isn't yours.")
    err = _take(b) if take else _pass_on(b)
    return C.fail(err) if err else C.ok(booking=Mo.booking_dict(b))


@anvil.server.callable(require_user=True)
def waitlist_ask(booking_id, ask):
    """Change your mind about how a free mat reaches you: ask me first (20 minutes), or just move me in."""
    me = C.require_user()
    b = _own_booking(booking_id, me)
    if b is None or b["status"] != "waitlist":
        return C.fail("You're not on this waitlist any more.")
    if not Mo.has_col("bookings", "wl_ask"):
        return C.fail("This choice can't be saved yet.")
    b["wl_ask"] = bool(ask)
    return C.ok(booking=Mo.booking_dict(b))


def _workshop_ticket(me, c):
    """Workshops are paid per event: a one-off ticket, paid at the studio (free if the price is 0)."""
    for p in app_tables.passes.search(user=me, studio=c["studio"], kind="workshop"):
        if p["name"] == "Workshop: " + c["title"] and p["credits_left"]:
            return p
    price = c["price"] or 0
    return app_tables.passes.add_row(user=me, studio=c["studio"], product=None, name="Workshop: " + c["title"], kind="workshop",
                                     credits_total=1, credits_left=1, starts=C.now(), expires=C.aware(c["start"]) + dt.timedelta(days=1),
                                     paused_until=None, paid=price == 0, pay_method="free" if price == 0 else "",
                                     price=price, source="buy", created=C.now(), is_demo=False)


def _cards(s):
    from . import Cards  # here, because Cards imports this module's pass maker
    return Cards.offer(s)


@anvil.server.callable(require_user=True)
def cancel_booking(booking_id):
    me = C.require_user()
    b = _own_booking(booking_id, me)
    if b is None:
        return C.fail("That booking isn't yours.")
    result, err = _cancel(b)
    return C.fail(err) if err else C.ok(result=result, fee=Mo.flag(b, "fee", 0) if result == "late" and Mo.flag(b, "fee_state") else 0)


@C.atomic
def _cancel(b):
    """(result, error). Inside a transaction, so two taps (or two phones) can't give the credit back twice."""
    c = b["klass"]
    now = C.now()
    if b["status"] == "waitlist":
        lates = [b["offer_late"]] if Mo.flag(b, "offer_late") is not None else []
        held = Mo.offered(b)
        b.update(status="cancelled", updated=now)
        if held:
            b.update(offer_until=None, offer_late=None)
            Mo.promote(c, lates, fresh=False)
        Mo.recount(c)
        return "left_waitlist", None
    if b["status"] != "booked":
        return None, "This booking can't be cancelled any more."
    start = C.aware(c["start"])
    if start < now:
        return None, "Class has started. Talk to the front desk."
    Mo.settle(c)
    terms = Mo.terms_of(b)
    if now <= start - dt.timedelta(hours=terms["hours"]) or b["grace"]:
        Mo.refund(b["pass_used"])
        b.update(status="cancelled", updated=now)
        Mo.promote(c)
        return "refunded", None
    b.update(status="late", updated=now)
    if terms["late_fee"] and Mo.has_col("bookings", "fee_state"):
        b.update(fee=terms["late_fee"], fee_kind="late", fee_state="owed")
    moved = Mo.promote(c, [b] if terms["refill_free"] else [])
    if moved and b["status"] == "cancelled":  # somebody took the mat at once: free after all
        return "refilled", None
    return "late", None


def for_sale(me, product_id, slug=None):
    """What a shop id means right now: (item, None) or (None, why not). One place for the desk way and the card way.
    item: studio, name, kind, credits, days, price, product, neighbour, renews."""
    if isinstance(product_id, str) and product_id.startswith("nb:"):
        s = Mo.studio_by_slug(slug)
        n = next((x for x in Mo.nb_for_sale(s) if x.get_id() == product_id[3:]), None)
        if n is None or not Mo.visible(s, me):
            return None, "That neighbour pass isn't for sale any more."
        return {"studio": s, "name": n["name"], "kind": "neighbour", "credits": int(n["credits"]), "days": int(n["days"]),
                "price": n["price"] or 0, "product": None, "neighbour": n, "renews": False}, None
    p = C.row_by_id(app_tables.products, product_id)
    if p is None or p["active"] is False or p["kind"] not in Mo.PRODUCT_KINDS:
        return None, "That option isn't for sale any more."
    s = p["studio"]
    if not Mo.visible(s, me):
        return None, "This studio isn't taking bookings yet."
    if p["intro_only"]:
        had_intro = any(x["kind"] == "intro" for x in app_tables.passes.search(user=me, studio=s))
        if had_intro or Mo.has_visited(me, s):
            return None, "Intro offers are for your first visit to %s." % s["name"]
    return {"studio": s, "name": p["name"], "kind": p["kind"], "credits": p["credits"], "days": int(p["days"] or 30),
            "price": p["price"] or 0, "product": p, "neighbour": None, "renews": bool(Mo.flag(p, "renews")) and p["kind"] == "unlimited"}, None


def make_pass(user, item, paid, method, source="buy", expires=None):
    """A pass in someone's wallet."""
    now = C.now()
    row = app_tables.passes.add_row(user=user, studio=item["studio"], product=item["product"], name=item["name"], kind=item["kind"],
                                    credits_total=item["credits"], credits_left=item["credits"], starts=now,
                                    expires=expires or now + dt.timedelta(days=item["days"]), paused_until=None, paid=paid,
                                    pay_method=method, price=item["price"], source=source, created=now, is_demo=False)
    if item["neighbour"] is not None:
        row["neighbour"] = item["neighbour"]
    return row


@anvil.server.callable(require_user=True)
def buy_product(product_id, slug=None):
    """Take a pass now and pay at the studio: the desk marks it paid."""
    me = C.require_user()
    item, err = for_sale(me, product_id, slug)
    if err:
        return C.fail(err)
    if C.rate_limited("buy", 12, 3600):
        return C.fail("That's a lot of purchases in an hour. Please try again later.")
    free = not item["price"]
    return C.ok(pass_=Mo.pass_dict(make_pass(me, item, free, "free" if free else "")))


@anvil.server.callable(require_user=True)
def sign_waiver(slug, signature, emergency="", health="", share=False):
    me = C.require_user()
    s = Mo.studio_by_slug(slug)
    if s is None:
        return C.fail("That studio doesn't exist.")
    signature = C.text(signature, 80)
    if len(signature) < 3:
        return C.fail("Type your full name to sign.")
    row = C.waiver(s, me)
    vals: dict = dict(signed=C.now(), signature=signature, emergency=C.text(emergency, 120),
                health=C.text(health, 600, multiline=True), share=bool(share))
    if row:
        row.update(**vals)
    else:
        app_tables.waivers.add_row(studio=s, user=me, is_demo=False, **vals)
    return C.ok()


@anvil.server.callable(require_user=True)
def my_practice():
    """Everything the Practice page needs: upcoming, history (for the journal and stats), wallet, follows."""
    me = C.require_user()
    Mo.settle_due()
    from . import Cards, ImportData
    Cards.refresh_mine(me)
    staff, studios, rooms = (C.by_id(app_tables.staff.search()), C.by_id(app_tables.studios.search()),
                             C.by_id(app_tables.rooms.search()))
    now = C.now()
    upcoming, history, late = [], [], []
    rows = list(app_tables.bookings.search(user=me))
    for b in rows:
        k = b["klass"]
        if k is None:
            continue
        end = C.aware(k["start"]) + dt.timedelta(minutes=k["minutes"] or 60)
        d = Mo.booking_dict(b, Mo.class_dict(k, staff, studios, rooms))
        if b["status"] in ("booked", "waitlist") and end > now and k["status"] == "scheduled":
            upcoming.append(d)
        elif b["status"] in ("checked_in", "booked") and end <= now:
            history.append(d)
        elif b["status"] in ("late", "no_show"):
            late.append(d)
    upcoming.sort(key=lambda d: d["class"]["start"])
    history.sort(key=lambda d: d["class"]["start"], reverse=True)
    passes = [dict(Mo.pass_dict(p), can_card=Cards.can_pay(p)) for p in app_tables.passes.search(user=me)]
    passes.sort(key=lambda p: (p["state"] != "active", p["expires"] or ""))
    follows = []
    for f in app_tables.follows.search(user=me):
        if f["studio"] is not None:
            follows.append({"kind": "studio", "slug": f["studio"]["slug"], "name": f["studio"]["name"], "accent": f["studio"]["accent"]})
        elif f["teacher"] is not None:
            st = f["teacher"]["studio"]
            follows.append({"kind": "teacher", "id": f["teacher"].get_id(), "name": f["teacher"]["name"],
                            "slug": st["slug"] if st else "", "studio": st["name"] if st else ""})
    sent = [{"code": f["code"], "studio": f["studio"]["name"], "claimed": f["claimed_by"] is not None, "created": C.iso(f["created"])}
            for f in app_tables.friend_passes.search(sender=me)]
    asked = {}
    for r in Mo.kindness_rows(user=me):
        if r["booking"] is not None:
            asked[r["booking"].get_id()] = r["status"]
    for d in late:
        d["kindness"] = asked.get(d["id"], "")
        d["can_ask"] = not d["kindness"] and (C.parse_iso(d["class"]["start"]) or now) >= now - dt.timedelta(days=KIND_DAYS)
    from . import Weekly
    nxt = [d for d in upcoming if d["status"] == "booked"][:1]
    return {"brought": ImportData.waiting_for(me), "usuals": Weekly.usuals(me, rows), "next_room": _next_room(nxt[0]["class"]["id"]) if nxt else None,
            "upcoming": upcoming, "history": history[:200], "late": late[:20], "passes": passes, "follows": follows,
            "friend_passes": sent, "moods": {str(k): v for k, v in MOODS.items()}}  # Anvil can only send string keys


def _next_room(class_id):
    """The room of the next class with the mats people picked (mat names only, never who)."""
    c = C.row_by_id(app_tables.classes, class_id)
    room = c["room"] if c is not None else None
    if room is None:
        return None
    return {"rows": room["rows"], "cols": room["cols"], "blocked": room["blocked"] or [], "name": room["name"],
            "taken": [b["spot"] for b in app_tables.bookings.search(klass=c) if b["status"] in Mo.TAKES_MAT and b["spot"]]}


@anvil.server.callable(require_user=True)
def pause_pass(pass_id, weeks):
    me = C.require_user()
    p = C.row_by_id(app_tables.passes, pass_id)
    if p is None or p["user"] != me:
        return C.fail("That pass isn't yours.")
    if p["kind"] != "unlimited":
        return C.fail("Only memberships can be paused.")
    if Mo.flag(p, "renews"):
        return C.fail("A membership that renews by card can't be paused here. Ask the studio.")
    if p["paused_until"] is not None:
        return C.fail("This membership has been paused already. Ask the studio for another pause.")
    if Mo.pass_state(p) != "active":
        return C.fail("Only an active membership can be paused.")
    weeks = int(C.num(weeks, 1, 1, 4))
    until = C.now() + dt.timedelta(weeks=weeks)
    future = [b for b in app_tables.bookings.search(user=me, pass_used=p)
              if b["status"] in ("booked", "waitlist") and C.aware(b["start"]) < until and C.aware(b["start"]) > C.now()]
    if future:
        return C.fail("Cancel your %s during the pause first." % UI_plural(len(future), "booking"))
    p.update(paused_until=until, expires=C.aware(p["expires"]) + dt.timedelta(weeks=weeks))
    C.notify(p["studio"]["owner"], p["studio"], "pause", "%s paused their membership" % C.name_of(me),
             "For %s. Their end date moved by the same time." % UI_plural(weeks, "week"), "")
    return C.ok(pass_=Mo.pass_dict(p))


def UI_plural(n, one):
    return "%d %s" % (n, one if n == 1 else one + "s")


@anvil.server.callable(require_user=True)
def reflect(booking_id, mood, note=""):
    me = C.require_user()
    b = _own_booking(booking_id, me)
    if b is None:
        return C.fail("That class isn't in your journal.")
    if b["status"] not in ("checked_in", "booked") or C.aware(b["start"]) > C.now():
        return C.fail("You can add a reflection after class.")
    mood = int(C.num(mood, 3, 1, 5))
    b.update(mood=mood, note=C.text(note, 600, multiline=True))
    return C.ok(mood=mood)


@anvil.server.callable(require_user=True)
def review_class(booking_id, stars, text=""):
    me = C.require_user()
    b = _own_booking(booking_id, me)
    if b is None or b["status"] not in ("checked_in", "booked") or C.aware(b["start"]) > C.now():
        return C.fail("Only people who came to the class can review it.")
    if b["reviewed"]:
        return C.fail("You already reviewed this class. Thank you!")
    stars = int(C.num(stars, 0, 0, 5))
    if stars < 1:
        return C.fail("Choose 1 to 5 stars.")
    k = b["klass"]
    s = b["studio"]
    app_tables.reviews.add_row(studio=s, klass=k, teacher=k["teacher"], user=me, booking=b, stars=stars,
                               text=C.text(text, 800, multiline=True), created=C.now(), reply="", reply_at=None,
                               hidden=False, is_demo=False)
    b["reviewed"] = True
    refresh_rating(s)
    return C.ok()


def refresh_rating(s):
    rows = [r for r in app_tables.reviews.search(studio=s) if not r["hidden"]]
    n = len(rows)
    s.update(rating=round(sum(r["stars"] for r in rows) / n, 2) if n else 0, rating_n=n)


# ----------------------------------------------------------------------------------------------- inbox

def _notice(n):
    s = n["studio"]
    return {"id": n.get_id(), "kind": n["kind"], "title": n["title"], "body": n["body"] or "", "link": n["link"] or "",
            "created": C.iso(n["created"]), "read": bool(n["read"]),
            "studio": {"slug": s["slug"], "name": s["name"], "accent": s["accent"]} if s else None}


@anvil.server.callable(require_user=True)
def inbox():
    me = C.require_user()
    rows = sorted(app_tables.notices.search(user=me), key=lambda n: C.aware(n["created"]), reverse=True)
    return {"items": [_notice(n) for n in rows[:100]], "unread": len([n for n in rows if not n["read"]])}


@anvil.server.callable(require_user=True)
def inbox_count():
    me = C.require_user()
    Mo.settle_due()
    return len(app_tables.notices.search(user=me, read=False))


@anvil.server.callable(require_user=True)
def inbox_read(notice_id=None):
    me = C.require_user()
    if notice_id:
        n = C.row_by_id(app_tables.notices, notice_id)
        if n is None or n["user"] != me:
            return C.fail("That message isn't yours.")
        n["read"] = True
    else:
        for n in app_tables.notices.search(user=me, read=False):
            n["read"] = True
    return C.ok()


# ----------------------------------------------------------------------------------------------- friend passes

@anvil.server.callable(require_user=True)
def friend_pass_send(slug):
    me = C.require_user()
    s = Mo.studio_by_slug(slug)
    if s is None or s["status"] != "live":
        return C.fail("That studio isn't open.")
    if not any(p["kind"] in ("pack", "unlimited") and Mo.pass_state(p) == "active" for p in app_tables.passes.search(user=me, studio=s)):
        return C.fail("Friend passes come with a class pack or membership at %s." % s["name"])
    recent = [f for f in app_tables.friend_passes.search(sender=me, studio=s)
              if C.aware(f["created"]) > C.now() - dt.timedelta(days=30)]
    if len(recent) >= 2:
        return C.fail("You can share 2 friend passes a month per studio. More next month!")
    code = secrets.token_urlsafe(6).replace("-", "x").replace("_", "y")
    app_tables.friend_passes.add_row(studio=s, sender=me, code=code, created=C.now(), claimed_by=None, claimed_at=None, is_demo=False)
    return C.ok(code=code)


@anvil.server.callable
def friend_pass_get(code):
    f = app_tables.friend_passes.get(code=C.text(code, 20)) if code else None
    if f is None:
        return C.fail("That friend pass doesn't exist. Check the link?")
    me = C.me()
    s = f["studio"]
    return {"studio": Mo.studio_card(s), "from": C.first_name(f["sender"]), "claimed": f["claimed_by"] is not None,
            "mine": me is not None and f["claimed_by"] == me, "sender_is_me": me is not None and f["sender"] == me}


@anvil.server.callable(require_user=True)
def friend_pass_claim(code):
    me = C.require_user()
    f = app_tables.friend_passes.get(code=C.text(code, 20)) if code else None
    if f is None:
        return C.fail("That friend pass doesn't exist.")
    if f["sender"] == me:
        return C.fail("This one's for a friend! Send them the link.")
    if f["claimed_by"] is not None:
        return C.fail("This friend pass has been used already.") if f["claimed_by"] != me else C.ok(slug=f["studio"]["slug"])
    s = f["studio"]
    if Mo.has_visited(me, s):
        return C.fail("Friend passes are for a first visit to %s." % s["name"])
    now = C.now()
    app_tables.passes.add_row(user=me, studio=s, product=None, name="Friend pass from %s" % C.first_name(f["sender"]), kind="friend",
                              credits_total=1, credits_left=1, starts=now, expires=now + dt.timedelta(days=21), paused_until=None,
                              paid=True, pay_method="free", price=0, source="friend", created=now, is_demo=False)
    f.update(claimed_by=me, claimed_at=now)
    C.notify(f["sender"], s, "friend", "%s claimed your friend pass" % C.first_name(me),
             "They can come to a free class at %s. Book one together?" % s["name"], "#studio/" + s["slug"])
    return C.ok(slug=s["slug"])


# ----------------------------------------------------------------------------------------------- ask for kindness

KIND_REASONS = ["Sick", "Emergency", "Work", "Transport", "Other"]
KIND_DAYS = 30  # how long after a class you can still ask


@anvil.server.callable(require_user=True)
def ask_kindness(booking_id, reason, note=""):
    """A late cancel or no-show: ask the studio to give the credit back. One request per booking; the owner and
    front desk answer it on their Today board and the student hears back in the inbox."""
    me = C.require_user()
    b = _own_booking(booking_id, me)
    if b is None:
        return C.fail("That booking isn't yours.")
    if b["status"] not in ("late", "no_show"):
        return C.fail("Only late cancels and no-shows need forgiving.")
    k = b["klass"]
    if k is None or C.aware(k["start"]) < C.now() - dt.timedelta(days=KIND_DAYS):
        return C.fail("This was more than %d days ago. Please talk to the studio at the desk." % KIND_DAYS)
    t = Mo.kindness_table()
    if t is None:
        return C.fail("Asking in the app opens very soon. For now, please ask at the desk.")
    if Mo.kindness_rows(booking=b):
        return C.fail("You already asked. The studio will answer in your inbox.")
    if C.rate_limited("kindness", 6, 3600):
        return C.fail("That's a lot of requests in an hour. Please try again later.")
    reason = reason if reason in KIND_REASONS else "Other"
    s = b["studio"]
    t.add_row(booking=b, user=me, studio=s, reason=reason, note=C.text(note, 300, multiline=True), status="ask",
              reply="", created=C.now(), decided=None, is_demo=False)
    who = C.first_name(me)
    for st in app_tables.staff.search(studio=s):
        if st["user"] is not None and st["active"] is not False and st["role"] in ("owner", "desk") and st["user"] != me:
            C.notify(st["user"], s, "kindness", "%s asks you to forgive a %s" % (who, "no-show" if b["status"] == "no_show" else "late cancel"),
                     "%s: %s. Answer it on your Today board." % (k["title"], reason), "#manage/%s/today" % s["slug"])
    return C.ok(status="ask")


# ----------------------------------------------------------------------------------------------- practise together

def invite_salt():
    salt = C.get_setting("invite_salt")
    if not salt:
        salt = secrets.token_hex(16)
        C.set_setting("invite_salt", salt)
    return str(salt)


def invite_code(b, salt=None):
    """A short code for a booking's "practise together" link. Derived from the booking id and a secret salt kept in
    app_settings, so nothing new is stored on the booking and nobody can guess another person's link."""
    salt = salt or invite_salt()
    return hashlib.sha256((salt + b.get_id()).encode()).hexdigest()[:10]


@anvil.server.callable(require_user=True)
def invite_link(booking_id):
    me = C.require_user()
    b = _own_booking(booking_id, me)
    if b is None or b["status"] not in ("booked", "checked_in", "waitlist") or b["klass"] is None:
        return C.fail("You can invite friends to classes you're booked into.")
    return C.ok(path="#class/%s/with/%s" % (b["klass"].get_id(), invite_code(b)))
