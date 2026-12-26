"""Bring a studio over: clients, remaining passes and the schedule from a CSV file (Mindbody's exports or any spreadsheet).

Nothing is live before "yes": import_check() reads the file, says what every row would become and saves only a draft;
import_go() does it once (a transaction claims the draft, so two clicks can't import twice); import_undo() takes a whole
import back. The file itself is deleted as soon as the import is done or thrown away.

People in a file get no email, no message and no account. Their passes wait in import_people until
  - they sign in with that same address, PROVEN (Google, or a confirmed email), and add the pass to their wallet, or
  - the front desk hands the pass to their account, or uses a class from it at the desk.
A studio never learns from an import whether an address has an account here.

Column names are matched by what they usually say, in English and French, and can be changed on the check screen. No real
Mindbody file was available when this was built (Dec 2026).
"""
import csv
import datetime as dt
import io
import re
import unicodedata

import anvil
import anvil.server
import anvil.tables as tables
from anvil.tables import app_tables

from . import AdminAccess
from . import common as C
from . import DemoData
from . import Manage
from . import Model as Mo
from . import Weekly

MAX_BYTES = 1024 * 1024
MAX_ROWS = 2000
FIELDS = {
    "clients": [("name", "Full name", ["name", "client", "client name", "full name", "nom complet", "customer", "member", "student"]),
                ("first", "First name", ["first name", "first", "firstname", "prenom", "given name"]),
                ("last", "Last name", ["last name", "last", "lastname", "surname", "nom", "nom de famille", "family name"]),
                ("email", "Email", ["email", "e mail", "email address", "courriel", "adresse courriel", "mail"]),
                ("phone", "Phone", ["phone", "mobile phone", "cell phone", "mobile", "cell", "telephone", "home phone", "cellulaire", "phone number"]),
                ("pass", "Pass or membership", ["pricing option", "pass", "pass name", "service", "service name", "membership", "product", "item", "forfait",
                                                "abonnement", "pricing option name", "series", "carte"]),
                ("left", "Classes left", ["remaining", "sessions remaining", "visits remaining", "classes left", "remaining visits", "credits", "credits left",
                                          "restant", "cours restants", "seances restantes", "count remaining", "balance", "visits left"]),
                ("expires", "Valid until", ["expiration date", "expires", "expiry", "expiry date", "expiration", "exp date", "end date", "valid until",
                                            "date d expiration", "echeance", "valide jusqu au"])],
    "schedule": [("title", "Class name", ["class name", "class", "name", "title", "description", "session type", "cours", "nom du cours", "titre"]),
                 ("date", "Date", ["date", "class date", "day", "start date", "jour", "date du cours"]),
                 ("time", "Start time", ["start time", "time", "start", "heure", "heure de debut", "class time", "debut"]),
                 ("end", "End time", ["end time", "end", "heure de fin", "fin"]),
                 ("minutes", "Minutes", ["minutes", "duration", "length", "duree", "duration minutes"]),
                 ("teacher", "Teacher", ["teacher", "instructor", "staff", "professeur", "enseignant", "staff name", "teacher name", "instructor name"]),
                 ("room", "Room", ["room", "resource", "salle", "studio", "location", "space"]),
                 ("capacity", "Mats", ["capacity", "max capacity", "maximum capacity", "spots", "places", "capacite", "size", "class size"]),
                 ("style", "Style", ["style", "category", "program", "categorie", "type"])]}
NONE = "-"


