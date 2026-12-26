"""Video links for classes. A link is only ever given out here, to three kinds of people:
  - the studio's own team (any time)
  - someone with a mat in this class whose pass is PAID, from one hour before the start until half an hour after the end
Everybody else gets told when it opens or what is missing, never the link: it isn't in the public class data, the search,
the schedule pages or the calendar feed. Nothing is sent: the link opens in the app at that time.
"""
import datetime as dt
import re

import anvil.server
from anvil.tables import app_tables

from . import common as C
from . import Model as Mo

OPENS = dt.timedelta(hours=1)
STAYS = dt.timedelta(minutes=30)


def clean_link(value):
    """(link, error). Only plain https addresses; no spaces, no login hidden in the address."""
    v = C.text(value, 500)
    if not v:
        return "", None
    if not re.fullmatch(r"https://[A-Za-z0-9.-]+\.[A-Za-z]{2,}(:\d+)?(/[^\s<>\"'\\]*|\?[^\s<>\"'\\]*)?", v):
        return None, "Paste the full video link. It starts with https://"
    return v, None


@anvil.server.callable(require_user=True)
def online_link(class_id):
    """{state: "ready", url} | {state: "early", opens} | {state: "unpaid" | "closed" | "none"}"""
    me = C.require_user()
    c = C.row_by_id(app_tables.classes, class_id)
    link = Mo.flag(c, "online_link", "")
    if c is None or not link or c["status"] != "scheduled":
        return {"state": "none"}
    if Mo.is_staff(c["studio"], me):
        return {"state": "ready", "url": link, "staff": True}
    mine = [b for b in app_tables.bookings.search(klass=c, user=me) if b["status"] in ("booked", "checked_in")]
    if not mine:
        return {"state": "none"}
    if not any(Mo.paid_up(b["pass_used"]) for b in mine):
        return {"state": "unpaid"}
    start, now = C.aware(c["start"]), C.now()
    if now < start - OPENS:
        return {"state": "early", "opens": C.iso(start - OPENS)}
    if now > start + dt.timedelta(minutes=c["minutes"] or 60) + STAYS:
        return {"state": "closed"}
    return {"state": "ready", "url": link}
