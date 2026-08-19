"""Mapbox Lane Guidance lookup + Raylib atlas draw.

Canvas names and flip rules follow navigation-ui-resources/docs/lanes.md.
Driving side is right-hand traffic (China / Tesla).
"""
from __future__ import annotations

import json
from importlib.resources import as_file, files

import pyray as rl

from openpilot.system.ui.lib.application import gui_app

ATLAS_BASE = "navigation/lane_guidance_base.png"
ATLAS_HI = "navigation/lane_guidance_hi.png"
COLOR_DEFAULT = rl.WHITE
COLOR_HIGHLIGHT = rl.Color(52, 117, 166, 255)
ATLAS_MAP_RES = files("openpilot.selfdrive").joinpath("assets/navigation/lane_guidance.json")

# Internal flags. Amap currently fills STRAIGHT/LEFT/RIGHT/UTURN(/UTURN_RIGHT).
NONE = 0
UTURN = 1 << 0
SHARP_LEFT = 1 << 1
LEFT = 1 << 2
SLIGHT_LEFT = 1 << 3
STRAIGHT = 1 << 4
SLIGHT_RIGHT = 1 << 5
RIGHT = 1 << 6
SHARP_RIGHT = 1 << 7
UTURN_RIGHT = 1 << 8

# Amap actionsMask low/high byte (amap_navd.ACTION_BITS)
AMAP_STRAIGHT = 0x01
AMAP_LEFT = 0x02
AMAP_RIGHT = 0x04
AMAP_UTURN = 0x08
AMAP_UTURN_RIGHT = 0x10

AMAP_TO_DIR = (
  (AMAP_STRAIGHT, STRAIGHT),
  (AMAP_LEFT, LEFT),
  (AMAP_RIGHT, RIGHT),
  (AMAP_UTURN, UTURN),
  (AMAP_UTURN_RIGHT, UTURN_RIGHT),
)

# Amap nextTurnType -> single direction
TURN_TYPE_TO_DIR = {
  2: LEFT,
  3: RIGHT,
  4: SLIGHT_LEFT,
  5: SLIGHT_RIGHT,
  6: SHARP_LEFT,
  7: SHARP_RIGHT,
  8: UTURN,
  9: STRAIGHT,
  11: UTURN,
  12: UTURN,
  18: UTURN,
  19: UTURN_RIGHT,
  20: STRAIGHT,
  21: UTURN,
  65: STRAIGHT,
  66: STRAIGHT,
}

# token, leftward?, rightward?
_DIR_META = (
  (UTURN, "uturn", True, False),
  (SHARP_LEFT, "sharp left", True, False),
  (LEFT, "left", True, False),
  (SLIGHT_LEFT, "slight left", True, False),
  (STRAIGHT, "straight", False, False),
  (SLIGHT_RIGHT, "slight right", False, True),
  (RIGHT, "right", False, True),
  (SHARP_RIGHT, "sharp right", False, True),
  (UTURN_RIGHT, "uturn", False, True),
)

_SORT = (
  "opposite uturn",
  "opposite sharp turn",
  "opposite turn",
  "opposite slight turn",
  "straight",
  "slight turn",
  "turn",
  "sharp turn",
  "uturn",
)


def amap_mask_to_dirs(mask: int) -> int:
  dirs = 0
  for bit, flag in AMAP_TO_DIR:
    if mask & bit:
      dirs |= flag
  return dirs


def _tokens(dirs: int) -> list[tuple[str, bool, bool]]:
  out = []
  for flag, name, leftward, rightward in _DIR_META:
    if dirs & flag:
      out.append((name, leftward, rightward))
  return out


def _canon(name: str) -> str:
  return name.replace("left", "turn").replace("right", "turn")


