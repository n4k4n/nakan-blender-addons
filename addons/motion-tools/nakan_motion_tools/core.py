# SPDX-License-Identifier: GPL-3.0-or-later
"""Keyframe access and AE-style easing math (influence + speed per keyframe side)."""

import bpy
import numpy as np

try:
    from bpy_extras import anim_utils
except ImportError:  # pragma: no cover
    anim_utils = None

EPS = 1e-9
MIN_INFL = 0.001


# ---------------------------------------------------------------- what is animated
def _add_id(out, seen, idb, owner=None, bone_filter=None):
    if idb is None:
        return
    p = idb.as_pointer()
    if p in seen:
        return
    seen.add(p)
    out.append((idb, owner or idb, bone_filter))


def bone_selected(pb):
    """Blender 5 keeps the selection on the pose bone; older versions on the bone."""
    sel = getattr(pb, "select", None)
    if sel is None:
        sel = getattr(pb.bone, "select", False)
    return bool(sel)


def scope_ids(context, everything=False):
    """[(ID with the animation, owner shown to the user, set of visible bones or None)]
    following the editor filters (Only Show Selected, Show Hidden)."""
    scene = context.scene
    space = getattr(context, "space_data", None)
    ds = getattr(space, "dopesheet", None)
    only_sel = bool(ds.show_only_selected) if ds is not None else True
    show_hidden = bool(ds.show_hidden) if ds is not None else False
    if everything:
        only_sel, show_hidden = False, True
    out, seen = [], set()
    vl = context.view_layer
    mode = getattr(space, "mode", None) if getattr(space, "type", "") == "DOPESHEET_EDITOR" else None
    if mode in {"ACTION", "SHAPEKEY"} and not everything:
        # the Action / Shape Key editors only show the active object
        ob = getattr(context, "active_object", None)
        if ob is None:
            return out
        if mode == "ACTION":
            bones = None
            if only_sel and ob.type == "ARMATURE" and ob.pose:
                bones = {pb.name for pb in ob.pose.bones if bone_selected(pb)}
            _add_id(out, seen, ob, ob, bones)
        else:
            sk = getattr(ob.data, "shape_keys", None)
            _add_id(out, seen, sk, ob)
        return out
    # like the Dope Sheet (anim_filter.cc): an object in Pose Mode counts even when not
    # selected; with sorting off, the mode of the active object decides for all of them
    act_ob = vl.objects.active
    sorted_ = ds is None or (ds.use_datablock_sort and len(vl.objects) > 1)
    for ob in scene.objects:
        try:
            if only_sel:
                mode = ob.mode if sorted_ else (act_ob.mode if act_ob is not None else "OBJECT")
                if mode == "POSE":
                    if ob.mode != "POSE":
                        continue
                elif not ob.select_get(view_layer=vl):
                    continue
            if not show_hidden and not ob.visible_get(view_layer=vl):
                continue
        except RuntimeError:
            continue
        bones = None
        if only_sel and ob.type == "ARMATURE" and ob.pose and not everything:
            bones = {pb.name for pb in ob.pose.bones if bone_selected(pb)}
        _add_id(out, seen, ob, ob, bones)
        data = ob.data
        if data is not None:
            _add_id(out, seen, data, ob)
            sk = getattr(data, "shape_keys", None)
            if sk is not None:
                _add_id(out, seen, sk, ob)
        for slot in ob.material_slots:
            m = slot.material
            if m is not None:
                _add_id(out, seen, m, ob)
                if m.node_tree is not None:
                    _add_id(out, seen, m.node_tree, ob)
    _add_id(out, seen, scene, scene)
    if scene.world is not None:
        _add_id(out, seen, scene.world, scene.world)
        if scene.world.node_tree is not None:
            _add_id(out, seen, scene.world.node_tree, scene.world)
    return out


