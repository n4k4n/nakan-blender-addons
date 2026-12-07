# SPDX-License-Identifier: GPL-3.0-or-later
"""The interactive graph drawn inside the sidebar panel.

Speed mode: After Effects-like speed graph (a "mountain" from 0 to 0); each keyframe side
has a point (its speed) and a handle (its influence). Dragging updates the keys live.
Cascade mode: the curve that spreads the Offset (Lazy-like stagger).
"""

import math

import blf
import bpy
import gpu
import numpy as np
from gpu_extras.batch import batch_for_shader

from . import core

# region pointer -> info set by the panel draw (graph rows) and by the draw (hit items)
_shown = {}
_layout = {}
_view = {}  # region pointer -> {"u0", "u1": visible part of the time (0..1), "yz": vertical zoom, "sig"}

MIN_SPAN = 0.01


def view_of(ptr):
    return _view.setdefault(ptr, {"u0": 0.0, "u1": 1.0, "yz": 1.0, "yo": 0.0, "sig": None, "frame": None})


def view_reset(v):
    v["u0"], v["u1"], v["yz"], v["yo"] = 0.0, 1.0, 1.0, 0.0
    v["frame"] = None  # back to the automatic height


def view_zoom_x(v, factor, center):
    """factor < 1 zooms in, around center (0..1 of the whole time)."""
    span = min(max((v["u1"] - v["u0"]) * factor, MIN_SPAN), 1.0)
    c = min(max(center, v["u0"]), v["u1"])
    k = (c - v["u0"]) / max(v["u1"] - v["u0"], 1e-9)
    v["u0"] = c - k * span
    v["u1"] = v["u0"] + span
    view_pan(v, 0.0)


def view_pan(v, du):
    span = v["u1"] - v["u0"]
    u0 = min(max(v["u0"] + du, 0.0), 1.0 - span)
    v["u0"], v["u1"] = u0, u0 + span


def view_zoom_y(v, factor):
    v["yz"] = min(max(v["yz"] * factor, 0.05), 50.0)


def view_pan_y(v, d):
    """d in fractions of the fitted height."""
    v["yo"] = min(max(v.get("yo", 0.0) + d, -20.0), 20.0)


def view_is_zoomed(v):
    return (v["u0"] > 1e-6 or v["u1"] < 1 - 1e-6 or abs(v["yz"] - 1.0) > 1e-6
            or abs(v.get("yo", 0.0)) > 1e-6)

COL_BG = (0.105, 0.105, 0.105, 1.0)
COL_FRAME = (0.2, 0.2, 0.2, 1.0)
COL_GRID = (0.17, 0.17, 0.17, 1.0)
COL_CURVE = (0.267, 0.533, 0.937, 1.0)
COL_FILL = (0.267, 0.533, 0.937, 0.10)
COL_HANDLE = (0.75, 0.75, 0.75, 1.0)
COL_KNOB = (0.95, 0.95, 0.95, 1.0)
COL_ACTIVE = (1.0, 0.62, 0.2, 1.0)
COL_TEXT = (0.6, 0.6, 0.6, 1.0)
COL_DOT = (1.0, 0.62, 0.2, 1.0)


def ui_scale():
    return bpy.context.preferences.system.ui_scale


# ---------------------------------------------------------------- where the graph is
def graph_rect(region, rows):
    """Region rectangle of the graph: the first item of the first panel of the tab."""
    s = ui_scale()
    unit = 20.0 * s
    v2d = region.view2d
    top_view = -1.25 * unit - 8.0 * s
    _x, ytop = v2d.view_to_region(0, top_view, clip=False)
    _x, y2 = v2d.view_to_region(0, top_view - 100.0, clip=False)
    zoom = max((ytop - y2) / 100.0, 0.1)
    h = rows * unit * zoom
    x0 = 18.0 * s * zoom
    x1 = region.width - 37.0 * s * zoom
    return (x0 + 1, ytop - h + 1, x1 - 1, ytop - 1)


# ---------------------------------------------------------------- drawing helpers
_sh_u = None
_sh_l = None


def _shaders():
    global _sh_u, _sh_l
    if _sh_u is None:
        _sh_u = gpu.shader.from_builtin("UNIFORM_COLOR")
        _sh_l = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
    return _sh_u, _sh_l


def _tris(pts_tris, color):
    sh, _ = _shaders()
    b = batch_for_shader(sh, "TRIS", {"pos": pts_tris})
    sh.bind()
    sh.uniform_float("color", color)
    b.draw(sh)


