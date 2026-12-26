from anvil import *

from ._anvil_designer import ColumnPickTemplate
from ... import hb, state


class ColumnPick(ColumnPickTemplate):
    """Which column of the file holds this field. item = {label, field, cols, value, host}; host.pick_col(field, column)."""

    def __init__(self, **properties):
        super().__init__(**properties)
        it: dict = self.item
        hb.text(self.dom_nodes["label"], it["label"])
        self.box.items = it["cols"]
        self.box.selected_value = it["value"]
        state.set_control_attr(self.box, "aria-label", it["label"])

    @handle("box", "change")
    def box_change(self, **event_args):
        self.item["host"].pick_col(self.item["field"], self.box.selected_value)
