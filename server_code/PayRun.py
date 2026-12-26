"""Teacher pay run: what each teacher earned in a period, to the cent, closed once and exported for payroll.

pay = fixed amount per class + so much per student above N + hourly rate x length (Manage.pay_cents, in whole cents).
Closing a run freezes its lines: changing a rate or an attendance later doesn't change a closed run. A class is never in
two runs: one that was already paid is left out of the next, and a class changed after closing simply stays as it was.
Teachers see only their own lines, and only the numbers (my_pay_runs filters on the server).
Free for every studio, like the pay statement always was.
"""
import csv
import datetime as dt
import io

import anvil.server
import anvil.tables as tables
import anvil.tables.query as q
from anvil.tables import app_tables

from . import common as C
from . import Manage
from . import Model as Mo
from . import Weekly


def _period(s, first, last):
    """Two dates in the studio's own time zone (the last day included) -> (start, end) or an error."""
    try:
        a, b = dt.date.fromisoformat(str(first)[:10]), dt.date.fromisoformat(str(last)[:10])
    except ValueError:
        return None, None, "Choose the first and the last day."
    if b < a or (b - a).days > 92:
        return None, None, "Choose up to three months, with the last day after the first."
    tz = Weekly.studio_tz(s)[0]
    edge = lambda d: dt.datetime(d.year, d.month, d.day, tzinfo=tz).astimezone(dt.timezone.utc)
    return edge(a), edge(b + dt.timedelta(days=1)), None


def _runs(s):
    t = Mo.table("pay_runs")
    return [r for r in t.search(studio=s) if r["status"] == "closed"] if t is not None else []


def _lines(s, start, end):
    """One line per class that has ended, with nobody's class counted twice."""
    done = {x["id"] for r in _runs(s) for x in (r["lines"] or [])}
    now, out, already = C.now(), [], 0
    for c in app_tables.classes.search(studio=s, start=q.between(start, end), status="scheduled"):
        t = c["teacher"]
        if t is None or C.aware(c["start"]) + dt.timedelta(minutes=c["minutes"] or 60) > now:
            continue
        if c.get_id() in done:
            already += 1
            continue
        n = Manage.attended(c)
        o = c["orig_teacher"]
        out.append({"id": c.get_id(), "teacher": t.get_id(), "name": t["name"] or "", "title": c["title"], "start": C.iso(C.aware(c["start"])),
                    "minutes": int(c["minutes"] or 60), "heads": n, "cents": Manage.pay_cents(t, n, c["minutes"]),
                    "sub_for": (o["name"] or "") if o is not None and o != t else ""})
    out.sort(key=lambda x: (x["name"], x["start"]))
    return out, already


def _people(lines):
    out = {}
    for x in lines:
        d = out.setdefault(x["teacher"], {"id": x["teacher"], "name": x["name"], "classes": 0, "heads": 0, "minutes": 0, "cents": 0})
        d["classes"] += 1
        d["heads"] += x["heads"]
        d["minutes"] += x["minutes"]
        d["cents"] += x["cents"]
    return [dict(d, hours=round(d["minutes"] / 60.0, 2), pay=C.dollars(d["cents"])) for d in sorted(out.values(), key=lambda d: d["name"])]


def _run_dict(r):
    return {"id": r.get_id(), "label": r["label"], "total": C.dollars(r["cents"]), "created": C.iso(r["created"]), "by": r["by_name"] or "",
            "people": _people(r["lines"] or [])}


@anvil.server.callable(require_user=True)
def pay_preview(slug, first, last):
    """Nothing is saved: the totals as they stand, and the runs closed before."""
    me = C.require_user()
    s = Manage._studio_for(slug, me)
    start, end, err = _period(s, first, last)
    if err:
        return C.fail(err)
    lines, already = _lines(s, start, end)
    runs = sorted(_runs(s), key=lambda r: C.aware(r["created"]), reverse=True)
    no_rate = sorted({x["name"] for x in lines if x["cents"] == 0})
    return C.ok(people=_people(lines), total=C.dollars(sum(x["cents"] for x in lines)), classes=len(lines), already=already, no_rate=no_rate,
                running=end > C.now(), runs=[_run_dict(r) for r in runs[:24]], can_close=Mo.table("pay_runs") is not None)


@tables.in_transaction
def _close(s, me, start, end, label):
    lines, _ = _lines(s, start, end)
    if not lines:
        return None
    return Mo.table("pay_runs").add_row(studio=s, start=start, end=end, label=label, lines=lines, cents=sum(x["cents"] for x in lines),
                                        status="closed", by_name=C.name_of(me), created=C.now(), is_demo=False)


