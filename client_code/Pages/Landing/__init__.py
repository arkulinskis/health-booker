from anvil import *

from ._anvil_designer import LandingTemplate
from ... import hb, router, state

# The app's video on the Addanapp YouTube channel (APP_MAKER/youtube/manifest.json), shown in the Watch section.
YT_VIDEO = "FGpbBzg4idg"
# The step-by-step how-to video, shown next to the pitch in the Watch section.
YT_HOWTO = "2ceI3SPvdns"

# Shown only when no class is coming up; the caption says it is an example.
EXAMPLE = {"rows": 4, "cols": 5, "blocked": ["D5"], "taken": ["A2", "A4", "B1", "B3", "B4", "C2", "C5", "D3"]}


class Landing(LandingTemplate):
    """#landing (Persuade): students and studio owners. The hero is the next class with free mats
    in 3D (open_room; a labelled example when nothing is on): tapping a mat opens that class with it chosen. The Watch
    section plays the YouTube video only when pressed; then features, "what studios told us", steps and questions.
    Static copy lives in the template."""

    def __init__(self, args=(), **properties):
        super().__init__(**properties)
        me = state.me()
        self.guest_cta.visible = not me
        self.member_cta.visible = bool(me)
        self.dom_nodes["yt_cover"].addEventListener("click", self._play)
        self.dom_nodes["yt_cover_howto"].addEventListener("click", self._play_howto)

    @handle("", "show")
    def form_show(self, **event_args):
        if getattr(self, "_drawn", False):
            return
        self._drawn = True
        self.room3d.sketch(EXAMPLE, EXAMPLE["taken"], 9)
        d = None
        try:
            d = state.call_quiet("open_room")
        except Exception as e:  # the example room says it is an example: the page never waits for this
            print("open_room failed: %r" % (e,))
        self._room(d)

    def _room(self, d):
        dn = self.dom_nodes
        if not d:
            self.room3d.draw(EXAMPLE, EXAMPLE["taken"], 9, "sage", on_pick=lambda spot: router.go("discover"))
            hb.text(dn["cap_title"], "An example room")
            hb.text(dn["cap_sub"], "Nine people coming, ten mats free")
            return
        c = d["class"]
        s = c["studio"]
        hb.text(dn["cap_title"], c["title"])
        hb.text(dn["cap_sub"], "%s, %s%s. %s." % (s["name"], hb.when(c["start"]), " (example studio)" if d.get("demo") else "", hb.spots(c)[0]))
        hb.text(dn["cap_cta"], "Choose a mat")
        state.set_attr(self.cap_link, "href", router.href("class", c["id"]))
        self.room3d.draw(d["room"], d["taken"], c.get("booked"), s.get("accent"), on_pick=lambda spot: router.go("class", c["id"], "mat", spot))

    def _play(self, event):
        """Swap the video's cover for YouTube's player (privacy-enhanced); nothing loads from YouTube before this click."""
        self.dom_nodes["yt_frame"].innerHTML = (
            '<iframe src="https://www.youtube-nocookie.com/embed/' + YT_VIDEO + '?autoplay=1&rel=0&playsinline=1" '
            'title="ArviBook video" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen '
            'referrerpolicy="strict-origin-when-cross-origin"></iframe>')

    def _play_howto(self, event):
        """Swap the how-to video's cover for YouTube's player (privacy-enhanced); nothing loads from YouTube before this click."""
        self.dom_nodes["yt_frame_howto"].innerHTML = (
            '<iframe src="https://www.youtube-nocookie.com/embed/' + YT_HOWTO + '?autoplay=1&rel=0&playsinline=1" '
            'title="ArviBook how-to video" allow="autoplay; encrypted-media; picture-in-picture; fullscreen" allowfullscreen '
            'referrerpolicy="strict-origin-when-cross-origin"></iframe>')
