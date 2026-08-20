import math

import pyray as rl

from openpilot.common.constants import CV
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.selfdrive.ui.sunnypilot.onroad.lane_guidance import LaneGuidanceRenderer
from openpilot.system.ui.lib.application import gui_app, FontWeight
from openpilot.system.ui.lib.text_measure import measure_text_cached
from openpilot.system.ui.widgets import Widget


# Layout: larger than OP Qt HUD so the turn arrow is not cramped against the distance.
NAV_LEFT = 128
DIST_FONT = 103
WAIT_FONT = 58
ICON_GAP = 52
ICON_W = 192
ICON_H = 158
LANE_Y = 258
LANE_SLOT = 192
LANE_H = 166
class AmapNavRenderer(Widget):
  def __init__(self):
    super().__init__()
    self._font_black = gui_app.font(FontWeight.BOLD)
    self._lane_icons = LaneGuidanceRenderer()
    self._overspeed_pulse_frame = 0
    self._fresh = False
    self._has_next_turn = False
    self._next_turn_type = 0
    self._next_turn_distance_m = 0
    self._overspeed_android = False
    self._has_speed_limit = False
    self._speed_limit_kph = 0
    self._use_android_overspeed = False
    self._lanes: list[tuple[int, int]] = []
    self._cameras: list[object] = []
    self._speed_kph = 0.0

  def _update_state(self) -> None:
    sm = ui_state.sm
    if sm.recv_frame.get("amapNavigationState", 0) == 0:
      self._fresh = False
      return

    amap = sm["amapNavigationState"]
    connected = bool(amap.connected)
    age_ms = int(amap.lastMessageAgeMs)
    self._fresh = connected and age_ms <= 1500
    self._has_next_turn = bool(amap.hasNextTurn)
    self._next_turn_type = int(amap.nextTurnType)
    self._next_turn_distance_m = int(amap.nextTurnDistanceMeters)
    self._overspeed_android = bool(amap.isOverspeed)
    self._has_speed_limit = bool(amap.hasSpeedLimit)
    self._speed_limit_kph = int(amap.speedLimitKph)
    try:
      self._use_android_overspeed = ui_state.params.get_bool("AmapOverspeedUseAndroid")
    except Exception:
      self._use_android_overspeed = False

    self._lanes = []
    for lane in amap.lanes:
      packed = int(lane.actionsMask)
      allowed = packed & 0xFF
      recommended = (packed >> 8) & 0xFF
      if recommended == 0 and bool(lane.recommended):
        recommended = allowed
      self._lanes.append((allowed, recommended))

    self._cameras = list(amap.cameras)

    car_state = sm["carState"]
    v_ego = car_state.vEgoCluster if car_state.vEgoCluster != 0.0 else car_state.vEgo
    self._speed_kph = max(0.0, float(v_ego) * CV.MS_TO_KPH)

  @staticmethod
  def _format_distance(meters: int) -> str:
    if meters >= 1000:
      km = meters / 1000.0
      return f"{km:.0f} km" if meters >= 10000 else f"{km:.1f} km"
    return f"{max(0, meters)} m"

  def _film_alpha(self) -> int:
    fps = max(1, int(gui_app.target_fps))
    period = max(10, int(fps * 1.0))
    phase = (self._overspeed_pulse_frame % period) / period
    wave = 0.5 - 0.5 * math.cos(2.0 * math.pi * phase)
    return int(40 + 96 * wave)

  def draw_overspeed_film(self, rect: rl.Rectangle) -> None:
    if not self._fresh or not self._overspeed():
      self._overspeed_pulse_frame = 0
      return
    self._overspeed_pulse_frame += 1
    alpha = self._film_alpha()
    x, y = int(rect.x), int(rect.y)
    w, h = int(rect.width), int(rect.height)
    if w <= 0 or h <= 0:
      return
    edge = rl.Color(210, 18, 18, alpha)
    clear = rl.Color(210, 18, 18, 0)
    band_h = max(1, int(h * 0.30))
    band_w = max(1, int(w * 0.20))
    rl.draw_rectangle_gradient_v(x, y, w, band_h, edge, clear)
    rl.draw_rectangle_gradient_v(x, y + h - band_h, w, band_h, clear, edge)
    rl.draw_rectangle_gradient_h(x, y, band_w, h, edge, clear)
    rl.draw_rectangle_gradient_h(x + w - band_w, y, band_w, h, clear, edge)

  def _overspeed(self) -> bool:
    if self._use_android_overspeed:
      return self._overspeed_android
    limit_kph = 0
    for camera in self._cameras:
      cam_type = int(camera.cameraType)
      if cam_type not in (0, 10):
        continue
      if not camera.hasDistance or camera.distanceMeters < 0 or camera.distanceMeters > 300:
        continue
      if not camera.hasLimitSpeed or camera.limitSpeedKph < 1 or camera.limitSpeedKph > 300:
        continue
      if limit_kph == 0 or camera.limitSpeedKph < limit_kph:
        limit_kph = int(camera.limitSpeedKph)
    return limit_kph > 0 and self._speed_kph > float(limit_kph) + 2.0

  def _render(self, rect: rl.Rectangle) -> None:
    content_left = int(rect.x + NAV_LEFT)
    block_h = LANE_Y + LANE_H
    content_top = int(rect.y + max(0, (rect.height - block_h) / 2))
    content_width = min(1200, int(rect.width - NAV_LEFT - 40))

    if not self._fresh:
      text = "WAITING FOR NAVIGATION DATA"
      rl.draw_text_ex(
        self._font_black,
        text,
        rl.Vector2(content_left, content_top + 42),
        WAIT_FONT,
        0,
        rl.Color(180, 180, 180, 255),
      )
      return

    accent = rl.WHITE
    divider = rl.Color(255, 255, 255, 155)

    if self._has_next_turn:
      distance = self._format_distance(self._next_turn_distance_m)
      dist_w = measure_text_cached(self._font_black, distance, DIST_FONT).x
      rl.draw_text_ex(
        self._font_black,
        distance,
        rl.Vector2(content_left, content_top + 18),
        DIST_FONT,
        0,
        accent,
      )
      icon_rect = rl.Rectangle(content_left + dist_w + ICON_GAP, content_top, ICON_W, ICON_H)
      self._lane_icons.draw_turn_type(icon_rect, self._next_turn_type, accent)

    lane_count = len(self._lanes)
    if lane_count > 0:
      lane_y = content_top + LANE_Y
      visible = min(lane_count, content_width // LANE_SLOT)
      for i in range(visible):
        slot_x = content_left + i * LANE_SLOT
        allowed, recommended = self._lanes[i]
        lane_rect = rl.Rectangle(slot_x + 16, lane_y, LANE_SLOT - 32, LANE_H)
        if allowed:
          self._lane_icons.draw_amap_lane(lane_rect, allowed, recommended, accent)
