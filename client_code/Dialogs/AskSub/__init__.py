from anvil import *

from ._anvil_designer import AskSubTemplate
from ... import hb, state


class AskSub(AskSubTemplate):
    """Ask colleagues to cover a class (request_sub): the teacher, or the owner or desk for a teacher who is ill. Then says who
    was asked: only teachers who do this style and have no class at that time. Closes with True when sent."""

    def __init__(self, class_id=None, teacher=None, **properties):
        super().__init__(**properties)
        self.class_id = class_id
        self.sent = False
        self.done_part.visible = False
        hb.text(self.dom_nodes["lead"], ("For %s. " % teacher if teacher else "") +
                "We ask the teachers here who do this style and are free then. They see it in ArviBook. The first yes takes the class, and the schedule and the pay follow.")

    @handle("send_button", "click")
    def send_button_click(self, **event_args):
        self.send_button.enabled = False
        r = state.call("request_sub", self.class_id, self.reason_box.text or "")
        self.send_button.enabled = True
        if not r:
            return
        self.sent = True
        self.ask_part.visible = self.send_button.visible = False
        self.done_part.visible = True
        self.close_button.text = "Done"
        names = r.get("asked") or []
        hb.text(self.dom_nodes["done_title"], "Asked %s" % hb.plural(len(names), "teacher") if names else "Nobody can cover it")
        hb.text(self.dom_nodes["done_text"], (", ".join(names) + ". You hear from us here when someone says yes.") if names else
                "No other teacher here does this style and is free then. The owner knows: change the teacher or cancel the class in the schedule.")

    @handle("close_button", "click")
    def close_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=self.sent)
