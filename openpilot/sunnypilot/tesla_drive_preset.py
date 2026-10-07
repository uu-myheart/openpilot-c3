from openpilot.common.params import Params

_PARAMS_DIR = "/data/params/d"


def _read_bool_file(key: str) -> bool:
  try:
    with open(f"{_PARAMS_DIR}/{key}") as handle:
      return handle.read().strip() == "1"
  except OSError:
    return False


def _put_bool(params: Params, key: str, value: bool) -> None:
  try:
    params.put_bool(key, value)
  except Exception:
    with open(f"{_PARAMS_DIR}/{key}", "w") as handle:
      handle.write("1" if value else "0")


def drive_preset_is_comma(params: Params) -> bool:
  try:
    return params.get_bool("TeslaDrivePreset")
  except Exception:
    return _read_bool_file("TeslaDrivePreset")


def apply_drive_preset(params: Params, comma: bool) -> None:
  if comma:
    _put_bool(params, "TeslaFsdBridgeLat", False)
    _put_bool(params, "TeslaFsdLongChill", False)
    _put_bool(params, "TeslaKillNag", False)
    _put_bool(params, "AlphaLongitudinalEnabled", True)
    _put_bool(params, "TeslaKickAss", False)
    _put_bool(params, "TeslaKeepClose", False)
    _put_bool(params, "TeslaEarlyBrake", False)
    _put_bool(params, "ExperimentalMode", True)
  else:
    _put_bool(params, "TeslaFsdBridgeLat", True)
    _put_bool(params, "TeslaFsdLongChill", True)
    _put_bool(params, "TeslaKillNag", True)
    _put_bool(params, "AlphaLongitudinalEnabled", False)
    _put_bool(params, "TeslaKickAss", True)
    _put_bool(params, "TeslaKeepClose", True)
    _put_bool(params, "TeslaEarlyBrake", True)
    _put_bool(params, "ExperimentalMode", False)
  _put_bool(params, "TeslaDrivePreset", comma)
