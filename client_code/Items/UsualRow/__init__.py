from anvil import *

from ._anvil_designer import UsualRowTemplate
from ... import hb


class UsualRow(UsualRowTemplate):
    """A weekly habit on My practice. item = {u: {class, times, spot}, host}; host.usual(class, spot)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        u: dict = self.item["u"]
        c = u["class"]
        d = self.dom_nodes
        hb.text(d["title"], "%s at %s" % (c["title"], (c.get("studio") or {}).get("name")))
        hb.text(d["sub"], "You came %s in six weeks%s. Next: %s." % (
            "twice" if u["times"] == 2 else "%d times" % u["times"], (", mostly on mat " + u["spot"]) if u.get("spot") else "", hb.when(c["start"])))

    @handle("book_button", "click")
    def book_button_click(self, **event_args):
        self.item["host"].usual(self.item["u"]["class"], self.item["u"].get("spot"))
