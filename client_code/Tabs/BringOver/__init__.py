from anvil import *

from ._anvil_designer import BringOverTemplate
from ... import hb, router, state


class BringOver(BringOverTemplate):
    """Back office > Clients > Bring people over: a CSV from another system. The file is read, a check screen shows what would
    happen (columns, dates, what is skipped and why), nothing is live before "yes", and a whole file can be taken back.
    Nobody in a file gets an email or an account. Server: import_state/check/change/go/undo, brought_people/desk."""

    def __init__(self, slug="", studio=None, how="", **properties):
        super().__init__(**properties)
        self.slug = slug
        self.studio: dict = studio or {}
        state.set_attr(self.back_link, "href", router.href("manage", slug, "clients"))
        self.kind_box.items = [("Clients and their passes", "clients"), ("The schedule", "schedule")]
        self.kind_box.selected_value = "clients"
        self.c: dict = {}
        self.file.role = ["btn", "btn-primary"]
        state.set_control_attr(self.find_box, "aria-label", "Search people who came over")
        self.kind_box_change()
        self.load()

    def load(self):
        d = state.call("import_state", self.slug)
        if d is None:
            return
        self.off.visible = not d["on"]
        self.start_part.visible = bool(d["on"]) and not self.c
        self.check_part.visible = bool(self.c)
        self.old_part.visible = bool(d["imports"]) and not self.c
        rows = []
        for i in d["imports"]:
            n, live = i["counts"], i["status"] == "live"
            word = hb.plural(n.get("rows") or 0, "person", "people") + ", " + hb.plural(n.get("passes") or 0, "pass", "passes") if i["kind"] == "clients" else hb.plural(n.get("rows") or 0, "class", "classes")
            rows.append({"title": i["file"], "sub": "%s · %s%s" % (word, hb.ago(i["at"]), ". Taken back, except %d already in use" % n["kept"] if n.get("kept") else ""),
                         "badge": "" if live else "Taken back", "id": i["id"], "action": "Take it back" if live else None, "on_action": self._undo})
        self.old_panel.items = rows
        self.people()

    def people(self):
        d: dict = state.call("brought_people", self.slug, self.find_box.text or "") or {"people": [], "total": 0}
        self.people_part.visible = bool(d["total"] or self.find_box.text) and not self.c
        hb.text(self.dom_nodes["people_n"], "%s waiting" % hb.plural(d["total"], "person", "people") + (", the first 200 shown" if d["total"] > len(d["people"]) else ""))
        self.people_panel.items = [{"title": p["name"], "who": p["name"], "p": p, "id": p["id"],
                                    "sub": " · ".join(x for x in [p["email"] or p["phone"], p["pass"], p["left"], "until " + hb.full_date(p["expires"]) if p.get("expires") else ""] if x),
                                    "action": "Use one class" if p["pass"] else None, "on_action": self._use, "action2": "Hand over", "on_action2": self._give} for p in d["people"]]

    # ---- choosing a file
    @handle("kind_box", "change")
    def kind_box_change(self, **event_args):
        hb.text(self.dom_nodes["kind_text"], "We look for a name, an email, a pass, the classes left and an end date." if self.kind_box.selected_value == "clients" else
                "We look for the class name, date, start time, teacher, room and mats. Only classes in the future come over.")

    @handle("consent_box", "change")
    def consent_box_change(self, **event_args):
        self.file.enabled = bool(self.consent_box.checked)

    @handle("file", "change")
    def file_change(self, file, **event_args):
        if file is None:
            return
        r = state.call("import_check", self.slug, self.kind_box.selected_value, file, bool(self.consent_box.checked))
        self.file.clear()
        if r:
            self.found = bool(r["found"])
            self._show(r["check"])

    # ---- the check
    def _show(self, c):
        self.c = c
        dn = self.dom_nodes
        people = c["kind"] == "clients"
        self.start_part.visible = self.old_part.visible = self.people_part.visible = False
        self.check_part.visible = True
        hb.text(dn["file"], c["file"])
        n = hb.plural(c["good"], "person", "people") if people else hb.plural(c["good"], "class", "classes")
        hb.text(dn["sum"], "%s ready%s. %s skipped." % (n, " with " + hb.plural(c["passes"], "pass", "passes") if people else "", c["skipped"] or "Nothing"))
        self.dates.visible = bool(c["unsure"])
        self.order_box.items = [("Day first (31/12/2027)", True), ("Month first (12/31/2027)", False)]
        self.order_box.selected_value = bool(c["dayfirst"])
        hb.text(dn["dates_text"], "These dates can be read two ways. The first one becomes %s: is that right?" % hb.full_date(c["sample"]) if c["sample"] else "These dates can be read two ways.")
        cols = [("Not in the file", -1)] + [(str(h) or "Column %d" % (i + 1), i) for i, h in enumerate(c["columns"])]
        self.cols_panel.items = [{"label": label, "field": f, "cols": cols, "value": c["cols"].get(f, -1), "host": self} for f, label in c["fields"]]
        if people:
            rows = [{"title": r["name"] or r["email"], "sub": " · ".join(x for x in [r["email"], r["phone"], r["pass"], ("unlimited" if r["unlimited"] else "%s left" % r["left"]) if r["pass"] else "",
                                                                          "until " + hb.full_date(r["expires"]) if r["expires"] else ""] if x)} for r in c["rows"]]
        else:
            rows = [{"title": r["title"], "sub": "%s · %s · %s · %s" % (hb.when(r["start"]), r["teacher_name"], r["room_name"], hb.plural(r["capacity"], "mat"))} for r in c["rows"]]
        self.rows_panel.items = rows
        more = c["good"] - len(rows)
        hb.text(dn["more"], "and %d more" % more if more > 0 else "")
        self.issues_part.visible = bool(c["issues"])
        hb.text(dn["issues_n"], "%s to know about" % hb.plural(len(c["issues"]) + c["more_issues"], "thing"))
        self.issues_panel.items = [{"cells": [("Line %s" % x[0], "c muted"), ((x[1] + ": " if x[1] else "") + x[2], "c")], "cls": "nd-hb-issue"} for x in c["issues"]]
        self.go_button.enabled = c["good"] > 0
        self.go_button.text = "Yes, bring over " + n
        hb.text(dn["go_text"], "They get no email and no account. Someone who signs up with the same email finds the pass waiting in their wallet." if people else
                "The classes go on your schedule right away, open for booking.")

    def pick_col(self, field, value):
        cols = dict((k, v) for k, v in dict(self.c["cols"]).items() if k != field)
        if value >= 0:
            cols[field] = value
        r = state.call("import_change", self.c["id"], cols, None)
        if r:
            self._show(r["check"])

    @handle("order_box", "change")
    def order_box_change(self, **event_args):
        r = state.call("import_change", self.c["id"], None, bool(self.order_box.selected_value))
        if r:
            self._show(r["check"])

    @handle("go_button", "click")
    def go_button_click(self, **event_args):
        self.go_button.enabled = False
        r = state.call("import_go", self.c["id"])
        self.go_button.enabled = True
        if r:
            state.toast("Done: %s came over." % (hb.plural(r["counts"]["rows"], "person", "people") if r["kind"] == "clients" else hb.plural(r["counts"]["rows"], "class", "classes")), "ok")
            self.c = {}
            self.load()

    @handle("drop_button", "click")
    def drop_button_click(self, **event_args):
        state.call("import_undo", self.c["id"])  # a check that isn't live is simply deleted, file included
        self.c = {}
        self.load()

    def _undo(self, item):
        if confirm("Everything from %s goes away again. Only what someone already used stays: a class with bookings, a pass with bookings." % item["title"], title="Take it back?",
                   buttons=[("Keep it", False), ("Take it back", True)], role="app-dialog"):
            r = state.call("import_undo", item["id"])
            if r:
                state.toast("%d stay because they're in use. The rest is gone." % r["kept"] if r["kept"] else "Taken back. Nothing is left of it.", "ok")
                self.load()

    # ---- people at the desk
    @handle("find_box", "pressed_enter")
    def find_box_pressed_enter(self, **event_args):
        self.people()

    @handle("find_button", "click")
    def find_button_click(self, **event_args):
        self.people()

    def _use(self, item):
        if confirm("%s takes a class now, without an account." % item["title"], title="Use one class?", buttons=[("Cancel", False), ("Use one", True)], role="app-dialog"):
            r = state.call("brought_desk", item["id"], "use", "")
            if r:
                state.toast("Done. %s now." % r["left"], "ok")
                self.people()

    def _give(self, item):
        email = hb.reason("Hand it to their account", "%s signed up with another email? Type the email of their ArviBook account." % item["title"], "Hand over", "name@example.com")
        if email and state.call("brought_desk", item["id"], "give", email):
            state.toast("It's in their wallet.", "ok")
            self.people()