def resolve_canvas(dirs: int, recommended: int = 0) -> tuple[str, bool]:
  """Return (canvas_name, flip_x) per Mapbox lanes.md. RHT."""
  items = _tokens(dirs)
  if not items:
    return "lane straight", False

  rec_items = _tokens(recommended & dirs) if recommended else []
  valid_raw = rec_items[0][0] if len(rec_items) == 1 else None

  has_left = any(l for _, l, _ in items)
  has_right = any(r for _, _, r in items)
  flipped = False
  valid_is_left = False
  if valid_raw is not None:
    for name, l, _r in items:
      if name == valid_raw:
        valid_is_left = l
        break

  named: list[str] = []
  if has_left and has_right:
    if valid_raw is not None and valid_is_left:
      flipped = True
      for name, _l, r in items:
        named.append(("opposite " + name) if r else name)
    else:
      for name, l, _r in items:
        named.append(("opposite " + name) if l else name)
  else:
    if has_left:
      flipped = True
    named = [name for name, _l, _r in items]

  named = [_canon(n) for n in named]
  valid = _canon(valid_raw) if valid_raw is not None else None

  named = list(dict.fromkeys(named))
  named.sort(key=lambda n: _SORT.index(n) if n in _SORT else 99)
  if len(named) > 3:
    keep = []
    if valid in named:
      keep.append(valid)
    for n in named:
      if n not in keep:
        keep.append(n)
      if len(keep) == 3:
        break
    named = sorted(keep, key=lambda n: _SORT.index(n) if n in _SORT else 99)

  canvas = "lane " + " or ".join(named)
  if valid:
    canvas = f"{canvas} using {valid}"
  return canvas, flipped


def _fallback(canvas: str) -> list[str]:
  if " using " in canvas:
    base, valid = canvas.split(" using ", 1)
    return [canvas, f"lane {valid} using {valid}", base, "lane straight"]
  return [canvas, "lane straight"]


class LaneGuidanceRenderer:
  def __init__(self):
    self._base: rl.Texture | None = None
    self._base_flip: rl.Texture | None = None
    self._hi: rl.Texture | None = None
    self._hi_flip: rl.Texture | None = None
    self._atlas_w = 0
    self._icons: dict[str, dict[str, int]] = {}

  def _ensure(self) -> bool:
    if self._base is not None:
      return True
    try:
      with as_file(ATLAS_MAP_RES) as path:
        meta = json.loads(path.read_text())
      self._icons = meta["icons"]
      self._atlas_w = int(meta["width"])
      self._base = gui_app.texture(ATLAS_BASE)
      self._base_flip = gui_app.texture(ATLAS_BASE, flip_x=True)
      self._hi = gui_app.texture(ATLAS_HI)
      self._hi_flip = gui_app.texture(ATLAS_HI, flip_x=True)
    except Exception:
      self._base = None
      return False
    return self._base is not None

  def _blit(self, tex: rl.Texture, src: dict[str, int], rect: rl.Rectangle, flip: bool, tint: rl.Color) -> None:
    sx, sy, sw, sh = float(src["x"]), float(src["y"]), float(src["w"]), float(src["h"])
    if flip:
      sx = float(self._atlas_w) - sx - sw
    rl.draw_texture_pro(tex, rl.Rectangle(sx, sy, sw, sh), rect, rl.Vector2(0, 0), 0.0, tint)

  def draw_dirs(self, rect: rl.Rectangle, dirs: int, recommended: int = 0,
                color: rl.Color | None = None) -> None:
    if not self._ensure() or dirs == 0:
      return
    canvas, flip = resolve_canvas(dirs, recommended)
    src = None
    for name in _fallback(canvas):
      src = self._icons.get(name)
      if src is not None:
        break
    if src is None:
      return
    default = color if color is not None else COLOR_DEFAULT
    self._blit(self._base_flip if flip else self._base, src, rect, flip, default)
    self._blit(self._hi_flip if flip else self._hi, src, rect, flip, COLOR_HIGHLIGHT)

  def draw_amap_lane(self, rect: rl.Rectangle, allowed_mask: int, recommended_mask: int,
                     color: rl.Color | None = None) -> None:
    rec = recommended_mask
    # Multi-arm, all favored → equal weight (no using). Single-arm favored → using highlight.
    if rec == 0:
      rec = 0
    elif rec == allowed_mask and bin(allowed_mask).count("1") > 1:
      rec = 0
    self.draw_dirs(rect, amap_mask_to_dirs(allowed_mask), amap_mask_to_dirs(rec), color)

  def draw_turn_type(self, rect: rl.Rectangle, turn_type: int, color: rl.Color | None = None) -> None:
    dirs = TURN_TYPE_TO_DIR.get(int(turn_type), STRAIGHT)
    self.draw_dirs(rect, dirs, 0, color)
