import pyray as rl

from openpilot.common.params import Params
from openpilot.selfdrive.ui.ui_state import ui_state
from openpilot.system.ui.lib.application import gui_app
from openpilot.system.ui.widgets import Widget


class ExpButton(Widget):
  def __init__(self, button_size: int, icon_size: int):
    super().__init__()
    self._params = Params()
    self._experimental_mode = self._params.get_bool("ExperimentalMode")
    self._white_color = rl.Color(255, 255, 255, 255)
    self._black_bg = rl.Color(0, 0, 0, 166)
    self._chill_icon = gui_app.texture("icons/chffr_wheel.png", icon_size, icon_size)
    self._experimental_icon = gui_app.texture("icons/experimental.png", icon_size, icon_size)
    self._rect = rl.Rectangle(0, 0, button_size, button_size)

  def set_rect(self, rect: rl.Rectangle) -> None:
    self._rect.x, self._rect.y = rect.x, rect.y

  def _update_state(self) -> None:
    self._experimental_mode = ui_state.sm["selfdriveState"].deprecated.experimentalMode

  def _handle_mouse_release(self, _):
    super()._handle_mouse_release(_)
    current_mode = self._params.get_bool("ExperimentalMode")
    self._params.put_bool("ExperimentalMode", not current_mode)

  def _render(self, rect: rl.Rectangle) -> None:
    center_x = int(self._rect.x + self._rect.width // 2)
    center_y = int(self._rect.y + self._rect.height // 2)
    self._white_color.a = 180 if self.is_pressed else 255
    icon = self._experimental_icon if self._experimental_mode else self._chill_icon
    rl.draw_circle(center_x, center_y, self._rect.width / 2, self._black_bg)
    rl.draw_texture_ex(icon, rl.Vector2(center_x - icon.width / 2, center_y - icon.height / 2), 0.0, 1.0, self._white_color)