def _rect(x0, y0, x1, y1, color, r=0.0):
    if r <= 0:
        _tris([(x0, y0), (x1, y0), (x1, y1), (x0, y0), (x1, y1), (x0, y1)], color)
        return
    r = min(r, (x1 - x0) / 2, (y1 - y0) / 2)
    pts = []
    for cx, cy, a0 in ((x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180), (x1 - r, y0 + r, 270)):
        for k in range(7):
            a = math.radians(a0 + k * 15)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    c = ((x0 + x1) / 2, (y0 + y1) / 2)
    tri = []
    for i in range(len(pts)):
        tri += [c, pts[i], pts[(i + 1) % len(pts)]]
    _tris(tri, color)


def _line(pts, color, width=1.0, region=None):
    if len(pts) < 2:
        return
    _, sh = _shaders()
    b = batch_for_shader(sh, "LINE_STRIP", {"pos": pts})
    sh.bind()
    reg = region or bpy.context.region
    sh.uniform_float("viewportSize", (reg.width, reg.height))
    sh.uniform_float("lineWidth", width)
    sh.uniform_float("color", color)
    b.draw(sh)


def _circle(x, y, r, color, segs=16):
    tri = []
    for k in range(segs):
        a0 = 2 * math.pi * k / segs
        a1 = 2 * math.pi * (k + 1) / segs
        tri += [(x, y), (x + r * math.cos(a0), y + r * math.sin(a0)), (x + r * math.cos(a1), y + r * math.sin(a1))]
    _tris(tri, color)


def _ring(x, y, r, color, width=1.5):
    pts = [(x + r * math.cos(2 * math.pi * k / 20), y + r * math.sin(2 * math.pi * k / 20)) for k in range(21)]
    _line(pts, color, width)


def _text(x, y, txt, size, color, align="left"):
    fid = 0
    blf.size(fid, size)
    w, _h = blf.dimensions(fid, txt)
    if align == "center":
        x -= w / 2
    elif align == "right":
        x -= w
    blf.color(fid, *color)
    blf.position(fid, x, y, 0)
    blf.draw(fid, txt)


