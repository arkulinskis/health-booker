"""Neighbour pass: one pass that several independent studios take, with a split everybody can check.

The terms (price, classes, days, what the selling studio keeps) never change once made: other terms are a new pass, and
each studio agrees for itself. A studio can leave any day: it takes no new bookings, and bookings already made stand.

The split, in whole cents: the selling studio first keeps `keep` percent for selling and looking after the client. The rest
is divided by the number of classes; when that doesn't divide evenly, the first classes get one cent more. Each class goes
to the studio where it was taken. Classes never used stay with the studio that sold the pass. So the parts always add up
to exactly the price. A pass that isn't paid yet (at the desk or by card) moves no money until it is.

ArviBook moves no money between studios: the page says who owes whom, and the studios settle it themselves.
"""
import datetime as dt

import anvil.server
import anvil.tables as tables
from anvil.tables import app_tables

from . import common as C
from . import Manage
from . import Model as Mo
from . import Weekly

USED = ("checked_in", "booked", "no_show", "late")  # a used class, once it has started


def ready():
    return Mo.table("neighbours") is not None and Mo.table("neighbour_members") is not None and Mo.has_col("passes", "neighbour")


def shares(price_cents, credits, keep):
    """(what the seller keeps, [cents for the 1st class, the 2nd, ...]). Adds up to price_cents exactly."""
    kept = price_cents * int(keep) // 100
    each, extra = divmod(price_cents - kept, int(credits))
    return kept, [each + (1 if i < extra else 0) for i in range(int(credits))]


def _owner(s, me):
    st = Mo.staff_row(s, me)
    return C.is_admin(me) or s["owner"] == me or bool(st and st["role"] == "owner")


def _month(s, at):
    return at.astimezone(Weekly.studio_tz(s)[0]).strftime("%Y-%m")


def ledger(n, month):
    """Every class taken with this pass in a month: [(selling studio, host studio, cents, paid)]. No client names: the
    other studios only see where and when."""
    out = []
    now = C.now()
    for p in app_tables.passes.search(neighbour=n):
        if Mo.pass_state(p) == "refunded":
            continue
        _, parts = shares(C.cents(p["price"]), p["credits_total"] or 1, n["keep"] or 0)
        used = sorted([b for b in app_tables.bookings.search(pass_used=p) if b["status"] in USED and C.aware(b["start"]) < now],
                      key=lambda b: (C.aware(b["start"]), b.get_id()))
        for i, b in enumerate(used[:len(parts)]):
            if _month(p["studio"], C.aware(b["start"])) == month:
                out.append({"seller": p["studio"], "host": b["studio"], "cents": parts[i], "paid": bool(p["paid"]), "start": C.aware(b["start"]),
                            "title": b["klass"]["title"] if b["klass"] is not None else ""})
    return out


def _owed(rows, month, settled):
    """Net amounts between each pair of studios for one month: who pays whom."""
    pair = {}
    for r in rows:
        if r["seller"] == r["host"] or not r["paid"]:
            continue
        a, b = r["seller"], r["host"]
        k = tuple(sorted((a["slug"], b["slug"])))
        d = pair.setdefault(k, {"cents": 0, k[0]: a if a["slug"] == k[0] else b, k[1]: b if b["slug"] == k[1] else a})
        d["cents"] += r["cents"] if a["slug"] == k[0] else -r["cents"]
    out = []
    for k, d in sorted(pair.items()):
        if not d["cents"]:
            continue
        frm, to = (k[0], k[1]) if d["cents"] > 0 else (k[1], k[0])
        note = settled.get("%s|%s|%s" % (month, k[0], k[1])) or {}
        out.append({"from": frm, "to": to, "from_name": d[frm]["name"], "to_name": d[to]["name"], "amount": C.dollars(abs(d["cents"])),
                    "settled": note.get("cents") == abs(d["cents"]) and note.get("from") == frm, "changed": bool(note) and not (note.get("cents") == abs(d["cents"]) and note.get("from") == frm),
                    "at": note.get("at", "")})
    return out


