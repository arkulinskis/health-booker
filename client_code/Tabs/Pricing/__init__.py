from anvil import *

from ._anvil_designer import PricingTemplate
from ... import hb, router, state


class Pricing(PricingTemplate):
    """Back office > Pricing: the passes for sale (intro offers, drop-ins, packs, memberships), how many sold, edit or
    hide them. Server: manage_products, save_product."""

    def __init__(self, slug="", studio=None, **properties):
        super().__init__(**properties)
        self.slug = slug
        state.set_attr(self.cards_link, "href", router.href("manage", slug, "cards"))
        state.set_attr(self.near_link, "href", router.href("manage", slug, "neighbours"))
        hb.text(self.dom_nodes["near_text"], "One pass for you and other studios near you, with a split you all agree on.")
        self.load()

    def load(self):
        d = state.call("manage_products", self.slug)
        if d is None:
            return
        self.d: dict = d
        on = bool(d.get("cards_on"))
        hb.text(self.dom_nodes["pay_say"], "Students pay you by card or at the desk; ArviBook takes nothing." if on else "Students pay you at the desk; ArviBook takes nothing.")
        hb.text(self.dom_nodes["cards_text"], "On: the money goes straight to your Stripe account." if on else "Let students pay online, straight to your own Stripe account.")
        self.products_panel.items = [{"p": p, "host": self} for p in d["products"]]

    def edit(self, p):
        from ...Dialogs.ProductForm import ProductForm
        if hb.ask(ProductForm(slug=self.slug, product=p, kinds=self.d["kinds"])):
            self.load()

    @handle("new_button", "click")
    def new_button_click(self, **event_args):
        self.edit(None)
