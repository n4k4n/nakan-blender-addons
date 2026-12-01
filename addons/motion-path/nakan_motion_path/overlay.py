"""Viewport: a dot per frame along each motion path, the current frame highlighted,
and the frame number at each curve point (the timing you get from the radii)."""
import bpy

_handles = []
_cache = {}


def _data(cob):
    from . import path
    d = path.read_curve(cob, with_tilt=True)
    if d is None:
        return None
    s = cob.nkpath
    key = (cob.name, d[0].tobytes(), d[1].tobytes(), d[2].tobytes(), d[3].tobytes(), d[4].tobytes(), s.frame_start,
           s.frame_end, s.retime_mode, s.frames_per_degree, tuple(cob.matrix_world.col[3]),
           tuple(path.stored_frames(cob) if path.stored_frames(cob) is not None else ()))
    hit = _cache.get(cob.name)
    if hit is not None and hit[0] == key:
        return hit[1]
    res_ = path.evaluate(cob)
    if res_ is None:
        return None
    frames, pos, vf, _tan = res_
    res = (frames, pos, vf, d[0])
    _cache[cob.name] = (key, res)
    return res


def _visible_paths(context):
    from . import path
    for cob in path.path_objects():
        if cob.nkpath.show_frames and cob.visible_get():
            yield cob


def draw_view():
    import gpu
    from gpu_extras.batch import batch_for_shader
    context = bpy.context
    try:
        paths = list(_visible_paths(context))
    except Exception:
        return
    if not paths:
        return
    sh = gpu.shader.from_builtin("POINT_UNIFORM_COLOR")
    gpu.state.blend_set("ALPHA")
    gpu.state.depth_test_set("NONE")
    cur = context.scene.frame_current
    for cob in paths:
        d = _data(cob)
        if d is None:
            continue
        frames, pos, vf, P = d
        sel = cob.select_get()
        gpu.state.point_size_set(4.0 if sel else 3.0)
        sh.bind()
        sh.uniform_float("color", (1.0, 0.62, 0.18, 0.9 if sel else 0.45))
        batch_for_shader(sh, "POINTS", {"pos": [tuple(p) for p in pos]}).draw(sh)
        i = cur - int(frames[0])
        if 0 <= i < len(pos):
            gpu.state.point_size_set(9.0)
            sh.uniform_float("color", (1.0, 1.0, 1.0, 1.0))
            batch_for_shader(sh, "POINTS", {"pos": [tuple(pos[i])]}).draw(sh)
    gpu.state.point_size_set(1.0)
    gpu.state.blend_set("NONE")


def proportional_weights(context, cob):
    """How much each point follows the selected ones (1 = fully), as Alt+S and Ctrl+T will
    apply it. None when proportional editing is off."""
    from . import core, retime
    ts = context.scene.tool_settings
    if not ts.use_proportional_edit:
        return None
    if retime._running == cob.name:          # Ctrl+T running: show its own influence
        w = retime.shift_weights(cob, ts)
        return w if w.any() else None
    sel, d = retime._selected_and_dist(cob, cob.nkpath.along_path)
    if not sel.any():
        return None
    w = core.falloff_weight(d, ts.proportional_size, ts.proportional_edit_falloff)
    w[sel] = 1.0
    return w


def _draw_proportional_px(context):
    """Edit Mode + proportional on: a small round dot on each point, red = moves fully,
    black = not at all, so you see the influence (it follows the wheel live in Alt+S/Ctrl+T)."""
    import gpu
    import math
    import numpy as np
    from gpu_extras.batch import batch_for_shader
    from bpy_extras.view3d_utils import location_3d_to_region_2d
    ob = context.active_object
    if (ob is None or context.mode != "EDIT_CURVE" or ob.type != "CURVE" or not ob.nkpath.is_path
            or not len(ob.data.splines)):
        return
    try:
        w = proportional_weights(context, ob)
    except Exception:
        return
    if w is None:
        return
    region, rv3d = context.region, context.region_data
    sp = ob.data.splines[0]
    n = len(sp.bezier_points)
    co = np.empty(n * 3); sp.bezier_points.foreach_get("co", co); co = co.reshape(-1, 3)
    M = np.array(ob.matrix_world)
    co = co @ M[:3, :3].T + M[:3, 3]
    scale = context.preferences.system.ui_scale or 1.0
    r_in, r_out = 3.2 * scale, 4.4 * scale
    seg = 14
    ring = [(math.cos(2 * math.pi * i / seg), math.sin(2 * math.pi * i / seg)) for i in range(seg)]
    dark, fill = [], []
    cols = []
    for p, x in zip(co, np.clip(w, 0.0, 1.0)):
        xy = location_3d_to_region_2d(region, rv3d, p)
        if xy is None:
            continue
        for i in range(seg):
            a, b = ring[i], ring[(i + 1) % seg]
            dark += [(xy.x, xy.y), (xy.x + a[0] * r_out, xy.y + a[1] * r_out), (xy.x + b[0] * r_out, xy.y + b[1] * r_out)]
            fill += [(xy.x, xy.y), (xy.x + a[0] * r_in, xy.y + a[1] * r_in), (xy.x + b[0] * r_in, xy.y + b[1] * r_in)]
            c = (0.08 + 0.92 * x, 0.08 * (1 - x) + 0.12 * x, 0.08 * (1 - x) + 0.1 * x, 1.0)
            cols += [c, c, c]
    if not fill:
        return
    gpu.state.blend_set("ALPHA")
    sh = gpu.shader.from_builtin("UNIFORM_COLOR")
    sh.bind()
    sh.uniform_float("color", (0.0, 0.0, 0.0, 0.55))       # thin dark rim, reads on any background
    batch_for_shader(sh, "TRIS", {"pos": dark}).draw(sh)
    shc = gpu.shader.from_builtin("SMOOTH_COLOR")
    shc.bind()
    batch_for_shader(shc, "TRIS", {"pos": fill, "color": cols}).draw(shc)
    gpu.state.blend_set("NONE")


def draw_px():
    import blf
    from bpy_extras.view3d_utils import location_3d_to_region_2d
    context = bpy.context
    region, rv3d = context.region, context.region_data
    if region is None or rv3d is None:
        return
    try:
        _draw_proportional_px(context)
    except Exception:
        pass
    try:
        paths = [c for c in _visible_paths(context) if c.select_get()]
    except Exception:
        return
    font = 0
    scale = bpy.context.preferences.system.ui_scale or 1.0       # follows the screen (Retina) and UI scale
    blf.size(font, 11 * scale)
    for cob in paths:
        d = _data(cob)
        if d is None:
            continue
        frames, pos, vf, P = d
        for p, f in zip(P, vf):
            xy = location_3d_to_region_2d(region, rv3d, p)
            if xy is None:
                continue
            blf.color(font, 1.0, 0.85, 0.4, 1.0)
            blf.position(font, xy.x + 7 * scale, xy.y + 7 * scale, 0)
            blf.draw(font, f"{f:.0f}")


def enable():
    if _handles:
        return
    _handles.append(bpy.types.SpaceView3D.draw_handler_add(draw_view, (), "WINDOW", "POST_VIEW"))
    _handles.append(bpy.types.SpaceView3D.draw_handler_add(draw_px, (), "WINDOW", "POST_PIXEL"))


def disable():
    while _handles:
        h = _handles.pop()
        try:
            bpy.types.SpaceView3D.draw_handler_remove(h, "WINDOW")
        except Exception:
            pass
    _cache.clear()