def _plain(v):
    v = "".join(ch for ch in unicodedata.normalize("NFKD", str(v or "")) if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", " ", v.lower()).strip()


# ------------------------------------------------------------------------------------------------ reading the file

def read(raw):
    """bytes -> (header, rows, error). Handles Excel's encodings and , ; or tab between the cells."""
    if len(raw) > MAX_BYTES:
        return None, None, "This file is bigger than 1 MB. Split it into parts and bring them over one by one."
    if raw[:2] == b"PK" or raw[:4] == b"\xd0\xcf\x11\xe0":
        return None, None, "This is an Excel file. In Excel choose File, Save as, CSV UTF-8, and drop that file here."
    text = None
    for enc in (["utf-16"] if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else ["utf-8-sig", "cp1252", "latin-1"]):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if not text or "\x00" in text or not text.strip():
        return None, None, "We can't read this as a table. Save it as CSV and try again."
    lines = [x for x in text.splitlines() if x.strip()]
    if lines and lines[0].lower().startswith("sep=") and len(lines) > 1:
        text, lines = "\n".join(lines[1:]), lines[1:]
    sep = max((",", ";", "\t"), key=lambda d: sum(len(r) > 1 and len(r) or 0 for r in csv.reader(lines[:8], delimiter=d)))
    try:
        table = [[C.text(x, 200) for x in r] for r in csv.reader(io.StringIO(text, newline=""), delimiter=sep)]
    except csv.Error:
        return None, None, "We can't read this as a table. Save it as CSV and try again."
    table = [r for r in table if any(r)]
    if len(table) < 2:
        return None, None, "The file needs a first line with column names and at least one line below it."
    # exports often start with a title: the header is the line of the first ten where most names are known
    known = {w for f in FIELDS.values() for _, _, ws in f for w in ws}
    top = max(range(min(10, len(table) - 1)), key=lambda i: (sum(_plain(x) in known for x in table[i]), -i))
    header = [x or "Column %d" % (i + 1) for i, x in enumerate(table[top])][:60]
    rows = table[top + 1:]
    if len(rows) > MAX_ROWS:
        return None, None, "This file has %d lines. Bring over at most %d at a time." % (len(rows), MAX_ROWS)
    return header, rows, None


def guess(kind, header):
    """{field: column number} by what the columns are called: the exact name first, then one that starts with it."""
    names, out = [_plain(h) for h in header], {}
    for exact in (True, False):
        for field, _, words in FIELDS[kind]:
            if field in out:
                continue
            for w in words:
                hit = [i for i, n in enumerate(names) if i not in out.values() and (n == w if exact else (n.startswith(w + " ") or n.endswith(" " + w)))]
                if hit:
                    out[field] = hit[0]
                    break
    return out


DATE = re.compile(r"(\d{1,4})[./\- ](\d{1,2})[./\- ](\d{1,4})")
MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}
MONTHS.update({"janv": 1, "fevr": 2, "fev": 2, "mars": 3, "avr": 4, "avri": 4, "mai": 5, "juin": 6, "juil": 7, "aout": 8, "sept": 9})


def day_first(values):
    """True, False, or None when 03/04/2026 could be either and the file doesn't settle it."""
    first = second = False
    for v in values:
        m = DATE.match(v or "")
        if not m or len(m.group(1)) == 4:
            continue
        first |= int(m.group(1)) > 12
        second |= int(m.group(2)) > 12
    return True if first and not second else False if second and not first else None


def to_date(v, dayfirst):
    v = (v or "").strip()
    m = DATE.match(v)
    try:
        if m:
            a, b, c = m.groups()
            if len(a) == 4:
                return dt.date(int(a), int(b), int(c))
            y = int(c) + (2000 if len(c) == 2 else 0)
            return dt.date(y, int(b), int(a)) if dayfirst else dt.date(y, int(a), int(b))
        words = _plain(v).split()
        month = next((MONTHS.get(w[:4]) or MONTHS.get(w[:3]) for w in words if MONTHS.get(w[:4]) or MONTHS.get(w[:3])), None)
        nums = [int(w) for w in words if w.isdigit()]
        year = next((n for n in nums if n > 1900), None)
        day = next((n for n in nums if n <= 31), None)
        return dt.date(year, month, day) if year and month and day else None
    except ValueError:
        return None


def to_number(v):
    """'1 234,50' and '1,234.50' -> 1234.5; None if there is no number."""
    v = re.sub(r"[^\d,.\-]", "", v or "")
    if not re.search(r"\d", v):
        return None
    if "," in v and "." in v:
        v = v.replace(",", "") if v.rfind(".") > v.rfind(",") else v.replace(".", "").replace(",", ".")
    elif "," in v:
        v = v.replace(",", ".") if v.count(",") == 1 and len(v.split(",")[1]) != 3 else v.replace(",", "")
    try:
        return float(v)
    except ValueError:
        return None


