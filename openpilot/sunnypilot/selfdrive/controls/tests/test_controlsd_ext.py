import unittest
from types import SimpleNamespace

from openpilot.sunnypilot.selfdrive.controls.controlsd_ext import (
  AMAP_NAVIGATION_MAX_AGE_MS,
  AMAP_SIGNAL_TURN_TYPES,
  AMAP_TURN_SIGNAL_DISTANCE_METERS,
  ControlsExt,
  FSD_TURN_SIGNAL_MODE_OFF,
  FSD_TURN_SIGNAL_MODE_ON,
  FSD_TURN_SIGNAL_MODE_TURN,
  amap_turn_signal_allowed,
  should_cancel_fsd_turn_signal,
)


def nav_state(**overrides):
  values = {
    "connected": True,
    "lastMessageAgeMs": 0,
    "hasNextTurn": True,
    "nextTurnType": 2,
    "nextTurnDistanceMeters": AMAP_TURN_SIGNAL_DISTANCE_METERS - 1,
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


if __name__ == "__main__":
  unittest.main()
