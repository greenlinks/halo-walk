bl_info = {
    "name": "Halo Walk",
    "author": "mrgreen",
    "version": (1, 2, 0),
    "blender": (4, 2, 0),
    "location": "3D Viewport > Sidebar (N) > Halo",
    "description": "First-person playtesting with Halo-style movement presets",
    "category": "3D View",
}

import ctypes
import math
import time

import blf
import bpy
import gpu
from bpy.app.handlers import persistent
from gpu_extras.batch import batch_for_shader
from mathutils import Euler, Vector
from mathutils.bvhtree import BVHTree

WU = 3.048  # metres in one Halo world unit
UNIT_SCALE = {"M": 1.0, "WU": 1 / WU, "TOOL": 100 / WU}  # Blender units per metre

# All values in world units and seconds. See the notes in the panel.
# run/crouch = (forward, backward, sideways)
CLASSIC = dict(run=(2.25, 2.0, 2.0), accel=9.6, crouch=(0.9, 0.65, 0.6), caccel=1.05,
               air=1.05, height=0.70, cheight=0.50, eye=0.62, ceye=0.45, sprint=1.0)
MODERN = dict(run=(2.2, 1.98, 1.98), accel=8.5, crouch=(0.9, 0.81, 0.81), caccel=6.5,
              air=1.05, height=0.70, cheight=0.50, eye=0.60, ceye=0.42, sprint=1.35)

PRESETS = {
    "CE": dict(CLASSIC, label="Halo: CE", jump=2.1, gravity=3.21),
    "H2": dict(CLASSIC, label="Halo 2", jump=3.08, gravity=4.17),
    "H3": dict(CLASSIC, label="Halo 3", jump=3.08, gravity=4.17),
    "REACH": dict(MODERN, label="Halo: Reach", jump=2.3, gravity=3.75),
    "H4": dict(MODERN, label="Halo 4", jump=3.044, gravity=5.25,
               height=0.80, cheight=0.57, eye=0.725, ceye=0.50),
    "INF": dict(CLASSIC, label="Halo Infinite", jump=3.225, gravity=4.75, run=(2.6, 2.34, 2.34),
                accel=11.6, crouch=(1.35, 1.22, 1.22), caccel=9.0, sprint=1.2),
}
KEYS = dict(zip(("ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX"), PRESETS))


def stats(s):
    """Physics numbers in Blender units for the current settings."""
    p = PRESETS[s.preset]
    k = WU * UNIT_SCALE[s.units]
    out = {n: p[n] * k for n in ("accel", "caccel", "air", "height", "cheight", "eye", "ceye")}
    out["run"] = [v * k * s.speed_mult for v in p["run"]]
    out["crouch"] = [v * k * s.speed_mult for v in p["crouch"]]
    out["jump"] = p["jump"] * k * math.sqrt(s.jump_mult)  # jump_mult scales height
    out["gravity"] = p["gravity"] * k * s.gravity_mult
    out["sprint"] = p["sprint"]
    out["radius"] = 0.2 * k
    out["step"] = 0.12 * k
    return out


BUTTONS = {"UP": 0x0001, "DOWN": 0x0002, "LEFT": 0x0004, "RIGHT": 0x0008, "START": 0x0010,
           "BACK": 0x0020, "LS": 0x0040, "RS": 0x0080, "LB": 0x0100, "RB": 0x0200,
           "A": 0x1000, "B": 0x2000, "X": 0x4000, "Y": 0x8000}
LAYOUTS = {"DEFAULT": {"jump": "A", "sprint": "LB"},
           "BUMPER": {"jump": "LB", "sprint": "A"}}


TRAILS = []  # jump arcs, each a list of feet positions
DRAW = {}


def draw_trails():
    context = bpy.context
    settings = getattr(context.scene, "halo_walk", None)
    if not TRAILS or settings is None or not settings.show_trails:
        return
    shader = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
    shader.uniform_float("viewportSize", (context.region.width, context.region.height))
    shader.uniform_float("lineWidth", 3.0)
    shader.uniform_float("color", (1.0, 0.65, 0.1, 1.0))
    for trail in TRAILS:
        batch_for_shader(shader, "LINE_STRIP", {"pos": [tuple(v) for v in trail]}).draw(shader)


@persistent
def clear_trails_on_load(*args):
    TRAILS.clear()


class _Gamepad(ctypes.Structure):
    _fields_ = [("buttons", ctypes.c_ushort), ("lt", ctypes.c_ubyte), ("rt", ctypes.c_ubyte),
                ("lx", ctypes.c_short), ("ly", ctypes.c_short), ("rx", ctypes.c_short), ("ry", ctypes.c_short)]


class _State(ctypes.Structure):
    _fields_ = [("packet", ctypes.c_uint32), ("pad", _Gamepad)]


def stick(x, y, deadzone):
    """Radial deadzone; returns x, y with length 0..1."""
    x, y = x / 32767, y / 32767
    length = math.hypot(x, y)
    if length <= deadzone:
        return 0.0, 0.0
    scale = min(1.0, (length - deadzone) / (1 - deadzone)) / length
    return x * scale, y * scale


class Controller:
    """First connected XInput controller (Windows only)."""

    def __init__(self):
        self.dll, self.index, self.next_scan = None, None, 0.0
        for name in ("xinput1_4", "xinput9_1_0"):
            try:
                self.dll = ctypes.WinDLL(name)
                break
            except (AttributeError, OSError):
                pass

    def read(self):
        if self.dll is None:
            return None
        state = _State()
        if self.index is not None:
            if self.dll.XInputGetState(self.index, ctypes.byref(state)) == 0:
                return state.pad
            self.index = None
        if time.perf_counter() < self.next_scan:  # scanning empty slots is slow
            return None
        self.next_scan = time.perf_counter() + 2.0
        for i in range(4):
            if self.dll.XInputGetState(i, ctypes.byref(state)) == 0:
                self.index = i
                return state.pad
        return None
