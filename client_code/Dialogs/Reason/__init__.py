from anvil import *

from ._anvil_designer import ReasonTemplate
from ... import hb, state


class Reason(ReasonTemplate):
    """One short text (why a fee is waived, why a credit goes back). Closes with the text, or None."""

    def __init__(self, title="", body="", ok="Save", placeholder="", least=3, **properties):
        super().__init__(**properties)
        self.least = least
        hb.text(self.dom_nodes["title"], title)
        hb.text(self.dom_nodes["body"], body)
        self.ok_button.text = ok
        self.text_box.placeholder = placeholder

    @handle("text_box", "pressed_enter")
    @handle("ok_button", "click")
    def ok_button_click(self, **event_args):
        v = (self.text_box.text or "").strip()
        if len(v) < self.least:
            state.toast("Write a few words first.", "error")
            state.focus(self.text_box)
            return
        self.raise_event("x-close-alert", value=v)

    @handle("close_button", "click")
    def close_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=None)
