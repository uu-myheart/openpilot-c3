"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
import time

import openpilot.cereal.messaging as messaging
from openpilot.cereal import log, custom

from opendbc.car import structs
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.sunnypilot import PARAMS_UPDATE_PERIOD
from openpilot.sunnypilot.livedelay.helpers import get_lat_delay
from openpilot.sunnypilot.modeld_v2.modeld_base import ModelStateBase
from openpilot.sunnypilot.selfdrive.controls.lib.blinker_pause_lateral import BlinkerPauseLateral
from openpilot.sunnypilot.selfdrive.controls.lib.latcontrol_torque_v0 import LatControlTorque as LatControlTorqueV0

FSD_TURN_SIGNAL_MODE_OFF = 0
FSD_TURN_SIGNAL_MODE_ON = 1
FSD_TURN_SIGNAL_MODE_TURN = 2

# AMap Navi SDK 11.2 IconType values that use a conventional turn signal.
# Straight/continue and roundabout maneuvers are deliberately excluded.
AMAP_SIGNAL_TURN_TYPES = frozenset({2, 3, 4, 5, 6, 7, 8, 19, 65, 66})
AMAP_TURN_SIGNAL_DISTANCE_METERS = 100
AMAP_NAVIGATION_MAX_AGE_MS = 1500
AMAP_STRAIGHT_TURN_TYPES = frozenset({9, 20})
KICK_ASS_NAVIGATION_DISTANCE_METERS = 500
AMAP_SPEED_CAMERA_TYPES = frozenset({0, 8, 9, 10})
AMAP_SPEED_CAMERA_TYPE_PRIORITY = {8: 2, 9: 2, 10: 1, 0: 0}
AMAP_SPEED_CAMERA_MIN_KPH = 20
AMAP_SPEED_CAMERA_MAX_KPH = 140


def amap_turn_signal_allowed(amap, message_valid: bool) -> bool:
  """Return whether TURN mode should preserve the current FSD signal request."""
  return bool(
    message_valid and
    amap.connected and
    amap.lastMessageAgeMs <= AMAP_NAVIGATION_MAX_AGE_MS and
    amap.hasNextTurn and
    amap.nextTurnType in AMAP_SIGNAL_TURN_TYPES and
    0 <= amap.nextTurnDistanceMeters < AMAP_TURN_SIGNAL_DISTANCE_METERS
  )


def should_cancel_fsd_turn_signal(mode: int, amap, message_valid: bool) -> bool:
  if mode == FSD_TURN_SIGNAL_MODE_OFF:
    return False
  if mode == FSD_TURN_SIGNAL_MODE_ON:
    return True
  return not amap_turn_signal_allowed(amap, message_valid)


def kick_ass_navigation_blocked(amap, message_valid: bool) -> bool:
  navigation_active = (message_valid and amap.connected and
                       amap.lastMessageAgeMs <= AMAP_NAVIGATION_MAX_AGE_MS and
                       str(amap.navigationMode).upper() == "REALTIME")
  return bool(navigation_active and amap.hasNextTurn and
              amap.nextTurnType not in AMAP_STRAIGHT_TURN_TYPES and
              0 <= amap.nextTurnDistanceMeters <= KICK_ASS_NAVIGATION_DISTANCE_METERS)


def nearest_amap_speed_camera(amap, message_valid: bool) -> tuple[int, int] | None:
  navigation_valid = (message_valid and amap.connected and
                      amap.lastMessageAgeMs <= AMAP_NAVIGATION_MAX_AGE_MS)
  if not navigation_valid:
    return None

  nearest = None
  for camera in amap.cameras:
    camera_type = int(camera.cameraType)
    distance_m = int(camera.distanceMeters)
    limit_kph = int(camera.limitSpeedKph)
    if (camera_type not in AMAP_SPEED_CAMERA_TYPES or
        not camera.hasDistance or distance_m < 0 or
        not camera.hasLimitSpeed or
        not AMAP_SPEED_CAMERA_MIN_KPH <= limit_kph <= AMAP_SPEED_CAMERA_MAX_KPH):
      continue

    if nearest is None:
      nearest = (camera_type, distance_m, limit_kph)
      continue

    nearest_type, nearest_distance, _ = nearest
    if (distance_m < nearest_distance or
        (distance_m == nearest_distance and
         AMAP_SPEED_CAMERA_TYPE_PRIORITY[camera_type] > AMAP_SPEED_CAMERA_TYPE_PRIORITY[nearest_type])):
      nearest = (camera_type, distance_m, limit_kph)

  if nearest is None:
    return None
  _, distance_m, limit_kph = nearest
  return limit_kph, distance_m


