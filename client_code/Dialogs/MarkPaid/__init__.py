from anvil import *

from ._anvil_designer import MarkPaidTemplate
from ... import state


class MarkPaid(MarkPaidTemplate):
    """The desk marks a pass paid (mark_paid), or a late fee (fee = the booking), with how it was paid. True when done."""

    def __init__(self, pass_id=None, fee=None, **properties):
        super().__init__(**properties)
        self.pass_id = pass_id
        self.fee = fee
        self.comp_button.visible = fee is None  # a fee is waived with a reason instead

    def _paid(self, method):
        if state.call("fee_paid", self.fee, method) if self.fee else state.call("mark_paid", self.pass_id, method):
            state.toast("Marked paid.", "ok")
            self.raise_event("x-close-alert", value=True)

    @handle("card_button", "click")
    def card_button_click(self, **event_args):
        self._paid("card")

    @handle("cash_button", "click")
    def cash_button_click(self, **event_args):
        self._paid("cash")

    @handle("etransfer_button", "click")
    def etransfer_button_click(self, **event_args):
        self._paid("e-transfer")

    @handle("comp_button", "click")
    def comp_button_click(self, **event_args):
        self._paid("comp")

    @handle("close_button", "click")
    def close_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=False)
