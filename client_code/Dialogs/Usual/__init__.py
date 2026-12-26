import anvil.server
from anvil import *

from ._anvil_designer import UsualTemplate
from ... import hb, state


class Usual(UsualTemplate):
    """Book my usual: the same weekly class, the same mat, for the weeks you tick. data = usual_preview(class_id, spot).
    Weeks with a free mat are ticked to start with; full weeks are your choice. Closes with True when something was booked."""

    def __init__(self, data=None, class_id="", **properties):
        super().__init__(**properties)
        self.d: dict = data or {}
        self.class_id = class_id
        self.ticked = set()
        self.changed = False
        self.draw(True)

    def draw(self, fresh=False):
        d = self.d
        s = d["studio"]
        hb.set_acc(self.box, s.get("accent"))
        weeks = d["weeks"]
        if fresh:
            self.ticked = set(w["id"] for w in weeks if w["state"] == "open")
        dn = self.dom_nodes
        hb.text(dn["lead"], "%s at %s%s." % (d["title"], s["name"], (", on mat %s whenever it's free" % d["spot"]) if d.get("spot") else ""))
        self.weeks_panel.items = [{"w": w, "on": w["id"] in self.ticked, "host": self} for w in weeks]
        hb.text(dn["note"], "Each week stays its own booking: cancel any one for free up to %s hours before. It uses one class credit "
                "a week, or none with a membership." % d.get("cancel_hours"))
        self.pass_note.visible = any(w["state"] == "nopass" for w in weeks)
        self._button()

    def _button(self):
        n = len(self.ticked)
        self.book_button.text = "Book %s" % hb.plural(n, "week") if n else "Tick a week"
        self.book_button.enabled = bool(n)

    def toggle(self, class_id, on):
        if on:
            self.ticked.add(class_id)
        else:
            self.ticked.discard(class_id)
        self._button()

    @handle("pass_button", "click")
    def pass_button_click(self, **event_args):
        if hb.shop(self.d["studio"], self.d.get("products") or [], cards=self.d.get("cards")):
            d = state.call("usual_preview", self.class_id, self.d.get("spot"))
            if d:
                self.d = d
                self.draw(True)

    @handle("book_button", "click")
    def book_button_click(self, **event_args):
        ids = [w["id"] for w in self.d["weeks"] if w["id"] in self.ticked]
        self.book_button.enabled = False
        try:
            r = anvil.server.call("usual_book", ids, self.d.get("spot"))
            if r.get("need") == "waiver" and hb.waiver(self.d["studio"], r.get("waiver_text") or ""):
                r = anvil.server.call("usual_book", ids, self.d.get("spot"))
        finally:
            self.book_button.enabled = True
        if not r.get("ok"):
            if r.get("need") != "waiver":
                state.toast(r.get("error") or "That didn't work.", "error")
            return
        bad = [x for x in r["results"] if x.get("error")]
        got = [hb.plural(r["booked"], "week") + " booked"] if r["booked"] else []
        if r["waiting"]:
            got.append(hb.plural(r["waiting"], "week") + " on the waitlist")
        text = (", ".join(got) + "." if got else "Nothing was booked.")
        if bad:
            text += " %s: %s" % (", ".join(hb.date(x["start"]) for x in bad), bad[0]["error"])
        state.toast(text, "error" if bad else "ok")
        hb.refresh_unread(True)
        self.raise_event("x-close-alert", value=bool(got))

    @handle("close_button", "click")
    def close_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=False)
