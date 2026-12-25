from anvil import *
from anvil.js import window

from ._anvil_designer import QuietClassTemplate
from ... import hb


class QuietClass(QuietClassTemplate):
    """A coming class with many free mats. item = {c, host}; host.fill(class). One small mark per mat, filled = booked."""

    def __init__(self, **properties):
        super().__init__(**properties)
        c: dict = self.item["c"]
        d = self.dom_nodes
        hb.text(d["title"], c["title"])
        hb.text(d["sub"], "%s · %s · %s of %s mats booked" % (hb.when(c["start"]), (c.get("teacher") or {}).get("name") or "", c["booked"], c["capacity"]))
        for i in range(min(40, int(c["capacity"] or 0))):
            m = window.document.createElement("i")
            if i < (c["booked"] or 0):
                m.className = "on"
            d["dots"].appendChild(m)

    @handle("fill_button", "click")
    def fill_button_click(self, **event_args):
        self.item["host"].fill(self.item["c"])