def channelbag(idb):
    ad = getattr(idb, "animation_data", None)
    if ad is None or ad.action is None:
        return None
    act = ad.action
    if anim_utils is not None and hasattr(anim_utils, "action_get_channelbag_for_slot"):
        try:
            slot = ad.action_slot
            return anim_utils.action_get_channelbag_for_slot(act, slot) if slot else None
        except Exception:
            return None
    return act  # Blender < 4.4: legacy action.fcurves


def id_fcurves(idb):
    cb = channelbag(idb)
    if cb is None:
        return []
    return list(getattr(cb, "fcurves", []))


def bone_of(fc):
    dp = fc.data_path
    if dp.startswith('pose.bones["'):
        end = dp.find('"]', 12)
        if end > 0:
            return dp[12:end]
    return None


class Channel:
    """One F-Curve in the editor scope, with its owner and selected keys."""
    __slots__ = ("fc", "owner", "bone", "sel", "bag", "idb")

    def __init__(self, fc, owner, bone, sel, bag, idb=None):
        self.fc, self.owner, self.bone, self.sel, self.bag = fc, owner, bone, sel, bag
        self.idb = idb  # the ID whose animation holds this curve (object, mesh, material...)

    @property
    def group_key(self):
        return (self.owner.name, self.bone)

    @property
    def group_name(self):
        return "%s: %s" % (self.owner.name, self.bone) if self.bone else self.owner.name


def selected_mask(fc):
    n = len(fc.keyframe_points)
    if not n:
        return np.zeros(0, bool)
    buf = np.zeros(n, bool)
    fc.keyframe_points.foreach_get("select_control_point", buf)
    return buf


def selected_indices(fc):
    """Indices of the selected keys (plain lists are faster than numpy for short curves)."""
    kps = fc.keyframe_points
    n = len(kps)
    if not n:
        return []
    if n > 64:
        return np.flatnonzero(selected_mask(fc)).tolist()
    buf = [False] * n
    kps.foreach_get("select_control_point", buf)
    if True not in buf:
        return []
    return [i for i in range(n) if buf[i]]


def channels(context, need_selection=True, everything=False):
    space = getattr(context, "space_data", None)
    graph = getattr(space, "type", "") == "GRAPH_EDITOR"
    out = []
    for idb, owner, bones in scope_ids(context, everything):
        bag = channelbag(idb)
        if bag is None:
            continue
        for fc in getattr(bag, "fcurves", []):
            if fc.lock or (graph and fc.hide and not everything):
                continue
            b = bone_of(fc)
            if bones is not None and b is not None and b not in bones:
                continue
            sel = selected_indices(fc)
            if need_selection and not sel:
                continue
            out.append(Channel(fc, owner, b, sel, bag, idb))
    return out


_cache = {}
TTL = 0.025  # one redraw: the panel, its fields and the graph share the same scan


def invalidate():
    _cache.clear()


def _cache_key(context, what):
    area = getattr(context, "area", None)
    space = getattr(context, "space_data", None)
    return (what, area.as_pointer() if area else 0, context.scene.as_pointer(),
            getattr(space, "mode", None), getattr(space, "type", None))


def cached(context, what, fn):
    import time
    key = _cache_key(context, what)
    now = time.monotonic()
    hit = _cache.get(key)
    if hit is not None and now - hit[0] < TTL:
        return hit[1]
    val = fn()
    _cache[key] = (now, val)
    return val


def channels_cached(context):
    return cached(context, "channels", lambda: channels(context))


def model_cached(context):
    return cached(context, "model", lambda: build_model(context, channels_cached(context)))


def active_fcurve(context):
    try:
        return getattr(context, "active_editable_fcurve", None)
    except Exception:
        return None


# ---------------------------------------------------------------- segments
def segment_pairs(fc, sel):
    """Adjacent pairs of selected keys; a single selected key uses the key after it."""
    n = len(fc.keyframe_points)
    sel = list(sel)
    if len(sel) == 1:
        i = sel[0]
        if i + 1 < n:
            return [(i, i + 1)]
        if i > 0:
            return [(i - 1, i)]
        return []
    return [(i, j) for i, j in zip(sel, sel[1:]) if j == i + 1]


