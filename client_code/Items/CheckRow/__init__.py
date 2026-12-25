from anvil import *
from anvil.js import window

from ._anvil_designer import CheckRowTemplate
from ... import hb

TONE = {"cost": "bad", "losing": "warn", "quiet": "warn", "grow": "good", "keep": "good", "ok": "", "early": ""}


class CheckRow(CheckRowTemplate):
    """One weekly class in the schedule check-up. item = {r} from Grow.checkup."""

    def __init__(self, **properties):
        super().__init__(**properties)
        r: dict = self.item["r"]
        d = self.dom_nodes
        hb.text(d["title"], r["title"])
        hb.text(d["when"], "%ss %s%s" % (r["day"], r["time"], (" · " + r["teacher"]) if r.get("teacher") else ""))
        cap = max(1, r["capacity"])
        for n in r["heads"]:
            bar = hb.loose(window.document.createElement("i"))
            bar.style.height = "%d%%" % max(4, min(100, round(100.0 * n / cap)))
            d["spark"].appendChild(bar)
        d["spark"].setAttribute("aria-label", "Students per class, oldest first: " + ", ".join(str(n) for n in r["heads"]))
        hb.text(d["avg"], "%s of %s" % (hb.one_dp(r["avg"]), r["capacity"]))
        hb.text(d["fill"], "%d%% full%s" % (r["fill"], (", %+d%% lately" % r["change"]) if abs(r["change"]) >= 10 else ""))
        net = r["income"] - r["pay"]
        hb.text(d["net"], ("$%d left" % net) if net >= 0 else "$%d short" % -net)
        hb.text(d["money"], "$%d in, $%d teacher" % (r["income"], r["pay"]))
        hb.text(d["label"], r["label"])
        d["label"].className = "ui-badge " + TONE.get(r["verdict"], "")
        hb.text(d["advice"], r["advice"] + (" %s come almost every week." % hb.plural(r["regulars"], "person", "people").replace("person come", "person comes")
                                            if r["regulars"] and r["verdict"] in ("cost", "quiet", "losing") else ""))
