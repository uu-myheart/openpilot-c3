import unittest
from types import SimpleNamespace

from openpilot.sunnypilot.selfdrive.controls.controlsd_ext import (
  AMAP_NAVIGATION_MAX_AGE_MS,
  AMAP_SIGNAL_TURN_TYPES,
  AMAP_SPEED_CAMERA_TYPES,
  AMAP_TURN_SIGNAL_DISTANCE_METERS,
  KICK_ASS_NAVIGATION_DISTANCE_METERS,
  ControlsExt,
  FSD_TURN_SIGNAL_MODE_OFF,
  FSD_TURN_SIGNAL_MODE_ON,
  FSD_TURN_SIGNAL_MODE_TURN,
  amap_turn_signal_allowed,
  nearest_amap_speed_camera,
  should_cancel_fsd_turn_signal,
)


def nav_state(**overrides):
  values = {
    "connected": True,
    "lastMessageAgeMs": 0,
    "navigationMode": "REALTIME",
    "hasNextTurn": True,
    "nextTurnType": 2,
    "nextTurnDistanceMeters": AMAP_TURN_SIGNAL_DISTANCE_METERS - 1,
    "cameras": [],
  }
  values.update(overrides)
  return SimpleNamespace(**values)


class FakeParams:
  def __init__(self, values=None):
    self.values = dict(values or {})

  def get(self, key):
    return self.values.get(key)

  def get_bool(self, key):
    return bool(self.values.get(key, False))

  def put(self, key, value):
    self.values[key] = value

  def put_bool(self, key, value):
    self.values[key] = bool(value)


class TestFsdTurnSignalMode(unittest.TestCase):
  @staticmethod
  def read_mode(params):
    controls = ControlsExt.__new__(ControlsExt)
    controls.params = params
    return controls._read_fsd_turn_signal_mode()

  def test_migrates_legacy_boolean(self):
    params = FakeParams({"CancelFsdAutoTurnSignal": True})
    self.assertEqual(self.read_mode(params), FSD_TURN_SIGNAL_MODE_ON)
    self.assertEqual(params.values["FsdTurnSignalMode"], FSD_TURN_SIGNAL_MODE_ON)

  def test_reads_all_modes_and_syncs_legacy_boolean(self):
    for mode in (FSD_TURN_SIGNAL_MODE_OFF, FSD_TURN_SIGNAL_MODE_ON, FSD_TURN_SIGNAL_MODE_TURN):
      with self.subTest(mode=mode):
        params = FakeParams({"FsdTurnSignalMode": mode})
        self.assertEqual(self.read_mode(params), mode)
        self.assertEqual(params.values["CancelFsdAutoTurnSignal"], mode != FSD_TURN_SIGNAL_MODE_OFF)

  def test_clamps_invalid_mode(self):
    params = FakeParams({"FsdTurnSignalMode": 99})
    self.assertEqual(self.read_mode(params), FSD_TURN_SIGNAL_MODE_TURN)


  def test_mode_decision(self):
    allowed_turn = nav_state()
    blocked_turn = nav_state(hasNextTurn=False)
    self.assertFalse(should_cancel_fsd_turn_signal(FSD_TURN_SIGNAL_MODE_OFF, blocked_turn, False))
    self.assertTrue(should_cancel_fsd_turn_signal(FSD_TURN_SIGNAL_MODE_ON, allowed_turn, True))
    self.assertFalse(should_cancel_fsd_turn_signal(FSD_TURN_SIGNAL_MODE_TURN, allowed_turn, True))
    self.assertTrue(should_cancel_fsd_turn_signal(FSD_TURN_SIGNAL_MODE_TURN, blocked_turn, True))


class TestAmapTurnSignalPolicy(unittest.TestCase):
  def test_turn_mode_allows_supported_maneuvers(self):
    for turn_type in sorted(AMAP_SIGNAL_TURN_TYPES):
      with self.subTest(turn_type=turn_type):
        self.assertTrue(amap_turn_signal_allowed(nav_state(nextTurnType=turn_type), True))

  def test_turn_mode_excludes_straight_continue_and_roundabouts(self):
    for turn_type in [9, 20, 11, 12, 17, 18, *range(21, 29)]:
      with self.subTest(turn_type=turn_type):
        self.assertFalse(amap_turn_signal_allowed(nav_state(nextTurnType=turn_type), True))

  def test_turn_mode_uses_strict_100_meter_boundary(self):
    self.assertTrue(amap_turn_signal_allowed(nav_state(nextTurnDistanceMeters=99), True))
    self.assertFalse(amap_turn_signal_allowed(nav_state(nextTurnDistanceMeters=100), True))

  def test_turn_mode_rejects_missing_stale_or_invalid_navigation(self):
    cases = [
      ({"connected": False}, True),
      ({"lastMessageAgeMs": AMAP_NAVIGATION_MAX_AGE_MS + 1}, True),
      ({"hasNextTurn": False}, True),
      ({"nextTurnDistanceMeters": -1}, True),
      ({}, False),
    ]
    for overrides, valid in cases:
      with self.subTest(overrides=overrides, valid=valid):
        self.assertFalse(amap_turn_signal_allowed(nav_state(**overrides), valid))


def camera(camera_type: int, distance: int | None, limit: int | None):
  return SimpleNamespace(
    cameraType=camera_type,
    hasDistance=distance is not None,
    distanceMeters=distance or 0,
    hasLimitSpeed=limit is not None,
    limitSpeedKph=limit or 0,
  )


