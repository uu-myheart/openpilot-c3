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
RADIUS_STRAIGHT_M = 10000.0
MIN_SPEED_MS = 0.1
MIN_CURVATURE = 1e-6


def _percentile(values: list[float], q: float) -> float:
  xs = sorted(values)
  if not xs:
    return 0.0
  if len(xs) == 1:
    return xs[0]
  rank = (q / 100.0) * (len(xs) - 1)
  lo = int(rank)
  hi = min(lo + 1, len(xs) - 1)
  frac = rank - lo
  return xs[lo] * (1.0 - frac) + xs[hi] * frac


def predicted_turn_radius_m(model) -> float | None:
  yaw_rates = list(model.orientationRate.z)
  speeds = list(model.velocity.x)
  n = min(len(yaw_rates), len(speeds))
  if n < 2:
    return None

  curvatures = []
  for i in range(n):
    speed = max(float(speeds[i]), MIN_SPEED_MS)
    curvatures.append(abs(float(yaw_rates[i])) / speed)

  kappa = _percentile(curvatures, 97.0)
  if kappa < MIN_CURVATURE:
    return None
  return 1.0 / kappa


class DebugWindowRenderer(Widget):
  def __init__(self):
    super().__init__()
    self._font = gui_app.font(FontWeight.NORMAL)
    self._font_semi_bold = gui_app.font(FontWeight.SEMI_BOLD)
    self._enabled = False
    self._tesla_209_values: tuple[tuple[str, str], ...] = ()
    self._comma_2b9_values: tuple[tuple[str, str], ...] = ()
    self._kick_ass_values: tuple[tuple[str, str], ...] = ()
    self._scroll_values: tuple[tuple[str, str], ...] = ()

  def _update_state(self) -> None:
    self._enabled = (ui_state.CP is not None and ui_state.CP.brand == "tesla" and
                     ui_state.tesla_209_debug_window)
    if not self._enabled:
      return

    car_state_sp = ui_state.sm["carStateSP"]
    self._tesla_209_values = (
      ("Accel", f"{float(car_state_sp.tesla209Accel):.3f} m/s²"),
      ("Speed", f"{float(car_state_sp.tesla209Speed):.2f} km/h"),
    )
    self._comma_2b9_values = (
      ("Accel", f"{float(car_state_sp.comma2B9Accel):.3f} m/s²"),
      ("Speed", f"{float(car_state_sp.comma2B9Speed):.2f} km/h"),
    )

    steer_angle = float(ui_state.sm["carState"].steeringAngleDeg)
    radius = predicted_turn_radius_m(ui_state.sm["modelV2"]) if ui_state.sm.valid["modelV2"] else None
    if radius is None:
      radius_text = "—"
    elif radius >= RADIUS_STRAIGHT_M:
      radius_text = ">9999 m"
    else:
      radius_text = f"{radius:.0f} m"
    self._kick_ass_values = (
      ("Angle", f"{steer_angle:.1f}°"),
      ("Radius", radius_text),
    )

    amap = ui_state.sm["amapNavigationState"]
    if amap.hasSwcLeftScrollTicks:
      scroll_text = str(int(amap.swcLeftScrollTicks))
    else:
      scroll_text = "—"
    self._scroll_values = (("Left", scroll_text),)

  def _draw_panel(self, panel: rl.Rectangle, title: str, rows: tuple[tuple[str, str], ...]) -> None:
    rl.draw_rectangle_rounded(panel, 0.08, 10, rl.Color(0, 0, 0, 130))
    rl.draw_text_ex(self._font_semi_bold, title,
                    rl.Vector2(panel.x + PANEL_PADDING, panel.y + 20), TITLE_SIZE, 0, rl.WHITE)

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
    kick_ass_y = panel_y - PANEL_GAP - PANEL_HEIGHT

    self._draw_panel(rl.Rectangle(comma_x, kick_ass_y, PANEL_WIDTH, PANEL_HEIGHT),
                     "Kick Ass", self._kick_ass_values)
    self._draw_panel(rl.Rectangle(tesla_x, kick_ass_y, PANEL_WIDTH, PANEL_HEIGHT),
                     "Scroll", self._scroll_values)
    self._draw_panel(rl.Rectangle(tesla_x, panel_y, PANEL_WIDTH, PANEL_HEIGHT),
                     "0x209", self._tesla_209_values)
    self._draw_panel(rl.Rectangle(comma_x, panel_y, PANEL_WIDTH, PANEL_HEIGHT),
                     "comma 0x2B9", self._comma_2b9_values)
