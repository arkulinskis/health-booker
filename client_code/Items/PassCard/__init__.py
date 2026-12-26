from anvil import *

from ._anvil_designer import PassCardTemplate
from ... import hb, router, state


class PassCard(PassCardTemplate):
    """A pass in the wallet: studio, credits left, dates, pay (at the desk or by card), pause a membership, stop or restart one
    that renews by card, change that card. item = {p, host}."""

    def __init__(self, **properties):
        super().__init__(**properties)
        p: dict = self.item["p"]
        s: dict = p.get("studio") or {}
        d = self.dom_nodes
        live = p.get("state") in ("active", "paused")
        hb.set_acc(self.card, s.get("accent"))
        self.card.classes["dim"] = not live
        hb.text(d["studio"], s.get("name"))
        st = p.get("state") or ""
        hb.text(d["state_badge"], st[:1].upper() + st[1:])
        d["state_badge"].className = "ui-badge " + {"active": "good", "paused": "warn"}.get(st, "")
        cs = p.get("card_state") or ""
        if cs == "past_due":
            hb.text(d["state_badge"], "Payment failed")
            d["state_badge"].className = "ui-badge bad"
        hb.text(d["name"], p["name"])
        if p.get("unlimited"):
            hb.text(d["big"], "Unlimited")
            hb.text(d["of"], "")
        else:
            hb.text(d["big"], p.get("credits_left"))
            hb.text(d["of"], " of %s left" % p.get("credits_total"))
        hb.text(d["dates"], ("Paused until %s · " % hb.full_date(p.get("paused_until")) if st == "paused" else "") +
                ("Refunded. " if st == "refunded" else "") +
                ("Renews on " if live and p.get("renews") and cs == "active" else "Valid until " if live else "Ended ") + hb.full_date(p.get("expires")) +
                (". The last payment didn't go through: change your card to keep it." if cs == "past_due" else
                 ". It ends then and won't renew." if cs == "ending" and live else ""))
        near = [x for x in p.get("neighbours") or [] if x != s.get("name")]
        hb.text(d["near"], ("Also takes you to " + ", ".join(near)) if near else "")
        d["near"].hidden = not near
        self.pay.visible = not p.get("paid") and live
        hb.text(d["pay_text"], "To pay: " + hb.money(p.get("price")) + ("" if p.get("can_card") else ", at the desk"))
        self.card_button.visible = self.pay.visible and bool(p.get("can_card"))
        self.stop_button.visible = bool(p.get("renews")) and cs in ("active", "past_due", "ending") and live
        self.stop_button.text = "Renew it again" if cs == "ending" else "Stop renewing"
        self.portal_button.visible = bool(p.get("renews")) and cs in ("active", "past_due")
        self.pause_button.visible = bool(p.get("can_pause"))
        state.set_attr(self.book_link, "href", router.href("studio", s.get("slug")))

    @handle("card_button", "click")
    def card_button_click(self, **event_args):
        self.card_button.enabled = False
        if not hb.pay_card(pass_id=self.item["p"]["id"]):
            self.card_button.enabled = True

    @handle("stop_button", "click")
    def stop_button_click(self, **event_args):
        self.item["host"].renewal(self.item["p"])

    @handle("portal_button", "click")
    def portal_button_click(self, **event_args):
        from anvil.js import window
        r = state.call("card_portal", self.item["p"]["id"])
        if r:
            window.location.href = r["url"]

    @handle("pause_button", "click")
    def pause_button_click(self, **event_args):
        self.item["host"].pause(self.item["p"])
