from anvil import *

from ._anvil_designer import NeighbourCardTemplate
from ... import hb, state


class NeighbourCard(NeighbourCardTemplate):
    """One shared pass in the back office: who takes it, the split in dollars, and one month's sums. item = {g, d, slug, host}."""

    def __init__(self, **properties):
        super().__init__(**properties)
        it: dict = self.item
        g: dict = it["g"]
        d: dict = it["d"]
        dn = self.dom_nodes
        owner, mine = bool(d.get("owner")), g["mine"]
        hb.text(dn["name"], g["name"])
        hb.text(dn["terms"], "%s for %s, valid %s." % (hb.plural(g["credits"], "class", "classes"), hb.money(g["price"]), hb.plural(g["days"], "day")))
        each = "%s to the studio where it is taken" % hb.money0(g["each"])
        if g["extra"]:
            each = "%s for the first %d and %s for the others, to the studio where it is taken" % (hb.money0(g["each_top"]), g["extra"], hb.money0(g["each"]))
        hb.text(dn["split"], "The studio that sells it keeps %s (%d%%). Each class then pays %s. Classes nobody takes stay with the studio that sold the pass." % (
            hb.money0(g["kept"]), g["keep"], each))
        word = {"agreed": ("takes it", "good", "check"), "invited": ("not answered yet", "warn", "clock"), "left": ("left", "", None), "no": ("said no", "", None)}
        hb.fill(dn["members"], [("%s: %s" % (m["name"], word[m["status"]][0]), "ui-badge " + word[m["status"]][1], word[m["status"]][2]) for m in g["members"]])
        hb.text(dn["open"], "On sale at every studio that takes it." if g["open"] else "On sale as soon as two studios take it.")
        self.yes_button.visible = owner and mine in ("invited", "left")
        self.yes_button.text = "Join again" if mine == "left" else "Yes, we take it"
        self.no_button.visible = owner and mine == "invited"
        self.leave_button.visible = owner and mine == "agreed"
        self.month_part.visible = mine in ("agreed", "left")
        if not self.month_part.visible:
            return
        month = d["month"]
        state.set_control_attr(self.prev_button, "aria-label", "Month before")
        state.set_control_attr(self.next_button, "aria-label", "Month after")
        self.next_button.enabled = month < d["this_month"]
        from anvil.js import window
        hb.text(dn["month"], str(window.HBD.fmt.monthYear(month + "-15T12:00:00")))
        me, over = it["slug"], month < d["this_month"]
        rows = []
        for o in g["owed"]:
            to_me = o["to"] == me
            rows.append({"title": ("%s owes you" % o["from_name"]) if to_me else ("You owe %s" % o["to_name"]), "amount": "$%.2f" % o["amount"],
                         "sub": "Changed after it was ticked off: check it again." if o["changed"] else "" if over else "So far. Settle it once the month is over.",
                         "badge": "Settled" if o["settled"] else "", "badge_cls": "good", "on": o["settled"], "other": o["from"] if to_me else o["to"],
                         "action": ("Undo" if o["settled"] else "It's paid") if to_me and over else None, "on_action": self._settle})
        self.owed_panel.items = rows
        say = "%s with this pass that concern you." % hb.plural(g["visits"], "class", "classes") if g["visits"] else "No classes with this pass in this month."
        if g["visits"] and not rows:
            say += " Nobody owes anybody."
        if g["waiting"]:
            say += " $%.2f waits for passes that aren't paid yet." % g["waiting"]
        hb.text(dn["visits"], say)
        self.lines.visible = bool(g.get("lines"))
        self.lines_panel.items = [{"title": "%s · %s" % (x["title"], hb.when(x["start"])), "sub": "Sold by %s, taken at %s" % (x["sold_by"], x["at"]), "amount": "$%.2f" % x["amount"],
                                   "badge": "" if x["paid"] else "Pass not paid", "badge_cls": "warn"} for x in g.get("lines") or []]

    def _settle(self, item):
        self.item["host"].settled(self.item["g"], item["other"], not item["on"])

    @handle("prev_button", "click")
    def prev_button_click(self, **event_args):
        self.item["host"].go_month(-1)

    @handle("next_button", "click")
    def next_button_click(self, **event_args):
        self.item["host"].go_month(1)

    @handle("yes_button", "click")
    def yes_button_click(self, **event_args):
        self.item["host"].answer(self.item["g"], "yes")

    @handle("no_button", "click")
    def no_button_click(self, **event_args):
        self.item["host"].answer(self.item["g"], "no")

    @handle("leave_button", "click")
    def leave_button_click(self, **event_args):
        self.item["host"].answer(self.item["g"], "leave")
