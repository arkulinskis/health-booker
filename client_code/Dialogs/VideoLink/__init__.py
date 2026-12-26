from anvil import *
from anvil.js import window

from ._anvil_designer import VideoLinkTemplate
from ... import hb, state


class VideoLink(VideoLinkTemplate):
    """The studio's video link, as a real link (so no pop-up blocker is in the way), with the website it opens."""

    def __init__(self, url="", title="", staff=False, **properties):
        super().__init__(**properties)
        self.url = url
        hb.text(self.dom_nodes["title"], title)
        hb.text(self.dom_nodes["host"], "Opens %s in a new tab." % hb.loose(window).URL.new(url).hostname)
        hb.text(self.dom_nodes["note"], "Students see this link from one hour before class, once their pass is paid." if staff
                else "This link is for you. Please don't pass it on: the class has a set number of places.")
        state.set_attr(self.open_link, "href", url)

    @handle("copy_button", "click")
    def copy_button_click(self, **event_args):
        hb.copy(self.url)

    @handle("close_button", "click")
    def close_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=None)
