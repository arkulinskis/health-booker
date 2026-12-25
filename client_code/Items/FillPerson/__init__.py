from anvil import *

from ._anvil_designer import FillPersonTemplate
from ... import hb


class FillPerson(FillPersonTemplate):
    """Someone who might like a quiet class. item = {p, on, host}; host.toggle(id, on)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        p: dict = self.item["p"]
        self.tick.text = p["name"]
        self.tick.checked = bool(self.item.get("on"))
        hb.text(self.dom_nodes["why"], "%s, last here %s · %s" % (p["why"], hb.ago(p["last"]), p["pass"]))

    @handle("tick", "change")
    def tick_change(self, **event_args):
        self.item["host"].toggle(self.item["p"]["id"], self.tick.checked)
