import asyncio
import json
import logging
import time
from typing import Any

from aiohttp import WSMsgType, web

from openpilot.cereal import messaging
from openpilot.common.params import Params
from openpilot.sunnypilot.tesla_drive_preset import apply_drive_preset, drive_preset_is_comma

logging.basicConfig(
  level=logging.INFO,
  format="%(asctime)s amap_navd %(levelname)s %(message)s",
)
log = logging.getLogger("amap_navd")

HOST = "0.0.0.0"
PORT = 7766
PATH = "/amap-navigation"
MAX_MESSAGE_SIZE = 32 * 1024
ROUTE_REPUBLISH_INTERVAL = 5.0

ACTION_BITS = {
  "STRAIGHT": 0x01,
  "LEFT": 0x02,
  "RIGHT": 0x04,
  "U_TURN": 0x08,
  "LEFT_U_TURN": 0x08,
  "RIGHT_U_TURN": 0x10,
}

def action_mask(actions: Any) -> int:
  mask = 0
  if isinstance(actions, list):
    for action in actions:
      mask |= ACTION_BITS.get(str(action), 0)
  return mask


def pack_lane_actions(allowed_actions: Any, recommended_actions: Any) -> int:
  return action_mask(allowed_actions) | (action_mask(recommended_actions) << 8)


CAMERA_TYPES = {
  "SPEED": 0,
  "SURVEILLANCE": 1,
  "TRAFFIC_LIGHT": 2,
  "VIOLATION": 3,
  "BUS_LANE": 4,
  "EMERGENCY": 5,
  "BICYCLE": 6,
  "INTERVAL_START": 8,
  "INTERVAL_END": 9,
  "FLOW_SPEED": 10,
  "ETC": 11,
  "UNKNOWN": -1,
}


def bounded_int(value: Any, default: int, low: int, high: int) -> int:
  try:
    return max(low, min(high, int(value)))
  except (TypeError, ValueError):
    return default


