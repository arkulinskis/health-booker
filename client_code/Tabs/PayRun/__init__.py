from anvil import *
from anvil.js import window

from ._anvil_designer import PayRunTemplate
from ... import hb, router, state


class PayRun(PayRunTemplate):
    """Back office > Team > Pay run: classes, students, hours and pay per teacher for the dates chosen, as a CSV for the
    payroll program; closing a run keeps its numbers and leaves its classes out of the next one. ArviBook pays nobody.
    Server: pay_preview, pay_close, pay_reopen, pay_csv."""

    def __init__(self, slug="", studio=None, how="", **properties):
        super().__init__(**properties)
        self.slug = slug
        self.studio: dict = studio or {}
        state.set_attr(self.back_link, "href", router.href("manage", slug, "team"))
        fmt = window.HBD.fmt
        self.first_box.text = hb.day_key(str(fmt.monthStart(-1)))
        self.last_box.text = hb.day_key(hb.add_days(str(fmt.monthStart(0)), -1))
        self.load()

    def load(self):
        r = state.call("pay_preview", self.slug, self.first_box.text, self.last_box.text)
        if not r:
            return
        dn = self.dom_nodes
        people = r["people"]
        self.table.visible = self.acts.visible = bool(people)
        self.empty.visible = not people
        hb.text(dn["empty_text"], "Every class in these days is in a closed run already." if r["already"] else "No classes were taught in these days.")
        head = {"cells": [("Teacher", "th"), ("Classes", "th n"), ("Students", "th n"), ("Hours", "th n"), ("Pay", "th n")], "cls": "nd-hb-pay tc-head"}
        rows = [{"cells": [(p["name"], "c"), (p["classes"], "c n"), (p["heads"], "c n"), ("%g" % p["hours"], "c n"), ("$%.2f" % p["pay"], "c n")], "cls": "nd-hb-pay"} for p in people]
        foot = {"cells": [("Total", "c"), (r["classes"], "c n"), (sum(p["heads"] for p in people), "c n"), ("%g" % round(sum(p["minutes"] for p in people) / 60.0, 2), "c n"),
                          ("$%.2f" % r["total"], "c n")], "cls": "nd-hb-pay tc-foot"}
        self.rows_panel.items = [head] + rows + [foot]
        notes = []
        if r["no_rate"]:
            notes.append("No pay for %s: check their pay rule in Team." % ", ".join(r["no_rate"]))
        if r["already"]:
            notes.append("%s left out: already in a closed run." % hb.plural(r["already"], "class is", "classes are"))
        if r["running"]:
            notes.append("These days aren't over yet, so only classes that have ended count.")
        hb.text(dn["note"], " ".join(notes))
        dn["note"].hidden = not notes
        self.close_button.visible = bool(r["can_close"])
        self.runs_part.visible = bool(r["runs"])
        self.runs_panel.items = [{"title": x["label"], "sub": "%s · closed %s by %s" % (", ".join("%s $%.2f" % (p["name"], p["pay"]) for p in x["people"]), hb.ago(x["created"]), x["by"]),
                                  "amount": "$%.2f" % x["total"], "id": x["id"], "action": "CSV", "action_role": ["ic-download"], "on_action": self._csv,
                                  "action2": "Open again", "on_action2": self._undo} for x in r["runs"]]

    def _csv(self, item):
        r = state.call("pay_csv", self.slug, self.first_box.text, self.last_box.text, item["id"] if item else None)
        if r:
            hb.download(r["filename"], r["csv"], "text/csv")
            state.toast("Downloaded " + r["filename"], "ok")

    def _undo(self, item):
        if confirm("Its classes count again in the next run. Did you pay it already? Then leave it closed.", title="Open this run again?",
                   buttons=[("Leave it closed", False), ("Open it", True)], role="app-dialog") and state.call("pay_reopen", item["id"]):
            self.load()

    @handle("first_box", "change")
    def first_box_change(self, **event_args):
        self.load()

    @handle("last_box", "change")
    def last_box_change(self, **event_args):
        self.load()

    @handle("csv_button", "click")
    def csv_button_click(self, **event_args):
        self._csv(None)

    @handle("close_button", "click")
    def close_button_click(self, **event_args):
        if confirm("The numbers are kept as they are now, and each teacher sees their own part in Teach. ArviBook doesn't pay anyone: you do that as usual.",
                   title="Close this pay run?", buttons=[("Not yet", False), ("Close it", True)], role="app-dialog") and state.call("pay_close", self.slug, self.first_box.text, self.last_box.text):
            state.toast("Closed. Your teachers can check their part.", "ok")
            self.load()
