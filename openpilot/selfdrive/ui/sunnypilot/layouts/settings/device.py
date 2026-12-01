from pathlib import Path
"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
from openpilot.selfdrive.ui.layouts.settings.device import DeviceLayout
from openpilot.selfdrive.ui.onroad.cabin_camera_dialog import CabinCameraDialog
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.common.hardware import HARDWARE
from openpilot.system.ui.lib.application import gui_app
from openpilot.system.ui.lib.multilang import tr
from openpilot.system.ui.sunnypilot.widgets.list_view import option_item_sp, multiple_button_item_sp, button_item_sp, \
  dual_button_item_sp, dual_button_option_item_sp, dual_option_item_sp, triple_button_item_sp, button_dual_option_item_sp, Spacer
from openpilot.system.ui.widgets import DialogResult
from openpilot.system.ui.widgets.button import ButtonStyle
from openpilot.system.ui.widgets.confirm_dialog import alert_dialog, ConfirmDialog
from openpilot.system.ui.widgets.list_view import text_item
from openpilot.system.ui.widgets.scroller_tici import LineSeparator

FSD_TURN_SIGNAL_MODE_OFF = 0
FSD_TURN_SIGNAL_MODE_ON = 1
FSD_TURN_SIGNAL_MODE_TURN = 2
FSD_TURN_SIGNAL_MODE_LABELS = ("OFF", "ON", "TURN")


def _read_fsd_turn_signal_mode() -> int:
  raw_mode = ui_state.params.get("FsdTurnSignalMode")
  if raw_mode is None:
    mode = FSD_TURN_SIGNAL_MODE_ON if ui_state.params.get_bool("CancelFsdAutoTurnSignal") else FSD_TURN_SIGNAL_MODE_OFF
    ui_state.params.put("FsdTurnSignalMode", mode)
  else:
    try:
      mode = int(raw_mode)
    except (TypeError, ValueError):
      mode = FSD_TURN_SIGNAL_MODE_OFF
    mode = max(FSD_TURN_SIGNAL_MODE_OFF, min(FSD_TURN_SIGNAL_MODE_TURN, mode))
  return mode


offroad_time_options = {
  0: 0,
  1: 5,
  2: 10,
  3: 15,
  4: 30,
  5: 60,
  6: 120,
  7: 180,
  8: 300,
  9: 600,
  10: 1440,
  11: 1800,
}


