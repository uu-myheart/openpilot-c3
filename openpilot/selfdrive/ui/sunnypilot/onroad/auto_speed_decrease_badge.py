import pyray as rl

from openpilot.selfdrive.ui.onroad.hud_renderer import UI_CONFIG
from openpilot.selfdrive.ui.sunnypilot.onroad.amap_nav_renderer import LIMIT_BLUE
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import FontWeight, gui_app
from openpilot.system.ui.lib.text_measure import measure_text_cached
from openpilot.system.ui.widgets import Widget


BADGE_WIDTH = UI_CONFIG.button_size
BADGE_HEIGHT = 104
BADGE_GAP = 24
BORDER_WIDTH = 5
TEXT_SIZE = 60
BG_COLOR = rl.Color(0, 0, 0, 166)
ACTIVE_BORDER_COLOR = rl.Color(0xEE, 0x63, 0x63, 0xFF)


class AutoSpeedDecreaseBadgeRenderer(Widget):
  def __init__(self):
    super().__init__()
    self._font = gui_app.font(FontWeight.BOLD)
    self._visible = False
    self._active = False
    self._start_distance_m = 0

  def _update_state(self) -> None:
    state = ui_state.sm["carStateSP"]
    self._visible = bool(state.autoSpeedDecreaseVisible)
    self._active = bool(state.autoSpeedDecreaseActive)
    self._start_distance_m = int(state.autoSpeedDecreaseStartDistanceMeters)

  def _render(self, rect: rl.Rectangle) -> None:
    if not self._visible:
      return

    x = rect.x + rect.width - UI_CONFIG.border_size - BADGE_WIDTH
    y = rect.y + UI_CONFIG.border_size + UI_CONFIG.button_size + BADGE_GAP
    panel = rl.Rectangle(x, y, BADGE_WIDTH, BADGE_HEIGHT)
    border_color = ACTIVE_BORDER_COLOR if self._active else LIMIT_BLUE

    rl.draw_rectangle_rounded(panel, 0.28, 12, BG_COLOR)
    rl.draw_rectangle_rounded_lines_ex(panel, 0.28, 12, BORDER_WIDTH, border_color)

    text = f"{self._start_distance_m}m"
    text_size = measure_text_cached(self._font, text, TEXT_SIZE)
    text_x = x + (BADGE_WIDTH - text_size.x) / 2
    text_y = y + (BADGE_HEIGHT - text_size.y) / 2
    rl.draw_text_ex(self._font, text, rl.Vector2(text_x, text_y), TEXT_SIZE, 0, rl.WHITE)