class ControlsExt(ModelStateBase):
  def __init__(self, CP: structs.CarParams, params: Params):
    ModelStateBase.__init__(self)
    self.CP = CP
    self.params = params
    self._param_update_time: float = 0.0
    self.fsd_turn_signal_mode = self._read_fsd_turn_signal_mode()
    self.kick_ass_navigation_blocked = False
    self.amap_speed_camera_valid = False
    self.amap_speed_camera_limit_kph = 0
    self.amap_speed_camera_distance_m = 0
    self.blinker_pause_lateral = BlinkerPauseLateral()

    cloudlog.info("controlsd_ext is waiting for CarParamsSP")
    self.CP_SP = messaging.log_from_bytes(params.get("CarParamsSP", block=True), custom.CarParamsSP)
    cloudlog.info("controlsd_ext got CarParamsSP")

    self.sm_services_ext = ['radarState', 'selfdriveStateSP', 'amapNavigationState']
    self.pm_services_ext = ['carControlSP']

  def _read_fsd_turn_signal_mode(self) -> int:
    raw_mode = self.params.get("FsdTurnSignalMode")
    if raw_mode is None:
      # One-time migration from the original boolean setting.
      mode = FSD_TURN_SIGNAL_MODE_ON if self.params.get_bool("CancelFsdAutoTurnSignal") else FSD_TURN_SIGNAL_MODE_OFF
      self.params.put("FsdTurnSignalMode", mode)
    else:
      try:
        mode = int(raw_mode)
      except (TypeError, ValueError):
        mode = FSD_TURN_SIGNAL_MODE_OFF
      mode = max(FSD_TURN_SIGNAL_MODE_OFF, min(FSD_TURN_SIGNAL_MODE_TURN, mode))

    # Keep the old key synchronized for compatibility with older code/UI.
    self.params.put_bool("CancelFsdAutoTurnSignal", mode != FSD_TURN_SIGNAL_MODE_OFF)
    return mode

  def initialize_lateral_control(self, lac, CI, dt):
    enforce_torque_control = self.params.get_bool("EnforceTorqueControl")
    torque_versions = self.params.get("TorqueControlTune")
    if not enforce_torque_control:
      if self.CP.lateralTuning.which() == 'torque':
        return LatControlTorqueV0(self.CP, self.CP_SP, CI, dt)  # FIXME-SP: revert when upstream fixes tuning issues with v1
      return lac

    if torque_versions == 0.0:  # v0
      return LatControlTorqueV0(self.CP, self.CP_SP, CI, dt)
    else:
      return lac

  def get_params_sp(self, sm: messaging.SubMaster) -> None:
    if time.monotonic() - self._param_update_time > PARAMS_UPDATE_PERIOD:
      self.blinker_pause_lateral.get_params()
      self.fsd_turn_signal_mode = self._read_fsd_turn_signal_mode()

      if self.CP.lateralTuning.which() == 'torque':
        self.lat_delay = get_lat_delay(self.params, sm["lateralDelay"].lateralDelay)

      self._param_update_time = time.monotonic()

  def get_lat_active(self, sm: messaging.SubMaster) -> bool:
    if self.blinker_pause_lateral.update(sm['carState']):
      return False

    ss_sp = sm['selfdriveStateSP']
    if ss_sp.mads.available:
      return bool(ss_sp.mads.active)

    # MADS not available, use stock state to engage
    return bool(sm['selfdriveState'].active)

  @staticmethod
  def get_lead_data(_lead, src: log.RadarState.LeadData) -> None:
    _lead.dRel = src.dRel
    _lead.yRel = src.yRel
    _lead.vRel = src.vRel
    _lead.aRel = src.deprecated.aRel
    _lead.vLead = src.vLead
    _lead.dPath = src.deprecated.dPath
    _lead.vLat = src.deprecated.vLat
    _lead.vLeadK = src.vLeadK
    _lead.aLeadK = src.aLeadK
    _lead.fcw = src.deprecated.fcw
    _lead.status = src.present
    _lead.aLeadTau = src.aLeadTau
    _lead.modelProb = src.modelProb
    _lead.radar = src.radar
    _lead.radarTrackId = src.radarTrackId

  def update_kick_ass_navigation_blocked(self, sm: messaging.SubMaster) -> bool:
    if sm.updated['amapNavigationState']:
      self.kick_ass_navigation_blocked = kick_ass_navigation_blocked(
        sm['amapNavigationState'], sm.valid['amapNavigationState']
      )
    elif not sm.alive['amapNavigationState']:
      self.kick_ass_navigation_blocked = False

    return self.kick_ass_navigation_blocked

  def update_amap_speed_camera(self, sm: messaging.SubMaster) -> None:
    if sm.updated['amapNavigationState']:
      nearest = nearest_amap_speed_camera(
        sm['amapNavigationState'], sm.valid['amapNavigationState']
      )
      self.amap_speed_camera_valid = nearest is not None
      if nearest is None:
        self.amap_speed_camera_limit_kph = 0
        self.amap_speed_camera_distance_m = 0
      else:
        self.amap_speed_camera_limit_kph, self.amap_speed_camera_distance_m = nearest
    elif not sm.alive['amapNavigationState']:
      self.amap_speed_camera_valid = False
      self.amap_speed_camera_limit_kph = 0
      self.amap_speed_camera_distance_m = 0

  def state_control_ext(self, sm: messaging.SubMaster) -> custom.CarControlSP:
    CC_SP = custom.CarControlSP.new_message()

    CC_SP.cancelFsdAutoTurnSignal = should_cancel_fsd_turn_signal(
      self.fsd_turn_signal_mode, sm['amapNavigationState'], sm.valid['amapNavigationState']
    )
    CC_SP.kickAssNavigationBlocked = self.update_kick_ass_navigation_blocked(sm)
    self.update_amap_speed_camera(sm)
    CC_SP.amapSpeedCameraValid = self.amap_speed_camera_valid
    CC_SP.amapSpeedCameraLimitKph = self.amap_speed_camera_limit_kph
    CC_SP.amapSpeedCameraDistanceMeters = self.amap_speed_camera_distance_m

    self.get_lead_data(CC_SP.leadOne, sm['radarState'].leadOne)
    self.get_lead_data(CC_SP.leadTwo, sm['radarState'].leadTwo)

    # MADS state
    mads_src = sm['selfdriveStateSP'].mads
    CC_SP.mads.state = mads_src.state
    CC_SP.mads.enabled = mads_src.enabled
    CC_SP.mads.active = mads_src.active
    CC_SP.mads.available = mads_src.available

    # ICBM state
    icbm_src = sm['selfdriveStateSP'].intelligentCruiseButtonManagement
    CC_SP.intelligentCruiseButtonManagement.state = icbm_src.state
    CC_SP.intelligentCruiseButtonManagement.sendButton = icbm_src.sendButton
    CC_SP.intelligentCruiseButtonManagement.vTarget = icbm_src.vTarget

    return CC_SP

  @staticmethod
  def publish_ext(CC_SP: custom.CarControlSP, sm: messaging.SubMaster, pm: messaging.PubMaster) -> None:
    cc_sp_send = messaging.new_message('carControlSP')
    cc_sp_send.valid = sm['carState'].canValid
    cc_sp_send.carControlSP = CC_SP

    pm.send('carControlSP', cc_sp_send)

  def run_ext(self, sm: messaging.SubMaster, pm: messaging.PubMaster) -> None:
    CC_SP = self.state_control_ext(sm)
    self.publish_ext(CC_SP, sm, pm)
