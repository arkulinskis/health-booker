from anvil import *

from ._anvil_designer import NeighbourFormTemplate
from ... import hb, state


class NeighbourForm(NeighbourFormTemplate):
    """New neighbour pass: name, price, classes, what the seller keeps, which studios to invite, with the split shown in
    dollars while typing (the same sums as Neighbours.shares on the server). Closes with True when the invitations are out."""

    def __init__(self, slug="", studios=None, **properties):
        super().__init__(**properties)
        self.slug = slug
        self.studios = studios or []
        self.picked: list = []
        self.price_box.text, self.credits_box.text, self.days_box.text, self.keep_box.text = "120", "8", "90", "10"
        for b in (self.price_box, self.credits_box, self.keep_box):
            b.add_event_handler("change", self._split)
        self.draw()
        self._split()

    def draw(self):
        self.studios_panel.items = [{"group": "studio", "key": s["slug"], "label": s["name"], "on": s["slug"] in self.picked, "host": self} for s in self.studios]

    def chip_panel_for(self, group):
        return self.studios_panel

    def chip(self, group, key):
        self.picked = [x for x in self.picked if x != key] if key in self.picked else self.picked + [key]
        self.draw()

    def _num(self, box):
        try:
            return float(box.text or 0)
        except (TypeError, ValueError):
            return 0.0

    def _split(self, **event_args):
        cents, n, keep = int(round(self._num(self.price_box) * 100)), int(self._num(self.credits_box)), int(self._num(self.keep_box))
        if cents < 500 or n < 2 or not 0 <= keep <= 50:
            text = "At least 2 classes and $5. The selling studio can keep 0 to 50%."
        else:
            kept = cents * keep // 100
            each, extra = divmod(cents - kept, n)
            text = "You sell one: you keep $%.2f. Each class pays $%.2f%s to the studio where it is taken, yours or theirs. Together exactly $%.2f." % (
                kept / 100.0, each / 100.0, " (the first %d: $%.2f)" % (extra, (each + 1) / 100.0) if extra else "", cents / 100.0)
        hb.text(self.dom_nodes["split"], text)

    @handle("save_button", "click")
    def save_button_click(self, **event_args):
        self.save_button.enabled = False
        r = state.call("neighbour_create", self.slug, {"name": self.name_box.text or "", "price": self.price_box.text, "credits": self.credits_box.text,
                                                       "days": self.days_box.text, "keep": self.keep_box.text, "studios": self.picked})
        self.save_button.enabled = True
        if r:
            state.toast("Invited. It goes on sale when the first one says yes.", "ok")
            self.raise_event("x-close-alert", value=True)

    @handle("close_button", "click")
    def close_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=False)