def to_time(v):
    """'6:30 PM', '18:30', '18h30', '18 h' -> (18, 30)"""
    m = re.search(r"(\d{1,2})\s*(?:[:hH.]\s*(\d{2})?)?(?::\d{2})?\s*([aApP])?\.?\s*[mM]?", v or "")
    if not m or not m.group(1):
        return None
    h, mi, ap = int(m.group(1)), int(m.group(2) or 0), (m.group(3) or "").lower()
    if ap and not 1 <= h <= 12:
        return None
    h = h % 12 + (12 if ap == "p" else 0) if ap else h
    return (h, mi) if h < 24 and mi < 60 else None


# ------------------------------------------------------------------------------------------------ what each row would become

def _cell(row, cols, field):
    i = cols.get(field)
    return row[i] if isinstance(i, int) and 0 <= i < len(row) else ""


def _key(email, name, phone):
    return email or (_plain(name) + "|" + re.sub(r"\D", "", phone or "")[-7:])


def _clients(s, rows, cols, dayfirst):
    seen = {(_key(r["email"], r["name"], r["phone"]), _plain(r["pass_name"]), r["expires"] and C.aware(r["expires"]).date()) for r in _live_people(s)}
    known = {k[0] for k in seen}
    tz = Weekly.studio_tz(s)[0]
    good, issues = [], []
    today = C.now().astimezone(tz).date()
    for i, row in enumerate(rows):
        get = lambda f: _cell(row, cols, f)
        name = C.text(get("name") or (get("first") + " " + get("last")), 80)
        if "," in name and not get("first"):  # "Tremblay, Anne"
            name = " ".join(x.strip() for x in reversed(name.split(",", 1)))
        email = get("email").lower()
        line = i + 2
        if email and not re.fullmatch(r"[^@\s,;]+@[^@\s,;]+\.[a-z]{2,}", email):
            issues.append([line, name or email, "The email looks wrong, so it was left out", "warn"])
            email = ""
        if len(name) < 2 and not email:
            issues.append([line, "", "No name and no email: skipped", "skip"])
            continue
        pname, until, left, unlimited = C.text(get("pass"), 80), None, None, False
        lv = get("left")
        if re.search(r"unlim|illim|∞", _plain(lv) or lv):
            unlimited = True
        elif lv:
            n = to_number(lv)
            if n is None or n < 0 or n > 500 or n != int(n):
                issues.append([line, name or email, "\"%s\" isn't a number of classes: the pass was left out" % lv, "warn"])
                pname = ""
            else:
                left = int(n)
        elif pname:
            unlimited = bool(re.search(r"unlim|illim|membership|abonnement|monthly|mensuel", _plain(pname)))
            if not unlimited:
                issues.append([line, name or email, "The file doesn't say how many classes are left: the pass was left out", "warn"])
                pname = ""
        if left is not None and not pname:
            pname = "" if any(x[0] == line for x in issues) else "Classes brought over"
        if get("expires"):
            d = to_date(get("expires"), dayfirst)
            if d is None:
                issues.append([line, name or email, "\"%s\" isn't a date we understand: the pass was left out" % get("expires"), "warn"])
                pname = ""
            else:
                until = dt.datetime(d.year, d.month, d.day, 23, 59, tzinfo=tz).astimezone(dt.timezone.utc)
                if d < today and pname:
                    issues.append([line, name or email, "The pass ended on %s: only the person comes over" % d.isoformat(), "warn"])
                    pname = ""
        elif pname:
            issues.append([line, name or email, "No end date: the pass will be valid for a year", "warn"])
            until = C.now() + dt.timedelta(days=365)
        if left == 0 and pname:
            pname = ""
        k = _key(email, name, get("phone"))
        full = (k, _plain(pname), until and until.astimezone(dt.timezone.utc).date() if pname else None)
        if full in seen or (not pname and k in known):
            issues.append([line, name or email, "Here already: skipped", "skip"])
            continue
        seen.add(full)
        known.add(k)
        good.append({"line": line, "name": name, "email": email, "phone": C.text(get("phone"), 30), "pass": pname, "left": left if pname else None,
                     "unlimited": bool(unlimited and pname), "expires": C.iso(until) if pname else None})
    return good, issues


def _match(name, rows):
    """The row whose name is the same, or the only one it could mean ("Theo" for Theo Martin)."""
    n = _plain(name)
    if not n:
        return None
    if "," in name:
        n = _plain(" ".join(reversed(name.split(",", 1))))
    same = [r for r in rows if _plain(r["name"]) == n]
    part = [r for r in rows if set(n.split()) <= set(_plain(r["name"]).split())]
    return same[0] if same else part[0] if len(part) == 1 else None