def _group(n, s, month):
    ms = [m for m in app_tables.neighbour_members.search(neighbour=n) if m["studio"] is not None]
    mine = next((m for m in ms if m["studio"] == s), None)
    kept, parts = shares(C.cents(n["price"]), n["credits"] or 1, n["keep"] or 0)
    d = {"id": n.get_id(), "name": n["name"], "price": n["price"] or 0, "credits": int(n["credits"] or 1), "days": int(n["days"] or 90), "keep": int(n["keep"] or 0),
         "kept": C.dollars(kept), "each": C.dollars(parts[-1]), "each_top": C.dollars(parts[0]), "extra": len([x for x in parts if x > parts[-1]]),
         "mine": mine["status"] if mine is not None else "", "open": len([m for m in ms if m["status"] == "agreed"]) >= 2,
         "members": [{"slug": m["studio"]["slug"], "name": m["studio"]["name"], "status": m["status"]} for m in sorted(ms, key=lambda m: m["studio"]["name"])],
         "owed": [], "visits": 0, "waiting": 0, "sold": 0}
    if mine is not None and mine["status"] in ("agreed", "left"):
        rows = ledger(n, month)
        near = [r for r in rows if s in (r["seller"], r["host"])]
        d.update(owed=[o for o in _owed(rows, month, n["settled"] or {}) if s["slug"] in (o["from"], o["to"])], visits=len(near),
                 waiting=C.dollars(sum(r["cents"] for r in near if not r["paid"] and r["seller"] != r["host"])),
                 sold=len(app_tables.passes.search(neighbour=n, studio=s)),
                 lines=[{"start": C.iso(r["start"]), "title": r["title"], "sold_by": r["seller"]["name"], "at": r["host"]["name"], "amount": C.dollars(r["cents"]),
                         "paid": r["paid"]} for r in sorted(near, key=lambda r: r["start"])[:200]])
    return d


@anvil.server.callable(require_user=True)
def neighbour_state(slug, month=None):
    me = C.require_user()
    s = Manage._studio_for(slug, me)
    if not ready():
        return {"on": False, "groups": [], "studios": [], "month": ""}
    now = _month(s, C.now())
    month = month if isinstance(month, str) and len(month) == 7 and month[4] == "-" and month <= now else now
    groups = [_group(m["neighbour"], s, month or now) for m in app_tables.neighbour_members.search(studio=s) if m["neighbour"] is not None and m["status"] != "no"]
    others = sorted([x for x in app_tables.studios.search(status="live") if x != s and bool(x["is_demo"]) == bool(s["is_demo"])], key=lambda x: x["name"])
    return {"on": True, "owner": _owner(s, me), "groups": sorted(groups, key=lambda g: g["name"]), "month": month, "this_month": now,
            "studios": [{"slug": x["slug"], "name": x["name"], "neighbourhood": x["neighbourhood"] or ""} for x in others]}


def _tell_owner(s, title, body):
    C.notify(s["owner"], s, "neighbour", title, body, "#manage/%s/neighbours" % s["slug"])


