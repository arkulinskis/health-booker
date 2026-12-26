from anvil import *

from ._anvil_designer import ShopTemplate
from ... import hb, state


class Shop(ShopTemplate):
    """Choose and get a pass: paid at the studio (buy_product; closes with the new pass dict) or, where the studio takes
    cards, on Stripe's page (hb.pay_card leaves the app). products come from the server with .eligible, cards = Cards.offer."""

    def __init__(self, studio=None, products=None, klass=None, cards=None, **properties):
        super().__init__(**properties)
        self.cards: dict = cards or {}
        self.klass = klass
        self.studio: dict = studio or {}
        self.products = products or []
        ok = [p for p in self.products if p.get("eligible")]
        intro = [p for p in ok if p.get("intro_only")]
        self.pick = (intro or ok or [None])[0]
        hb.text(self.dom_nodes["lead"], ("To book %s, you need a pass for %s." % (klass["title"], self.studio.get("name")))
                if klass else "Passes for %s." % self.studio.get("name"))
        self.draw()

    def draw(self):
        pid = self.pick["id"] if self.pick else None
        self.products_panel.items = [{"p": p, "on": p["id"] == pid, "host": self} for p in self.products]
        p: dict = self.pick or {}
        price = p.get("price") or 0
        card = bool(self.cards.get("on")) and price >= 1
        self.get_button.enabled = self.pick is not None
        self.card_button.visible = card
        self.card_button.text = "Pay %s by card" % hb.money(price)
        self.get_button.text = "Get this pass" if not card else "Pay at the studio"
        self.get_button.role = ["btn", "ic-ticket"] if card else ["btn", "btn-primary", "ic-ticket"]
        name = self.studio.get("name") or "the studio"
        if not price:
            say = "This one is free."
        elif not card:
            say = "You pay %s at your first visit (card, cash or e-Transfer). No fees on top." % name
        elif p.get("renews"):
            say = ("By card it renews every %s until you stop it in your wallet, and you keep it until the day you paid for. Paid at the studio, "
                   "it runs once and ends." % hb.plural(p.get("days") or 30, "day"))
        else:
            say = "The payment goes straight to %s through Stripe, and you type your card on Stripe's page. No fees on top." % name
        hb.text(self.dom_nodes["hint"], say)
        self.test_note.visible = card and bool(self.cards.get("test"))

    def choose(self, p):
        self.pick = p
        k = state.focus_key()
        self.draw()
        state.refocus(self.products_panel, k)

    @handle("get_button", "click")
    def get_button_click(self, **event_args):
        if not self.pick:
            return
        self.get_button.enabled = False
        try:
            r = state.call("buy_product", self.pick["id"], self.studio.get("slug"))
        finally:
            self.get_button.enabled = True
        if r:
            state.toast("Pass added to your wallet. Pay at the desk on your first visit." if self.pick.get("price")
                        else "Pass added to your wallet.", "ok")
            self.raise_event("x-close-alert", value=r["pass_"])

    @handle("card_button", "click")
    def card_button_click(self, **event_args):
        self.card_button.enabled = self.get_button.enabled = False
        if not hb.pay_card(self.pick["id"], self.studio.get("slug"), klass=self.klass):
            self.card_button.enabled = self.get_button.enabled = True

    @handle("cancel_button", "click")
    def cancel_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=None)
