from anvil import *

from ._anvil_designer import NeighboursTemplate
from ... import hb, router, state


class Neighbours(NeighboursTemplate):
    """Back office > Pricing > Neighbour pass: passes shared with other studios. Each studio agrees for itself and can leave;
    the page says who owes whom per month, and the studio that is owed ticks it off. ArviBook moves no money between them.
    Server: neighbour_state, neighbour_create, neighbour_answer, neighbour_settled."""

    def __init__(self, slug="", studio=None, how="", **properties):
        super().__init__(**properties)
        self.slug = slug
        self.studio: dict = studio or {}
        state.set_attr(self.back_link, "href", router.href("manage", slug, "pricing"))
        self.month: str = ""
        self.load()

    def load(self):
        d = state.call("neighbour_state", self.slug, self.month or None)
        if d is None:
            return
        self.d: dict = d
        self.off.visible = not d["on"]
        self.new_button.visible = bool(d["on"] and d.get("owner") and d["studios"])
        self.alone.visible = bool(d["on"]) and not d["studios"] and not d["groups"]
        self.month = d.get("month") or ""
        self.panel.items = [{"g": g, "d": d, "slug": self.slug, "host": self} for g in d["groups"]]

    def go_month(self, step):
        y, m = [int(x) for x in self.month.split("-")]
        n = y * 12 + m - 1 + step
        self.month = "%04d-%02d" % (n // 12, n % 12 + 1)
        self.load()

    def answer(self, g, how):
        ask = {"yes": ("Take this pass?", "Your studio takes %s from now on. The split below can't change later, and you can leave any day." % g["name"], "Yes, we take it"),
               "no": ("Say no?", "They hear that you won't take part.", "Say no"),
               "leave": ("Leave this pass?", "No new bookings with it at your studio. Classes booked already still happen, and still count in the split.", "Leave")}[how]
        if confirm(ask[1], title=ask[0], buttons=[("Not now", False), (ask[2], True)], role="app-dialog") and state.call("neighbour_answer", g["id"], self.slug, how):
            self.load()

    def settled(self, g, other, on):
        if state.call("neighbour_settled", g["id"], self.slug, self.month, other, on):
            self.load()

    @handle("new_button", "click")
    def new_button_click(self, **event_args):
        from ...Dialogs.NeighbourForm import NeighbourForm
        if hb.ask(NeighbourForm(slug=self.slug, studios=self.d["studios"]), large=True):
            self.load()