class Seg:
    """Geometry of one bezier segment a -> b."""
    __slots__ = ("fc", "i", "j", "t0", "t1", "v0", "v1", "dt", "r")

    def __init__(self, fc, i, j):
        kp = fc.keyframe_points
        a, b = kp[i], kp[j]
        self.fc, self.i, self.j = fc, i, j
        self.t0, self.v0 = a.co
        self.t1, self.v1 = b.co
        self.dt = max(self.t1 - self.t0, EPS)
        dv = self.v1 - self.v0
        # reference speed = the average speed; a flat segment uses a 1-unit change
        self.r = dv / self.dt if abs(dv) > 1e-9 else 1.0 / self.dt

    @property
    def a(self):
        return self.fc.keyframe_points[self.i]

    @property
    def b(self):
        return self.fc.keyframe_points[self.j]

    # --- read: (influence 0..1, speed in multiples of the average speed)
    def read(self, side):
        a, b = self.a, self.b
        if a.interpolation == "LINEAR":
            return 1.0 / 3.0, 1.0
        if a.interpolation == "CONSTANT":
            return 1.0 / 3.0, 0.0
        if side == "out":
            dx = a.handle_right[0] - self.t0
            dy = a.handle_right[1] - self.v0
        else:
            dx = self.t1 - b.handle_left[0]
            dy = self.v1 - b.handle_left[1]
        infl = min(max(dx / self.dt, 0.0), 1.0)
        speed = (dy / dx) / self.r if dx > EPS else 0.0
        return infl, speed

    def interp(self):
        return self.a.interpolation

    # --- write
    def write(self, side, infl, speed):
        infl = min(max(infl, MIN_INFL), 1.0)
        a, b = self.a, self.b
        if a.interpolation != "BEZIER":
            # keep the other side as it looks now (linear = 1/3, speed 1)
            other = "in" if side == "out" else "out"
            oi, os_ = self.read(other)
            a.interpolation = "BEZIER"
            self._put(other, oi, os_)
        self._put(side, infl, speed)

    def _put(self, side, infl, speed):
        a, b = self.a, self.b
        dx = infl * self.dt
        if side == "out":
            if a.handle_right_type != "FREE":
                a.handle_right_type = "FREE"
            a.handle_right = (self.t0 + dx, self.v0 + speed * self.r * dx)
        else:
            if b.handle_left_type != "FREE":
                b.handle_left_type = "FREE"
            b.handle_left = (self.t1 - dx, self.v1 - speed * self.r * dx)

    def bezier_norm(self):
        """Control points of the segment in normalized space (0,0)->(1,1)."""
        oi, os_ = self.read("out")
        ii, is_ = self.read("in")
        return (oi, oi * os_), (1.0 - ii, 1.0 - ii * is_)

    def speed_samples(self, n=48):
        """(u in 0..1 of time, speed in multiples of the average) along the segment."""
        interp = self.a.interpolation
        if interp == "LINEAR":
            return np.array([0.0, 1.0]), np.array([1.0, 1.0])
        if interp == "CONSTANT":
            return np.array([0.0, 1.0]), np.array([0.0, 0.0])
        if interp != "BEZIER":  # elastic, bounce...: sample the real curve
            ts = np.linspace(self.t0, self.t1, n)
            vs = np.array([self.fc.evaluate(t) for t in ts])
            sp = np.gradient(vs, ts) / self.r
            return (ts - self.t0) / self.dt, sp
        (x1, y1), (x2, y2) = self.bezier_norm()
        u = np.linspace(0.0, 1.0, n)
        m = 1.0 - u
        x = 3 * m * m * u * x1 + 3 * m * u * u * x2 + u ** 3
        dx = 3 * m * m * x1 + 6 * m * u * (x2 - x1) + 3 * u * u * (1 - x2)
        dy = 3 * m * m * y1 + 6 * m * u * (y2 - y1) + 3 * u * u * (1 - y2)
        with np.errstate(divide="ignore", invalid="ignore"):
            sp = np.where(np.abs(dx) > 1e-6, dy / np.where(np.abs(dx) > 1e-6, dx, 1.0), 0.0)
        # ends: the limit is the handle slope
        sp[0] = y1 / x1 if x1 > 1e-6 else 0.0
        sp[-1] = (1 - y2) / (1 - x2) if (1 - x2) > 1e-6 else 0.0
        return x, sp