# ---------------------------------------------------------------- speed layout
class SpeedLayout:
    """Maps the model to pixels: x = time across the selected segments, y = speed."""

    def __init__(self, model, rect, yrange=None, view=None, trange=None):
        self.model = model
        v = view or {"u0": 0.0, "u1": 1.0, "yz": 1.0}
        self.u0, self.u1, self.yz, self.yo = v["u0"], v["u1"], v["yz"], v.get("yo", 0.0)
        x0, y0, x1, y1 = rect
        s = ui_scale()
        self.pad_x = 14 * s
        self.pad_b = 12 * s
        self.pad_t = 14 * s
        self.ix0, self.ix1 = x0 + self.pad_x, x1 - self.pad_x
        self.iy0, self.iy1 = y0 + self.pad_b, y1 - self.pad_t
        segs = model.segs
        # x = real time across the selected keys (frozen while a key is dragged in time)
        if trange is not None:
            t0, total = trange
        else:
            t0 = segs[0].t0 if segs else 0.0
            total = (max(sg.t1 for sg in segs) - t0) if segs else 1.0
        total = total if total > core.EPS else 1.0
        self.T0, self.total = t0, total
        self.starts = [(sg.t0 - t0) / total for sg in segs]
        self.widths = [sg.dt / total for sg in segs]
        self.rabs = [abs(sg.r) for sg in segs]
        # real speed scale (comparable between segments)
        self.samples = [sg.speed_samples() for sg in segs]
        frame = v.get("frame")
        if yrange is None and frame is not None:
            # the user is navigating: the height stays where they put it
            base, span0 = frame
            ymin = base + self.yo * span0
            yrange = (ymin, ymin + span0 / self.yz)
            self.base, self.span0 = base, span0
        elif yrange is None:
            # whole view: fit the height, including speeds below 0 (anticipation / overshoot)
            m = 0.0
            lo = 0.0
            for k, sg in enumerate(segs):
                a, w = self.starts[k], self.widths[k]
                if a + w < self.u0 or a > self.u1:
                    continue
                u, sp = self.samples[k]
                uu = a + np.asarray(u) * w
                vis = (uu >= self.u0 - 1e-6) & (uu <= self.u1 + 1e-6)
                vals = np.asarray(sp)[vis] if vis.any() else np.asarray(sp)
                vals = vals[np.isfinite(vals)]
                if len(vals):
                    m = max(m, float(vals.max()) * self.rabs[k])
                    lo = min(lo, float(vals.min()) * self.rabs[k])
                m = max(m, self.rabs[k])
                for side in ("out", "in"):
                    sp_k = sg.read(side)[1] * self.rabs[k]
                    m = max(m, sp_k)
                    lo = min(lo, sp_k)
            span0 = (m - lo) * 1.15 if m > lo else 1.0
            base = lo - (m - lo) * 0.07 if lo < 0 else 0.0
            span = span0 / self.yz
            ymin = base + self.yo * span0
            yrange = (ymin, ymin + span)
            self.base, self.span0 = base, span0
        else:
            self.base, self.span0 = yrange[0], yrange[1] - yrange[0]
        self.ymin, self.ymax = yrange

    def X(self, u):
        return self.ix0 + (u - self.u0) / max(self.u1 - self.u0, 1e-9) * (self.ix1 - self.ix0)

    def Y(self, v):
        return self.iy0 + (v - self.ymin) / (self.ymax - self.ymin) * (self.iy1 - self.iy0)

    def U(self, x):
        return self.u0 + (x - self.ix0) / max(self.ix1 - self.ix0, 1.0) * (self.u1 - self.u0)

    def V(self, y):
        return self.ymin + (y - self.iy0) / max(self.iy1 - self.iy0, 1.0) * (self.ymax - self.ymin)

    def visible(self, x, y):
        return self.ix0 - 6 <= x <= self.ix1 + 6 and self.iy0 - 6 <= y <= self.iy1 + 6

    def items(self):
        """Draggable things: (kind, seg, side, x, y, anchor_x)."""
        out = []
        for k, sg in enumerate(self.model.segs):
            u0, w = self.starts[k], self.widths[k]
            for side in ("out", "in"):
                infl, sp = sg.read(side)
                y = self.Y(sp * self.rabs[k])
                if side == "out":
                    ax, kx = self.X(u0), self.X(u0 + infl * w)
                else:
                    ax, kx = self.X(u0 + w), self.X(u0 + w - infl * w)
                out.append(("knob", k, side, kx, y, ax))
                out.append(("key", k, side, ax, y, ax))
        return out

    def curve_points(self):
        pts = []
        for k, sg in enumerate(self.model.segs):
            u, sp = self.samples[k]
            interp = sg.interp()
            us = self.starts[k] + np.asarray(u) * self.widths[k]
            vs = np.asarray(sp) * self.rabs[k]
            seg = [(self.X(a), self.Y(b)) for a, b in zip(us, vs) if np.isfinite(b)]
            if interp == "CONSTANT" and seg:
                seg = [(self.X(self.starts[k]), self.Y(0)), (self.X(self.starts[k] + self.widths[k]), self.Y(0))]
            pts.append(seg)
        return pts


# ---------------------------------------------------------------- cascade layout
class CascadeLayout:
    def __init__(self, settings, rect, n_items):
        x0, y0, x1, y1 = rect
        s = ui_scale()
        p = 16 * s
        self.ix0, self.ix1, self.iy0, self.iy1 = x0 + p, x1 - p, y0 + p, y1 - p
        self.st = settings
        self.n = n_items

    def X(self, u):
        return self.ix0 + u * (self.ix1 - self.ix0)

    def Y(self, v):
        return self.iy0 + v * (self.iy1 - self.iy0)

    def U(self, x):
        return (x - self.ix0) / max(self.ix1 - self.ix0, 1.0)

    def V(self, y):
        return (y - self.iy0) / max(self.iy1 - self.iy0, 1.0)

    def items(self):
        st = self.st
        return [("p1", 0, "out", self.X(st.cascade_x1), self.Y(st.cascade_y1), self.X(0)),
                ("p2", 0, "in", self.X(st.cascade_x2), self.Y(st.cascade_y2), self.X(1))]


# ---------------------------------------------------------------- draw
def draw_callback():
    context = bpy.context
    region = context.region
    if region is None or region.type != "UI":
        return
    ptr = region.as_pointer()
    info = _shown.pop(ptr, None)
    if info is None:
        _layout.pop(ptr, None)
        return
    st = context.scene.nakan_motion
    rect = graph_rect(region, st.graph_rows)
    x0, y0, x1, y1 = rect
    if x1 - x0 < 40 or y1 - y0 < 30:
        return
    s = ui_scale()
    gpu.state.blend_set("ALPHA")
    _rect(x0, y0, x1, y1, COL_FRAME, 6 * s)
    _rect(x0 + 1, y0 + 1, x1 - 1, y1 - 1, COL_BG, 5 * s)
    drag = _layout.get(ptr, {}).get("drag")
    try:
        if st.graph_mode == "CASCADE":
            _draw_cascade(context, region, rect, st, drag)
        else:
            _draw_speed(context, region, rect, st, drag)
    except Exception as e:  # never break the editor drawing
        _text(x0 + 8 * s, (y0 + y1) / 2, "Graph error: %s" % e, 10 * s, COL_TEXT)
    gpu.state.blend_set("NONE")


