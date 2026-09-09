import pyray as rl

from openpilot.selfdrive.ui.sunnypilot.onroad.developer_ui import get_bottom_dev_ui_offset
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import FontWeight, gui_app
from openpilot.system.ui.lib.text_measure import measure_text_cached
from openpilot.system.ui.widgets import Widget


TEXT = "Catch Up"
TEXT_SIZE = 56
PAD_X = 28
PAD_Y = 18
RIGHT_MARGIN = 36
BOTTOM_MARGIN = 24
BG_COLOR = rl.Color(0, 0, 0, 130)
TEXT_COLOR = rl.WHITE


class CatchUpBadgeRenderer(Widget):
  def __init__(self):
    super().__init__()
    self._font = gui_app.font(FontWeight.SEMI_BOLD)
    self._active = False

  def _update_state(self) -> None:
    self._active = bool(ui_state.sm["carStateSP"].catchUpActive)

  def _render(self, rect: rl.Rectangle) -> None:
    if not self._active:
      return

    text_w = measure_text_cached(self._font, TEXT, TEXT_SIZE).x
    text_h = measure_text_cached(self._font, TEXT, TEXT_SIZE).y
    panel_w = text_w + PAD_X * 2
    panel_h = text_h + PAD_Y * 2
    panel_x = rect.x + rect.width - RIGHT_MARGIN - panel_w
    panel_y = rect.y + rect.height - BOTTOM_MARGIN - panel_h - get_bottom_dev_ui_offset()
    panel = rl.Rectangle(panel_x, panel_y, panel_w, panel_h)

    rl.draw_rectangle_rounded(panel, 0.08, 10, BG_COLOR)
    rl.draw_text_ex(self._font, TEXT, rl.Vector2(panel_x + PAD_X, panel_y + PAD_Y),
                    TEXT_SIZE, 0, TEXT_COLOR)