def _schedule(s, rows, cols, dayfirst):
    tz = Weekly.studio_tz(s)[0]
    team = [t for t in app_tables.staff.search(studio=s, teaches=True) if t["active"] is not False]
    rooms = list(app_tables.rooms.search(studio=s))
    now = C.now()
    have = {(_plain(c["title"]), C.aware(c["start"])) for c in app_tables.classes.search(studio=s) if C.aware(c["start"]) > now}
    good, issues = [], []
    for i, row in enumerate(rows):
        get = lambda f: _cell(row, cols, f)
        line, title = i + 2, C.text(get("title"), 70)
        d = to_date(get("date"), dayfirst)
        at = to_time(get("time") or (get("date").split(" ", 1)[1] if " " in get("date") else ""))
        if len(title) < 3 or d is None or at is None:
            issues.append([line, title, "Needs a class name, a date and a start time: skipped", "skip"])
            continue
        start = dt.datetime(d.year, d.month, d.day, at[0], at[1], tzinfo=tz).astimezone(dt.timezone.utc)
        if start < now:
            issues.append([line, title, "In the past: skipped", "skip"])
            continue
        if start > now + dt.timedelta(days=400):
            issues.append([line, title, "More than a year away: skipped", "skip"])
            continue
        if (_plain(title), start) in have:
            issues.append([line, title, "This class is on your schedule already: skipped", "skip"])
            continue
        t = _match(get("teacher"), team)
        if t is None:
            issues.append([line, title, ("\"%s\" isn't on your team" % get("teacher") if get("teacher") else "No teacher given") + ": you are down as teacher for now", "warn"])
            t = next((x for x in team if x["role"] == "owner"), team[0] if team else None)
        if t is None or not rooms:
            issues.append([line, title, "Your studio needs a teacher and a room first: skipped", "skip"])
            continue
        r = _match(get("room"), rooms) or rooms[0]
        mins, end = to_number(get("minutes")), to_time(get("end"))
        if mins is None and end:
            mins = (end[0] * 60 + end[1] - at[0] * 60 - at[1]) % 1440
        mats = (r["rows"] or 0) * (r["cols"] or 0) - len(r["blocked"] or [])
        cap = to_number(get("capacity"))
        if cap and cap > mats:
            issues.append([line, title, "%s has %d mats, so it's %d instead of %d" % (r["name"], mats, mats, cap), "warn"])
        style = next((x for x in Mo.STYLES if _plain(x) in _plain(get("style") + " " + title).split()), None)
        have.add((_plain(title), start))
        good.append({"line": line, "title": title, "start": C.iso(start), "teacher": t.get_id(), "teacher_name": t["name"] or "", "room": r.get_id(), "room_name": r["name"],
                     "minutes": int(min(300, max(15, mins or 60))), "capacity": int(min(mats, max(1, cap or mats))), "style": style or (t["styles"] or ["Hatha"])[0]})
    return good, issues


# ------------------------------------------------------------------------------------------------ check, yes, undo

def ready():
    return Mo.table("imports") is not None and Mo.table("import_people") is not None and Mo.has_col("classes", "import_row")


def _live_people(s):
    return [r for r in app_tables.import_people.search(studio=s) if r["import_row"] is not None and r["import_row"]["status"] == "live"]


def _work_out(imp):
    """The draft's file and choices -> (header, good rows, issues, dayfirst, ambiguous)."""
    o = imp["options"]
    header, rows, err = read(imp["file"].get_bytes())
    if err or rows is None or header is None:
        return None, [], [], True, False
    cols = {k: v for k, v in o["cols"].items() if isinstance(v, int) and 0 <= v < len(header)}
    f = "expires" if imp["kind"] == "clients" else "date"
    found = day_first([_cell(r, cols, f) for r in rows])
    seen = [DATE.match(_cell(r, cols, f)) for r in rows]
    unsure = found is None and any(m is not None and len(m.group(1)) != 4 for m in seen)
    dayfirst = found if found is not None else o["dayfirst"] if o.get("dayfirst") is not None else True
    good, issues = (_clients if imp["kind"] == "clients" else _schedule)(imp["studio"], rows, cols, dayfirst)
    return header, good, issues, dayfirst, unsure


