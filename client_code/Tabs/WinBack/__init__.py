from anvil import *

from ._anvil_designer import WinBackTemplate
from ... import hb, router, state


class WinBack(WinBackTemplate):
    """Back office > Clients > Win people back: who came every week and stopped. ArviBook sends nothing: the owner copies a
    note in English or French (Dialogs/WinNote). People who opted out of news aren't listed. Server: win_back."""

    def __init__(self, slug="", studio=None, how="", **properties):
        super().__init__(**properties)
        self.slug = slug
        self.studio: dict = studio or {}
        state.set_attr(self.back_link, "href", router.href("manage", slug, "clients"))
        d = state.call("win_back", slug)
        if d is None:
            return
        self.panel.items = [{"title": p["name"], "who": p["name"], "p": p, "action": "Write a note", "action_role": ["ic-chat"], "on_action": self._write,
                             "sub": " · ".join(x for x in ["%s, last one %s" % (hb.plural(p["visits"], "class", "classes"), hb.ago(p["last"])),
                                                           "liked " + p["favourite"] if p.get("favourite") else "",
                                                           hb.plural(p["credits"], "class", "classes") + " left on a pass" if p.get("credits") else ""] if x)} for p in d["people"]]
        self.empty.visible = not d["people"]
        n = d.get("hidden") or 0
        hb.text(self.dom_nodes["hidden"], "%s asked not to get news from you, so they aren't in this list." % hb.plural(n, "person", "people") if n else "")

    def _write(self, item):
        from ...Dialogs.WinNote import WinNote
        hb.ask(WinNote(person=item["p"], studio=self.studio.get("name")))
