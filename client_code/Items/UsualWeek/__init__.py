from anvil import *

from ._anvil_designer import UsualWeekTemplate
from ... import hb


class UsualWeek(UsualWeekTemplate):
    """One week in "Book my usual". item = {w: week from usual_preview, on, host, result?}; host.toggle(id, on)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        w: dict = self.item["w"]
        st = w["state"]
        can = st in ("open", "full")
        self.tick.text = "%s · %s" % (hb.date(w["start"]), hb.time(w["start"]))
        self.tick.enabled = can
        self.tick.checked = bool(self.item.get("on")) or st in ("mine", "waiting")
        n = w.get("left") or 0
        words = {"open": ("Mat %s" % w["spot"]) if w.get("spot") else "Any mat, %d free" % n,
                 "full": "Full: joins the waitlist (%d waiting)" % (w.get("waiting") or 0),
                 "mine": "Booked already" + (", mat %s" % w["spot"] if w.get("spot") else ""), "waiting": "On the waitlist already",
                 "none": "No class this week", "later": "Not on the schedule yet", "cancelled": "Cancelled by the studio", "nopass": "No pass left for this week"}
        hb.text(self.dom_nodes["state"], words.get(st, ""))
        self.row.classes["off"] = not can

    @handle("tick", "change")
    def tick_change(self, **event_args):
        self.item["host"].toggle(self.item["w"]["id"], self.tick.checked)