@anvil.server.callable(require_user=True)
def neighbour_create(slug, data):
    """New terms. My studio agrees by making them; each invited studio's owner says yes or no in their own Manage page."""
    me = C.require_user()
    s = Manage._studio_for(slug, me)
    if not _owner(s, me):
        return C.fail("Only the studio's owner can agree to share a pass.")
    if not ready():
        return C.fail("Neighbour passes open very soon.")
    data = data if isinstance(data, dict) else {}
    name = C.text(data.get("name"), 60)
    if len(name) < 3:
        return C.fail("Give the pass a name (at least 3 characters).")
    price, credits = C.num(data.get("price"), 0, 0, 2000), int(C.num(data.get("credits"), 0, 0, 50))
    if price < 5 or credits < 2:
        return C.fail("A neighbour pass has at least 2 classes and costs at least $5.")
    others = [x for x in (Mo.studio_by_slug(y) for y in C.str_list(data.get("studios"), 12, 60)) if x is not None and x != s and x["status"] == "live"]
    if not others:
        return C.fail("Choose at least one other studio.")
    if C.rate_limited("neighbour", 5, 86400):
        return C.fail("That's a lot of new passes in a day. Please try again tomorrow.")
    n = app_tables.neighbours.add_row(name=name, price=price, credits=credits, days=int(C.num(data.get("days"), 90, 7, 365)), keep=int(C.num(data.get("keep"), 10, 0, 50)),
                                      created_by=s, settled={}, status="open", created=C.now(), is_demo=False)
    app_tables.neighbour_members.add_row(neighbour=n, studio=s, status="agreed", by=me, at=C.now(), created=C.now(), is_demo=False)
    for x in others:
        app_tables.neighbour_members.add_row(neighbour=n, studio=x, status="invited", by=None, at=None, created=C.now(), is_demo=False)
        _tell_owner(x, "%s invites you to share a pass" % s["name"], "%s: %d classes for %s, taken at each studio that agrees. Read the split, then say yes or no." % (
            name, credits, Mo.money(price)))
    return C.ok(id=n.get_id())


@anvil.server.callable(require_user=True)
def neighbour_answer(group_id, slug, answer):
    """answer: "yes" (agree, or come back), "no", "leave". Only this studio's owner."""
    me = C.require_user()
    s = Manage._studio_for(slug, me)
    if not _owner(s, me):
        return C.fail("Only the studio's owner can decide this.")
    n = C.row_by_id(app_tables.neighbours, group_id) if ready() else None
    m = app_tables.neighbour_members.get(neighbour=n, studio=s) if n is not None else None
    if n is None or m is None:
        return C.fail("Your studio isn't invited to this pass.")
    if answer not in ("yes", "no", "leave") or (answer == "leave" and m["status"] != "agreed") or (answer == "no" and m["status"] != "invited"):
        return C.fail("That isn't possible right now.")
    m.update(status={"yes": "agreed", "no": "no", "leave": "left"}[answer], by=me, at=C.now())
    for x in Mo.nb_members(n):
        if x["studio"] != s:
            _tell_owner(x["studio"], "%s %s %s" % (s["name"], {"yes": "takes", "no": "said no to", "leave": "left"}[answer], n["name"]),
                        "New bookings there have stopped. Classes booked before still count." if answer == "leave" else "")
    return C.ok(status=m["status"])


@tables.in_transaction
def _settle(n, s, month, other, on):
    o = next((x for x in _owed(ledger(n, month), month, {}) if {x["from"], x["to"]} == {s["slug"], other}), None)
    if o is None:
        return "There's nothing to settle between you for that month."
    k = "%s|%s|%s" % ((month,) + tuple(sorted((s["slug"], other))))
    done = dict(n["settled"] or {})
    if on:
        done[k] = {"cents": C.cents(o["amount"]), "from": o["from"], "at": C.iso(C.now())}
    else:
        done.pop(k, None)
    n["settled"] = done
    return None


@anvil.server.callable(require_user=True)
def neighbour_settled(group_id, slug, month, other, on=True):
    """Tick a month as paid between two studios. If a class changes afterwards, the page says the amount changed.
    Only the studio that is owed the money can tick it: the one who pays can't declare it done."""
    me = C.require_user()
    s = Manage._studio_for(slug, me)
    n = C.row_by_id(app_tables.neighbours, group_id) if ready() else None
    if n is None or not len(app_tables.neighbour_members.search(neighbour=n, studio=s)):
        return C.fail("Your studio isn't part of this pass.")
    month, other = C.text(month, 7), C.text(other, 60)
    if month >= _month(s, C.now()):
        return C.fail("Settle a month once it's over.")
    o = next((x for x in _owed(ledger(n, month), month, {}) if {x["from"], x["to"]} == {s["slug"], other}), None)
    if o is not None and o["to"] != s["slug"]:
        return C.fail("%s ticks this off when the money has arrived." % o["to_name"])
    err = _settle(n, s, month, other, bool(on))
    return C.fail(err) if err else C.ok()