def _check_dict(imp):
    header, good, issues, dayfirst, unsure = _work_out(imp)
    cols = imp["options"]["cols"]
    sample = next((g for g in good if g.get("expires") or g.get("start")), None)
    return {"id": imp.get_id(), "kind": imp["kind"], "file": imp["file_name"], "columns": header, "cols": cols,
            "fields": [[f, label] for f, label, _ in FIELDS[imp["kind"]]], "good": len(good), "passes": len([g for g in good if g.get("pass")]),
            "skipped": len([x for x in issues if x[3] == "skip"]), "rows": good[:12], "issues": issues[:200], "more_issues": max(0, len(issues) - 200),
            "dayfirst": dayfirst, "unsure": unsure, "sample": (sample.get("expires") or sample.get("start")) if sample else ""}


def _draft(import_id, me):
    imp = C.row_by_id(app_tables.imports, import_id) if ready() else None
    if imp is None:
        return None
    Manage._studio_for(imp["studio"]["slug"], me)
    return imp


@anvil.server.callable(require_user=True)
def import_state(slug):
    me = C.require_user()
    s = Manage._studio_for(slug, me)
    if not ready():
        return {"on": False, "imports": [], "people": []}
    old = C.now() - dt.timedelta(days=2)
    for r in app_tables.imports.search(studio=s, status="draft"):
        if C.aware(r["created"]) < old:  # a check nobody finished: its file goes
            r.delete()
    for r in app_tables.imports.search(studio=s, status="working"):
        if C.aware(r["created"]) < C.now() - dt.timedelta(minutes=30):  # the connection broke halfway: half an import is worse than none
            _take_back(r)
            r.delete()
    rows = sorted([r for r in app_tables.imports.search(studio=s) if r["status"] in ("live", "undone")], key=lambda r: C.aware(r["created"]), reverse=True)
    return {"on": True, "imports": [{"id": r.get_id(), "kind": r["kind"], "file": r["file_name"], "status": r["status"], "counts": r["counts"] or {}, "at": C.iso(r["done"])}
                                    for r in rows[:30]]}


@anvil.server.callable(require_user=True)
def import_check(slug, kind, file, consent):
    """Read a file and say what it would do. Nothing in the studio changes."""
    me = C.require_user()
    s = Manage._studio_for(slug, me)
    if not ready():
        return C.fail("Bringing files over opens very soon.")
    if kind not in FIELDS or not isinstance(file, anvil.Media):
        return C.fail("Choose a CSV file.")
    if consent is not True:
        return C.fail("Please confirm that your studio may use these people's details.")
    if C.rate_limited("import", 20, 3600):
        return C.fail("That's a lot of files in an hour. Please try again later.")
    if (file.length or 0) > MAX_BYTES:
        return C.fail("This file is bigger than 1 MB. Split it into parts and bring them over one by one.")
    raw = file.get_bytes()
    header, rows, err = read(raw)
    if err:
        return C.fail(err)
    cols = guess(kind, header)
    need = [["title", "date"]] if kind == "schedule" else [["email"], ["name"], ["first"]]
    imp = app_tables.imports.add_row(studio=s, user=me, kind=kind, file_name=C.text(file.name, 80) or "file.csv", file=anvil.BlobMedia("text/csv", raw, name="import.csv"),
                                     options={"cols": cols, "dayfirst": None}, status="draft", counts={}, created=C.now(), done=None, is_demo=False)
    return C.ok(check=_check_dict(imp), found=any(all(f in cols for f in fs) for fs in need))


@anvil.server.callable(require_user=True)
def import_change(import_id, cols=None, dayfirst=None):
    """On the check screen: other columns, or "these dates start with the day"."""
    me = C.require_user()
    imp = _draft(import_id, me)
    if imp is None or imp["status"] != "draft":
        return C.fail("This check is over. Choose the file again.")
    o = dict(imp["options"])
    if isinstance(cols, dict):
        names = {f for f, _, _ in FIELDS[imp["kind"]]}
        o["cols"] = {k: int(v) for k, v in cols.items() if k in names and isinstance(v, (int, float)) and v >= 0}
    if dayfirst is not None:
        o["dayfirst"] = bool(dayfirst)
    imp["options"] = o
    return C.ok(check=_check_dict(imp))