class AmapNavigationBridge:
  def __init__(self) -> None:
    self.pm = messaging.PubMaster(["amapNavigationState", "amapRouteGeometry"])
    self.connected = False
    self.last_received_monotonic = 0.0
    self.state: dict[str, Any] = {}
    self.route: dict[str, Any] | None = None
    self.last_route_publish_monotonic = 0.0
    self.clients: set[web.WebSocketResponse] = set()
    self.params = Params()
    # None until the first readable accFollowDistanceSetting. True means the value is 6.
    self.follow_distance_is_six: bool | None = None

  def accept(self, payload: str) -> str:
    document = json.loads(payload)
    if document.get("schemaVersion") != 1:
      raise ValueError("unsupported navigation schema")

    if isinstance(document.get("state"), dict):
      self.state = document["state"]
      self.last_received_monotonic = time.monotonic()
      return "state"

    if isinstance(document.get("route"), dict):
      self.route = self.validate_route(document["route"])
      return "route"

    raise ValueError("unsupported navigation payload")

  def apply_follow_distance_preset(self) -> None:
    """Switch the FSD/Comma preset when accFollowDistanceSetting crosses 6."""
    is_six = self._follow_distance_is_six(self.state.get("accFollowDistanceSetting"))
    if is_six is None:
      return
    previous = self.follow_distance_is_six
    self.follow_distance_is_six = is_six
    if previous is None or previous == is_six:
      return
    want_comma = is_six
    if drive_preset_is_comma(self.params) == want_comma:
      return
    try:
      apply_drive_preset(self.params, want_comma)
    except Exception as exc:  # noqa: BLE001 — a param write must not drop the navigation update
      self.follow_distance_is_six = previous
      log.warning("drive preset write failed: %s", exc)
      return
    log.info("acc follow distance -> %s, drive preset -> %s", "6" if is_six else "non-6", "Comma" if want_comma else "FSD")

  @staticmethod
  def _follow_distance_is_six(raw: Any) -> bool | None:
    if isinstance(raw, bool):
      return None
    if isinstance(raw, float) and not raw.is_integer():
      return None
    try:
      return int(raw) == 6
    except (TypeError, ValueError):
      return None

  @staticmethod
  def validate_route(source: dict[str, Any]) -> dict[str, Any]:
    available = bool(source.get("available", False))
    revision = bounded_int(source.get("revision"), 0, 0, 2**64 - 1)
    if not available:
      return {
        "revision": revision,
        "available": False,
        "pathId": 0,
        "totalDistanceMeters": 0,
        "sourcePointCount": 0,
        "toleranceMeters": 0.0,
        "points": [],
      }

    source_points = source.get("points")
    if not isinstance(source_points, list) or len(source_points) < 2:
      raise ValueError("route points missing")

    points: list[tuple[float, float]] = []
    for source_point in source_points:
      if not isinstance(source_point, dict):
        raise ValueError("invalid route point")
      latitude = float(source_point.get("latitude"))
      longitude = float(source_point.get("longitude"))
      if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
        raise ValueError("route point out of range")
      points.append((latitude, longitude))

    return {
      "revision": revision,
      "available": True,
      "pathId": bounded_int(source.get("pathId"), 0, -(2**63), 2**63 - 1),
      "totalDistanceMeters": bounded_int(source.get("totalDistanceMeters"), 0, 0, 2**32 - 1),
      "sourcePointCount": bounded_int(source.get("sourcePointCount"), len(points), 0, 2**32 - 1),
      "toleranceMeters": max(0.0, float(source.get("toleranceMeters") or 0.0)),
      "points": points,
    }

  def publish(self) -> None:
    now = time.monotonic()
    age_ms = 0xFFFFFFFF if self.last_received_monotonic == 0 else bounded_int(
      (now - self.last_received_monotonic) * 1000, 0xFFFFFFFF, 0, 0xFFFFFFFF,
    )
    source = self.state
    msg = messaging.new_message("amapNavigationState", valid=self.connected and age_ms <= 1500)
    nav = msg.amapNavigationState
    nav.connected = self.connected
    nav.lastMessageAgeMs = age_ms
    nav.timestampMs = bounded_int(source.get("timestamp"), 0, 0, 2**64 - 1)
    nav.navigationMode = str(source.get("navigationMode") or "IDLE")[:24]

    turn_type = source.get("nextTurnType")
    turn_distance = source.get("nextTurnDistanceMeters")
    nav.hasNextTurn = turn_type is not None and turn_distance is not None
    nav.nextTurnType = bounded_int(turn_type, 0, -32768, 32767)
    nav.nextTurnDistanceMeters = bounded_int(turn_distance, 0, 0, 2**31 - 1)
    nav.currentSpeedKph = max(0.0, min(400.0, float(source.get("speedKph") or 0.0)))

    speed_limit = source.get("speedLimitKph")
    nav.hasSpeedLimit = speed_limit is not None and bounded_int(speed_limit, 0, -1, 400) > 0
    nav.speedLimitKph = bounded_int(speed_limit, 0, -32768, 32767)
    nav.isOverspeed = bool(source.get("isOverspeed", False))
    nav.warningLevel = {"NONE": 0, "WARNING": 1, "CRITICAL": 2}.get(source.get("warningLevel"), 0)

    scroll = source.get("swcLeftScrollTicks")
    if isinstance(scroll, bool) or not isinstance(scroll, int):
      nav.hasSwcLeftScrollTicks = False
      nav.swcLeftScrollTicks = 0
    else:
      nav.hasSwcLeftScrollTicks = True
      nav.swcLeftScrollTicks = bounded_int(scroll, 0, -32768, 32767)

    nav.vehicleLocationAgeMs = age_ms
    try:
      latitude = float(source.get("latitude"))
      longitude = float(source.get("longitude"))
    except (TypeError, ValueError):
      nav.hasVehicleLocation = False
    else:
      nav.hasVehicleLocation = -90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0
      if nav.hasVehicleLocation:
        nav.vehicleLatitude = latitude
        nav.vehicleLongitude = longitude

    source_lanes = source.get("lanes") if isinstance(source.get("lanes"), list) else []
    visible_lanes: list[tuple[dict[str, Any], int]] = []
    for source_lane in source_lanes[:16]:
      lane = source_lane if isinstance(source_lane, dict) else {}
      allowed_actions = lane.get("allowedActions") if isinstance(lane.get("allowedActions"), list) else []
      recommended_actions = lane.get("recommendedActions")
      if not isinstance(recommended_actions, list):
        recommended_actions = allowed_actions if lane.get("recommended", False) else []
      packed_mask = pack_lane_actions(allowed_actions, recommended_actions)
      if packed_mask & 0xFF:
        visible_lanes.append((lane, packed_mask))

    lanes = nav.init("lanes", len(visible_lanes))
    for index, (lane, mask) in enumerate(visible_lanes):
      lanes[index].index = bounded_int(lane.get("index"), index, 0, 255)
      lanes[index].actionsMask = mask
      lanes[index].recommended = bool((mask >> 8) & 0xFF)
      lanes[index].rawLaneType = bounded_int(lane.get("rawLaneType"), -1, -32768, 32767)

    source_cameras = source.get("cameras") if isinstance(source.get("cameras"), list) else []
    cameras = nav.init("cameras", len(source_cameras))
    for index, source_camera in enumerate(source_cameras):
      camera = source_camera if isinstance(source_camera, dict) else {}
      distance = camera.get("distanceMeters")
      limit_speed = camera.get("limitSpeedKph")
      average_speed = camera.get("averageSpeedKph")
      interval_remain = camera.get("intervalRemainDistanceMeters")
      cameras[index].cameraType = CAMERA_TYPES.get(str(camera.get("type") or "UNKNOWN"), -1)
      cameras[index].hasDistance = distance is not None
      cameras[index].distanceMeters = bounded_int(distance, 0, 0, 2**31 - 1)
      cameras[index].hasLimitSpeed = limit_speed is not None and bounded_int(limit_speed, 0, -1, 400) > 0
      cameras[index].limitSpeedKph = bounded_int(limit_speed, 0, -32768, 32767)
      cameras[index].hasAverageSpeed = average_speed is not None and bounded_int(average_speed, 0, -1, 400) > 0
      cameras[index].averageSpeedKph = bounded_int(average_speed, 0, -32768, 32767)
      cameras[index].hasIntervalRemainDistance = interval_remain is not None
      cameras[index].intervalRemainDistanceMeters = bounded_int(interval_remain, 0, 0, 2**31 - 1)

    try:
      self.pm.send("amapNavigationState", msg)
    except Exception as exc:  # noqa: BLE001 — keep the websocket alive if another publisher exists
      log.warning("cereal publish failed: %s", exc)


  def publish_route(self, force: bool = False) -> None:
    if self.route is None:
      return
    now = time.monotonic()
    if not force and now - self.last_route_publish_monotonic < ROUTE_REPUBLISH_INTERVAL:
      return

    source = self.route
    msg = messaging.new_message("amapRouteGeometry", valid=self.connected)
    route = msg.amapRouteGeometry
    route.revision = source["revision"]
    route.available = source["available"]
    route.pathId = source["pathId"]
    route.totalDistanceMeters = source["totalDistanceMeters"]
    route.sourcePointCount = source["sourcePointCount"]
    route.toleranceMeters = source["toleranceMeters"]
    source_points = source["points"]
    points = route.init("points", len(source_points))
    for index, (latitude, longitude) in enumerate(source_points):
      points[index].latitude = latitude
      points[index].longitude = longitude

    try:
      self.pm.send("amapRouteGeometry", msg)
      self.last_route_publish_monotonic = now
    except Exception as exc:  # noqa: BLE001 — keep the websocket alive if another publisher exists
      log.warning("route cereal publish failed: %s", exc)


