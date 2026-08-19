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
PUBLISH_INTERVAL = 0.25
CAN_POLL_INTERVAL = 0.2  # evaluate last-seen bit often; 568 frames can be sparse
MAX_MESSAGE_SIZE = 32 * 1024

# Tesla UI_driverAssistMapData (BO_ 568 / 0x238) on vehicle bus1 (cereal src=1)
UI_MAP_DATA_ADDR = 568
UI_MAP_DATA_BUS = 1  # bus1 only (user requirement)
# SG_ UI_navRouteActive : 29|1@1+ (intel) → byte 3, bit 5
NAV_ROUTE_ACTIVE_BYTE = 3
NAV_ROUTE_ACTIVE_SHIFT = 5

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


class AmapNavigationBridge:
  def __init__(self) -> None:
    self.pm = messaging.PubMaster(["amapNavigationState"])
    self.connected = False
    self.last_received_monotonic = 0.0
    self.state: dict[str, Any] = {}
    self.clients: set[web.WebSocketResponse] = set()
    # None until first bus1 sample; track last confirmed active bit
    self.prev_nav_route_active: int | None = None

    self.sm = messaging.SubMaster(["can"])


  def accept(self, payload: str) -> None:
    document = json.loads(payload)
    if document.get("schemaVersion") != 1 or not isinstance(document.get("state"), dict):
      raise ValueError("unsupported navigation schema")
    self.state = document["state"]
    self.last_received_monotonic = time.monotonic()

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


  def poll_nav_route_active_edge(self) -> bool:
    """Detect Tesla UI_navRouteActive falling edge on CAN bus1.

    Simple logic:
    - Read latest CAN 568 message.
    - Keep previous UI_navRouteActive value.
    - Trigger stop when state changes from 1 -> 0.
    """
    self.sm.update(0)

    if not self.sm.updated["can"]:
      return False

    for c in self.sm["can"]:
      # User requirement: only use Tesla bus1.
      if c.src != UI_MAP_DATA_BUS:
        continue

      if c.address != UI_MAP_DATA_ADDR:
        continue

      bit = decode_nav_route_active(bytes(c.dat))
      if bit is None:
        continue

      previous = self.prev_nav_route_active

      self.prev_nav_route_active = bit

      if previous == 1 and bit == 0:
        log.info(
          "STOP_NAV: UI_navRouteActive falling edge bus=%s clients=%d mode=%s",
          UI_MAP_DATA_BUS,
          len(self.clients),
          self.state.get("navigationMode"),
        )
        return True

    return False


  async def broadcast_stop_navigation(self) -> None:
    if not self.clients:
      log.warning("EDGE stopNavigation but no Android WS clients connected")
      return
    payload = json.dumps({
      "schemaVersion": 1,
      "type": "command",
      "command": "stopNavigation",
      "reason": "teslaNavRouteInactive",
      "timestampMs": int(time.time() * 1000),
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
        log.warning("send stopNavigation failed: %s", exc)
        dead.append(ws)
    for ws in dead:
      self.clients.discard(ws)
    log.info("broadcast stopNavigation sent=%d dead=%d", sent, len(dead))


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
            bridge.accept(message.data)
          except (json.JSONDecodeError, TypeError, ValueError):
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

  async def publish_loop() -> None:
    """Publish Android navigation state to cereal periodically."""
    while True:
      bridge.publish()
      await asyncio.sleep(PUBLISH_INTERVAL)


  async def can_monitor_loop() -> None:
    """Monitor Tesla CAN and send stopNavigation on 1 -> 0 edge."""
    while True:
      if bridge.poll_nav_route_active_edge():
        await bridge.broadcast_stop_navigation()
      await asyncio.sleep(CAN_POLL_INTERVAL)


  try:
    await asyncio.gather(
      publish_loop(),
      can_monitor_loop(),
    )
  finally:
    await runner.cleanup()



def main() -> None:
  asyncio.run(run_server())


if __name__ == "__main__":
  main()
