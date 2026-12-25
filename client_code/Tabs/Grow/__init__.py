from anvil import *

from ._anvil_designer import GrowTemplate
from ... import hb, lifetime, state


class Grow(GrowTemplate):
    """Back office > Grow: the Studio pack (Grow.py). Fill a quiet class, the schedule check-up, the schedule on your own
    website. The server decides who has the pack (the owner's purchase covers the front desk); without it this page shows
    what is waiting and the offer."""

    def __init__(self, slug="", studio=None, **properties):
        super().__init__(**properties)
        self.slug = slug
        self.load()

    def load(self):
        d = state.call("grow", self.slug)
        if d is None:
            return
        self.d: dict = d
        dn = self.dom_nodes
        pack = d["pack"]
        self.pack_part.visible = not pack
        if not pack:
            price = lifetime.status().get("price")
            hb.text(dn["pack_text"], "Fill quiet classes, see what every class earns, and put your schedule on your own site. One payment, "
                    "no monthly fee, for every studio you own. The rest of your back office stays free.")
            self.pack_button.text = "Get it once for $%s" % price if price else "See the Studio pack"
        quiet = d["quiet"]
        hb.text(dn["quiet_lead"], ("%s in the next four days %s plenty of free mats. We'll suggest regulars who already have a pass for it." % (
            hb.plural(len(quiet), "class", "classes"), "has" if len(quiet) == 1 else "have")) if quiet else
            "Nothing to fill: no class in the next four days is half empty.")
        self.quiet_panel.items = [{"c": c, "host": self} for c in quiet]
        r = d["results"]
        hb.text(dn["results"], ("Last 30 days: %s, %s booked." % (hb.plural(r["sent"], "invitation"), r["booked"])) if r["sent"] else "")
        if not d["total"]:
            text = "Once your classes have run for three weeks, this shows which ones to keep, move or repeat."
        elif pack:
            text = "Every weekly class over the last %d weeks, the ones that need a decision first." % d["weeks"]
        else:
            text = "%d of your %d weekly classes need a look, going by the last %d weeks." % (d["look"], d["total"], d["weeks"])
        hb.text(dn["check_lead"], text)
        self.check_panel.items = [{"r": x} for x in d["rows"]]
        self.how.visible = bool(d["rows"])
        self.embed_part.visible = pack
        self.embed_locked.visible = not pack
        hb.text(dn["code"], d["embed"])
        state.set_attr(self.page_link, "href", d["page"])

    def fill(self, c):
        if not self.d["pack"]:
            lifetime.offer("Fill a quiet class")
            return
        r = state.call("fill_suggest", c["id"])
        if r:
            from ...Dialogs.FillClass import FillClass
            if hb.ask(FillClass(data=r)):
                self.load()

    @handle("pack_button", "click")
    def pack_button_click(self, **event_args):
        lifetime.offer()

    @handle("copy_button", "click")
    def copy_button_click(self, **event_args):
        hb.copy(self.d["embed"], "Copied. Paste it into your website.")
