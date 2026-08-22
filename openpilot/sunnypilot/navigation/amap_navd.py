import asyncio
import json
import logging
import time
from typing import Any

from aiohttp import WSMsgType, web

from openpilot.cereal import messaging

logging.basicConfig(
  level=logging.INFO,
  format="%(asctime)s amap_navd %(levelname)s %(message)s",
)
log = logging.getLogger("amap_navd")

HOST = "0.0.0.0"
PORT = 7766
PATH = "/amap-navigation"
CAN_POLL_INTERVAL = 0.2
MAX_MESSAGE_SIZE = 32 * 1024
ROUTE_REPUBLISH_INTERVAL = 5.0

# Tesla UI_driverAssistMapData (BO_ 568 / 0x238) on vehicle bus1 (cereal src=1)
UI_MAP_DATA_ADDR = 568
UI_MAP_DATA_BUS = 1  # bus1 only (user requirement)
# SG_ UI_navRouteActive : 29|1@1+ (intel) → byte 3, bit 5
NAV_ROUTE_ACTIVE_BYTE = 3
NAV_ROUTE_ACTIVE_SHIFT = 5

# Tesla UI_locationStatus (BO_ 79 / 0x04F) on vehicle bus1.
UI_LOCATION_STATUS_ADDR = 79
VEHICLE_LOCATION_MAX_AGE_MS = 3000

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


def decode_nav_route_active(dat: bytes) -> int | None:
  if len(dat) <= NAV_ROUTE_ACTIVE_BYTE:
    return None
  return (dat[NAV_ROUTE_ACTIVE_BYTE] >> NAV_ROUTE_ACTIVE_SHIFT) & 1


def sign_extend(value: int, bits: int) -> int:
  sign_bit = 1 << (bits - 1)
  return value - (1 << bits) if value & sign_bit else value


def decode_vehicle_location(dat: bytes) -> tuple[float, float, float] | None:
  if len(dat) < 8:
    return None
  raw = int.from_bytes(dat[:8], "little")
  latitude = sign_extend(raw & ((1 << 28) - 1), 28) * 1e-6
  longitude = sign_extend((raw >> 28) & ((1 << 29) - 1), 29) * 1e-6
  accuracy = ((raw >> 57) & 0x7F) * 0.2
  if not (-90.0 <= latitude <= 90.0 and -180.0 <= longitude <= 180.0):
    return None
  return latitude, longitude, accuracy


class AmapNavigationBridge:
  def __init__(self) -> None:
    self.pm = messaging.PubMaster(["amapNavigationState", "amapRouteGeometry"])
    self.connected = False
    self.last_received_monotonic = 0.0
    self.state: dict[str, Any] = {}
    self.route: dict[str, Any] | None = None
    self.last_route_publish_monotonic = 0.0
    self.clients: set[web.WebSocketResponse] = set()
    # None until first bus1 sample; track last confirmed active bit
    self.prev_nav_route_active: int | None = None
    self.vehicle_location: tuple[float, float, float] | None = None
    self.vehicle_location_monotonic = 0.0

    self.sm = messaging.SubMaster(["can"])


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

    vehicle_location_age_ms = 0xFFFFFFFF if self.vehicle_location_monotonic == 0 else bounded_int(
      (now - self.vehicle_location_monotonic) * 1000, 0xFFFFFFFF, 0, 0xFFFFFFFF,
    )
    has_vehicle_location = self.vehicle_location is not None and vehicle_location_age_ms <= VEHICLE_LOCATION_MAX_AGE_MS
    nav.hasVehicleLocation = has_vehicle_location
    nav.vehicleLocationAgeMs = vehicle_location_age_ms
    if self.vehicle_location is not None:
      nav.vehicleLatitude, nav.vehicleLongitude, nav.vehicleLocationAccuracy = self.vehicle_location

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
    cameras = nav.init("cameras", min(len(source_cameras), 4))
    for index, source_camera in enumerate(source_cameras[:4]):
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
    except Exception as exc:  # noqa: BLE001 — keep WS/CAN path alive if another publisher exists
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
    except Exception as exc:  # noqa: BLE001 — keep WS/CAN path alive if another publisher exists
      log.warning("route cereal publish failed: %s", exc)


  def update_nav_route_active(self) -> None:
    """Store the latest Tesla UI_navRouteActive value from CAN bus1."""
    self.sm.update(0)

    if not self.sm.updated["can"]:
      return

    for c in self.sm["can"]:
      # User requirement: only use Tesla bus1.
      if c.src != UI_MAP_DATA_BUS:
        continue

      if c.address == UI_MAP_DATA_ADDR:
        bit = decode_nav_route_active(bytes(c.dat))
        if bit is not None:
          self.prev_nav_route_active = bit
      elif c.address == UI_LOCATION_STATUS_ADDR:
        location = decode_vehicle_location(bytes(c.dat))
        if location is not None:
          self.vehicle_location = location
          self.vehicle_location_monotonic = time.monotonic()


  async def broadcast_can_state(self) -> None:
    if not self.clients or self.prev_nav_route_active is None:
      return
    payload = json.dumps({
      "schemaVersion": 1,
      "timestampMs": int(time.time() * 1000),
      "data": {
        "is_tesla_nav_active": bool(self.prev_nav_route_active),
      },
    })
    dead: list[web.WebSocketResponse] = []
    sent = 0
    for ws in list(self.clients):
      if ws.closed:
        dead.append(ws)
        continue
      try:
        await ws.send_str(payload)
        sent += 1
      except (ConnectionError, RuntimeError) as exc:
        log.warning("send CAN state failed: %s", exc)
        dead.append(ws)
    for ws in dead:
      self.clients.discard(ws)
    if dead:
      log.info("broadcast CAN state sent=%d dead=%d", sent, len(dead))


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

  async def can_monitor_loop() -> None:
    """Send the latest Tesla CAN state to Android every 200 ms."""
    while True:
      bridge.update_nav_route_active()
      await bridge.broadcast_can_state()
      await asyncio.sleep(CAN_POLL_INTERVAL)


  try:
    await asyncio.gather(
      can_monitor_loop(),
    )
  finally:
    await runner.cleanup()



def main() -> None:
  asyncio.run(run_server())


if __name__ == "__main__":
  main()
