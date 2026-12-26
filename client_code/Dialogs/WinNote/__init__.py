from anvil import *
from anvil.js import window

from ._anvil_designer import WinNoteTemplate
from ... import hb, state


def write(p, studio, lang):
    """A short, honest note from what the studio knows: their name, the class they liked, credits left, when it runs next."""
    fr = lang == "fr"
    first, fav, left = p.get("first") or "", p.get("favourite") or "", p.get("credits") or 0
    day = ""
    if p.get("next"):  # "YYYY-MM-DDTHH:MM" on the studio's own clock
        at = hb.loose(window).Date(p["next"])
        day = str(at.toLocaleDateString("fr-CA" if fr else "en-CA", {"weekday": "long", "day": "numeric", "month": "long"}))
        clock = p["next"][11:16]
        day += (" à " + clock.replace(":", " h ")) if fr else (" at " + clock)
    if fr:
        out = ["Bonjour%s," % (" " + first if first else ""), "", "Ça fait un moment qu'on ne s'est pas croisés au studio, et tu nous manques."]
        if fav:
            out.append("%s continue%s." % (fav, " : le prochain cours est le " + day if day else ""))
        if left:
            out.append("Il te reste %d cours sur ta carte." % left)
        out += ["Si l'horaire ou autre chose ne te convenait plus, dis-le-moi : ça m'aide vraiment.", "", "À bientôt,", studio]
    else:
        out = ["Hi%s," % (" " + first if first else ""), "", "We haven't seen you at the studio for a while, and we miss you."]
        if fav:
            out.append("%s is still on%s." % (fav, ": the next one is " + day if day else ""))
        if left:
            out.append("You still have %s on your pass." % hb.plural(left, "class", "classes"))
        out += ["If the times or something else stopped working for you, tell me: it really helps.", "", "See you soon,", studio]
    return "\n".join(out)


class WinNote(WinNoteTemplate):
    """A note to copy for one person, in English or French. Nothing is sent from here."""

    def __init__(self, person=None, studio="", **properties):
        super().__init__(**properties)
        self.p: dict = person or {}
        self.studio = studio or ""
        self.lang = self.p.get("lang") or "en"
        hb.text(self.dom_nodes["title"], "A note for " + (self.p.get("name") or ""))
        state.set_control_attr(self.note_box, "aria-label", "The note")
        self.draw()

    def draw(self):
        self.lang_panel.items = [{"group": "lang", "key": k, "label": label, "on": k == self.lang, "host": self} for k, label in (("en", "English"), ("fr", "Français"))]
        self.note_box.text = write(self.p, self.studio, self.lang)

    def chip_panel_for(self, group):
        return self.lang_panel

    def chip(self, group, key):
        self.lang = key
        self.draw()

    @handle("copy_button", "click")
    def copy_button_click(self, **event_args):
        hb.copy(self.note_box.text or "", "Copied. Paste it in your own email or text.")

    @handle("close_button", "click")
    def close_button_click(self, **event_args):
        self.raise_event("x-close-alert", value=None)
