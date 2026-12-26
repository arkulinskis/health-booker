from anvil import *
from anvil.js import window

from ._anvil_designer import CardPayTemplate
from ... import hb, router, state


class CardPay(CardPayTemplate):
    """Back office > Pricing > Card payments. The studio connects its own Stripe account (Stripe's form, never ours), sees
    whether it may take cards, and the payments made through ArviBook. Addresses: .../cards, .../cards-done (back from
    Stripe), .../cards-again (Stripe's link ran out). Server: cards_state, cards_connect, cards_stop, card_check."""

    def __init__(self, slug="", studio=None, how="", **properties):
        super().__init__(**properties)
        self.slug = slug
        self.studio: dict = studio or {}
        state.set_attr(self.back_link, "href", router.href("manage", slug, "pricing"))
        self.how = how
        self.load(how == "done")

    def load(self, check=False):
        d = state.call("cards_state", self.slug, check)
        if d is None:
            return
        self.d: dict = d
        dn = self.dom_nodes
        st = d["status"]
        on, owner = d["on"] and not d["demo"], bool(d["owner"])
        self.test_note.visible = bool(d["test"])
        self.new_part.visible = on and not st
        self.country_field.visible = self.connect_button.visible = owner
        self.open_part.visible = on and bool(st)
        if not d["on"]:
            say = "Card payments aren't switched on in ArviBook yet. Until then students pay at your studio and your desk marks it, like today."
        elif d["demo"]:
            say = "This is an example studio, so it can't take real cards. In your own studio you connect your Stripe account here."
        elif st == "active":
            say = "On. Students can pay by card, in %s, and can still choose to pay at the studio." % d["currency"]
        elif st:
            say = "Almost there: Stripe still needs something, or is checking your details."
        elif not owner:
            say = "Only the studio's owner can switch this on."
        else:
            say = "Students pay for passes and memberships online. The money goes straight to your own Stripe account, and Stripe takes its card fee there. ArviBook adds nothing."
        hb.text(dn["say"], say)
        hb.text(dn["note"], d.get("note") or ("That link from Stripe ran out. Press Continue at Stripe for a new one." if self.how == "again" and st == "waiting" else ""))
        dn["note"].hidden = not dn["note"].textContent
        self.go_button.visible = owner and st == "waiting"
        self.check_button.visible = bool(st)
        self.stop_button.visible = owner and bool(st)
        if owner and not self.country_box.items:
            self.country_box.items = [(name, code) for code, name in d["countries"]]
            self.country_box.selected_value = "CA"
        pays = d["payments"]
        self.pays_part.visible = bool(pays) or st == "active"
        self.no_pays.visible = not pays
        word = {"paid": ("Paid", "good"), "refunded": ("Refunded", "warn"), "disputed": ("Disputed", "bad"), "failed": ("Failed", "bad"), "expired": ("Not finished", ""), "check": ("Look at this", "bad")}
        self.pays_panel.items = [{"title": p["who"], "who": p["who"], "sub": "%s · %s%s" % (p["name"], hb.ago(p["created"]), ". " + p["note"] if p.get("note") else ""),
                                  "amount": "%s %s" % (hb.money(p["amount"]), p["currency"]), "badge": word.get(p["status"], (p["status"].replace("_", " "), ""))[0],
                                  "badge_cls": word.get(p["status"], ("", ""))[1], "id": p["id"],
                                  "action": "Check with Stripe" if p["status"] == "paid" else None, "on_action": self._check} for p in pays]

    def _check(self, item):
        r = state.call("card_check", item["id"])
        if r:
            state.toast("Stripe says: %s." % r["payment"]["status"].replace("_", " "), "ok")
            self.load()

    def _go(self, button):
        button.enabled = False
        r = state.call("cards_connect", self.slug, self.country_box.selected_value or "CA")
        if r:
            window.location.href = r["url"]
        else:
            button.enabled = True

    @handle("connect_button", "click")
    def connect_button_click(self, **event_args):
        self._go(self.connect_button)

    @handle("go_button", "click")
    def go_button_click(self, **event_args):
        self._go(self.go_button)

    @handle("check_button", "click")
    def check_button_click(self, **event_args):
        self.how = ""
        self.load(True)

    @handle("stop_button", "click")
    def stop_button_click(self, **event_args):
        if confirm("Students can only pay at the studio from now on. Your Stripe account stays yours. Memberships that renew by card keep renewing until you cancel them in Stripe.",
                   title="Stop taking cards in ArviBook?", buttons=[("Keep it on", False), ("Stop", True)], role="app-dialog") and state.call("cards_stop", self.slug):
            state.toast("Card payments are off.")
            self.load()
