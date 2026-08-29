import pyray as rl

from openpilot.selfdrive.ui.sunnypilot.onroad.developer_ui import get_bottom_dev_ui_offset
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import FontWeight, gui_app
from openpilot.system.ui.lib.text_measure import measure_text_cached
from openpilot.system.ui.widgets import Widget


PANEL_WIDTH = 960
PANEL_HEIGHT = 410
PANEL_GAP = 24
RIGHT_MARGIN = 36
BOTTOM_MARGIN = 24
PANEL_PADDING = 44
TITLE_SIZE = 84
TEXT_SIZE = 68
ROW_HEIGHT = 104


class DebugWindowRenderer(Widget):
  def __init__(self):
    super().__init__()
    self._font = gui_app.font(FontWeight.NORMAL)
    self._font_semi_bold = gui_app.font(FontWeight.SEMI_BOLD)
    self._enabled = False
    self._tesla_209_values = (0.0, 0.0)
    self._comma_2b9_values = (0.0, 0.0)

  def _update_state(self) -> None:
    self._enabled = (ui_state.CP is not None and ui_state.CP.brand == "tesla" and
                     ui_state.tesla_209_debug_window)
    if not self._enabled:
      return

    car_state_sp = ui_state.sm["carStateSP"]
    self._tesla_209_values = (
      float(car_state_sp.tesla209Accel),
      float(car_state_sp.tesla209Speed),
    )
    self._comma_2b9_values = (
      float(car_state_sp.comma2B9Accel),
      float(car_state_sp.comma2B9Speed),
    )

  def _draw_panel(self, panel: rl.Rectangle, title: str, values: tuple[float, float]) -> None:
    rl.draw_rectangle_rounded(panel, 0.08, 10, rl.Color(0, 0, 0, 130))
    rl.draw_rectangle_rounded_lines_ex(panel, 0.08, 10, 2, rl.WHITE)
    rl.draw_text_ex(self._font_semi_bold, title,
                    rl.Vector2(panel.x + PANEL_PADDING, panel.y + 20), TITLE_SIZE, 0, rl.WHITE)

    accel, speed = values
    rows = (
      ("Accel", f"{accel:.3f} m/s²"),
      ("Speed", f"{speed:.2f} km/h"),
    )

    label_x = panel.x + PANEL_PADDING
    value_right = panel.x + panel.width - PANEL_PADDING
    row_y = panel.y + 150
    for label, value in rows:
      rl.draw_text_ex(self._font, label, rl.Vector2(label_x, row_y), TEXT_SIZE, 0, rl.WHITE)
      value_width = measure_text_cached(self._font_semi_bold, value, TEXT_SIZE).x
      rl.draw_text_ex(self._font_semi_bold, value, rl.Vector2(value_right - value_width, row_y),
                      TEXT_SIZE, 0, rl.WHITE)
      row_y += ROW_HEIGHT

  def _render(self, rect: rl.Rectangle) -> None:
    if not self._enabled:
      return

    panel_y = rect.y + rect.height - BOTTOM_MARGIN - PANEL_HEIGHT - get_bottom_dev_ui_offset()
    comma_x = rect.x + rect.width - RIGHT_MARGIN - PANEL_WIDTH
    tesla_x = comma_x - PANEL_GAP - PANEL_WIDTH

    self._draw_panel(rl.Rectangle(tesla_x, panel_y, PANEL_WIDTH, PANEL_HEIGHT),
                     "Debug window · 0x209", self._tesla_209_values)
    self._draw_panel(rl.Rectangle(comma_x, panel_y, PANEL_WIDTH, PANEL_HEIGHT),
                     "Debug window · Comma 0x2B9", self._comma_2b9_values)
