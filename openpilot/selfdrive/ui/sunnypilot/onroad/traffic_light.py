import time

import pyray as rl

from openpilot.selfdrive.ui.sunnypilot.onroad.developer_ui import get_bottom_dev_ui_offset
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import FontWeight, gui_app
from openpilot.system.ui.lib.text_measure import measure_text_cached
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
CAPTURE_TEXT = "Traffic light captured"
CAPTURE_SECONDS = 1.0


class TrafficLightRenderer(Widget):
  def __init__(self):
    super().__init__()
    self._font = gui_app.font(FontWeight.SEMI_BOLD)
    self._capture_font = gui_app.font(FontWeight.BOLD)
    self._is_tesla = False
    self._valid = False
    self._color = 0
    self._distance = 0.0
    self._capture_count: int | None = None
    self._capture_until = 0.0
    self._capture_text = CAPTURE_TEXT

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

  def _note_capture(self) -> None:
    sm = ui_state.sm
    if sm.recv_frame["trafficLightCollect"] < ui_state.started_frame:
      return
    count = int(sm["trafficLightCollect"].savedCount)
    if self._capture_count is None or count < self._capture_count:
      self._capture_count = count
      return
    if count > self._capture_count:
      self._capture_count = count
      self._capture_text = f"{CAPTURE_TEXT} {count}"
      self._capture_until = time.monotonic() + CAPTURE_SECONDS

  def _render(self, rect: rl.Rectangle) -> None:
    self._note_capture()
    self._draw_capture(rect)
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

  def _draw_capture(self, rect: rl.Rectangle) -> None:
    if time.monotonic() >= self._capture_until:
      return
    font_size = 132
    text_size = measure_text_cached(self._capture_font, self._capture_text, font_size)
    pad_x = 72
    pad_y = 36
    panel_w = text_size.x + pad_x * 2
    panel_h = text_size.y + pad_y * 2
    panel = rl.Rectangle(
      rect.x + (rect.width - panel_w) / 2,
      rect.y + (rect.height - panel_h) / 2,
      panel_w,
      panel_h,
    )
    rl.draw_rectangle_rounded(panel, 0.15, 10, rl.Color(0x15, 0x15, 0x15, 0xF1))
    rl.draw_text_ex(
      self._capture_font,
      self._capture_text,
      rl.Vector2(panel.x + pad_x, panel.y + pad_y),
      font_size,
      0,
      rl.WHITE,
    )