class DeviceLayoutSP(DeviceLayout):
  def __init__(self):
    DeviceLayout.__init__(self)
    self._scroller._line_separator = None

  def _initialize_items(self):
    DeviceLayout._initialize_items(self)

    self._always_offroad_btn = triple_button_item_sp(
      left_text=lambda: tr("Enable Always Offroad"),
      left_callback=self._handle_always_offroad,
      mid_text=lambda: "lat:tesla" if ui_state.params.get_bool("TeslaFsdBridgeLat") else "lat:comma",
      mid_callback=self._handle_fsd_lat,
      right_text=lambda: "bridge stock long",
      right_callback=self._handle_bridge_long,
    )

    self._kill_nag_btn = triple_button_item_sp(
      left_text=lambda: "Kill Nag",
      left_callback=self._handle_kill_nag,
      mid_text=lambda: f"Indicator:{FSD_TURN_SIGNAL_MODE_LABELS[_read_fsd_turn_signal_mode()]}",
      mid_callback=self._handle_fsd_turn_signal,
      right_text=lambda: "Loggerd",
      right_callback=self._handle_loggerd,
    )

    self._overspeed_sim_btn = triple_button_item_sp(
      left_text=lambda: "Overspeed Android",
      left_callback=self._handle_overspeed_sim,
      mid_text=lambda: "Alpha Longitudinal",
      mid_callback=self._handle_alpha_longitudinal,
      right_text=lambda: "Traffic Light",
      right_callback=self._handle_traffic_light,
    )

    self._early_kick_keep_btn = triple_button_item_sp(
      left_text=lambda: "Early Brake",
      left_callback=self._handle_early_brake,
      mid_text=lambda: "Kick Ass",
      mid_callback=self._handle_kick_ass,
      right_text=lambda: "Keep Close",
      right_callback=self._handle_keep_close,
    )

    self._t_follow_offset_row = button_dual_option_item_sp(
      button_text=lambda: "Dynamic T Follow",
      button_callback=self._handle_dynamic_t_follow,
      min_title=lambda: "T Follow Start",
      min_param="TeslaDynamicTFollowOffsetStart",
      max_title=lambda: "T Follow End",
      max_param="TeslaDynamicTFollowOffsetEnd",
      min_value=-200,
      max_value=300,
      value_change_step=5,
      enabled=True,
      use_float_scaling=True,
      value_suffix=" s",
    )
    self._t_follow_speed_row = button_dual_option_item_sp(
      button_text=lambda: "bus1:radar" if ui_state.params.get_bool("TeslaBus1Radar") else "bus1:vehicle",
      button_callback=self._handle_bus1_mode,
      min_title=lambda: "Speed Start",
      min_param="TeslaDynamicTFollowSpeedStart",
      max_title=lambda: "Speed End",
      max_param="TeslaDynamicTFollowSpeedEnd",
      min_value=0,
      max_value=150,
      value_change_step=5,
      enabled=True,
      min_min=0,
      min_max=145,
      max_min=5,
      max_max=150,
      value_suffix=" km/h",
      button_enabled=lambda: ui_state.is_offroad(),
    )
    self._fallback_long_row = button_dual_option_item_sp(
      button_text=lambda: "Radar Tracks",
      button_callback=self._handle_radar_tracks,
      min_title=lambda: "Long Start",
      min_param="TeslaRadarFallbackLongStart",
      max_title=lambda: "Long End",
      max_param="TeslaRadarFallbackLongEnd",
      min_value=0,
      max_value=250,
      value_change_step=5,
      enabled=True,
      min_min=0,
      min_max=245,
      max_min=5,
      max_max=250,
      value_suffix=" m",
    )
    self._fallback_lat_row = button_dual_option_item_sp(
      button_text=lambda: "Radar Fallback",
      button_callback=self._handle_radar_fallback,
      min_title=lambda: "Lat Start",
      min_param="TeslaRadarFallbackLatStart",
      max_title=lambda: "Lat End",
      max_param="TeslaRadarFallbackLatEnd",
      min_value=50,
      max_value=400,
      value_change_step=5,
      enabled=True,
      use_float_scaling=True,
      value_suffix=" m",
    )
    self._debug_catchup_btn = triple_button_item_sp(
      left_text=lambda: "Debug window",
      left_callback=self._handle_debug_window,
      mid_text=lambda: "Catch Up",
      mid_callback=self._handle_catch_up,
      right_text=lambda: "Disable Radar",
      right_callback=self._handle_disable_radar,
    )

    self._controls_separator_1 = (Spacer(10), LineSeparator(), Spacer(10))
    self._controls_separator_2 = (Spacer(90), LineSeparator(), Spacer(90))
    self._controls_separator_3 = (Spacer(10), LineSeparator(), Spacer(10))
    # Two empty button-height rows for swipe between the top controls and Debug window.
    self._bus1_swipe_space = (Spacer(150), LineSeparator(), Spacer(150))
    self._bus1_swipe_space_2 = (Spacer(150), LineSeparator(), Spacer(150))
    self._tl_collect_gap = (Spacer(150), LineSeparator(), Spacer(150))

    self._acc_min_row = dual_button_option_item_sp(
      left_text=lambda: "ACC Speed",
      left_callback=self._handle_custom_acc_speed,
      right_text=lambda: "acc_min",
      right_callback=self._handle_custom_acc_min,
      option_param="CustomAccMinKph",
      min_value=5,
      max_value=140,
      value_change_step=5,
    )
    self._auto_speed_row = dual_button_option_item_sp(
      left_text=lambda: "Auto Speed +",
      left_callback=self._handle_custom_acc_auto_speed_increase,
      right_text=lambda: "Auto Speed -",
      right_callback=self._handle_custom_acc_auto_speed_decrease,
      option_param="CustomAccAutoSpeedDecreaseMarginM",
      min_value=0,
      max_value=500,
      value_change_step=10,
    )

    self._tl_service_btn = triple_button_item_sp(
      left_text=lambda: "TL Collect",
      left_callback=self._handle_tl_collect,
      mid_text=lambda: "Service Mode",
      mid_callback=self._handle_service_mode,
      right_text="",
    )
    self._tl_service_btn.action_item.right_button.set_visible(False)

    def _clear_carparams(_value=None):
      ui_state.params.remove("CarParamsCache")
      ui_state.params.remove("CarParamsSPCache")

    self._jerk_limit_row = button_dual_option_item_sp(
      button_text=lambda: "Jerk Limit",
      button_callback=self._handle_jerk_limit,
      min_title=lambda: "Jerk Min",
      min_param="TeslaFsdJerkMin",
      max_title=lambda: "Jerk Max",
      max_param="TeslaFsdJerkMax",
      min_value=-1536,
      max_value=1524,
      value_change_step=12,
      enabled=lambda: ui_state.is_offroad(),
      min_min=-1536,
      min_max=0,
      max_min=0,
      max_max=1524,
      value_suffix=" m/s³",
      use_float_scaling=True,
    )
    self._accel_row = dual_option_item_sp(
      left_title=lambda: "Accel Start",
      left_param="TeslaFsdLongChillAccelMaxStart",
      right_title=lambda: "Accel End",
      right_param="TeslaFsdLongChillAccelMaxEnd",
      min_value=40,
      max_value=300,
      value_change_step=4,
      enabled=lambda: ui_state.is_offroad(),
      use_float_scaling=True,
      on_value_changed=_clear_carparams,
    )
    self._speed_row = dual_option_item_sp(
      left_title=lambda: "Speed Start",
      left_param="TeslaFsdLongChillSpeedStart",
      right_title=lambda: "Speed End",
      right_param="TeslaFsdLongChillSpeedEnd",
      min_value=0,
      max_value=150,
      value_change_step=5,
      enabled=lambda: ui_state.is_offroad(),
      left_min=0,
      left_max=145,
      right_min=5,
      right_max=150,
      value_suffix=" km/h",
      on_value_changed=_clear_carparams,
    )

    self._max_time_offroad = option_item_sp(
      title=lambda: tr("Max Time Offroad"),
      description=lambda: tr("Device will automatically shutdown after set time once the engine is turned off.\n(30h is the default)"),
      param="MaxTimeOffroad",
      min_value=0,
      max_value=11,
      value_change_step=1,
      on_value_changed=None,
      enabled=True,
      icon="",
      value_map=offroad_time_options,
      label_width=360,
      use_float_scaling=False,
      inline=True,
      label_callback=self._update_max_time_offroad_label
    )

    self._device_wake_mode = multiple_button_item_sp(
      title=lambda: tr("Wake Up Behavior"),
      description=self.wake_mode_description,
      param="DeviceBootMode",
      buttons=[lambda: tr("Default"), lambda: tr("Offroad")],
      button_width=364,
      callback=None,
      inline=True,
    )

    self._quiet_mode_and_dcam = dual_button_item_sp(
      left_text=lambda: tr("Quiet Mode"),
      right_text=lambda: tr("Driver Camera Preview"),
      left_callback=lambda: ui_state.params.put_bool("QuietMode", not ui_state.params.get_bool("QuietMode")),
      right_callback=lambda: gui_app.push_widget(CabinCameraDialog())
    )
    self._quiet_mode_and_dcam.action_item.right_button.set_button_style(ButtonStyle.NORMAL)

    self._reg_and_training = dual_button_item_sp(
      left_text=lambda: tr("Regulatory"),
      left_callback=self._on_regulatory,
      right_text=lambda: tr("Training Guide"),
      right_callback=self._on_review_training_guide
    )
    self._reg_and_training.action_item.right_button.set_button_style(ButtonStyle.NORMAL)

    self._onroad_uploads_and_reset_settings = dual_button_item_sp(
      left_text=lambda: tr("Onroad Uploads"),
      left_callback=lambda: ui_state.params.put_bool("OnroadUploads", not ui_state.params.get_bool("OnroadUploads")),
      right_text=lambda: tr("Reset Settings"),
      right_callback=self._reset_settings
    )

    self._power_buttons = dual_button_item_sp(
      left_text=lambda: tr("Reboot"),
      right_text=lambda: tr("Power Off"),
      left_callback=self._reboot_prompt,
      right_callback=self._power_off_prompt
    )

    items = [
      text_item(lambda: tr("Dongle ID"), self._params.get("DongleId") or (lambda: tr("N/A"))),
      LineSeparator(),
      text_item(lambda: tr("Serial"), self._params.get("HardwareSerial") or (lambda: tr("N/A"))),
      LineSeparator(),
      self._pair_device_btn,
      LineSeparator(),
      self._reset_calib_btn,
      LineSeparator(),
      button_item_sp(lambda: tr("Change Language"), lambda: tr("CHANGE"), callback=self._show_language_dialog),
      LineSeparator(),
      self._device_wake_mode,
      LineSeparator(),
      self._max_time_offroad,
      LineSeparator(height=10),
      self._quiet_mode_and_dcam,
      self._reg_and_training,
      self._onroad_uploads_and_reset_settings,
      Spacer(10),
      LineSeparator(height=10),
      self._power_buttons,
    ]

    return items

  def _offroad_transition(self):
    self._power_buttons.action_item.right_button.set_visible(ui_state.is_offroad())

  @staticmethod
  def wake_mode_description() -> str:
    def_str = tr("Default: Device will boot/wake-up normally & will be ready to engage.")
    offrd_str = tr("Offroad: Device will be in Always Offroad mode after boot/wake-up.")
    header = tr("Controls state of the device after boot/sleep.")

    return f"{header}\n\n{def_str}\n{offrd_str}"

  @staticmethod
  def _reset_settings():
    def _do_reset(result: int):
      if result == DialogResult.CONFIRM:
        for _key in ui_state.params.all_keys():
          ui_state.params.remove(_key)
        HARDWARE.reboot()

    def _second_confirm(result: int):
      if result == DialogResult.CONFIRM:
        gui_app.push_widget(ConfirmDialog(
          text=tr("The reset cannot be undone. You have been warned."),
          confirm_text=tr("Confirm"), callback=_do_reset
        ))

    gui_app.push_widget(ConfirmDialog(
      text=tr("Are you sure you want to reset all sunnypilot settings to default? Once the settings are reset, there is no going back."),
      confirm_text=tr("Reset"), callback=_second_confirm
    ))

  @staticmethod
  def _handle_always_offroad():
    if ui_state.engaged:
      gui_app.push_widget(alert_dialog(tr("Disengage to Enter Always Offroad Mode")))
      return

    _offroad_mode_state = ui_state.params.get_bool("OffroadMode")
    _offroad_mode_str = tr("Are you sure you want to exit Always Offroad mode?") if _offroad_mode_state else \
                        tr("Are you sure you want to enter Always Offroad mode?")

    def _set_always_offroad(result: int):
      if result == DialogResult.CONFIRM and not ui_state.engaged:
        ui_state.params.put_bool("OffroadMode", not _offroad_mode_state)

    gui_app.push_widget(ConfirmDialog(_offroad_mode_str, tr("Confirm"), callback=lambda result: _set_always_offroad(result)))

  @staticmethod
  def _handle_fsd_lat():
    try:
      enabled = not ui_state.params.get_bool("TeslaFsdBridgeLat")
    except Exception:
      enabled = True
    ui_state.params.put_bool("TeslaFsdBridgeLat", enabled)

  @staticmethod
  def _handle_bridge_long():
    try:
      enabled = not ui_state.params.get_bool("TeslaFsdLongChill")
    except Exception:
      enabled = True
    ui_state.params.put_bool("TeslaFsdLongChill", enabled)

  @staticmethod
  def _handle_jerk_limit():
    if not ui_state.is_offroad():
      return

    enabled = not ui_state.params.get_bool("TeslaFsdJerkLimit")
    ui_state.params.put_bool("TeslaFsdJerkLimit", enabled)

  @staticmethod
  def _handle_kill_nag():
    try:
      enabled = not ui_state.params.get_bool("TeslaKillNag")
    except Exception:
      enabled = True
    ui_state.params.put_bool("TeslaKillNag", enabled)

  @staticmethod
  def _handle_fsd_turn_signal():
    next_mode = (_read_fsd_turn_signal_mode() + 1) % 3
    ui_state.params.put("FsdTurnSignalMode", next_mode)
    ui_state.params.put_bool("CancelFsdAutoTurnSignal", next_mode != FSD_TURN_SIGNAL_MODE_OFF)

  @staticmethod
  def _handle_loggerd():
    try:
      enabled = not ui_state.params.get_bool("EnableLoggerd")
    except Exception:
      enabled = True
    ui_state.params.put_bool("EnableLoggerd", enabled)

  @staticmethod
  def _handle_overspeed_sim():
    try:
      enabled = not ui_state.params.get_bool("AmapOverspeedUseAndroid")
    except Exception:
      enabled = True
    ui_state.params.put_bool("AmapOverspeedUseAndroid", enabled)

  @staticmethod
  def _handle_traffic_light():
    enabled = not ui_state.params.get_bool("ShowTrafficLight")
    ui_state.params.put_bool("ShowTrafficLight", enabled)

  @staticmethod
  def _handle_custom_acc_speed():
    enabled = not ui_state.params.get_bool("CustomAccSpeedEnabled")
    ui_state.params.put_bool("CustomAccSpeedEnabled", enabled)

  @staticmethod
  def _handle_custom_acc_min():
    enabled = not ui_state.params.get_bool("CustomAccMinEnabled")
    ui_state.params.put_bool("CustomAccMinEnabled", enabled)

  @staticmethod
  def _handle_custom_acc_auto_speed_increase():
    enabled = not ui_state.params.get_bool("CustomAccAutoSpeedIncreaseEnabled")
    ui_state.params.put_bool("CustomAccAutoSpeedIncreaseEnabled", enabled)

  @staticmethod
  def _handle_custom_acc_auto_speed_decrease():
    enabled = not ui_state.params.get_bool("CustomAccAutoSpeedDecreaseEnabled")
    ui_state.params.put_bool("CustomAccAutoSpeedDecreaseEnabled", enabled)

  @staticmethod
  def _handle_tl_collect():
    enabled = not ui_state.params.get_bool("TeslaTlCollect")
    ui_state.params.put_bool("TeslaTlCollect", enabled)

  @staticmethod
  def _handle_service_mode():
    ui_state.params.put_bool("TeslaServiceModeRequest", True)

  @staticmethod
  def _handle_debug_window():
    enabled = not ui_state.params.get_bool("Tesla209DebugWindow")
    ui_state.params.put_bool("Tesla209DebugWindow", enabled)

  @staticmethod
  def _handle_radar_tracks():
    try:
      enabled = not ui_state.params.get_bool("TeslaRadarTracks")
    except Exception:
      enabled = True
    try:
      ui_state.params.put_bool("TeslaRadarTracks", enabled)
    except Exception:
      pass

  @staticmethod
  def _handle_early_brake():
    enabled = not ui_state.params.get_bool("TeslaEarlyBrake")
    ui_state.params.put_bool("TeslaEarlyBrake", enabled)

  @staticmethod
  def _handle_radar_fallback():
    try:
      enabled = not ui_state.params.get_bool("TeslaRadarFallback")
    except Exception:
      try:
        enabled = Path("/data/params/d/TeslaRadarFallback").read_text().strip() != "1"
      except Exception:
        enabled = True
    try:
      ui_state.params.put_bool("TeslaRadarFallback", enabled)
    except Exception:
      Path("/data/params/d/TeslaRadarFallback").write_text("1" if enabled else "0")

  @staticmethod
  def _handle_bus1_mode():
    if not ui_state.is_offroad():
      return
    enabled = not ui_state.params.get_bool("TeslaBus1Radar")
    ui_state.params.put_bool("TeslaBus1Radar", enabled)

  @staticmethod
  def _handle_kick_ass():
    enabled = not ui_state.params.get_bool("TeslaKickAss")
    ui_state.params.put_bool("TeslaKickAss", enabled)

  @staticmethod
  def _handle_catch_up():
    enabled = not ui_state.params.get_bool("TeslaCatchUp")
    ui_state.params.put_bool("TeslaCatchUp", enabled)

  @staticmethod
  def _handle_disable_radar():
    enabled = not ui_state.params.get_bool("TeslaDisableRadar")
    ui_state.params.put_bool("TeslaDisableRadar", enabled)

  @staticmethod
  def _handle_keep_close():
    enabled = not ui_state.params.get_bool("TeslaKeepClose")
    ui_state.params.put_bool("TeslaKeepClose", enabled)

  @staticmethod
  def _handle_dynamic_t_follow():
    enabled = not ui_state.params.get_bool("TeslaDynamicTFollow")
    ui_state.params.put_bool("TeslaDynamicTFollow", enabled)

  @staticmethod
  def _handle_alpha_longitudinal():
    if ui_state.engaged:
      gui_app.push_widget(alert_dialog(tr("Disengage to Change Alpha Longitudinal")))
      return
    enabled = not ui_state.params.get_bool("AlphaLongitudinalEnabled")
    ui_state.params.put_bool("AlphaLongitudinalEnabled", enabled)

  @staticmethod
  def _update_max_time_offroad_label(value: int) -> str:
    label = tr("Always On") if value == 0 else f"{value}" + tr("m") if value < 60 else f"{value // 60}" + tr("h")
    label += tr(" (Default)") if value == 1800 else ""
    return label

  def _update_state(self):
    super()._update_state()

    # Handle Always Offroad button
    always_offroad = ui_state.params.get_bool("OffroadMode")

    # Text & Color
    offroad_mode_btn_text = tr("Exit Always Offroad") if always_offroad else tr("Enable Always Offroad")
    offroad_mode_btn_style = ButtonStyle.PRIMARY if always_offroad else ButtonStyle.DANGER
    self._always_offroad_btn.action_item.left_button.set_text(offroad_mode_btn_text)
    self._always_offroad_btn.action_item.left_button.set_button_style(offroad_mode_btn_style)

    try:
      fsd_lat = ui_state.params.get_bool("TeslaFsdBridgeLat")
    except Exception:
      fsd_lat = False
    self._always_offroad_btn.action_item.mid_button.set_text("lat:tesla" if fsd_lat else "lat:comma")
    self._always_offroad_btn.action_item.mid_button.set_button_style(ButtonStyle.PRIMARY if fsd_lat else ButtonStyle.NORMAL)

    try:
      fsd_long = ui_state.params.get_bool("TeslaFsdLongChill")
    except Exception:
      fsd_long = False
    self._always_offroad_btn.action_item.right_button.set_button_style(ButtonStyle.PRIMARY if fsd_long else ButtonStyle.NORMAL)

    try:
      kill_nag = ui_state.params.get_bool("TeslaKillNag")
    except Exception:
      kill_nag = False
    self._kill_nag_btn.action_item.left_button.set_button_style(ButtonStyle.PRIMARY if kill_nag else ButtonStyle.NORMAL)

    fsd_turn_mode = _read_fsd_turn_signal_mode()
    self._kill_nag_btn.action_item.mid_button.set_text(f"Indicator:{FSD_TURN_SIGNAL_MODE_LABELS[fsd_turn_mode]}")
    self._kill_nag_btn.action_item.mid_button.set_button_style(
      ButtonStyle.PRIMARY if fsd_turn_mode != FSD_TURN_SIGNAL_MODE_OFF else ButtonStyle.NORMAL
    )

    try:
      loggerd = ui_state.params.get_bool("EnableLoggerd")
    except Exception:
      loggerd = False
    self._kill_nag_btn.action_item.right_button.set_button_style(ButtonStyle.PRIMARY if loggerd else ButtonStyle.NORMAL)

    try:
      overspeed_sim = ui_state.params.get_bool("AmapOverspeedUseAndroid")
    except Exception:
      overspeed_sim = False
    self._overspeed_sim_btn.action_item.left_button.set_button_style(ButtonStyle.PRIMARY if overspeed_sim else ButtonStyle.NORMAL)

    alpha_long = ui_state.params.get_bool("AlphaLongitudinalEnabled")
    self._overspeed_sim_btn.action_item.mid_button.set_button_style(ButtonStyle.PRIMARY if alpha_long else ButtonStyle.NORMAL)

    show_traffic_light = ui_state.params.get_bool("ShowTrafficLight")
    self._overspeed_sim_btn.action_item.right_button.set_button_style(
      ButtonStyle.PRIMARY if show_traffic_light else ButtonStyle.NORMAL
    )

    custom_acc_speed_enabled = ui_state.params.get_bool("CustomAccSpeedEnabled")
    self._acc_min_row.action_item.left_button.set_button_style(
      ButtonStyle.PRIMARY if custom_acc_speed_enabled else ButtonStyle.NORMAL
    )
    custom_acc_min_enabled = ui_state.params.get_bool("CustomAccMinEnabled")
    self._acc_min_row.action_item.right_button.set_button_style(
      ButtonStyle.PRIMARY if custom_acc_min_enabled else ButtonStyle.NORMAL
    )
    custom_acc_auto_speed_increase_enabled = ui_state.params.get_bool("CustomAccAutoSpeedIncreaseEnabled")
    self._auto_speed_row.action_item.left_button.set_button_style(
      ButtonStyle.PRIMARY if custom_acc_auto_speed_increase_enabled else ButtonStyle.NORMAL
    )
    custom_acc_auto_speed_decrease_enabled = ui_state.params.get_bool("CustomAccAutoSpeedDecreaseEnabled")
    self._auto_speed_row.action_item.right_button.set_button_style(
      ButtonStyle.PRIMARY if custom_acc_auto_speed_decrease_enabled else ButtonStyle.NORMAL
    )
    tl_collect = ui_state.params.get_bool("TeslaTlCollect")
    self._tl_service_btn.action_item.left_button.set_button_style(
      ButtonStyle.PRIMARY if tl_collect else ButtonStyle.NORMAL
    )

    early_brake = ui_state.params.get_bool("TeslaEarlyBrake")
    self._early_kick_keep_btn.action_item.left_button.set_button_style(
      ButtonStyle.PRIMARY if early_brake else ButtonStyle.NORMAL
    )
    kick_ass = ui_state.params.get_bool("TeslaKickAss")
    self._early_kick_keep_btn.action_item.mid_button.set_button_style(
      ButtonStyle.PRIMARY if kick_ass else ButtonStyle.NORMAL
    )
    keep_close = ui_state.params.get_bool("TeslaKeepClose")
    self._early_kick_keep_btn.action_item.right_button.set_button_style(
      ButtonStyle.PRIMARY if keep_close else ButtonStyle.NORMAL
    )

    dynamic_t_follow = ui_state.params.get_bool("TeslaDynamicTFollow")
    self._t_follow_offset_row.action_item.left_button.set_button_style(
      ButtonStyle.PRIMARY if dynamic_t_follow else ButtonStyle.NORMAL
    )
    bus1_radar = ui_state.params.get_bool("TeslaBus1Radar")
    self._t_follow_speed_row.action_item.left_button.set_text("bus1:radar" if bus1_radar else "bus1:vehicle")
    self._t_follow_speed_row.action_item.left_button.set_button_style(ButtonStyle.NORMAL)

    try:
      radar_tracks = ui_state.params.get_bool("TeslaRadarTracks")
    except Exception:
      radar_tracks = False
    self._fallback_long_row.action_item.left_button.set_button_style(
      ButtonStyle.PRIMARY if radar_tracks else ButtonStyle.NORMAL
    )
    try:
      radar_fallback = ui_state.params.get_bool("TeslaRadarFallback")
    except Exception:
      try:
        radar_fallback = Path("/data/params/d/TeslaRadarFallback").read_text().strip() == "1"
      except Exception:
        radar_fallback = False
    self._fallback_lat_row.action_item.left_button.set_button_style(
      ButtonStyle.PRIMARY if radar_fallback else ButtonStyle.NORMAL
    )
    debug_window = ui_state.params.get_bool("Tesla209DebugWindow")
    self._debug_catchup_btn.action_item.left_button.set_button_style(
      ButtonStyle.PRIMARY if debug_window else ButtonStyle.NORMAL
    )
    catch_up = ui_state.params.get_bool("TeslaCatchUp")
    self._debug_catchup_btn.action_item.mid_button.set_button_style(
      ButtonStyle.PRIMARY if catch_up else ButtonStyle.NORMAL
    )
    disable_radar = ui_state.params.get_bool("TeslaDisableRadar")
    self._debug_catchup_btn.action_item.right_button.set_button_style(
      ButtonStyle.PRIMARY if disable_radar else ButtonStyle.NORMAL
    )

    jerk_limit = ui_state.params.get_bool("TeslaFsdJerkLimit")
    self._jerk_limit_row.action_item.left_button.set_button_style(
      ButtonStyle.PRIMARY if jerk_limit else ButtonStyle.NORMAL
    )

    # Group rows 1-2, rows 3-4, and rows 5-7 with the same separators used by the rest of this page.
    placed = (self._always_offroad_btn, self._kill_nag_btn, *self._controls_separator_1,
              self._overspeed_sim_btn, *self._bus1_swipe_space,
              self._acc_min_row, self._auto_speed_row, self._tl_service_btn, *self._tl_collect_gap,
              self._early_kick_keep_btn,
              self._t_follow_offset_row, self._t_follow_speed_row,
              *self._bus1_swipe_space_2,
              self._fallback_long_row, self._fallback_lat_row, self._debug_catchup_btn,
              *self._controls_separator_2,
              self._jerk_limit_row, self._accel_row, self._speed_row, *self._controls_separator_3)
    for item in placed:
      if self._scroller._items.__contains__(item):
        self._scroller._items.remove(item)
    insert_at = 0
    for offset, item in enumerate(placed):
      self._scroller._items.insert(insert_at + offset, item)

    # Quiet Mode button
    self._quiet_mode_and_dcam.action_item.left_button.set_button_style(ButtonStyle.PRIMARY if ui_state.params.get_bool("QuietMode") else ButtonStyle.NORMAL)

    # Onroad Uploads
    self._onroad_uploads_and_reset_settings.action_item.left_button.set_button_style(
      ButtonStyle.PRIMARY if ui_state.params.get_bool("OnroadUploads") else ButtonStyle.NORMAL
    )

    # Offroad only buttons
    self._quiet_mode_and_dcam.action_item.right_button.set_enabled(ui_state.is_offroad())
    self._reg_and_training.action_item.left_button.set_enabled(ui_state.is_offroad())
    self._reg_and_training.action_item.right_button.set_enabled(ui_state.is_offroad())
    self._onroad_uploads_and_reset_settings.action_item.right_button.set_enabled(ui_state.is_offroad())
