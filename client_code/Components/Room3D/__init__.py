import json

from anvil import *
from anvil.js import window

from ._anvil_designer import Room3DTemplate


class Room3D(Room3DTemplate):
    """The studio room in 3D (theme/assets/hb-nd.js, HBN.room): real mats, someone sitting on each taken one.
    draw(room, taken, ...) can be called again at any time: only what changed moves. on_pick(spot) runs when a free mat is
    tapped. The same choice always exists as a button too (Components/MatGrid), for keyboards and screen readers."""

    def __init__(self, **properties):
        super().__init__(**properties)
        self._pick = None

    def _data(self, room, taken, booked, accent, mine="", selected="", pick=False):
        taken = list(taken or [])
        loose = max(0, int(booked or 0) - len(taken))
        label = "The room: %d mats across, %d deep, %d taken" % (room.get("cols") or 1, room.get("rows") or 1, len(taken))
        if mine:
            label += ", yours is %s" % mine
        return json.dumps({"rows": room.get("rows") or 1, "cols": room.get("cols") or 1, "blocked": list(room.get("blocked") or []),
                           "taken": taken, "loose": loose, "mine": mine or "", "selected": selected or "", "accent": accent or "sage",
                           "pick": bool(pick), "label": label + "."})

    def sketch(self, room, taken, booked=0, accent="sage"):
        window.HBN.sketch(self.dom_nodes["box"], self._data(room, taken, booked, accent))

    def draw(self, room, taken, booked=0, accent="sage", mine="", selected="", on_pick=None):
        self._pick = on_pick
        window.HBN.room(self.dom_nodes["box"], self._data(room, taken, booked, accent, mine, selected, on_pick is not None), self._picked)

    def _picked(self, spot):
        if self._pick:
            self._pick(str(spot))