def _draw_speed(context, region, rect, st, drag):
    s = ui_scale()
    x0, y0, x1, y1 = rect
    ptr = region.as_pointer()
    model = core.model_cached(context)
    if not model.ok:
        _layout[ptr] = {"rect": rect, "mode": "SPEED", "items": [], "lay": None}
        _text((x0 + x1) / 2, (y0 + y1) / 2 - 4 * s, "Select 2 or more keyframes", 11 * s, COL_TEXT, "center")
        return
    v = view_of(ptr)
    ref = model.ref
    # which keys are shown, by name (stays the same through undo and while keys are moved)
    ch0 = ref[0]
    sig = (ch0.owner.name, ch0.fc.data_path, ch0.fc.array_index, model.n_chans,
           tuple((sg.i, sg.j) for sg in ref[1]))
    if v["sig"] != sig:  # another selection: show it whole
        if v["sig"] is not None and not drag:
            view_reset(v)
        v["sig"] = sig
    yr = drag.get("yrange") if drag else None
    lay = SpeedLayout(model, rect, yr, v, drag.get("trange") if drag else None)
    # clip to the graph box
    vx, vy, _vw, _vh = gpu.state.viewport_get()
    old_sc = gpu.state.scissor_get()
    gpu.state.scissor_set(int(vx + x0 + 1), int(vy + y0 + 1), int(x1 - x0 - 2), int(y1 - y0 - 2))
    gpu.state.scissor_test_set(True)
    # grid: segment borders and the zero line
    for k in range(1, len(lay.starts)):
        x = lay.X(lay.starts[k])
        _line([(x, lay.iy0), (x, lay.iy1)], COL_GRID, 1.0, region)
    _line([(lay.ix0, lay.Y(0)), (lay.ix1, lay.Y(0))], COL_GRID, 1.0, region)
    # curve + soft fill
    for seg in lay.curve_points():
        if len(seg) < 2:
            continue
        base = lay.Y(0)
        tri = []
        for (ax, ay), (bx, by) in zip(seg, seg[1:]):
            tri += [(ax, base), (ax, ay), (bx, by), (ax, base), (bx, by), (bx, base)]
        _tris(tri, COL_FILL)
        _line(seg, COL_CURVE, 2.5 * s, region)
    # handles
    items = lay.items()
    active = (drag["kind"], drag["seg"], drag["side"]) if drag else None
    for kind, k, side, x, y, ax in items:
        if kind != "knob":
            continue
        col = COL_ACTIVE if active and active[1:] == (k, side) else COL_HANDLE
        _line([(ax, y), (x, y)], col, 1.5 * s, region)
    for kind, k, side, x, y, ax in items:
        on = active and active[1:] == (k, side)
        if kind == "knob":
            _circle(x, y, 4.5 * s, COL_ACTIVE if on else COL_KNOB)
        else:
            _circle(x, y, 3.0 * s, COL_ACTIVE if on else COL_CURVE)
    gpu.state.scissor_set(*old_sc)  # region drawing keeps its own scissor on
    if view_is_zoomed(v):
        # where we are: a thin bar at the bottom + zoom read-out
        bx0, bx1 = x0 + 8 * s, x1 - 8 * s
        by = y0 + 3 * s
        _line([(bx0, by), (bx1, by)], COL_GRID, 2.0 * s, region)
        _line([(bx0 + v["u0"] * (bx1 - bx0), by), (bx0 + v["u1"] * (bx1 - bx0), by)], COL_HANDLE, 2.0 * s, region)
        zl = "%.1f×" % (1.0 / max(v["u1"] - v["u0"], 1e-9))
        if abs(v["yz"] - 1.0) > 1e-6:
            zl += "  ↕%.1f×" % v["yz"]
        _text((x0 + x1) / 2, y1 - 24 * s, zl + "  ·  Home", 9 * s, COL_TEXT, "center")
    # read-out
    sg0 = model.segs[0]
    sgl = model.segs[-1]
    oi, os_ = sg0.read("out")
    ii, is_ = sgl.read("in")
    txt = "%d%%" % round(oi * 100)
    _text(x0 + 6 * s, y1 - 12 * s, txt, 10 * s, COL_TEXT)
    _text(x1 - 6 * s, y1 - 12 * s, "%d%%" % round(ii * 100), 10 * s, COL_TEXT, "right")
    n = model.count()
    if n > len(model.segs):
        _text((x0 + x1) / 2, y1 - 12 * s, "%d curves" % model.n_chans, 9 * s, COL_TEXT, "center")
    items = [it for it in items if lay.visible(it[3], it[4])]
    _layout[ptr] = {"rect": rect, "mode": "SPEED", "items": items, "lay": lay, "drag": drag}


