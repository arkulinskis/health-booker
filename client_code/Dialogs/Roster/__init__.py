from anvil import *
from anvil.js import window

from ._anvil_designer import RosterTemplate
from ... import hb, state


class Roster(RosterTemplate):
    """The class list (Teach and Manage): check in, no-show, forgive a late cancel, mark a pass paid, add a walk-in.
    .changed tells the page to reload after the dialog closes. Server: roster, set_attendance, forgive, mark_paid,
    add_walkin."""

    def __init__(self, class_id=None, **properties):
        super().__init__(**properties)
        self.class_id = class_id
        self.changed = False
        state.set_control_attr(self.walkin_name, "aria-label", "Walk-in name")
        state.set_control_attr(self.walkin_email, "aria-label", "Walk-in account email")
        self.load()

    def load(self):
        d = state.call("roster", self.class_id)
        if not d:
            return
        c: dict = d["class"]
        people = [p for p in d["people"] if p["status"] != "waitlist"]
        waiting = [p for p in d["people"] if p["status"] == "waitlist"]
        n_in = len([p for p in people if p["status"] == "checked_in"])
        started = hb.ms(c["start"]) < hb.now_ms()
        hb.text(self.dom_nodes["title"], c["title"])
        hb.text(self.dom_nodes["summary"], "%s · %s · %d checked in of %s booked · %s mats" % (
            hb.when(c["start"]), (c.get("teacher") or {}).get("name") or "", n_in, c.get("booked"), c.get("capacity")))
        mgr = bool(d.get("can_manage"))
        self.people_panel.items = [{"p": p, "mgr": mgr, "started": started, "host": self} for p in people]
        self.nobody.visible = not people
        self.wait_part.visible = bool(waiting)
        self.wait_panel.items = [{"title": p["name"], "sub": "Joined " + hb.ago(p.get("wl_at")) + ((". A mat is held for them until " + hb.time(p["offer_until"])) if p.get("offer_until") else ""), "who": str(i + 1)}
                                 for i, p in enumerate(waiting)]
        self.walkin.visible = mgr
        self._draw_map(d.get("room"), people)

    def _draw_map(self, room, people):
        """The room with first names on the mats, as the teacher sees it (row A nearest, their left is the students' right)."""
        here = {p["spot"]: p for p in people if p.get("spot") and p["status"] in ("booked", "checked_in", "no_show")}
        self.map_part.visible = bool(room and here)
        if not room or not here:
            return
        box = self.dom_nodes["map"]
        box.textContent = ""
        rows, cols = int(room.get("rows") or 1), int(room.get("cols") or 1)
        box.style.setProperty("--cols", str(cols))
        blocked = room.get("blocked") or []
        for r in range(rows - 1, -1, -1):
            for k in range(cols, 0, -1):
                spot = "%s%d" % (chr(65 + r), k)
                p = here.get(spot)
                node = hb.loose(window.document.createElement("button" if p else "span"))
                node.className = "rm-mat" + (" gap" if spot in blocked else "") + (" on" if p else "")
                if p:
                    inside = p["status"] == "checked_in"
                    node.type = "button"
                    node.className += " in" if inside else ""
                    parts = p["name"].split(" ")
                    twin = len([x for x in here.values() if x["name"].split(" ")[0] == parts[0]]) > 1
                    name = parts[0] + (" %s." % parts[-1][:1] if twin and len(parts) > 1 else "")
                    more = ["first visit"] if p.get("first_visit") else []
                    more += ["health note"] if p.get("health") else []
                    more += ["no-show"] if p["status"] == "no_show" else []
                    hb.text(node, name)
                    if more:
                        small = hb.loose(window.document.createElement("small"))
                        small.textContent = ", ".join(more)
                        node.appendChild(small)
                    node.setAttribute("aria-pressed", "true" if inside else "false")
                    node.setAttribute("aria-label", "%s, mat %s%s, %s" % (p["name"], spot, "".join(", " + m for m in more), "checked in" if inside else "not here yet"))
                    node.addEventListener("click", self._tapper(p["id"], "booked" if inside else "checked_in"))
                elif spot not in blocked:
                    node.textContent = spot
                box.appendChild(node)
        free = len([p for p in people if not p.get("spot") and p["status"] in ("booked", "checked_in")])
        hb.text(self.dom_nodes["map_note"], "%s without a chosen mat." % hb.plural(free, "person", "people") if free else "")

    def _tapper(self, booking_id, status):
        def tap(event):
            self.attend(booking_id, status)
        return tap

    def attend(self, booking_id, status):
        self.changed = True
        if state.call("set_attendance", booking_id, status) is not None:
            self.load()

    def forgive(self, booking_id):
        why = hb.reason("Forgive it?", "The class credit goes back, and an open fee goes away. Your team sees the reason.", "Forgive", "e.g. Ill, called the desk")
        if not why:
            return
        self.changed = True
        if state.call("forgive", booking_id, why):
            state.toast("Forgiven: their credit is back.", "ok")
            self.load()

    def paid(self, pass_id):
        self.changed = True
        if hb.mark_paid(pass_id):
            self.load()

    @handle("walkin_button", "click")
    def walkin_button_click(self, **event_args):
        self.changed = True
        if state.call("add_walkin", self.class_id, self.walkin_name.text or "", self.walkin_email.text or ""):
            state.toast("Added and checked in.", "ok")
            self.walkin_name.text = self.walkin_email.text = ""
            self.load()

    @handle("close_button", "click")
    def close_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=self.changed)
