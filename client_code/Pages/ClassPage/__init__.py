import anvil.server
from anvil import *
from anvil.js import window

from ._anvil_designer import ClassPageTemplate
from ... import hb, router, state


LATE_TEXT = {"": "You cancelled inside the window. Something came up? Ask the studio: they can forgive it.",
             "ask": "You cancelled inside the window and asked the studio to forgive it. They'll answer in your inbox.",
             "forgiven": "The studio forgave this one: your credit is back.",
             "kept": "The studio kept the credit for this one."}


class ClassPage(ClassPageTemplate):
    """#class/<id>[/solo]: one class. Details, the teacher (follow, reviews), the room with pick-a-mat, which pass to
    use, then book / join the waitlist / cancel; after class, the reflection + review. Staff also get the class list.
    Server: get_class (+ book_class / cancel_booking through hb.book / hb.cancel)."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        self.id = args[0] if args else ""
        self.solo = "solo" in args[1:]
        self.invite = args[2] if len(args) > 2 and args[1] == "with" else None
        if self.solo:
            hb.loose(window.document.documentElement).classList.add("hb-solo")
        self.spot = str(args[2]).upper()[:4] if len(args) > 2 and args[1] == "mat" else None  # from a room on another page
        self.pass_id = None
        self.cutoff_box.items = hb.WL_ITEMS
        self.ask_box.items = self.wlask_box.items = hb.ASK_ITEMS
        self.wlask_box.selected_value = hb.wl_ask()
        self.wl_box.items = hb.WL_ITEMS
        self.wl_box.selected_value = int(state.store_get("wl-hours", 0) or 0)
        state.set_control_attr(self.room_button, "aria-label", "Book this mat")
        self.load()

    def load(self):
        r = anvil.server.call("get_class", self.id, self.invite)
        ok = bool(r) and r.get("ok") is not False
        self.not_found.visible = not ok
        self.main.visible = ok
        if not ok:
            return
        self.d: dict = r
        if self.spot and (self.spot in (r.get("taken") or []) or not self._in_room(self.spot)):
            self.spot = None
        passes = r.get("passes") or []
        if passes and self.pass_id not in [p["id"] for p in passes]:
            self.pass_id = passes[0]["id"]
        self.draw()

    def draw(self):
        d = self.d
        c: dict = d["class"]
        s: dict = c["studio"]
        t = d.get("teacher")
        dn = self.dom_nodes
        me = state.me()
        window.document.title = c["title"] + " · ArviBook"
        hb.set_acc(self.page, s.get("accent"))
        state.set_attr(self.back_link, "href", router.href("studio", s["slug"], "solo" if self.solo else ""))
        hb.text(dn["back_text"], s["name"])
        hb.text(dn["title"], c["title"])
        hb.text(dn["when"], "%s%s · %s · %s" % (c.get("style") or "", " workshop" if c.get("kind") == "workshop" else "",
                                                 hb.when(c["start"]), hb.mins(c.get("minutes"))))
        tags = [x for x in hb.class_tags(c, True) if x[1] != "hb-tag" or x[0] not in (c.get("style"), hb.LEVEL.get(c.get("level")))]
        if c.get("sub") and t:
            tags = [x for x in tags if "sub" not in x[1]] + [("%s is subbing for %s" % (t["name"], c.get("orig_teacher")), "hb-tag sub", None)]
        hb.fill(dn["tags"], tags)
        hb.text(dn["level"], hb.LEVEL.get(c.get("level"), c.get("level")))
        hb.leaves(dn["leaves"], c.get("intensity"))
        hb.text(dn["intensity"], hb.INTENSITY[int(c.get("intensity") or 2)])
        hb.text(dn["room"], (c.get("room") or {}).get("name") or s["name"])
        hb.text(dn["hood"], s.get("neighbourhood"))
        if c.get("online"):
            hb.text(dn["room"], "Online" if c["online"] == "only" else dn["room"].textContent + ", or online")
            hb.text(dn["hood"], "The video link opens here one hour before class.")
        suits = c.get("suits") or []
        self.suits_part.visible = bool(suits)
        self.suits_panel.items = [{"title": n, "sub": text} for n, text in suits]
        hb.text(dn["mats_n"], "%s of %s mats" % (c.get("booked"), c.get("capacity")))
        hb.text(dn["waiting"], ("%d waiting" % c["waiting"]) if c.get("waiting") else "")
        hb.text(dn["about"], c.get("about"))
        self.address.visible = bool(s.get("address")) and c.get("online") != "only"
        hb.text(dn["address_text"], "%s, %s" % (s["name"], s.get("address") or ""))
        self.teacher_card.visible = bool(t)
        if t:
            hb.text(dn["t_initials"], state.initials(t["name"]))
            hb.text(dn["t_name"], t["name"])
            hb.text(dn["t_bio"], t.get("bio"))
            self.tfollow_button.visible = bool(me)
            tf = t["id"] in d["follows"]["teachers"]
            self.tfollow_button.text = "Following" if tf else "Follow"
            self.tfollow_button.role = ["btn", "btn-sm", "ic-heartfill" if tf else "ic-heart"]
            state.set_control_attr(self.tfollow_button, "aria-pressed", "true" if tf else "false")
            self.reviews_panel.items = [{"r": r, "mode": "class"} for r in d.get("reviews") or []]
        self.roster_button.visible = bool(d.get("is_staff"))
        self.draw_book()

    def draw_book(self):
        d = self.d
        c: dict = d["class"]
        s: dict = c["studio"]
        b = d.get("booking")
        dn = self.dom_nodes
        me = state.me()
        for box in (self.cancelled_box, self.booked_box, self.wait_box, self.late_box, self.past_box, self.book_box):
            box.visible = False
        self.room_part.visible = False
        if c.get("status") == "cancelled":
            self.cancelled_box.visible = True
            hb.text(dn["cancelled_text"], "This class was cancelled. " + (c.get("cancel_note") or ""))
            return
        if b and b["status"] in ("booked", "checked_in"):
            self.booked_box.visible = True
            past = bool(d.get("past"))
            terms: dict = b.get("terms") or {}
            fee = (" and %s is owed at the studio" % hb.money(terms["late_fee"])) if terms.get("late_fee") else ""
            hb.text(dn["booked_title"], "You came to this class" if past else "You're booked")
            hb.text(dn["booked_line"], ("Mat %s · " % b["spot"] if b.get("spot") else "Any mat · ") + (b.get("pass_name") or ""))
            hb.text(dn["booked_note"], "" if past else (
                "It's inside the %s-hour window: cancelling now counts against your pass%s." % (terms.get("hours", s.get("cancel_hours")), fee)
                if b.get("late_if_cancel") else "Free to cancel until %s.%s" % (hb.when(b.get("cancel_by")), " Later it counts against your pass%s." % fee if fee else "")))
            self.join_button.visible = bool(c.get("online")) and not past
            self.unpaid_note.visible = bool(b.get("unpaid")) and not past
            self.reflect_button.visible = past
            self.reflect_button.text = "Edit your reflection" if b.get("mood") else "How do you feel?"
            self.booked_actions.visible = not past
            self.invite_button.visible = not past
            self.usual_button.visible = not past and c.get("kind") != "workshop"
            move = not past and b["status"] == "booked" and c.get("kind") != "workshop" and (c.get("left") or 0) > 0
            self.draw_room(mine=b.get("spot"), selected=self.spot if move else None, pick=self.pick_spot if move else None)
            return
        if b and b["status"] == "waitlist":
            self.wait_box.visible = True
            held = b.get("offer_until")
            hb.text(dn["wait_title"], "A mat is yours if you want it" if held else "A mat is free right now" if b.get("can_take") else "You're #%s on the waitlist" % b.get("waitlist_pos"))
            hb.text(dn["wait_text"], ("Held for you until %s. After that the next person gets it." % hb.time(held)) if held else
                    "You didn't answer the last offer in time, but nobody has taken it. First to press gets it." if b.get("can_take") and b.get("offer_missed") else
                    "Take it now, before someone else does." if b.get("can_take") else hb.ASK_NOTE[bool(b.get("wl_ask"))])
            self.take_row.visible = bool(b.get("can_take"))
            self.pass_button.visible = bool(held)
            self.ask_box.selected_value = bool(b.get("wl_ask"))
            h = int(b.get("wl_hours") or 0)
            self.cutoff_box.selected_value = h
            hb.text(dn["cutoff_note"], "" if not h else "Your cut-off has passed, so we won't move you in any more. Choose a later one if you can still come."
                    if b.get("wl_closed") else "After that we leave you out, and the mat goes to the next person.")
            self.draw_room()
            return
        if b and b["status"] == "late":
            self.late_box.visible = True
            asked = b.get("kindness") or ""
            self.ask_button.visible = not asked
            f: dict = b.get("fee") or {}
            hb.text(dn["late_text"], LATE_TEXT.get(asked, LATE_TEXT[""]) + (
                " A fee of %s is owed at the studio, as shown when you booked." % hb.money(f.get("amount")) if f.get("state") == "owed" else
                " The fee is paid." if f.get("state") == "paid" else " The studio waived the fee." if f.get("state") == "waived" else ""))
            self.draw_room()
            return
        if d.get("past"):
            self.past_box.visible = True
            return
        self.book_box.visible = True
        full = (c.get("left") or 0) <= 0
        self.draw_with(full)
        ws = c.get("kind") == "workshop"
        hb.text(dn["book_title"], ("Workshop · " + hb.money(c.get("price"))) if ws else "Class is full" if full else "Book your mat")
        left, low = hb.spots(c)
        hb.text(dn["left"], left)
        dn["left"].className = "hb-left" + (" low" if low else "")
        show_mats = not full and bool(d.get("room")) and not ws and c.get("online") != "only"
        self.pick_hint.visible = show_mats
        self.draw_room(selected=self.spot if show_mats else None, pick=self.pick_spot if show_mats else None)
        self.wl_field.visible = self.wlask_field.visible = full
        hb.text(dn["wlask_note"], hb.ASK_NOTE[bool(self.wlask_box.selected_value)])
        self.weekly_button.visible = not ws and not full
        passes = d.get("passes") or []
        self.passes_panel.visible = bool(me and passes and not ws)
        self.passes_panel.items = [{"p": p, "on": p["id"] == self.pass_id, "host": self} for p in passes] if (me and not ws) else []
        self.pass_note.visible = bool(me and not passes and not ws)
        if me and not passes and not ws:
            intro = [p for p in d.get("products") or [] if p.get("intro_only") and p.get("eligible")]
            hb.text(dn["pass_note_text"], ("New to %s? %s for %s. You'll choose a pass in the next step." % (
                s["name"], intro[0]["name"], hb.money(intro[0].get("price")))) if intro else "You'll choose a pass in the next step.")
        self.ws_note.visible = ws
        hb.text(dn["ws_note_text"], "Pay %s at the door. Free to cancel until %s hours before." % (s["name"], s.get("cancel_hours")))
        self.book_button.text = ("Join the waitlist" + (" (%d waiting)" % c["waiting"] if c.get("waiting") else "")) if full else (
            "Book mat " + self.spot if self.spot else "Book")
        self.book_button.role = ["btn", "btn-lg", "btn-block", "ic-clock"] if full else ["btn", "btn-primary", "btn-lg", "btn-block", "ic-check"]
        hb.text(dn["free_note"], s.get("rule_text") or "Free cancellation until %s hours before class." % s.get("cancel_hours"))

    def _in_room(self, spot):
        room = self.d.get("room") or {}
        row, col = ord(spot[0]) - 64 if spot else 0, int(spot[1:]) if spot[1:].isdigit() else 0
        return 1 <= row <= (room.get("rows") or 0) and 1 <= col <= (room.get("cols") or 0) and spot not in (room.get("blocked") or [])

    def draw_room(self, mine=None, selected=None, pick=None):
        """The room in 3D, a line saying what it shows, and the same mats as buttons underneath."""
        d = self.d
        c: dict = d["class"]
        room = d.get("room")
        self.room_part.visible = bool(room) and not d.get("past") and c.get("online") != "only"
        if not self.room_part.visible:
            return
        taken = d.get("taken") or []
        self.room3d.draw(room, taken, c.get("booked"), (c.get("studio") or {}).get("accent"), mine or "", selected or "", pick)
        self.mats.draw(room, taken, mine, selected, on_pick=pick, nokey=not pick)
        self.plan.visible = bool(pick)
        others = max(0, (c.get("booked") or 0) - len(taken))
        say = "Mat %s is yours. " % mine if mine else ""
        if selected:
            say = ("Mat %s is free. You are on %s now." % (selected, mine)) if mine else "Mat %s is free." % selected
        else:
            say += hb.plural(len(taken), "mat") + " taken"
            say += (", and %s will take any free one (the rolled mats by the wall)." % hb.plural(others, "more person", "more people")) if others else "."
            if pick:
                say += " Tap a free mat to move there." if mine else " Tap a free mat."
        hb.text(self.dom_nodes["room_say"], say)
        self.room_button.visible = bool(selected)
        booked = bool(d.get("booking")) and d["booking"]["status"] == "booked"
        self.room_button.text = (("Move to mat %s" if mine else "Take mat %s") if booked else "Book mat %s") % selected if selected else "Book"
        state.set_control_attr(self.room_button, "aria-label", self.room_button.text)

    def draw_with(self, full):
        """Practise together: someone's invite link (#class/<id>/with/<code>) names them and offers the mats next to theirs."""
        w = self.d.get("with")
        self.with_box.visible = bool(w)
        if not w:
            return
        dn = self.dom_nodes
        name = w.get("name") or "Your friend"
        hb.text(dn["with_initials"], state.initials(name))
        near = [] if full else (w.get("near") or [])
        if w.get("waiting"):
            title, text = "%s is on the waitlist" % name, "Join them: people are moved in oldest first when mats free up."
        elif w.get("spot"):
            title = "%s is going, on mat %s" % (name, w["spot"])
            text = ("Pick a mat next to theirs:" if near else
                    "The class is full: join the waitlist and you'll be moved in when a mat frees up." if full else
                    "The mats right next to theirs are taken, but any free mat works.")
        else:
            title, text = "%s is going" % name, "Book any mat and say hi before class."
        hb.text(dn["with_title"], title)
        hb.text(dn["with_text"], text)
        self.near_panel.visible = bool(near)
        self.near_panel.items = [{"group": "near", "key": x, "label": "Mat " + x, "icon": "mat", "on": x == self.spot, "host": self}
                                 for x in near]

    def chip(self, group, key):
        self.pick_spot(key)

    def chip_panel_for(self, group):
        return self.near_panel

    # ---- choices
    def pick_spot(self, spot):
        self.spot = None if self.spot == spot else spot
        self.draw_book()

    def pick_pass(self, pid):
        self.pass_id = pid
        k = state.focus_key()
        self.draw_book()
        state.refocus(self.passes_panel, k)

    # ---- actions
    @handle("book_button", "click")
    def book_button_click(self, **event_args):
        self.book_button.enabled = self.room_button.enabled = False
        full = (self.d["class"].get("left") or 0) <= 0
        hours = int(self.wl_box.selected_value or 0) if full else 0
        try:
            b = hb.book(self.d["class"], self.pass_id if self.d.get("passes") else None, self.spot, hours)
        finally:
            self.book_button.enabled = self.room_button.enabled = True
        if b:
            self.spot = None
        if b or state.me():
            self.load()  # also when it didn't work: someone may have taken that mat in the meantime (a free one stays chosen)

    @handle("room_button", "click")
    def room_button_click(self, **event_args):
        b = self.d.get("booking")
        if not b or b["status"] != "booked":
            self.book_button_click()
            return
        self.room_button.enabled = False
        spot = self.spot
        try:
            r = state.call("change_mat", b["id"], spot)
        finally:
            self.room_button.enabled = True
        self.spot = None
        if r:
            state.toast("Mat %s is yours now." % spot, "ok")
        self.load()  # also after "someone just took that mat": the room shows who is where now

    @handle("wl_box", "change")
    def wl_box_change(self, **event_args):
        state.store_set("wl-hours", self.wl_box.selected_value)

    @handle("cutoff_box", "change")
    def cutoff_box_change(self, **event_args):
        if state.call("waitlist_cutoff", self.d["booking"]["id"], int(self.cutoff_box.selected_value or 0)):
            state.toast("Saved.", "ok")
        self.load()

    @handle("wlask_box", "change")
    def wlask_box_change(self, **event_args):
        state.store_set("wl-ask", bool(self.wlask_box.selected_value))
        hb.text(self.dom_nodes["wlask_note"], hb.ASK_NOTE[bool(self.wlask_box.selected_value)])

    @handle("ask_box", "change")
    def ask_box_change(self, **event_args):
        if state.call("waitlist_ask", self.d["booking"]["id"], bool(self.ask_box.selected_value)):
            state.toast("Saved.", "ok")
        self.load()

    @handle("take_button", "click")
    def take_button_click(self, **event_args):
        self._answer(True)

    @handle("pass_button", "click")
    def pass_button_click(self, **event_args):
        self._answer(False)

    def _answer(self, take):
        self.take_button.enabled = self.pass_button.enabled = False
        try:
            hb.offer(self.d["booking"], take)
        finally:
            self.take_button.enabled = self.pass_button.enabled = True
        self.load()  # also when it was too late: the page shows how it stands now

    @handle("join_button", "click")
    def join_button_click(self, **event_args):
        hb.join_online(self.d["class"])

    @handle("weekly_button", "click")
    def weekly_button_click(self, **event_args):
        if hb.usual(self.d["class"], self.spot):
            self.spot = None
            self.load()

    @handle("usual_button", "click")
    def usual_button_click(self, **event_args):
        if hb.usual(self.d["class"], (self.d.get("booking") or {}).get("spot")):
            self.load()

    def _booking(self):
        b = dict(self.d["booking"])
        b["class"] = self.d["class"]
        return b

    @handle("cancel_button", "click")
    def cancel_button_click(self, **event_args):
        if hb.cancel(self._booking()):
            self.load()

    @handle("leave_button", "click")
    def leave_button_click(self, **event_args):
        if hb.cancel(self._booking()):
            self.load()

    @handle("invite_button", "click")
    def invite_button_click(self, **event_args):
        hb.invite(self._booking())

    @handle("ask_button", "click")
    def ask_button_click(self, **event_args):
        if hb.ask_kindness(self._booking()):
            self.load()

    @handle("ics_button", "click")
    def ics_button_click(self, **event_args):
        hb.ics(self.d["class"])

    @handle("reflect_button", "click")
    def reflect_button_click(self, **event_args):
        if hb.reflect(self._booking()):
            self.load()

    @handle("roster_button", "click")
    def roster_button_click(self, **event_args):
        if hb.roster(self.id):
            self.load()

    @handle("tfollow_button", "click")
    def tfollow_button_click(self, **event_args):
        t = self.d["teacher"]
        r = state.call("toggle_follow", "teacher", t["id"])
        if r is None:
            return
        f = self.d["follows"]["teachers"]
        if r.get("following") and t["id"] not in f:
            f.append(t["id"])
        elif not r.get("following") and t["id"] in f:
            f.remove(t["id"])
        state.toast("You'll see %s's classes under \"Following\"." % hb.first_name(t["name"]) if r.get("following") else "Unfollowed.")
        self.draw()
