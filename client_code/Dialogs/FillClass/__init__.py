from anvil import *

from ._anvil_designer import FillClassTemplate
from ... import hb, state


class FillClass(FillClassTemplate):
    """Studio pack: who to invite to a quiet class (fill_suggest), then one note to each (fill_invite).
    Closes with True when invitations went out."""

    def __init__(self, data=None, **properties):
        super().__init__(**properties)
        self.d: dict = data or {}
        c = self.d["class"]
        people = self.d["people"]
        self.ticked = set(p["id"] for p in people[: max(1, c.get("left") or 1)])
        hb.text(self.dom_nodes["title"], "Fill " + c["title"])
        hb.text(self.dom_nodes["lead"], "%s, %s. These people already have a pass for it." % (hb.when(c["start"]), hb.plural(c.get("left") or 0, "free mat")))
        self.some.visible = bool(people)
        self.none.visible = not people
        self.send_button.visible = bool(people)
        self.people_panel.items = [{"p": p, "on": p["id"] in self.ticked, "host": self} for p in people]
        self._button()

    def _button(self):
        n = len(self.ticked)
        self.send_button.text = "Invite %s" % hb.plural(n, "person", "people") if n else "Tick someone"
        self.send_button.enabled = bool(n)

    def toggle(self, uid, on):
        if on:
            self.ticked.add(uid)
        else:
            self.ticked.discard(uid)
        self._button()

    @handle("send_button", "click")
    def send_button_click(self, **event_args):
        self.send_button.enabled = False
        r = state.call("fill_invite", self.d["class"]["id"], list(self.ticked), self.note_box.text or "")
        self.send_button.enabled = True
        if r:
            state.toast("%s sent." % hb.plural(r["sent"], "invitation"), "ok")
            self.raise_event("x-close-alert", value=True)

    @handle("close_button", "click")
    def close_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=False)