async def run_server() -> None:
  bridge = AmapNavigationBridge()

  async def websocket_handler(request: web.Request) -> web.WebSocketResponse:
    ws = web.WebSocketResponse(heartbeat=5.0, max_msg_size=MAX_MESSAGE_SIZE)
    await ws.prepare(request)
    bridge.connected = True
    bridge.clients.add(ws)
    log.info("Android WS connected clients=%d peer=%s", len(bridge.clients), request.remote)
    try:
      async for message in ws:
        if message.type == WSMsgType.TEXT:
          try:
            message_kind = bridge.accept(message.data)
            if message_kind == "state":
              bridge.apply_follow_distance_preset()
              bridge.publish()
              bridge.publish_route()
            else:
              bridge.publish_route(force=True)
          except (json.JSONDecodeError, OverflowError, TypeError, ValueError):
            await ws.close(code=1003, message=b"invalid navigation payload")
            break
        elif message.type == WSMsgType.ERROR:
          break
    finally:
      bridge.clients.discard(ws)
      bridge.connected = len(bridge.clients) > 0
      log.info("Android WS disconnected clients=%d", len(bridge.clients))
    return ws

  app = web.Application(client_max_size=MAX_MESSAGE_SIZE)
  app.router.add_get(PATH, websocket_handler)
  runner = web.AppRunner(app)
  await runner.setup()
  site = web.TCPSite(runner, HOST, PORT)
  await site.start()
  log.info("listening on ws://%s:%s%s", HOST, PORT, PATH)

  try:
    await asyncio.Event().wait()
  finally:
    await runner.cleanup()



def main() -> None:
  asyncio.run(run_server())


if __name__ == "__main__":
  main()
