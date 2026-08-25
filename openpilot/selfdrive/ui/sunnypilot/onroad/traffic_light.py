import pyray as rl

from openpilot.selfdrive.ui.sunnypilot.onroad.developer_ui import get_bottom_dev_ui_offset
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import FontWeight, gui_app
from openpilot.system.ui.widgets import Widget


LIGHT_COLORS = {
  1: rl.Color(255, 48, 48, 255),
  2: rl.Color(32, 220, 72, 255),
  3: rl.Color(255, 210, 32, 255),
}
LIGHT_RADIUS = 30
LEFT_MARGIN = 44
BOTTOM_MARGIN = 24
PANEL_HEIGHT = 92
PANEL_WIDTH = 330
TEXT_SIZE = 54


class TrafficLightRenderer(Widget):
  def __init__(self):
    super().__init__()
    self._font = gui_app.font(FontWeight.SEMI_BOLD)
    self._is_tesla = False
    self._valid = False
    self._color = 0
    self._distance = 0.0

  def _update_state(self) -> None:
    self._is_tesla = (ui_state.CP is not None and ui_state.CP.brand == "tesla" and
                      ui_state.show_traffic_light)
    if not self._is_tesla:
      return

    sm = ui_state.sm
    if sm.recv_frame["carStateSP"] < ui_state.started_frame:
      self._valid = False
      return

    car_state_sp = sm["carStateSP"]
    self._valid = bool(car_state_sp.trafficLightValid)
    self._color = int(car_state_sp.trafficLightColor)
    self._distance = float(car_state_sp.stopLineDistance)

  def _render(self, rect: rl.Rectangle) -> None:
    if not self._is_tesla:
      return

    panel_y = rect.y + rect.height - BOTTOM_MARGIN - PANEL_HEIGHT - get_bottom_dev_ui_offset()
    panel = rl.Rectangle(rect.x + LEFT_MARGIN, panel_y, PANEL_WIDTH, PANEL_HEIGHT)
    rl.draw_rectangle_rounded(panel, 0.45, 10, rl.Color(0, 0, 0, 145))

    center = rl.Vector2(panel.x + PANEL_HEIGHT / 2, panel.y + PANEL_HEIGHT / 2)
    light_color = LIGHT_COLORS.get(self._color, rl.WHITE) if self._valid else rl.WHITE
    rl.draw_circle_v(center, LIGHT_RADIUS, light_color)
    rl.draw_circle_lines(int(center.x), int(center.y), LIGHT_RADIUS, rl.Color(255, 255, 255, 180))

    distance_text = f"{self._distance:.1f} m" if self._valid else "-- m"
    rl.draw_text_ex(
      self._font,
      distance_text,
      rl.Vector2(panel.x + PANEL_HEIGHT + 14, panel.y + (PANEL_HEIGHT - TEXT_SIZE) / 2),
      TEXT_SIZE,
      0,
      rl.WHITE,
    )
