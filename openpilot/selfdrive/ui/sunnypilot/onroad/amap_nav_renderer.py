import math

import pyray as rl

from openpilot.common.constants import CV
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.selfdrive.ui.sunnypilot.onroad.lane_guidance import LaneGuidanceRenderer
from openpilot.system.ui.lib.application import gui_app, FontWeight
from openpilot.system.ui.lib.text_measure import measure_text_cached
from openpilot.system.ui.widgets import Widget


PANEL_PADDING = 64
PANEL_WIDTH = 1200
LIMIT_DIAMETER = 152
LIMIT_RADIUS = LIMIT_DIAMETER / 2
LIMIT_NAV_GAP = 48
LIMIT_BLUE = rl.Color(0, 140, 255, 255)
SPEED_CAMERA_TYPES = {
  0: "SPEED",
  8: "INTERVAL START",
  9: "INTERVAL END",
  10: "FLOW SPEED",
}
SPEED_CAMERA_TYPE_PRIORITY = {
  8: 2,   # INTERVAL START
  9: 2,   # INTERVAL END
  10: 1,  # FLOW SPEED
  0: 0,   # SPEED
}
SPEED_LIMIT_MIN_KPH = 1
SPEED_LIMIT_MAX_KPH = 300
CAMERA_DISTANCE_FONT = 60
CAMERA_TYPE_FONT = 40
DIST_FONT = 103
WAIT_FONT = 58
ICON_GAP = 52
ICON_W = 192
ICON_H = 158
LANE_ROW_Y = 276
LANE_SLOT = 164
LANE_INSET = 8
LANE_H = 150
ROUTE_ROW_GAP = 64
ROUTE_PADDING = 20
ROUTE_LINE_WIDTH = 16.0
VEHICLE_MARKER_RADIUS = 18.0
VEHICLE_LOCATION_MAX_ACCURACY_METERS = 25.0
VEHICLE_ROUTE_MAX_DISTANCE_METERS = 100.0
METERS_PER_DEGREE = 111320.0
ROUTE_TRAVELED_GRAY = rl.Color(120, 120, 120, 255)
LANE_HIGHLIGHT_BLUE = rl.Color(66, 149, 211, 255)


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
    self._use_android_overspeed = False
    self._lanes: list[tuple[int, int]] = []
    self._cameras: list[object] = []
    self._nearest_speed_camera: tuple[int, int, int] | None = None
    self._speed_kph = 0.0
    self._route_revision = -1
    self._route_points: list[tuple[float, float]] = []
    self._route_span_x = 0.0
    self._route_span_y = 0.0
    self._route_min_x = 0.0
    self._route_max_y = 0.0
    self._route_longitude_scale = 1.0
    self._has_vehicle_location = False
    self._vehicle_latitude = 0.0
    self._vehicle_longitude = 0.0
    self._vehicle_route_point: tuple[float, float] | None = None
    self._vehicle_route_segment_index: int | None = None
    self._vehicle_route_segment_ratio = 0.0

  def _update_state(self) -> None:
    sm = ui_state.sm
    self._update_route_geometry(sm)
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
    self._has_vehicle_location = bool(amap.hasVehicleLocation)
    self._vehicle_latitude = float(amap.vehicleLatitude)
    self._vehicle_longitude = float(amap.vehicleLongitude)
    if self._has_vehicle_location and float(amap.vehicleLocationAccuracy) <= VEHICLE_LOCATION_MAX_ACCURACY_METERS:
      self._update_vehicle_route_point()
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
    self._nearest_speed_camera = self._select_nearest_speed_camera(self._cameras)

    car_state = sm["carState"]
    v_ego = car_state.vEgoCluster if car_state.vEgoCluster != 0.0 else car_state.vEgo
    self._speed_kph = max(0.0, float(v_ego) * CV.MS_TO_KPH)

  def _update_route_geometry(self, sm) -> None:
    if sm.recv_frame.get("amapRouteGeometry", 0) == 0:
      return
    route = sm["amapRouteGeometry"]
    revision = int(route.revision)
    if revision == self._route_revision:
      return

    self._route_revision = revision
    self._route_points = []
    self._route_span_x = 0.0
    self._route_span_y = 0.0
    self._route_min_x = 0.0
    self._route_max_y = 0.0
    self._route_longitude_scale = 1.0
    self._vehicle_route_point = None
    self._vehicle_route_segment_index = None
    self._vehicle_route_segment_ratio = 0.0
    if not route.available or len(route.points) < 2:
      return

    source_points = [(float(point.latitude), float(point.longitude)) for point in route.points]
    mean_latitude = sum(latitude for latitude, _ in source_points) / len(source_points)
    self._route_longitude_scale = max(0.01, math.cos(math.radians(mean_latitude)))
    projected = [(longitude * self._route_longitude_scale, latitude) for latitude, longitude in source_points]
    self._route_min_x = min(point[0] for point in projected)
    max_x = max(point[0] for point in projected)
    min_y = min(point[1] for point in projected)
    self._route_max_y = max(point[1] for point in projected)
    self._route_span_x = max(max_x - self._route_min_x, 1e-9)
    self._route_span_y = max(self._route_max_y - min_y, 1e-9)
    self._route_points = [(x - self._route_min_x, self._route_max_y - y) for x, y in projected]

  def _update_vehicle_route_point(self) -> None:
    if len(self._route_points) < 2:
      return

    vehicle = (
      self._vehicle_longitude * self._route_longitude_scale - self._route_min_x,
      self._route_max_y - self._vehicle_latitude,
    )
    nearest: tuple[float, float] | None = None
    nearest_segment_index: int | None = None
    nearest_segment_ratio = 0.0
    nearest_distance_sq = math.inf
    for segment_index, (start, end) in enumerate(zip(self._route_points, self._route_points[1:], strict=False)):
      dx = end[0] - start[0]
      dy = end[1] - start[1]
      length_sq = dx * dx + dy * dy
      ratio = 0.0
      if length_sq == 0.0:
        candidate = start
      else:
        ratio = ((vehicle[0] - start[0]) * dx + (vehicle[1] - start[1]) * dy) / length_sq
        ratio = max(0.0, min(1.0, ratio))
        candidate = (start[0] + ratio * dx, start[1] + ratio * dy)
      distance_sq = (vehicle[0] - candidate[0]) ** 2 + (vehicle[1] - candidate[1]) ** 2
      if distance_sq < nearest_distance_sq:
        nearest = candidate
        nearest_segment_index = segment_index
        nearest_segment_ratio = ratio
        nearest_distance_sq = distance_sq

    if nearest is not None and math.sqrt(nearest_distance_sq) * METERS_PER_DEGREE <= VEHICLE_ROUTE_MAX_DISTANCE_METERS:
      self._vehicle_route_point = nearest
      self._vehicle_route_segment_index = nearest_segment_index
      self._vehicle_route_segment_ratio = nearest_segment_ratio

  @staticmethod
  def _draw_text_centered(font, text: str, size: int, center: rl.Vector2, color: rl.Color) -> None:
    measured = measure_text_cached(font, text, size)
    position = rl.Vector2(center.x - measured.x / 2, center.y - measured.y / 2)
    rl.draw_text_ex(font, text, position, size, 0, color)

  @staticmethod
  def _is_better_speed_camera(camera: object, nearest: object) -> bool:
    distance = int(camera.distanceMeters)
    nearest_distance = int(nearest.distanceMeters)
    if distance != nearest_distance:
      return distance < nearest_distance
    return SPEED_CAMERA_TYPE_PRIORITY.get(int(camera.cameraType), -1) > SPEED_CAMERA_TYPE_PRIORITY.get(int(nearest.cameraType), -1)

  @staticmethod
  def _select_nearest_speed_camera(cameras: list[object]) -> tuple[int, int, int] | None:
    nearest = None
    for camera in cameras:
      camera_type = int(camera.cameraType)
      if camera_type not in SPEED_CAMERA_TYPES:
        continue
      if not camera.hasDistance or int(camera.distanceMeters) < 0:
        continue
      if nearest is None or AmapNavRenderer._is_better_speed_camera(camera, nearest):
        nearest = camera

    if nearest is None or not nearest.hasLimitSpeed:
      return None
    limit_kph = int(nearest.limitSpeedKph)
    if not SPEED_LIMIT_MIN_KPH <= limit_kph <= SPEED_LIMIT_MAX_KPH:
      return None
    return int(nearest.cameraType), int(nearest.distanceMeters), limit_kph

  def _draw_speed_limit(self, left: int, top: int) -> None:
    if self._nearest_speed_camera is None:
      return
    camera_type, distance_meters, limit_kph = self._nearest_speed_camera
    center = rl.Vector2(left + LIMIT_RADIUS, top + LIMIT_RADIUS)
    rl.draw_circle_v(center, LIMIT_RADIUS, rl.WHITE)
    rl.draw_ring(center, LIMIT_RADIUS * 0.72, LIMIT_RADIUS, 0, 360, 48, LIMIT_BLUE)
    value = str(limit_kph)
    font_size = 62 if len(value) >= 3 else 74
    self._draw_text_centered(self._font_black, value, font_size, center, rl.BLACK)
    self._draw_text_centered(
      self._font_black,
      self._format_distance(distance_meters),
      CAMERA_DISTANCE_FONT,
      rl.Vector2(center.x, top + LIMIT_DIAMETER + 28),
      rl.WHITE,
    )
    self._draw_text_centered(
      self._font_black,
      SPEED_CAMERA_TYPES[camera_type],
      CAMERA_TYPE_FONT,
      rl.Vector2(center.x, top + LIMIT_DIAMETER + 82),
      rl.WHITE,
    )

  def _draw_route_overview(self, rect: rl.Rectangle) -> None:
    if len(self._route_points) < 2 or rect.width <= ROUTE_PADDING * 2 or rect.height <= ROUTE_PADDING * 2:
      return

    available_width = rect.width - ROUTE_PADDING * 2
    available_height = rect.height - ROUTE_PADDING * 2
    scale = min(available_width / self._route_span_x, available_height / self._route_span_y)
    drawn_width = self._route_span_x * scale
    drawn_height = self._route_span_y * scale
    offset_x = rect.x + (rect.width - drawn_width) / 2
    offset_y = rect.y + (rect.height - drawn_height) / 2

    screen_points = [rl.Vector2(offset_x + x * scale, offset_y + y * scale) for x, y in self._route_points]
    for segment_index, (start, end) in enumerate(zip(screen_points, screen_points[1:], strict=False)):
      if self._vehicle_route_segment_index is None or segment_index > self._vehicle_route_segment_index:
        rl.draw_line_ex(start, end, ROUTE_LINE_WIDTH, rl.WHITE)
      elif segment_index < self._vehicle_route_segment_index:
        rl.draw_line_ex(start, end, ROUTE_LINE_WIDTH, ROUTE_TRAVELED_GRAY)
      else:
        marker = rl.Vector2(
          start.x + (end.x - start.x) * self._vehicle_route_segment_ratio,
          start.y + (end.y - start.y) * self._vehicle_route_segment_ratio,
        )
        rl.draw_line_ex(start, marker, ROUTE_LINE_WIDTH, ROUTE_TRAVELED_GRAY)
        rl.draw_line_ex(marker, end, ROUTE_LINE_WIDTH, rl.WHITE)

    if self._vehicle_route_point is not None:
      marker = rl.Vector2(
        offset_x + self._vehicle_route_point[0] * scale,
        offset_y + self._vehicle_route_point[1] * scale,
      )
      rl.draw_circle_v(marker, VEHICLE_MARKER_RADIUS, LANE_HIGHLIGHT_BLUE)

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
      if not camera.hasDistance or camera.distanceMeters < 0 or camera.distanceMeters > 500:
        continue
      if not camera.hasLimitSpeed or camera.limitSpeedKph < 1 or camera.limitSpeedKph > 300:
        continue
      if limit_kph == 0 or camera.limitSpeedKph < limit_kph:
        limit_kph = int(camera.limitSpeedKph)
    return limit_kph > 0 and self._speed_kph > float(limit_kph) + 2.0

  def _render(self, rect: rl.Rectangle) -> None:
    content_left = int(rect.x + PANEL_PADDING)
    content_top = int(rect.y + PANEL_PADDING)
    content_width = min(PANEL_WIDTH, int(rect.width - PANEL_PADDING * 2))

    if not self._fresh:
      rl.draw_text_ex(
        self._font_black,
        "WAITING FOR NAVIGATION DATA",
        rl.Vector2(content_left, content_top + 42),
        WAIT_FONT,
        0,
        rl.Color(180, 180, 180, 255),
      )
      return

    accent = rl.WHITE
    speed_limit_left = content_left

    if self._has_next_turn:
      navigation_left = content_left
      distance = self._format_distance(self._next_turn_distance_m)
      distance_width = measure_text_cached(self._font_black, distance, DIST_FONT).x
      rl.draw_text_ex(
        self._font_black,
        distance,
        rl.Vector2(navigation_left, content_top + 18),
        DIST_FONT,
        0,
        accent,
      )
      icon_rect = rl.Rectangle(navigation_left + distance_width + ICON_GAP, content_top, ICON_W, ICON_H)
      self._lane_icons.draw_turn_type(icon_rect, self._next_turn_type, accent)
      speed_limit_left = min(
        int(content_left + content_width - LIMIT_DIAMETER),
        int(icon_rect.x + icon_rect.width + LIMIT_NAV_GAP),
      )

    self._draw_speed_limit(speed_limit_left, content_top)

    lane_count = len(self._lanes)
    lane_top = content_top + LANE_ROW_Y
    if lane_count > 0:
      visible = min(lane_count, content_width // LANE_SLOT)
      for index in range(visible):
        slot_x = content_left + index * LANE_SLOT
        allowed, recommended = self._lanes[index]
        lane_rect = rl.Rectangle(slot_x + LANE_INSET, lane_top, LANE_SLOT - LANE_INSET * 2, LANE_H)
        if allowed:
          self._lane_icons.draw_amap_lane(lane_rect, allowed, recommended, accent)

    route_top = lane_top + LANE_H + ROUTE_ROW_GAP
    route_height = max(0, int(rect.y + rect.height - PANEL_PADDING - route_top))
    route_width = max(0, min(content_width, int(rect.width * 0.40 - PANEL_PADDING * 2)))
    route_rect = rl.Rectangle(content_left, route_top, route_width, route_height)
    self._draw_route_overview(route_rect)