def _draw_cascade(context, region, rect, st, drag):
    from . import tools
    s = ui_scale()
    ptr = region.as_pointer()
    groups = tools.cascade_groups(context)
    lay = CascadeLayout(st, rect, len(groups))
    # diagonal and frame
    _line([(lay.X(0), lay.Y(0)), (lay.X(1), lay.Y(1))], COL_GRID, 1.0, region)
    pts = []
    for k in range(65):
        x = k / 64
        pts.append((lay.X(x), lay.Y(core.bezier_y_at_x(st.cascade_x1, st.cascade_y1, st.cascade_x2, st.cascade_y2, x))))
    # true bezier drawn by parameter (the curve itself)
    bp = []
    for k in range(65):
        u = k / 64
        m = 1 - u
        bx = 3 * m * m * u * st.cascade_x1 + 3 * m * u * u * st.cascade_x2 + u ** 3
        by = 3 * m * m * u * st.cascade_y1 + 3 * m * u * u * st.cascade_y2 + u ** 3
        bp.append((lay.X(bx), lay.Y(by)))
    _line(bp, COL_CURVE, 2.5 * s, region)
    items = lay.items()
    active = drag["kind"] if drag else None
    _line([(lay.X(0), lay.Y(0)), (items[0][3], items[0][4])], COL_HANDLE, 1.5 * s, region)
    _line([(lay.X(1), lay.Y(1)), (items[1][3], items[1][4])], COL_HANDLE, 1.5 * s, region)
    # one dot per item, at its share of the spread
    n = len(groups)
    if n:
        for i in range(n):
            x = i / (n - 1) if n > 1 else 0.0
            y = core.bezier_y_at_x(st.cascade_x1, st.cascade_y1, st.cascade_x2, st.cascade_y2, x)
            _circle(lay.X(x), lay.Y(y), 3.2 * s, COL_DOT)
    for kind, _k, _side, x, y, _ax in items:
        _circle(x, y, 4.5 * s, COL_ACTIVE if kind == active else COL_KNOB)
    x0, y0, x1, y1 = rect
    label = "%d items" % n if n else "Select keys on 2+ objects/bones"
    _text(x0 + 6 * s, y1 - 12 * s, label, 10 * s, COL_TEXT)
    _layout[ptr] = {"rect": rect, "mode": "CASCADE", "items": items, "lay": lay, "drag": drag}