@tables.in_transaction
def _claim(imp, was, to):
    if imp["status"] != was:
        return False
    imp["status"] = to
    return True


@anvil.server.callable(require_user=True)
def import_go(import_id):
    """The "yes". The rows are worked out again from the file, exactly as the check screen did."""
    me = C.require_user()
    imp = _draft(import_id, me)
    if imp is None or imp["status"] != "draft":
        return C.fail("This file was brought over already." if imp is not None and imp["status"] in ("live", "working") else "This check is over. Choose the file again.")
    _, good, _, _, _ = _work_out(imp)
    if not good:
        return C.fail("There's nothing to bring over in this file.")
    if not _claim(imp, "draft", "working"):
        return C.fail("This file is being brought over already.")
    s = imp["studio"]
    try:
        if imp["kind"] == "clients":
            DemoData._bulk(app_tables.import_people, [dict(
                studio=s, import_row=imp, name=g["name"], email=g["email"], phone=g["phone"], pass_name=g["pass"], credits=g["left"], unlimited=g["unlimited"],
                expires=C.parse_iso(g["expires"]), user=None, pass_row=None, claimed=None, is_demo=False) for g in good])
        else:
            staff, rooms = C.by_id(app_tables.staff.search(studio=s)), C.by_id(app_tables.rooms.search(studio=s))
            DemoData._bulk(app_tables.classes, [dict(
                studio=s, series="i" + re.sub(r"\D+", "-", imp.get_id()).strip("-") + "-" + C.slugify(g["title"]), title=g["title"], style=g["style"], level="all", intensity=2, heated=False, tags=[],
                about="", teacher=staff[g["teacher"]], orig_teacher=staff[g["teacher"]], room=rooms[g["room"]], start=C.parse_iso(g["start"]), minutes=g["minutes"],
                capacity=g["capacity"], booked=0, waiting=0, kind="class", price=0, status="scheduled", cancel_note="", is_demo=False, import_row=imp) for g in good])
    except Exception as e:  # half an import is worse than none: take back what was added, and say so
        print("import failed: %r" % (e,))
        _take_back(imp)
        imp["status"] = "draft"
        return C.fail("Something went wrong while saving, so nothing was brought over. Please try again.")
    counts = {"rows": len(good), "passes": len([g for g in good if g.get("pass")])}
    imp.update(status="live", counts=counts, done=C.now(), file=None)
    return C.ok(counts=counts, kind=imp["kind"])


@tables.in_transaction
def _drop_class(c):
    if len(app_tables.bookings.search(klass=c)):
        return False
    for x in app_tables.subs.search(klass=c):
        x.delete()
    c.delete()
    return True


@tables.in_transaction
def _drop_person(r):
    p = r["pass_row"]
    if p is not None and len(app_tables.bookings.search(pass_used=p)):
        return False
    r.delete()
    if p is not None:
        p.delete()
    return True


def _take_back(imp):
    kept = 0
    for c in list(app_tables.classes.search(import_row=imp)):
        kept += not _drop_class(c)
    for r in list(app_tables.import_people.search(import_row=imp)):
        kept += not _drop_person(r)
    return kept


@anvil.server.callable(require_user=True)
def import_undo(import_id):
    """Take a whole import back. Only what someone has already used stays: a class with bookings, a pass with bookings."""
    me = C.require_user()
    imp = _draft(import_id, me)
    if imp is None:
        return C.fail("That import doesn't exist.")
    if imp["status"] == "draft":
        imp.delete()
        return C.ok(kept=0)
    if imp["status"] != "live":
        return C.fail("This import was taken back already.")
    kept = _take_back(imp)
    if kept:
        imp["counts"] = dict(imp["counts"] or {}, kept=kept)
    else:
        imp["status"] = "undone"
    return C.ok(kept=kept)


# ------------------------------------------------------------------------------------------------ the people who came over

def _left(r):
    return "Unlimited" if r["unlimited"] else "%d left" % (r["credits"] or 0) if r["pass_name"] else ""


def count(s):
    return len([r for r in _live_people(s) if r["claimed"] is None]) if ready() else 0