class _Segs:
    """The segments of one channel, built when first needed."""
    __slots__ = ("fc", "pairs", "_segs")

    def __init__(self, fc, pairs):
        self.fc, self.pairs, self._segs = fc, pairs, None

    def __len__(self):
        return len(self.pairs)

    def get(self):
        if self._segs is None:
            self._segs = [Seg(self.fc, i, j) for i, j in self.pairs]
        return self._segs


class Model:
    """What the graph shows and edits: segments of a reference channel; edits go to the
    same segment number on every selected channel."""

    def __init__(self, chans, ref):
        self._chans = chans         # [(Channel, _Segs)]
        self._ref = ref             # (Channel, _Segs) or None

    @property
    def chans(self):
        return [(ch, s.get()) for ch, s in self._chans]

    @property
    def ref(self):
        return (self._ref[0], self._ref[1].get()) if self._ref else None

    @property
    def segs(self):
        return self._ref[1].get() if self._ref else []

    @property
    def ok(self):
        return bool(self._ref)

    @property
    def n_chans(self):
        return len(self._chans)

    def count(self):
        return sum(len(s) for _c, s in self._chans)

    def apply(self, j, side, infl=None, speed=None):
        """Set one side of segment j (None keeps the current value) on every channel."""
        n = 0
        for _ch, lazy in self._chans:
            if j < len(lazy):
                sg = lazy.get()[j]
                ci, cs = sg.read(side)
                sg.write(side, ci if infl is None else infl, cs if speed is None else speed)
                n += 1
        return n


def build_model(context, chans_in=None):
    chans = []
    for ch in (chans_in if chans_in is not None else channels(context)):
        pairs = segment_pairs(ch.fc, ch.sel)
        if pairs:
            chans.append((ch, _Segs(ch.fc, pairs)))
    if not chans:
        return Model([], None)
    act = active_fcurve(context)
    ref = None
    if act is not None:
        ref = next((c for c in chans if c[0].fc == act), None)
    if ref is None:
        ref = max(chans, key=lambda c: len(c[1]))
    return Model(chans, ref)


# ---------------------------------------------------------------- cubic-bezier helpers
def bezier_y_at_x(x1, y1, x2, y2, x):
    """y of the CSS-like cubic bezier (0,0),(x1,y1),(x2,y2),(1,1) at x (Newton + bisection)."""
    x = min(max(x, 0.0), 1.0)
    lo, hi, u = 0.0, 1.0, x
    for _ in range(30):
        m = 1 - u
        xu = 3 * m * m * u * x1 + 3 * m * u * u * x2 + u ** 3
        if abs(xu - x) < 1e-7:
            break
        if xu < x:
            lo = u
        else:
            hi = u
        u = (lo + hi) / 2
    m = 1 - u
    return 3 * m * m * u * y1 + 3 * m * u * u * y2 + u ** 3


def tag_redraw(context=None):
    invalidate()
    wm = bpy.context.window_manager
    for win in wm.windows:
        for area in win.screen.areas:
            if area.type in {"DOPESHEET_EDITOR", "GRAPH_EDITOR", "VIEW_3D", "NLA_EDITOR", "TIMELINE"}:
                area.tag_redraw()
