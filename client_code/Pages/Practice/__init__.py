import json

from anvil import *
from anvil.js import window

from ._anvil_designer import PracticeTemplate
from ... import hb, router, state

TABS = ["upcoming", "journal", "wallet", "following"]


class Practice(PracticeTemplate):
    """#practice[/journal|wallet|following]: the student's home. Upcoming bookings (cancel, calendar), the journal
    (12-week heatmap, styles, mood after class, reflections), the wallet (passes at every studio, pause a membership,
    friend passes) and who they follow. One server call: my_practice; stats are worked out in local time (HBD.stats)."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        self.tab = args[0] if args and args[0] in TABS else "upcoming"
        self.load()

    def load(self):
        d = state.call("my_practice")
        if d is None:
            return
        self.d: dict = d
        self.draw()

    def draw(self):
        d, dn = self.d, self.dom_nodes
        me = state.me() or {}
        hist = [{"start": b["class"]["start"], "minutes": b["class"].get("minutes") or 0, "mood": b.get("mood")} for b in d["history"]]
        s = json.loads(window.HBD.stats(json.dumps(hist)))
        hb.text(dn["hello"], "Hello %s. Your classes, your journal and your passes at every studio." % hb.first_name(me.get("name")))
        self._draw_next()
        hb.text(dn["k_month"], s["month"])
        hb.text(dn["k_streak"], s["streak"])
        hb.text(dn["k_streak_word"], ("week" if s["streak"] == 1 else "weeks") + " in a row")
        hb.text(dn["k_hours"], hb.one_dp(s["hours"]))
        self.mood_bit.visible = bool(s["mood"])
        hb.text(dn["k_mood"], hb.MOODS[int(round(s["mood"])) - 1].lower() if s["mood"] else "")
        live = [p for p in d["passes"] if p.get("state") in ("active", "paused")] + (d.get("brought") or [])
        hb.text(dn["n_upcoming"], len(d["upcoming"]) or "")
        dn["n_upcoming"].hidden = not d["upcoming"]
        hb.text(dn["n_wallet"], len(live) or "")
        dn["n_wallet"].hidden = not live
        for name in TABS:
            getattr(self, "tab_" + name).classes["on"] = name == self.tab
            getattr(self, name + "_part").visible = name == self.tab
        getattr(self, "_draw_" + self.tab)()

    def _draw_next(self):
        """The next class: when and where, and its real room with your mat in it."""
        d, dn = self.d, self.dom_nodes
        nxt = [b for b in d["upcoming"] if b["status"] == "booked"][:1]
        room = d.get("next_room")
        self.next_part.visible = bool(nxt)
        self.scene.visible = bool(nxt and room)
        self.top.classes["has-scene"] = bool(nxt and room)
        us = d.get("usuals") or []
        self.usual_part.visible = bool(us)
        self.usual_panel.items = [{"u": u, "host": self} for u in us]
        if not nxt:
            return
        c = nxt[0]["class"]
        s = c.get("studio") or {}
        hb.text(dn["next_when"], hb.when(c["start"]))
        hb.text(dn["next_title"], c["title"])
        dn["next_title"].setAttribute("href", router.href("class", c["id"]))
        spot = nxt[0].get("spot") or ""
        hb.text(dn["next_where"], "%s%s · %s" % (s.get("name") or "", ", " + s["address"] if s.get("address") else "", "Mat " + spot if spot else "Any free mat"))
        if room:
            self.room3d.draw(room, room["taken"], c.get("booked"), s.get("accent"), spot)

    def usual(self, c, spot):
        if hb.usual(c, spot):
            self.load()

    @handle("calendar_button", "click")
    def calendar_button_click(self, **event_args):
        r = state.call("calendar_link")
        if r:
            from ...Dialogs.CalendarLink import CalendarLink
            hb.ask(CalendarLink(cal=r))

    def _draw_upcoming(self):
        rows = [{"c": b["class"], "b": b, "mine": b["status"], "mode": "upcoming", "host": self} for b in self.d["upcoming"]]
        self.up_panel.items = hb.by_day(rows)
        self.no_upcoming.visible = not rows

    def _draw_journal(self):
        h = self.d["history"]
        self.no_journal.visible = not h
        self.journal_body.visible = bool(h)
        if not h:
            return
        counts: dict = {}
        styles: dict = {}
        for b in h:
            k = hb.day_key(b["class"]["start"])
            counts[k] = counts.get(k, 0) + 1
            st = b["class"].get("style") or ""
            styles[st] = styles.get(st, 0) + 1
        self.heat_chart.draw("heat", {"counts": counts})
        top = sorted(styles.keys(), key=lambda k: -styles[k])[:6]
        self.styles_chart.draw("hbars", {"rows": [{"label": k, "value": styles[k]} for k in top]})
        moods = [b for b in h if b.get("mood")][:15]
        moods.reverse()
        self.mood_card.visible = len(moods) >= 2
        if len(moods) >= 2:
            hb.text(self.dom_nodes["mood_note"], "Your last %d reflections. Hover a dot for the class." % len(moods))
            self.mood_chart.draw("mood", {"points": [{"mood": b["mood"], "label": "%s, %s" % (b["class"]["title"], hb.date(b["class"]["start"]))}
                                                     for b in moods]})
        self.entries_panel.items = [{"b": b, "host": self} for b in h]

    def _draw_wallet(self):
        d = self.d
        self.passes_panel.items = [{"p": p, "host": self} for p in d["passes"]]
        came = d.get("brought") or []
        self.no_passes.visible = not d["passes"] and not came
        self.brought_part.visible = bool(came)
        self.brought_panel.items = [{"title": b.get("pass") or "Your details", "sub": "%s%s%s" % (b["studio"], " · " + b["left"] if b.get("left") else "",
                                     " · until " + hb.full_date(b["expires"]) if b.get("expires") else ""),
                                     "action": "Put it in my wallet", "action_role": ["btn-primary"], "id": b["id"], "on_action": self._claim} for b in came]
        self.late_part.visible = bool(d["late"])
        self.late_panel.items = [self._late_item(b) for b in d["late"]]
        self.friends_panel.items = [{"title": f["studio"], "sub": "Created " + hb.ago(f.get("created")),
                                     "badge": "Claimed" if f.get("claimed") else "", "badge_cls": "good",
                                     "action": None if f.get("claimed") else "Copy link", "action_role": ["ic-copy"],
                                     "code": f["code"], "on_action": self._copy_gift} for f in d["friend_passes"]]

    def _late_item(self, b):
        kind = "Late cancel" if b["status"] == "late" else "No-show"
        asked = b.get("kindness") or ""
        badge, cls = {"ask": ("Asked the studio", "warn"), "kept": ("Studio kept it", ""),
                      "forgiven": ("Forgiven", "good")}.get(asked, (kind, "warn" if b["status"] == "late" else "bad"))
        return {"title": b["class"]["title"], "b": b,
                "sub": "%s · %s%s" % ((b["class"].get("studio") or {}).get("name"), hb.date(b["class"]["start"]), (" · " + kind) if asked else ""),
                "badge": badge, "badge_cls": cls, "action": "Ask to forgive" if b.get("can_ask") else None,
                "action_role": ["ic-heart"], "on_action": self._ask}

    def _ask(self, item):
        if hb.ask_kindness(item["b"]):
            self.load()

    def _draw_following(self):
        self.follow_panel.items = [{"f": f} for f in self.d["follows"]]
        self.no_follows.visible = not self.d["follows"]

    # ---- actions
    def _claim(self, item):
        if state.call("brought_claim", item["id"]):
            state.toast("It's in your wallet now.", "ok")
            self.load()

    def renewal(self, p):
        on = p.get("card_state") == "ending"
        end = hb.full_date(p.get("expires"))
        text = "Your card is charged %s on %s, and then each time it renews." % (hb.money(p.get("price")), end) if on else "You keep it until %s, the day you've paid for. Nothing is charged after that." % end
        if confirm(text, title="Renew it again?" if on else "Stop renewing?", role="app-dialog", buttons=[("Leave it as it is", False), ("Yes, renew it" if on else "Yes, stop", True)]):
            if state.call("membership_renewal", p["id"], on):
                state.toast("It renews again on %s." % end if on else "Stopped. It's yours until %s." % end, "ok")
                self.load()

    def offer_row(self, b, take):
        hb.offer(b, take)
        self.load()  # also when it didn't work: the mat may have gone to the next person

    def _copy_gift(self, item):
        hb.copy(hb.link("#gift/" + item["code"]), "Friend pass link copied.")

    def cancel_row(self, b):
        if hb.cancel(b):
            self.load()

    def book_row(self, c, button):
        pass

    def reflect(self, b):
        if hb.reflect(b):
            self.load()

    def pause(self, p):
        from ...Dialogs.Pause import Pause
        if hb.ask(Pause(pass_id=p["id"])):
            self.load()