@anvil.server.callable(require_user=True)
def brought_people(slug, find=""):
    """People from files who have no account here yet (or didn't pick up their pass)."""
    me = C.require_user()
    s = Manage._studio_for(slug, me)
    if not ready():
        return {"people": [], "total": 0}
    rows, f = [r for r in _live_people(s) if r["claimed"] is None], _plain(find)
    rows = [r for r in rows if not f or f in _plain(r["name"] + " " + r["email"])]
    rows.sort(key=lambda r: _plain(r["name"]))
    return {"total": len(rows), "people": [{"id": r.get_id(), "name": r["name"] or r["email"], "email": r["email"] or "", "phone": r["phone"] or "", "pass": r["pass_name"] or "",
                                            "left": _left(r), "expires": C.iso(r["expires"])} for r in rows[:200]]}


@tables.in_transaction
def _hand_over(r, user):
    """The waiting pass goes into a wallet, once."""
    if r["claimed"] is not None:
        return None
    p = None
    if r["pass_name"] and r["expires"] is not None and C.aware(r["expires"]) > C.now() and (r["unlimited"] or r["credits"]):
        p = app_tables.passes.add_row(user=user, studio=r["studio"], product=None, name=r["pass_name"], kind="unlimited" if r["unlimited"] else "pack",
                                      credits_total=None if r["unlimited"] else r["credits"], credits_left=None if r["unlimited"] else r["credits"], starts=C.now(),
                                      expires=r["expires"], paused_until=None, paid=True, pay_method="brought over", price=0, source="import", created=C.now(), is_demo=False)
    r.update(claimed=C.now(), user=user, pass_row=p)
    return p


def _mine(me):
    if not ready() or not me["email"] or not AdminAccess.verified(me):
        return []
    return [r for r in app_tables.import_people.search(email=me["email"].strip().lower(), claimed=None)
            if r["import_row"] is not None and r["import_row"]["status"] == "live" and r["pass_name"] and r["expires"] is not None and C.aware(r["expires"]) > C.now()]


def waiting_for(me):
    """My practice: passes a studio brought over for my own, proven address."""
    return [{"id": r.get_id(), "studio": r["studio"]["name"], "accent": r["studio"]["accent"] or "sage", "pass": r["pass_name"], "left": _left(r), "expires": C.iso(r["expires"])}
            for r in _mine(me)]


@anvil.server.callable(require_user=True)
def brought_claim(person_id):
    me = C.require_user()
    r = next((x for x in _mine(me) if x.get_id() == person_id), None)
    if r is None:
        return C.fail("That pass isn't waiting for you. Ask your studio's front desk.")
    p = _hand_over(r, me)
    return C.ok(pass_=Mo.pass_dict(p)) if p is not None else C.fail("That pass was picked up already.")


@anvil.server.callable(require_user=True)
def brought_desk(person_id, action, email=""):
    """At the desk: "use" one class from a waiting pass, or "give" the pass to the account of the person standing there."""
    me = C.require_user()
    r = C.row_by_id(app_tables.import_people, person_id) if ready() else None
    if r is None:
        return C.fail("That person isn't in your list any more.")
    s = Manage._studio_for(r["studio"]["slug"], me)
    if action == "use":
        left, err = _use(r)
        return C.fail(err) if err else C.ok(left=left)
    email = C.text(email, 200).lower()
    u = app_tables.users.get(email=email) if "@" in email else None
    if u is None or u["enabled"] is False:
        return C.fail("There's no account with that email. Ask them to sign up on their phone, then try again.")
    if C.rate_limited("brought", 60, 3600):
        return C.fail("That's a lot in an hour. Please try again later.")
    if r["claimed"] is not None:
        return C.fail("That pass was picked up already.")
    p = _hand_over(r, u)
    C.notify(u, s, "pass", "%s put a pass in your wallet" % s["name"], "%s, brought over from their old system." % (r["pass_name"] or "Your details"), "#practice/wallet")
    return C.ok(given=p is not None)


@tables.in_transaction
def _use(r):
    if r["claimed"] is not None or not r["pass_name"]:
        return None, "This pass isn't waiting here any more."
    if r["expires"] is not None and C.aware(r["expires"]) < C.now():
        return None, "This pass has ended."
    if r["unlimited"]:
        return "Unlimited", None
    if not r["credits"]:
        return None, "There are no classes left on this pass."
    r["credits"] = r["credits"] - 1
    return "%d left" % r["credits"], None
