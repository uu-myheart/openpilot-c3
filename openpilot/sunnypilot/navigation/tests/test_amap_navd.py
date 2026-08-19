import json

from sunnypilot.navigation.amap_navd import AmapNavigationBridge


def make_bridge() -> AmapNavigationBridge:
  bridge = AmapNavigationBridge.__new__(AmapNavigationBridge)
  bridge.last_received_monotonic = 0.0
  bridge.state = {}
  return bridge


def payload(timestamp: int) -> str:
  return json.dumps({
    "schemaVersion": 1,
    "state": {"timestamp": timestamp, "navigationMode": "REALTIME"},
  })


def test_accepts_each_valid_state() -> None:
  bridge = make_bridge()
  bridge.accept(payload(timestamp=2))

  assert bridge.state["timestamp"] == 2


def test_packs_allowed_and_recommended_actions_separately() -> None:
  import sunnypilot.navigation.amap_navd as amap_navd

  assert hasattr(amap_navd, "pack_lane_actions")
  assert amap_navd.pack_lane_actions(["STRAIGHT", "RIGHT"], ["STRAIGHT"]) == 0x0105
