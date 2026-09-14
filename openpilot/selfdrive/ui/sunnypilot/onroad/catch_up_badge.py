import pyray as rl

from openpilot.selfdrive.ui.sunnypilot.onroad.developer_ui import get_bottom_dev_ui_offset
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import FontWeight, gui_app
from openpilot.system.ui.lib.text_measure import measure_text_cached
from openpilot.system.ui.widgets import Widget


# 从右往左：No Accel Limit、Keep Close Start/Stop、Radar Fallback。等宽格子。
NO_ACCEL_LIMIT_TEXT = "No Accel Limit"
KEEP_CLOSE_START_TEXT = "Keep Close Start"
KEEP_CLOSE_STOP_TEXT = "Keep Close Stop"
RADAR_FALLBACK_TEXT = "Radar Fallback"
TEXT_SIZE = 56
PAD_X = 28
PAD_Y = 18
PANEL_GAP = 16
RIGHT_MARGIN = 36
BOTTOM_MARGIN = 24
BG_COLOR = rl.Color(0, 0, 0, 130)
NO_ACCEL_LIMIT_COLOR = rl.WHITE
KEEP_CLOSE_COLOR = rl.Color(0xF5, 0x9E, 0x0B, 0xFF)
RADAR_FALLBACK_COLOR = rl.WHITE


class CatchUpBadgeRenderer(Widget):
  def __init__(self):
    super().__init__()
    self._font = gui_app.font(FontWeight.SEMI_BOLD)
    self._catch_up_active = False
    self._keep_close_text = None
    self._radar_fallback_active = False
    text_h = measure_text_cached(self._font, NO_ACCEL_LIMIT_TEXT, TEXT_SIZE).y
    text_w = max(measure_text_cached(self._font, t, TEXT_SIZE).x
                 for t in (NO_ACCEL_LIMIT_TEXT, KEEP_CLOSE_START_TEXT, KEEP_CLOSE_STOP_TEXT, RADAR_FALLBACK_TEXT))
    self._panel_w = text_w + PAD_X * 2
    self._panel_h = text_h + PAD_Y * 2

  def _update_state(self) -> None:
    car_state_sp = ui_state.sm["carStateSP"]
    self._catch_up_active = bool(car_state_sp.catchUpActive)
    if car_state_sp.keepCloseActive:
      self._keep_close_text = KEEP_CLOSE_START_TEXT
    elif car_state_sp.keepCloseStopActive:
      self._keep_close_text = KEEP_CLOSE_STOP_TEXT
    else:
      self._keep_close_text = None
    try:
      self._radar_fallback_active = int(ui_state.sm["radarState"].radarFallbackTrackId) >= 0
    except Exception:
      self._radar_fallback_active = False

  def _draw_badge(self, panel_x: float, panel_y: float, text: str, color: rl.Color) -> None:
    panel = rl.Rectangle(panel_x, panel_y, self._panel_w, self._panel_h)
    rl.draw_rectangle_rounded(panel, 0.08, 10, BG_COLOR)
    text_w = measure_text_cached(self._font, text, TEXT_SIZE).x
    text_x = panel_x + (self._panel_w - text_w) / 2
    rl.draw_text_ex(self._font, text, rl.Vector2(text_x, panel_y + PAD_Y),
                    TEXT_SIZE, 0, color)

  def _render(self, rect: rl.Rectangle) -> None:
    badges: list[tuple[str, rl.Color]] = []
    if self._catch_up_active:
      badges.append((NO_ACCEL_LIMIT_TEXT, NO_ACCEL_LIMIT_COLOR))
    if self._keep_close_text is not None:
      badges.append((self._keep_close_text, KEEP_CLOSE_COLOR))
    if self._radar_fallback_active:
      badges.append((RADAR_FALLBACK_TEXT, RADAR_FALLBACK_COLOR))
    if not badges:
      return

    panel_y = rect.y + rect.height - BOTTOM_MARGIN - self._panel_h - get_bottom_dev_ui_offset()
    right_x = rect.x + rect.width - RIGHT_MARGIN - self._panel_w
    for i, (text, color) in enumerate(badges):
      self._draw_badge(right_x - i * (self._panel_w + PANEL_GAP), panel_y, text, color)