# ---------------------------------------------------------------- drag operator
class NMT_OT_graph_drag(bpy.types.Operator):
    """Drag a point or handle of the graph"""
    bl_idname = "nakan_motion.graph_drag"
    bl_label = "Drag Graph Handle"
    bl_options = {"REGISTER", "UNDO", "INTERNAL"}

    def _hit(self, info, mx, my):
        s = ui_scale()
        best, bd = None, (10.0 * s) ** 2
        for it in info["items"]:
            kind, k, side, x, y, ax = it
            d = (x - mx) ** 2 + (y - my) ** 2
            if kind == "key":
                d *= 1.4  # handles win over points when they overlap
                # a middle key has two points: pick the side the mouse is on
                if abs(x - mx) < 3 * s and ((side == "in" and mx > x + 0.5) or (side == "out" and mx < x - 0.5)):
                    d *= 1.2
            if d < bd:
                best, bd = it, d
        return best

    def invoke(self, context, event):
        region = context.region
        if region is None or region.type != "UI":
            return {"PASS_THROUGH"}
        ptr = region.as_pointer()
        info = _layout.get(ptr)
        if not info:
            return {"PASS_THROUGH"}
        mx, my = event.mouse_region_x, event.mouse_region_y
        x0, y0, x1, y1 = info["rect"]
        if not (x0 <= mx <= x1 and y0 <= my <= y1):
            return {"PASS_THROUGH"}
        it = self._hit(info, mx, my)
        if it is None:
            return {"FINISHED"}  # a click on the empty graph does nothing
        self.region = region
        self.ptr = ptr
        self.item = it
        self.mode = info["mode"]
        self.start = (event.mouse_x, event.mouse_y)
        st = context.scene.nakan_motion
        if self.mode == "CASCADE":
            self.backup = (st.cascade_x1, st.cascade_y1, st.cascade_x2, st.cascade_y2)
            self.lay = info["lay"]
        else:
            self.model = core.build_model(context)
            if not self.model.ok:
                return {"CANCELLED"}
            self.lay = SpeedLayout(self.model, info["rect"], None, view_of(ptr))
            # every key of the edited curves, to cancel with Esc / right click
            self.backup = []
            for ch, _lazy in self.model._chans:
                self.backup.append((ch.fc, [(tuple(kp.co), tuple(kp.handle_left), tuple(kp.handle_right),
                                             kp.handle_left_type, kp.handle_right_type, kp.interpolation)
                                            for kp in ch.fc.keyframe_points]))
            if it[0] == "key":
                self._prepare_key_move(it[1], it[2])
        lay = getattr(self, "lay", None)
        speed_lay = isinstance(lay, SpeedLayout)
        info["drag"] = {"kind": it[0], "seg": it[1], "side": it[2],
                        "yrange": (lay.ymin, lay.ymax) if speed_lay else None,
                        "trange": (lay.T0, lay.total) if speed_lay else None}
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def _apply(self, context, event):
        mx = event.mouse_x - self.region.x
        my = event.mouse_y - self.region.y
        kind, k, side = self.item[0], self.item[1], self.item[2]
        lay = self.lay
        st = context.scene.nakan_motion
        if self.mode == "CASCADE":
            u = min(max(lay.U(mx), 0.0), 1.0)
            v = lay.V(my)
            if event.shift:  # keep it on the line
                v = u
            if kind == "p1":
                st.cascade_x1, st.cascade_y1 = u, v
            else:
                st.cascade_x2, st.cascade_y2 = u, v
            return
        u0, w = lay.starts[k], lay.widths[k]
        if kind == "knob":
            # handle: only its length (influence); the key stays where it is
            u = lay.U(mx)
            infl = (u - u0) / w if side == "out" else (u0 + w - u) / w
            infl = min(max(infl, core.MIN_INFL), 1.0)
            self.model.apply(k, side, infl, None)
            if st.symmetric != event.alt:
                self.model.apply(k, "in" if side == "out" else "out", infl, None)
            live = self.model.segs[k].read(side)
            context.area.header_text_set("Influence %.1f%%   (Alt: both sides)" % (live[0] * 100))
            return
        # key point: only up/down = speed. The key never moves in time: this graph edits easing
        speed = lay.V(my) / max(lay.rabs[k], core.EPS)
        self._move_key(None, speed)
        context.area.header_text_set("Speed %.2f×" % speed)

    # ---- key point drag: move the key in time and set its speed, on every curve
    def _prepare_key_move(self, k, side):
        """Remember, for every curve, which key moves and the easing of its two segments."""
        self.km = []
        for ch, lazy in self.model._chans:
            if k >= len(lazy.pairs):
                continue
            fc = ch.fc
            kps = fc.keyframe_points
            i, j = lazy.pairs[k]
            ki = i if side == "out" else j
            sides = {}
            for a, b in ((ki - 1, ki), (ki, ki + 1)):
                if a >= 0 and b < len(kps):
                    sg = core.Seg(fc, a, b)
                    sides[(a, b)] = (kps[a].interpolation, sg.read("out"), sg.read("in"))
            lo = kps[ki - 1].co[0] if ki > 0 else -1e9
            hi = kps[ki + 1].co[0] if ki + 1 < len(kps) else 1e9
            self.km.append((fc, ki, tuple(kps[ki].co), tuple(kps[ki].handle_left),
                            tuple(kps[ki].handle_right), lo, hi, sides))
        self.km_side = side
        ref = self.model.segs[k]
        self.km_ref_t = ref.t0 if side == "out" else ref.t1

    def _move_key(self, frame, speed):
        d = 0.0 if frame is None else frame - self.km_ref_t
        side = self.km_side
        for fc, ki, co, hl, hr, lo, hi, sides in self.km:
            kps = fc.keyframe_points
            t = min(max(co[0] + d, lo + 0.01), hi - 0.01)
            dt = t - kps[ki].co[0]
            kp = kps[ki]
            kp.co = (t, co[1])
            kp.handle_left = (kp.handle_left[0] + dt, kp.handle_left[1])
            kp.handle_right = (kp.handle_right[0] + dt, kp.handle_right[1])
            # keep the easing (influence %) of the two segments around the moved key
            for (a, b), (ip, out_side, in_side) in sides.items():
                if ip != "BEZIER":
                    continue
                sg = core.Seg(fc, a, b)
                o_inf, o_sp = out_side
                i_inf, i_sp = in_side
                if speed is not None and side == "out" and a == ki:
                    o_sp = speed
                if speed is not None and side == "in" and b == ki:
                    i_sp = speed
                sg._put("out", o_inf, o_sp)
                sg._put("in", i_inf, i_sp)
            if speed is not None:
                # a linear/hold segment becomes bezier only when its speed is changed
                pair = (ki, ki + 1) if side == "out" else (ki - 1, ki)
                ip_out = sides.get(pair)
                if ip_out is not None and ip_out[0] != "BEZIER":
                    sg = core.Seg(fc, *pair)
                    sg.write(side, (ip_out[1] if side == "out" else ip_out[2])[0], speed)
                    sides[pair] = ("BEZIER", sg.read("out"), sg.read("in"))
        return self.km_ref_t + d

    def modal(self, context, event):
        if event.type == "MOUSEMOVE":
            self._apply(context, event)
            core.tag_redraw()
            return {"RUNNING_MODAL"}
        if event.type == "LEFTMOUSE" and event.value == "RELEASE":
            self._end(context)
            return {"FINISHED"}
        if event.type in {"RIGHTMOUSE", "ESC"} and event.value == "PRESS":
            self._restore(context)
            self._end(context)
            return {"CANCELLED"}
        return {"RUNNING_MODAL"}

    def _restore(self, context):
        st = context.scene.nakan_motion
        if self.mode == "CASCADE":
            st.cascade_x1, st.cascade_y1, st.cascade_x2, st.cascade_y2 = self.backup
            return
        for fc, keys in self.backup:
            kps = fc.keyframe_points
            for kp, (co, hl, hr, hlt, hrt, ip) in zip(kps, keys):
                kp.interpolation = ip
                kp.handle_left_type = kp.handle_right_type = "FREE"
                kp.co = co
                kp.handle_left = hl
                kp.handle_right = hr
                kp.handle_left_type, kp.handle_right_type = hlt, hrt
            fc.update()

    def _end(self, context):
        info = _layout.get(self.ptr)
        if info:
            info["drag"] = None
        try:
            context.area.header_text_set(None)
        except Exception:
            pass
        core.tag_redraw()


