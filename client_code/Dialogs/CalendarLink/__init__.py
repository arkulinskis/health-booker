from anvil import *
from anvil.js import window

from ._anvil_designer import CalendarLinkTemplate
from ... import hb, state

REMIND = [("No reminder", 0), ("1 hour before", 60), ("2 hours before", 120), ("12 hours before", 720), ("The day before", 1440)]


class CalendarLink(CalendarLinkTemplate):
    """The private calendar link (Weekly.calendar_link / calendar_set): add it once, it keeps itself up to date."""

    def __init__(self, cal=None, **properties):
        super().__init__(**properties)
        self.remind_box.items = REMIND
        self.draw(cal or {})

    def draw(self, cal):
        self.off_part.visible = not cal.get("on")
        self.on_part.visible = bool(cal.get("on"))
        if not cal.get("on"):
            return
        self.url = cal["origin"] + cal["path"]
        web = "webcal://" + self.url.split("://", 1)[1]
        state.set_attr(self.open_link, "href", web)
        state.set_attr(self.google_link, "href", "https://calendar.google.com/calendar/r?cid=" + str(window.encodeURIComponent(web)))
        self.remind_box.selected_value = cal.get("remind")

    def _set(self, action, remind=None, message=None):
        r = state.call("calendar_set", action, remind)
        if r:
            self.draw(r["cal"])
            if message:
                state.toast(message, "ok")

    @handle("on_button", "click")
    def on_button_click(self, **event_args):
        self._set("on")

    @handle("copy_button", "click")
    def copy_button_click(self, **event_args):
        hb.copy(self.url, "Calendar link copied.")

    @handle("remind_box", "change")
    def remind_box_change(self, **event_args):
        self._set("remind", self.remind_box.selected_value, "Reminder saved.")

    def new_click(self, event):
        self._set("new", None, "New link made. The old one no longer works.")

    def off_click(self, event):
        self._set("off", None, "Calendar link switched off.")

    @handle("close_button", "click")
    def close_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=None)