class TestAmapSpeedCameraSelection(unittest.TestCase):
  def test_selects_nearest_valid_speed_camera(self):
    cameras = [
      camera(0, 100, 10),
      camera(3, 50, 80),
      camera(0, 400, 60),
      camera(0, 200, 80),
    ]
    self.assertEqual(nearest_amap_speed_camera(nav_state(cameras=cameras), True), (80, 200))

  def test_accepts_speed_enforcement_camera_types_and_limit_boundaries(self):
    for camera_type in AMAP_SPEED_CAMERA_TYPES:
      for limit_kph in (20, 140):
        with self.subTest(camera_type=camera_type, limit_kph=limit_kph):
          selected = nearest_amap_speed_camera(nav_state(cameras=[camera(camera_type, 100, limit_kph)]), True)
          self.assertEqual(selected, (limit_kph, 100))

  def test_rejects_invalid_navigation_or_camera_fields(self):
    cases = [
      (nav_state(cameras=[camera(0, 100, 80)], connected=False), True),
      (nav_state(cameras=[camera(0, 100, 80)], lastMessageAgeMs=AMAP_NAVIGATION_MAX_AGE_MS + 1), True),
      (nav_state(cameras=[camera(0, 100, 80)]), False),
      (nav_state(cameras=[camera(0, None, 80)]), True),
      (nav_state(cameras=[camera(0, 100, None)]), True),
      (nav_state(cameras=[camera(0, 100, 19)]), True),
      (nav_state(cameras=[camera(0, 100, 141)]), True),
    ]
    for amap, valid in cases:
      with self.subTest(amap=amap, valid=valid):
        self.assertIsNone(nearest_amap_speed_camera(amap, valid))

  def test_same_distance_uses_existing_camera_type_priority(self):
    cameras = [
      camera(0, 100, 80),
      camera(8, 100, 70),
    ]
    self.assertEqual(nearest_amap_speed_camera(nav_state(cameras=cameras), True), (70, 100))


class FakeSubMaster:
  def __init__(self, amap, *, updated=True, alive=True, valid=True):
    self.data = {"amapNavigationState": amap}
    self.updated = {"amapNavigationState": updated}
    self.alive = {"amapNavigationState": alive}
    self.valid = {"amapNavigationState": valid}

  def __getitem__(self, service):
    return self.data[service]


class TestKickAssNavigationBlockedCache(unittest.TestCase):
  @staticmethod
  def controls():
    controls = ControlsExt.__new__(ControlsExt)
    controls.kick_ass_navigation_blocked = False
    return controls

  def test_recomputes_only_when_navigation_message_updates(self):
    controls = self.controls()
    blocked = nav_state(nextTurnDistanceMeters=KICK_ASS_NAVIGATION_DISTANCE_METERS)
    self.assertTrue(controls.update_kick_ass_navigation_blocked(FakeSubMaster(blocked)))

    unblocked = nav_state(nextTurnType=9)
    self.assertTrue(controls.update_kick_ass_navigation_blocked(FakeSubMaster(unblocked, updated=False)))

    self.assertFalse(controls.update_kick_ass_navigation_blocked(FakeSubMaster(unblocked, updated=True)))

  def test_clears_cached_result_when_navigation_service_is_not_alive(self):
    controls = self.controls()
    controls.kick_ass_navigation_blocked = True

    sm = FakeSubMaster(nav_state(), updated=False, alive=False)
    self.assertFalse(controls.update_kick_ass_navigation_blocked(sm))


class TestAmapSpeedCameraCache(unittest.TestCase):
  @staticmethod
  def controls():
    controls = ControlsExt.__new__(ControlsExt)
    controls.amap_speed_camera_valid = False
    controls.amap_speed_camera_limit_kph = 0
    controls.amap_speed_camera_distance_m = 0
    return controls

  def test_recomputes_only_when_navigation_message_updates(self):
    controls = self.controls()
    controls.update_amap_speed_camera(FakeSubMaster(
      nav_state(cameras=[camera(0, 200, 80)])
    ))
    self.assertTrue(controls.amap_speed_camera_valid)
    self.assertEqual(controls.amap_speed_camera_limit_kph, 80)
    self.assertEqual(controls.amap_speed_camera_distance_m, 200)

    controls.update_amap_speed_camera(FakeSubMaster(nav_state(cameras=[]), updated=False))
    self.assertTrue(controls.amap_speed_camera_valid)
    self.assertEqual(controls.amap_speed_camera_limit_kph, 80)

    controls.update_amap_speed_camera(FakeSubMaster(nav_state(cameras=[]), updated=True))
    self.assertFalse(controls.amap_speed_camera_valid)
    self.assertEqual(controls.amap_speed_camera_limit_kph, 0)
    self.assertEqual(controls.amap_speed_camera_distance_m, 0)

  def test_clears_cache_when_navigation_service_is_not_alive(self):
    controls = self.controls()
    controls.amap_speed_camera_valid = True
    controls.amap_speed_camera_limit_kph = 80
    controls.amap_speed_camera_distance_m = 200

    controls.update_amap_speed_camera(FakeSubMaster(nav_state(), updated=False, alive=False))
    self.assertFalse(controls.amap_speed_camera_valid)
    self.assertEqual(controls.amap_speed_camera_limit_kph, 0)
    self.assertEqual(controls.amap_speed_camera_distance_m, 0)


if __name__ == "__main__":
  unittest.main()