@anvil.server.callable(require_user=True)
def pay_close(slug, first, last):
    me = C.require_user()
    s = Manage._studio_for(slug, me)
    start, end, err = _period(s, first, last)
    if err:
        return C.fail(err)
    if Mo.table("pay_runs") is None:
        return C.fail("Pay runs can't be saved yet. The export works already.")
    r = _close(s, me, start, end, "%s to %s" % (str(first)[:10], str(last)[:10]))
    if r is None:
        return C.fail("There's nothing left to pay in these days.")
    told = {x["teacher"] for x in r["lines"]}
    for t in app_tables.staff.search(studio=s):
        if t.get_id() in told and t["user"] is not None:
            C.notify(t["user"], s, "pay", "Your pay from %s is ready to check" % s["name"], "For %s. Open Teach, then Pay." % r["label"], "#teach/pay")
    return C.ok(run=_run_dict(r))


@anvil.server.callable(require_user=True)
def pay_reopen(run_id):
    """Undo a closed run: its classes count again in the next one."""
    me = C.require_user()
    t = Mo.table("pay_runs")
    r = C.row_by_id(t, run_id) if t is not None else None
    if r is None:
        return C.fail("That pay run doesn't exist.")
    Manage._studio_for(r["studio"]["slug"], me)
    r["status"] = "undone"
    return C.ok()


def safe(v):
    """A cell that a spreadsheet can't mistake for a formula."""
    v = "" if v is None else v
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def _csv(s, lines, name):
    buf = io.StringIO()
    w = csv.writer(buf)
    tz = Weekly.studio_tz(s)[0]
    w.writerow(["teacher", "email", "date", "time", "class", "minutes", "students", "covered_for", "pay"])
    emails = {t.get_id(): t["email"] or "" for t in app_tables.staff.search(studio=s)}
    for x in lines:
        at = (C.parse_iso(x["start"]) or C.now()).astimezone(tz)
        w.writerow([safe(x["name"]), safe(emails.get(x["teacher"], "")), at.strftime("%Y-%m-%d"), at.strftime("%H:%M"), safe(x["title"]), x["minutes"], x["heads"],
                    safe(x["sub_for"]), "%d.%02d" % divmod(x["cents"], 100)])
    for d in _people(lines):
        w.writerow([safe(d["name"]), safe(emails.get(d["id"], "")), "", "", "TOTAL", d["minutes"], d["heads"], "", "%d.%02d" % divmod(d["cents"], 100)])
    return C.ok(filename=name, csv=buf.getvalue())


@anvil.server.callable(require_user=True)
def pay_csv(slug, first, last, run_id=None):
    """The lines and a total per teacher, for the payroll program. A closed run exports exactly what was closed."""
    me = C.require_user()
    s = Manage._studio_for(slug, me)
    if run_id:
        r = C.row_by_id(Mo.table("pay_runs"), run_id) if Mo.table("pay_runs") is not None else None
        if r is None or r["studio"] != s:
            return C.fail("That pay run isn't at this studio.")
        return _csv(s, r["lines"] or [], "%s-pay-%s.csv" % (s["slug"], r["label"].replace(" ", "-")))
    start, end, err = _period(s, first, last)
    if err:
        return C.fail(err)
    return _csv(s, _lines(s, start, end)[0], "%s-pay-%s-to-%s.csv" % (s["slug"], str(first)[:10], str(last)[:10]))


@anvil.server.callable(require_user=True)
def my_pay_runs():
    """A teacher's own part of every closed run, at every studio they teach for. Never anybody else's line or total."""
    me = C.require_user()
    out = []
    for st in app_tables.staff.search(user=me):
        if st["studio"] is None:
            continue
        for r in _runs(st["studio"]):
            mine = [x for x in (r["lines"] or []) if x["teacher"] == st.get_id()]
            if mine:
                out.append({"studio": st["studio"]["name"], "label": r["label"], "created": C.iso(r["created"]), "classes": len(mine),
                            "heads": sum(x["heads"] for x in mine), "total": C.dollars(sum(x["cents"] for x in mine)),
                            "lines": [{"title": x["title"], "start": x["start"], "heads": x["heads"], "minutes": x["minutes"], "pay": C.dollars(x["cents"]),
                                       "sub_for": x["sub_for"]} for x in mine]})
    out.sort(key=lambda r: r["created"], reverse=True)
    return out[:24]
