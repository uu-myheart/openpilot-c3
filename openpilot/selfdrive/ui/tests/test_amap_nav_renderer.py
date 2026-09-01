from types import SimpleNamespace

import pytest

from openpilot.selfdrive.ui.sunnypilot.onroad.amap_nav_renderer import AmapNavRenderer


def camera(camera_type: int, distance: int | None, limit: int | None):
  return SimpleNamespace(
    cameraType=camera_type,
    hasDistance=distance is not None,
    distanceMeters=distance or 0,
    hasLimitSpeed=limit is not None,
    limitSpeedKph=limit or 0,
  )


def test_selects_nearest_speed_camera_instead_of_lowest_limit() -> None:
  cameras = [
    camera(0, 1200, 60),
    camera(0, 200, 80),
  ]

  assert AmapNavRenderer._select_nearest_speed_camera(cameras) == (0, 200, 80)


@pytest.mark.parametrize("camera_type", [0, 8, 9, 10])
def test_accepts_all_speed_enforcement_camera_types(camera_type: int) -> None:
  cameras = [camera(3, 50, 30), camera(camera_type, 100, 80)]

  assert AmapNavRenderer._select_nearest_speed_camera(cameras) == (camera_type, 100, 80)


def test_nearest_speed_camera_with_invalid_limit_does_not_use_farther_camera() -> None:
  cameras = [camera(10, 100, None), camera(0, 200, 80)]

  assert AmapNavRenderer._select_nearest_speed_camera(cameras) is None


def test_overspeed_switch_uses_android_result_when_enabled() -> None:
  renderer = AmapNavRenderer.__new__(AmapNavRenderer)
  renderer._use_android_overspeed = True
  renderer._overspeed_android = True
  renderer._cameras = []
  renderer._speed_kph = 0.0

  assert renderer._overspeed()


def test_overspeed_switch_keeps_existing_comma_calculation_when_disabled() -> None:
  renderer = AmapNavRenderer.__new__(AmapNavRenderer)
  renderer._use_android_overspeed = False
  renderer._overspeed_android = False
  renderer._cameras = [camera(0, 100, 80)]

  renderer._speed_kph = 82.0
  assert not renderer._overspeed()
  renderer._speed_kph = 82.1
  assert renderer._overspeed()


def test_comma_overspeed_uses_500_meter_camera_range() -> None:
  renderer = AmapNavRenderer.__new__(AmapNavRenderer)
  renderer._use_android_overspeed = False
  renderer._overspeed_android = False
  renderer._speed_kph = 83.0

  renderer._cameras = [camera(0, 500, 80)]
  assert renderer._overspeed()
  renderer._cameras = [camera(0, 501, 80)]
  assert not renderer._overspeed()


def test_same_distance_prefers_interval_start_over_speed() -> None:
  cameras = [
    camera(0, 500, 70),
    camera(8, 500, 70),
  ]
  assert AmapNavRenderer._select_nearest_speed_camera(cameras) == (8, 500, 70)


def test_same_distance_keeps_interval_when_speed_comes_second() -> None:
  cameras = [
    camera(8, 500, 70),
    camera(0, 500, 70),
  ]
  assert AmapNavRenderer._select_nearest_speed_camera(cameras) == (8, 500, 70)


def test_same_distance_prefers_interval_end_over_speed() -> None:
  cameras = [
    camera(0, 500, 70),
    camera(9, 500, 70),
  ]
  assert AmapNavRenderer._select_nearest_speed_camera(cameras) == (9, 500, 70)


def test_nearer_speed_still_wins_over_farther_interval() -> None:
  cameras = [
    camera(0, 200, 80),
    camera(8, 500, 70),
  ]
  assert AmapNavRenderer._select_nearest_speed_camera(cameras) == (0, 200, 80)