class NMT_OT_graph_view(bpy.types.Operator):
    """Zoom and pan the speed graph (same shortcuts as the timeline)"""
    bl_idname = "nakan_motion.graph_view"
    bl_label = "Zoom Graph"
    bl_options = {"INTERNAL"}

    def invoke(self, context, event):
        region = context.region
        if region is None or region.type != "UI":
            return {"PASS_THROUGH"}
        ptr = region.as_pointer()
        info = _layout.get(ptr)
        if not info or info.get("mode") != "SPEED" or info.get("lay") is None:
            return {"PASS_THROUGH"}
        mx, my = event.mouse_region_x, event.mouse_region_y
        x0, y0, x1, y1 = info["rect"]
        if not (x0 <= mx <= x1 and y0 <= my <= y1):
            return {"PASS_THROUGH"}
        v = view_of(ptr)
        lay = info["lay"]
        if v.get("frame") is None:
            # freeze the current height: from now on only the user moves it
            v["frame"] = (lay.base, lay.span0)
        width = max(lay.ix1 - lay.ix0, 1.0)
        um = min(max(lay.U(mx), 0.0), 1.0)
        span = v["u1"] - v["u0"]
        t = event.type
        if t in {"WHEELUPMOUSE", "WHEELDOWNMOUSE"}:
            up = t == "WHEELUPMOUSE"
            if event.ctrl:  # scroll in time
                view_pan(v, (-0.1 if up else 0.1) * span)
            elif event.alt:  # up / down
                view_pan_y(v, (0.1 if up else -0.1) / max(v["yz"], 1e-6))
            elif event.shift:  # height
                view_zoom_y(v, 1.25 if up else 0.8)
            else:
                view_zoom_x(v, 0.8 if up else 1.25, um)
        elif t == "TRACKPADPAN":
            dx = event.mouse_x - event.mouse_prev_x
            dy = event.mouse_y - event.mouse_prev_y
            if event.is_direction_inverted:
                dx, dy = -dx, -dy
            if event.ctrl:
                view_zoom_x(v, math.exp(-dx * 0.01), um)
                view_zoom_y(v, math.exp(dy * 0.01))
            elif event.shift:
                view_zoom_y(v, math.exp(dy * 0.01))
            elif event.alt:  # up / down
                view_pan_y(v, dy / max(lay.iy1 - lay.iy0, 1.0) / max(v["yz"], 1e-6))
            else:
                if abs(dy) > abs(dx) * 1.5:
                    return {"PASS_THROUGH"}  # vertical swipe still scrolls the sidebar
                view_pan(v, dx / width * span)
        elif t == "TRACKPADZOOM":
            d = event.mouse_x - event.mouse_prev_x
            view_zoom_x(v, math.exp(-d * 0.01), um)
        elif t in {"HOME", "NUMPAD_PERIOD"}:
            view_reset(v)
        elif t in {"NUMPAD_PLUS", "NUMPAD_MINUS"}:
            view_zoom_x(v, 0.8 if t == "NUMPAD_PLUS" else 1.25, um)
        elif t == "MIDDLEMOUSE":
            self.ptr, self.region, self.width = ptr, region, width
            self.height = max(lay.iy1 - lay.iy0, 1.0)
            self.last = (event.mouse_x, event.mouse_y)
            self.zoom = event.ctrl
            self.center = um
            context.window_manager.modal_handler_add(self)
            return {"RUNNING_MODAL"}
        else:
            return {"PASS_THROUGH"}
        region.tag_redraw()
        return {"FINISHED"}

    def modal(self, context, event):
        if event.type == "MOUSEMOVE":
            v = view_of(self.ptr)
            dx = event.mouse_x - self.last[0]
            dy = event.mouse_y - self.last[1]
            self.last = (event.mouse_x, event.mouse_y)
            if self.zoom:  # Ctrl + middle drag: zoom like the timeline
                view_zoom_x(v, math.exp(-dx * 0.01), self.center)
                view_zoom_y(v, math.exp(dy * 0.01))
            else:  # pan in time and up/down
                view_pan(v, -dx / self.width * (v["u1"] - v["u0"]))
                view_pan_y(v, -dy / self.height / max(v["yz"], 1e-6))
            self.region.tag_redraw()
            return {"RUNNING_MODAL"}
        if event.type == "MIDDLEMOUSE" and event.value == "RELEASE":
            return {"FINISHED"}
        if event.type in {"ESC", "RIGHTMOUSE"}:
            return {"FINISHED"}
        return {"RUNNING_MODAL"}


