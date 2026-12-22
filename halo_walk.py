bl_info = {
    "name": "Halo Walk",
    "author": "mrgreen",
    "version": (1, 0, 0),
    "blender": (4, 2, 0),
    "location": "3D Viewport > Sidebar (N) > Halo",
    "description": "First-person playtesting with Halo-style movement presets",
    "category": "3D View",
}

import math
import time

import blf
import bpy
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


class _ColliderEntry:
    __slots__ = (
        "ob", "cache_key",
        "min_x", "min_y", "min_z",
        "max_x", "max_y", "max_z",
        "mat", "mat_inv", "dir_inv", "normal_mat", "inv_bound",
    )

    def __init__(self, ob, cache_key, bounds, mat, mat_inv, dir_inv, normal_mat, inv_bound):
        self.ob = ob
        self.cache_key = cache_key
        (self.min_x, self.min_y, self.min_z,
         self.max_x, self.max_y, self.max_z) = bounds
        self.mat = mat
        self.mat_inv = mat_inv
        self.dir_inv = dir_inv
        self.normal_mat = normal_mat
        self.inv_bound = inv_bound


class SceneCollider:
    """Lazy per-object BVH collider with a 2D spatial grid broadphase.

    Startup only reads object bounds and transforms (milliseconds even on
    large scenes). Local-space BVHTrees are built in C via BVHTree.FromObject
    on first query and shared across instances of the same mesh data.
    """

    def __init__(self, context):
        self.depsgraph = context.evaluated_depsgraph_get()
        self._bvh_cache = {}
        self._entries = []
        self._large = []
        self._grid = {}
        self._inv_cell = 1.0

        entries = []
        extents = []
        valid_types = {"MESH", "CURVE", "SURFACE", "FONT", "META"}
        skip_display = {"WIRE", "BOUNDS"}
        inf = math.inf
        sqrt = math.sqrt

        for inst in self.depsgraph.object_instances:
            ob = inst.object
            if ob.type not in valid_types:
                continue
            if ob.display_type in skip_display:
                continue
            if not inst.is_instance and not ob.original.visible_get():
                continue

            mat = inst.matrix_world.copy()
            try:
                mat_inv = mat.inverted()
            except ValueError:
                continue

            # Compute local AABB from the cached 8-corner bound_box.
            lx0 = ly0 = lz0 = inf
            lx1 = ly1 = lz1 = -inf
            for c in ob.bound_box:
                x, y, z = c[0], c[1], c[2]
                if x < lx0:
                    lx0 = x
                if x > lx1:
                    lx1 = x
                if y < ly0:
                    ly0 = y
                if y > ly1:
                    ly1 = y
                if z < lz0:
                    lz0 = z
                if z > lz1:
                    lz1 = z
            if lx0 > lx1:
                continue

            # Arvo's AABB transform (world-space bounds without Vector allocs).
            m00, m01, m02, m03 = mat[0]
            m10, m11, m12, m13 = mat[1]
            m20, m21, m22, m23 = mat[2]

            ax, bx = m00 * lx0, m00 * lx1
            ay, by = m01 * ly0, m01 * ly1
            az, bz = m02 * lz0, m02 * lz1
            min_x = m03 + (ax if ax < bx else bx) + (ay if ay < by else by) + (az if az < bz else bz)
            max_x = m03 + (bx if ax < bx else ax) + (by if ay < by else ay) + (bz if az < bz else az)

            ax, bx = m10 * lx0, m10 * lx1
            ay, by = m11 * ly0, m11 * ly1
            az, bz = m12 * lz0, m12 * lz1
            min_y = m13 + (ax if ax < bx else bx) + (ay if ay < by else by) + (az if az < bz else bz)
            max_y = m13 + (bx if ax < bx else ax) + (by if ay < by else ay) + (bz if az < bz else az)

            ax, bx = m20 * lx0, m20 * lx1
            ay, by = m21 * ly0, m21 * ly1
            az, bz = m22 * lz0, m22 * lz1
            min_z = m23 + (ax if ax < bx else bx) + (ay if ay < by else by) + (az if az < bz else bz)
            max_z = m23 + (bx if ax < bx else ax) + (by if ay < by else ay) + (bz if az < bz else az)

            dir_inv = mat_inv.to_3x3()
            normal_mat = dir_inv.transposed()
            inv_bound = sqrt(sum(v * v for row in dir_inv for v in row))

            # Share cached local BVHs across instances & unmodified linked meshes.
            if ob.type == "MESH" and not ob.modifiers and ob.data is not None:
                cache_key = (ob.data.as_pointer(), 0)
            else:
                cache_key = (ob.as_pointer(), 1)

            if inst.is_instance:
                # Transient depsgraph instance: cache its BVH now (once per
                # unique geometry) so we never retain a dangling pointer.
                if cache_key not in self._bvh_cache:
                    self._bvh_cache[cache_key] = self._build_one_bvh(ob)
                ob_ref = None
            else:
                # Persistent scene object: build BVH lazily on first query.
                ob_ref = ob.original

            entries.append(_ColliderEntry(
                ob_ref, cache_key, (min_x, min_y, min_z, max_x, max_y, max_z),
                mat, mat_inv, dir_inv, normal_mat, inv_bound,
            ))
            span = max(max_x - min_x, max_y - min_y)
            if span > 0.0:
                extents.append(span)

        self._entries = entries
        if not entries:
            return

        if extents:
            extents.sort()
            median = extents[len(extents) // 2]
            cell_size = max(1e-3, median * 2.0)
        else:
            cell_size = 1.0
        inv_cell = 1.0 / cell_size
        self._inv_cell = inv_cell

        floor = math.floor
        grid = self._grid
        large = self._large
        for e in entries:
            ix0 = floor(e.min_x * inv_cell)
            ix1 = floor(e.max_x * inv_cell)
            iy0 = floor(e.min_y * inv_cell)
            iy1 = floor(e.max_y * inv_cell)
            if (ix1 - ix0 + 1) * (iy1 - iy0 + 1) > 16:
                large.append(e)
            else:
                for ix in range(ix0, ix1 + 1):
                    for iy in range(iy0, iy1 + 1):
                        key = (ix, iy)
                        bucket = grid.get(key)
                        if bucket is None:
                            grid[key] = [e]
                        else:
                            bucket.append(e)

    def _build_one_bvh(self, ob):
        if ob is None:
            return None
        try:
            return BVHTree.FromObject(ob, self.depsgraph)
        except Exception:
            try:
                mesh = ob.to_mesh()
                if mesh is not None:
                    mesh.calc_loop_triangles()
                    verts = [v.co.copy() for v in mesh.vertices]
                    tris = [t.vertices[:] for t in mesh.loop_triangles]
                    ob.to_mesh_clear()
                    return BVHTree.FromPolygons(verts, tris) if tris else None
            except Exception:
                pass
            return None

    def _get_bvh(self, entry):
        key = entry.cache_key
        bvh = self._bvh_cache.get(key, False)
        if bvh is not False:
            return bvh
        bvh = self._build_one_bvh(entry.ob)
        self._bvh_cache[key] = bvh
        return bvh

    def ray_cast(self, origin, direction, distance=1e9):
        ox, oy, oz = origin.x, origin.y, origin.z
        dx, dy, dz = direction.x, direction.y, direction.z
        best_dist = distance
        best_hit = best_normal = best_idx = None

        if dx == 0.0 and dy == 0.0 and dz != 0.0:
            # Fast vertical path used by ray_down and crouch headroom checks.
            z0 = oz
            z1 = oz + dz * distance
            if z0 > z1:
                z0, z1 = z1, z0
            inv_cell = self._inv_cell
            bucket = self._grid.get((math.floor(ox * inv_cell), math.floor(oy * inv_cell)))
            if bucket is None:
                candidates = self._large
            elif not self._large:
                candidates = bucket
            else:
                candidates = bucket + self._large

            for e in candidates:
                if ox < e.min_x or ox > e.max_x or oy < e.min_y or oy > e.max_y:
                    continue
                if dz < 0.0:
                    if e.max_z < oz - best_dist or e.min_z > oz:
                        continue
                else:
                    if e.min_z > oz + best_dist or e.max_z < oz:
                        continue
                bvh = self._get_bvh(e)
                if bvh is None:
                    continue
                dir_l = e.dir_inv @ direction
                dir_len = dir_l.length
                if dir_len < 1e-12:
                    continue
                hit_l, normal_l, idx, dist_l = bvh.ray_cast(
                    e.mat_inv @ origin, dir_l / dir_len, best_dist * dir_len
                )
                if hit_l is not None:
                    dist_w = dist_l / dir_len
                    if dist_w < best_dist:
                        best_dist = dist_w
                        best_hit = e.mat @ hit_l
                        best_normal = (e.normal_mat @ normal_l).normalized()
                        best_idx = idx
            return best_hit, best_normal, best_idx, best_dist if best_hit is not None else None

        for e in self._entries:
            bvh = self._get_bvh(e)
            if bvh is None:
                continue
            dir_l = e.dir_inv @ direction
            dir_len = dir_l.length
            if dir_len < 1e-12:
                continue
            hit_l, normal_l, idx, dist_l = bvh.ray_cast(
                e.mat_inv @ origin, dir_l / dir_len, best_dist * dir_len
            )
            if hit_l is not None:
                dist_w = dist_l / dir_len
                if dist_w < best_dist:
                    best_dist = dist_w
                    best_hit = e.mat @ hit_l
                    best_normal = (e.normal_mat @ normal_l).normalized()
                    best_idx = idx
        return best_hit, best_normal, best_idx, best_dist if best_hit is not None else None

    def find_nearest(self, origin, distance):
        ox, oy, oz = origin.x, origin.y, origin.z
        inv_cell = self._inv_cell
        floor = math.floor
        ix0 = floor((ox - distance) * inv_cell)
        ix1 = floor((ox + distance) * inv_cell)
        iy0 = floor((oy - distance) * inv_cell)
        iy1 = floor((oy + distance) * inv_cell)

        grid = self._grid
        if ix0 == ix1 and iy0 == iy1:
            bucket = grid.get((ix0, iy0))
            if bucket is None:
                candidates = self._large
            elif not self._large:
                candidates = bucket
            else:
                candidates = bucket + self._large
        else:
            seen = set()
            candidates = []
            for ix in range(ix0, ix1 + 1):
                for iy in range(iy0, iy1 + 1):
                    bucket = grid.get((ix, iy))
                    if bucket is None:
                        continue
                    for e in bucket:
                        eid = id(e)
                        if eid not in seen:
                            seen.add(eid)
                            candidates.append(e)
            candidates.extend(self._large)

        best_dist = distance
        best_dist_sq = distance * distance
        best_hit = best_normal = best_idx = None
        sqrt = math.sqrt

        for e in candidates:
            dx = e.min_x - ox if ox < e.min_x else (ox - e.max_x if ox > e.max_x else 0.0)
            dy = e.min_y - oy if oy < e.min_y else (oy - e.max_y if oy > e.max_y else 0.0)
            dz = e.min_z - oz if oz < e.min_z else (oz - e.max_z if oz > e.max_z else 0.0)
            if dx * dx + dy * dy + dz * dz >= best_dist_sq:
                continue
            bvh = self._get_bvh(e)
            if bvh is None:
                continue
            hit_l, normal_l, idx, _ = bvh.find_nearest(
                e.mat_inv @ origin, best_dist * e.inv_bound
            )
            if hit_l is None:
                continue
            hit_w = e.mat @ hit_l
            dist_sq = (hit_w - origin).length_squared
            if dist_sq < best_dist_sq:
                best_dist_sq = dist_sq
                best_dist = sqrt(dist_sq)
                best_hit = hit_w
                best_normal = (e.normal_mat @ normal_l).normalized()
                best_idx = idx
        return best_hit, best_normal, best_idx, best_dist if best_hit is not None else None


def build_bvh(context):
    collider = SceneCollider(context)
    return collider if collider._entries else None


class Player:
    """Capsule controller. pos is the position of the feet."""

    def __init__(self, bvh, pos, floor):
        self.bvh, self.floor = bvh, floor
        self.pos, self.vel = pos.copy(), Vector((0, 0, 0))
        self.grounded = False
        self.crouched = False
        self.eye = None
        self.takeoff = None
        self.peak = self.air_time = 0.0
        self.last_jump = (0.0, 0.0)

    def ray_down(self, origin, dist):
        best = None
        if self.bvh:
            hit, normal, _, _ = self.bvh.ray_cast(origin, Vector((0, 0, -1)), dist)
            if hit and abs(normal.z) >= 0.707:  # walkable up to 45 degrees
                best = hit.z
        if self.floor and origin.z >= 0 >= origin.z - dist:
            best = 0.0 if best is None else max(best, 0.0)
        return best

    def ground_height(self, st, top, dist):
        r = st["radius"] * 0.5
        found = []
        for dx, dy in ((0, 0), (r, 0), (-r, 0), (0, r), (0, -r)):
            z = self.ray_down(Vector((self.pos.x + dx, self.pos.y + dy, top)), dist)
            if z is not None:
                found.append(z)
        return max(found, default=None)

    def set_crouch(self, st, want):
        if want == self.crouched:
            return
        diff = st["height"] - st["cheight"]
        if not want and self.grounded and self.bvh:
            start = self.pos + Vector((0, 0, st["cheight"] * 0.5))
            if self.bvh.ray_cast(start, Vector((0, 0, 1)), st["height"] - st["cheight"] * 0.5)[0]:
                return  # no headroom
        if not self.grounded:  # crouch jump: the feet tuck up, the head stays put
            if not want and self.ground_height(st, self.pos.z + 0.01, diff) is not None:
                return
            shift = diff if want else -diff
            self.pos.z += shift
            if self.eye is not None:
                self.eye -= shift
        self.crouched = want

    def step(self, st, dt, fwd, side, yaw, sprint, jump):
        forward = Vector((-math.sin(yaw), math.cos(yaw), 0))
        right = Vector((math.cos(yaw), math.sin(yaw), 0))
        speeds = st["crouch"] if self.crouched and self.grounded else st["run"]
        length = math.hypot(fwd, side) or 1.0
        f, s = fwd / length, side / length
        boost = st["sprint"] if sprint and fwd > 0 and not self.crouched else 1.0
        target = forward * (f * (speeds[0] * boost if f >= 0 else speeds[1])) + right * (s * speeds[2])

        flat = Vector((self.vel.x, self.vel.y, 0))
        if self.grounded or fwd or side:  # keep momentum in the air with no input
            rate = st["air"] if not self.grounded else st["caccel" if self.crouched else "accel"]
            delta = target - flat
            if delta.length > rate * dt:
                delta = delta.normalized() * rate * dt
            flat += delta
        self.vel.x, self.vel.y = flat.x, flat.y

        if jump and self.grounded:
            self.vel.z = st["jump"]
            self.grounded = False
            self.takeoff, self.peak, self.air_time = self.pos.z, 0.0, 0.0

        previous = self.pos.z
        self.pos.x += self.vel.x * dt
        self.pos.y += self.vel.y * dt
        if self.grounded:
            z = self.ground_height(st, self.pos.z + st["step"], st["step"] * 2)
            if z is None:
                self.grounded = False
            else:
                self.pos.z, self.vel.z = z, 0.0
        else:
            self.pos.z += self.vel.z * dt - 0.5 * st["gravity"] * dt * dt
            self.vel.z -= st["gravity"] * dt
            if self.vel.z <= 0:
                top = max(previous, self.pos.z) + 0.001
                z = self.ground_height(st, top, top - self.pos.z + 0.001)
                if z is not None:
                    self.pos.z, self.vel.z, self.grounded = z, 0.0, True
        self.collide(st)

        if self.takeoff is not None:
            self.air_time += dt
            self.peak = max(self.peak, self.pos.z - self.takeoff)
            if self.grounded:
                self.last_jump, self.takeoff = (self.peak, self.air_time), None

    def collide(self, st):
        if not self.bvh:
            return
        height = st["cheight" if self.crouched else "height"]
        r = min(st["radius"], height * 0.45)
        top = height - r
        low = min(r + (st["step"] if self.grounded else 0.0), top)
        for _ in range(4):
            moved = False
            for offset in (low, (low + top) * 0.5, top):
                centre = self.pos + Vector((0, 0, offset))
                hit, _, _, dist = self.bvh.find_nearest(centre, r)
                if hit is None or dist >= r - 1e-4 or dist < 1e-6:
                    continue
                n = (centre - hit) / dist
                self.pos += n * (r - dist)
                moved = True
                if n.z > 0.707 and self.vel.z <= 0:
                    self.grounded, self.vel.z = True, 0.0
                else:
                    into = self.vel.dot(n)
                    if into < 0:
                        self.vel -= n * into
            if not moved:
                break


def draw_hud(op):
    region = bpy.context.region
    if region != op.region:
        return
    st, p = stats(op.settings), op.player
    per_m = UNIT_SCALE[op.settings.units]
    speed = math.hypot(p.vel.x, p.vel.y) / per_m
    lines = [
        f"{PRESETS[op.settings.preset]['label']}   {speed:.2f} m/s",
        f"Last jump: {p.last_jump[0] / per_m:.2f} m high, {p.last_jump[1]:.2f} s",
        "WASD move | Space jump | C crouch | Shift sprint" + ("" if st["sprint"] > 1 else " (off)"),
        "1-6 preset | T respawn | R record" + (" [REC]" if op.recording else "") + " | Esc exit",
    ]
    blf.size(0, 15)
    blf.color(0, 0.6, 0.85, 1.0, 1.0)
    for i, text in enumerate(lines):
        blf.position(0, 24, 24 + (len(lines) - 1 - i) * 22, 0)
        blf.draw(0, text)
    blf.position(0, region.width / 2 - 4, region.height / 2 - 5, 0)
    blf.draw(0, "+")


class HALOWALK_OT_start(bpy.types.Operator):
    bl_idname = "view3d.halo_walk"
    bl_label = "Start Halo Walk"
    bl_description = "Playtest the scene in first person"

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type == "VIEW_3D" and context.mode == "OBJECT"

    def invoke(self, context, event):
        area = context.area
        self.region = next(r for r in area.regions if r.type == "WINDOW")
        self.space = area.spaces.active
        self.rv3d = self.space.region_3d
        self.settings = context.scene.halo_walk
        v = self.rv3d
        self.saved = (v.view_location.copy(), v.view_rotation.copy(), v.view_distance,
                      v.view_perspective, self.space.lens, self.space.clip_start)

        look = v.view_rotation @ Vector((0, 0, -1))
        self.yaw = math.atan2(-look.x, look.y) if look.xy.length > 1e-3 else 0.0
        self.pitch = 0.0

        bvh = build_bvh(context)
        origin = v.view_matrix.inverted().translation
        if self.settings.spawn == "CURSOR":
            origin = context.scene.cursor.location + Vector((0, 0, 0.1))
        probe = Player(bvh, origin, self.settings.floor)
        below = probe.ray_down(origin, 100000.0)
        spawn = Vector((origin.x, origin.y, origin.z if below is None else below))
        self.spawn = spawn
        self.player = Player(bvh, spawn, self.settings.floor)

        v.view_perspective = "PERSP"
        self.space.lens = 36.0 / math.tan(self.settings.fov / 2)
        self.space.clip_start = 0.05 * UNIT_SCALE[self.settings.units]

        self.held = set()
        self.jump = self.recording = False
        self.frames = []
        self.clock = time.perf_counter()
        self.bank = self.rec_bank = 0.0
        self.window = context.window
        self.centre = (self.region.x + self.region.width // 2, self.region.y + self.region.height // 2)
        self.window.cursor_modal_set("NONE")
        self.window.cursor_warp(*self.centre)
        self.timer = context.window_manager.event_timer_add(1 / 60, window=context.window)
        self.handle = bpy.types.SpaceView3D.draw_handler_add(draw_hud, (self,), "WINDOW", "POST_PIXEL")
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if event.type in {"ESC", "RIGHTMOUSE"} and event.value == "PRESS":
            self.finish(context)
            return {"FINISHED"}
        if event.type == "MOUSEMOVE":
            dx, dy = event.mouse_x - self.centre[0], event.mouse_y - self.centre[1]
            if dx or dy:
                sens = self.settings.sensitivity * 0.0025
                self.yaw -= dx * sens
                self.pitch = max(-1.5, min(1.5, self.pitch + dy * sens))
                self.window.cursor_warp(*self.centre)
        elif event.type == "TIMER":
            self.tick(context)
        elif event.value == "PRESS":
            self.held.add(event.type)
            if event.is_repeat:
                pass
            elif event.type == "SPACE":
                self.jump = True
            elif event.type in KEYS:
                self.settings.preset = KEYS[event.type]
                self.player.set_crouch(stats(self.settings), False)
            elif event.type == "T":
                self.player.pos = self.spawn.copy()
                self.player.vel.zero()
            elif event.type == "R":
                self.recording = not self.recording
        elif event.value == "RELEASE":
            self.held.discard(event.type)
        return {"RUNNING_MODAL"}

    def tick(self, context):
        now = time.perf_counter()
        elapsed = min(now - self.clock, 0.1)
        self.clock = now
        self.bank += elapsed
        st, p, held = stats(self.settings), self.player, self.held
        dt = 1 / 120
        while self.bank >= dt:
            self.bank -= dt
            p.set_crouch(st, bool(held & {"C", "LEFT_CTRL"}))
            p.step(st, dt, ("W" in held) - ("S" in held), ("D" in held) - ("A" in held),
                   self.yaw, "LEFT_SHIFT" in held, self.jump)
            self.jump = False
        if p.pos.z < self.spawn.z - 200 * UNIT_SCALE[self.settings.units]:
            p.pos = self.spawn.copy()
            p.vel.zero()

        target = st["ceye" if p.crouched else "eye"]
        p.eye = target if p.eye is None else p.eye + (target - p.eye) * min(1.0, elapsed * 14)
        eye = p.pos + Vector((0, 0, p.eye))
        rot = Euler((math.pi / 2 + self.pitch, 0, self.yaw), "XYZ").to_quaternion()
        v = self.rv3d
        v.view_rotation = rot
        v.view_distance = 1.0
        v.view_location = eye + rot @ Vector((0, 0, -1))

        if self.recording:
            self.rec_bank += elapsed
            frame = context.scene.render.fps_base / context.scene.render.fps
            while self.rec_bank >= frame:
                self.rec_bank -= frame
                self.frames.append((eye.copy(), rot.copy()))
        self.region.tag_redraw()

    def bake(self, context):
        data = bpy.data.cameras.new("HaloWalkCam")
        data.angle = self.settings.fov
        cam = bpy.data.objects.new("HaloWalkCam", data)
        context.scene.collection.objects.link(cam)
        euler = Euler((math.pi / 2, 0, 0))
        for i, (loc, rot) in enumerate(self.frames):
            euler = rot.to_euler("XYZ", euler)
            cam.location, cam.rotation_euler = loc, euler
            frame = context.scene.frame_start + i
            cam.keyframe_insert("location", frame=frame)
            cam.keyframe_insert("rotation_euler", frame=frame)

    def finish(self, context):
        context.window_manager.event_timer_remove(self.timer)
        bpy.types.SpaceView3D.draw_handler_remove(self.handle, "WINDOW")
        self.window.cursor_modal_restore()
        v = self.rv3d
        (v.view_location, v.view_rotation, v.view_distance,
         v.view_perspective, self.space.lens, self.space.clip_start) = self.saved
        if self.frames:
            self.bake(context)
        self.region.tag_redraw()

    def cancel(self, context):
        self.finish(context)


class HaloWalkSettings(bpy.types.PropertyGroup):
    preset: bpy.props.EnumProperty(name="Game", default="H3",
                                   items=[(k, v["label"], "") for k, v in PRESETS.items()])
    units: bpy.props.EnumProperty(name="Scene Scale", items=[
        ("M", "1 unit = 1 metre", ""),
        ("WU", "1 unit = 1 world unit", "About 3.05 m"),
        ("TOOL", "100 units = 1 world unit", "Halo editing kit / 3ds Max scale")])
    spawn: bpy.props.EnumProperty(name="Spawn", items=[("VIEW", "Below viewport", ""), ("CURSOR", "3D cursor", "")])
    speed_mult: bpy.props.FloatProperty(name="Speed", default=1.0, min=0.25, max=3.0)
    jump_mult: bpy.props.FloatProperty(name="Jump Height", default=1.0, min=0.25, max=4.0)
    gravity_mult: bpy.props.FloatProperty(name="Gravity", default=1.0, min=0.1, max=3.0)
    fov: bpy.props.FloatProperty(name="FOV", subtype="ANGLE", default=math.radians(85),
                                 min=math.radians(50), max=math.radians(120))
    sensitivity: bpy.props.FloatProperty(name="Mouse Sensitivity", default=1.0, min=0.1, max=5.0)
    floor: bpy.props.BoolProperty(name="Safety floor at Z=0", default=True)


class HALOWALK_PT_panel(bpy.types.Panel):
    bl_label = "Halo Walk"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Halo"

    def draw(self, context):
        layout, s = self.layout, context.scene.halo_walk
        layout.operator("view3d.halo_walk", icon="PLAY")
        for name in ("preset", "units", "spawn", "floor", "fov", "sensitivity"):
            layout.prop(s, name)
        box = layout.box()
        box.label(text="Gametype modifiers")
        for name in ("speed_mult", "jump_mult", "gravity_mult"):
            box.prop(s, name)

        st = stats(s)
        per_m = UNIT_SCALE[s.units]
        apex = st["jump"] ** 2 / (2 * st["gravity"])
        air = 2 * st["jump"] / st["gravity"]
        info = layout.box()
        info.label(text=f"Run speed: {st['run'][0] / per_m:.2f} m/s")
        info.label(text=f"Jump height: {apex / per_m:.2f} m")
        info.label(text=f"Crouch jump: {(apex + st['height'] - st['cheight']) / per_m:.2f} m")
        info.label(text=f"Air time: {air:.2f} s")
        info.label(text=f"Flat running jump: {st['run'][0] * air / per_m:.2f} m")
        if s.preset in {"REACH", "H4", "INF"}:
            info.label(text="Gravity / sprint are estimates", icon="INFO")


classes = (HaloWalkSettings, HALOWALK_OT_start, HALOWALK_PT_panel)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.halo_walk = bpy.props.PointerProperty(type=HaloWalkSettings)


def unregister():
    del bpy.types.Scene.halo_walk
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)


if __name__ == "__main__":
    register()
