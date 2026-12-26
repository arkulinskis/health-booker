from anvil import *

from ._anvil_designer import PaidTemplate
from ... import hb, router, state


class Paid(PaidTemplate):
    """#paid/<Stripe checkout session>: back from Stripe. The server asks Stripe what happened and hands out the pass once;
    reloading this page or opening it on another device shows the same answer. Server: card_confirm."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        self.sid = args[0] if args else ""
        self.load()

    def load(self):
        r: dict = state.call_quiet("card_confirm", self.sid) or {"ok": False, "error": "We couldn't reach the server. Your payment is safe: try again in a moment."}
        ok = bool(r.get("ok"))
        d = self.dom_nodes
        d["icon"].className = "ic ic-" + ("check" if ok else "clock" if r.get("state") == "open" else "info")
        self.again_button.visible = not ok and r.get("state") in (None, "open")
        self.class_link.visible = self.studio_link.visible = ok
        self.test_note.visible = ok and bool(r.get("test"))
        if not ok:
            hb.text(d["title"], "Not finished yet" if r.get("state") == "open" else "No pass from this payment")
            hb.text(d["text"], r.get("error"))
            return
        p: dict = r["pass_"]
        s: dict = p.get("studio") or {}
        hb.text(d["title"], "Paid. Your pass is ready.")
        hb.text(d["text"], "%s at %s, %s %s. Valid until %s." % (p["name"], s.get("name"), hb.money(r["amount"]), r["currency"], hb.full_date(p["expires"])) +
                (" It renews on that day, until you stop it in your wallet." if p.get("renews") else ""))
        c = state.store_dict("pay-class")
        self.class_link.visible = bool(c)
        if c:
            state.set_attr(self.class_link, "href", router.href("class", c["id"]))
            hb.text(d["class_text"], "Book " + str(c["title"]))
        state.set_attr(self.studio_link, "href", router.href("studio", s.get("slug")))
        hb.text(d["studio_text"], "See classes at " + (s.get("name") or "the studio"))

    @handle("again_button", "click")
    def again_button_click(self, **event_args):
        self.load()
