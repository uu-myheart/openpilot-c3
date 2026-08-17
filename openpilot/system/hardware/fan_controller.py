#!/usr/bin/env python3
import numpy as np

from openpilot.common.pid import PIDController


class FanController:
  def __init__(self, rate: int) -> None:
    self.last_ignition = False
    self.high_temp_fan = False
    self.controller = PIDController(k_p=0, k_i=4e-3, rate=rate)

  def update(self, cur_temp: float, ignition: bool) -> int:
    self.controller.pos_limit = 100 if ignition else 30
    self.controller.neg_limit = 30 if ignition else 0

    if ignition != self.last_ignition:
      self.controller.reset()

    error = cur_temp - 75
    fan_pwr_out = int(self.controller.update(
                      error=error,
                      feedforward=np.interp(cur_temp, [60.0, 100.0], [0, 100])
                    ))

    # Raise the onroad fan ceiling at high temperature. Hysteresis prevents
    # the limit from toggling repeatedly when the filtered temperature is near 90 C.
    if cur_temp >= 90.0:
      self.high_temp_fan = True
    elif cur_temp <= 87.0:
      self.high_temp_fan = False

    fan_max = 60 if self.high_temp_fan else 40
    fan_pwr_out = min(fan_max, fan_pwr_out)
    self.last_ignition = ignition
    return fan_pwr_out