_handles = []
_keymaps = []


VIEW_KEYS = [("WHEELUPMOUSE", "PRESS"), ("WHEELDOWNMOUSE", "PRESS"), ("TRACKPADPAN", "ANY"),
             ("TRACKPADZOOM", "ANY"), ("MIDDLEMOUSE", "PRESS"), ("HOME", "PRESS"),
             ("NUMPAD_PERIOD", "PRESS"), ("NUMPAD_PLUS", "PRESS"), ("NUMPAD_MINUS", "PRESS")]


def register():
    bpy.utils.register_class(NMT_OT_graph_drag)
    bpy.utils.register_class(NMT_OT_graph_view)
    for space in (bpy.types.SpaceDopeSheetEditor, bpy.types.SpaceGraphEditor):
        _handles.append((space, space.draw_handler_add(draw_callback, (), "UI", "POST_PIXEL")))
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc:
        for name, space in (("Dopesheet Generic", "DOPESHEET_EDITOR"), ("Graph Editor Generic", "GRAPH_EDITOR")):
            km = kc.keymaps.new(name=name, space_type=space)
            kmi = km.keymap_items.new(NMT_OT_graph_drag.bl_idname, "LEFTMOUSE", "PRESS", any=True)
            _keymaps.append((km, kmi))
        # the sidebar's own scroll keys come after ours: over the graph we zoom, elsewhere it scrolls
        km = kc.keymaps.new(name="View2D Buttons List", space_type="EMPTY", region_type="WINDOW")
        for key, value in VIEW_KEYS:
            kmi = km.keymap_items.new(NMT_OT_graph_view.bl_idname, key, value, any=True)
            _keymaps.append((km, kmi))


def unregister():
    for km, kmi in _keymaps:
        try:
            km.keymap_items.remove(kmi)
        except Exception:
            pass
    _keymaps.clear()
    for space, h in _handles:
        try:
            space.draw_handler_remove(h, "UI")
        except Exception:
            pass
    _handles.clear()
    _shown.clear()
    _layout.clear()
    _view.clear()
    bpy.utils.unregister_class(NMT_OT_graph_view)
    bpy.utils.unregister_class(NMT_OT_graph_drag)
