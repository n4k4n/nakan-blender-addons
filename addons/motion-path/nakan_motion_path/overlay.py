"""Viewport: each motion path drawn in its own color, a dot per frame along it, the current
frame highlighted, and the frame number at each curve point while the path is selected."""
import bpy
import numpy as np

_handles = []
_cache = {}


def _data(cob):
    from . import path, core
    d = path.read_curve(cob)
    if d is None:
        return None
    s = cob.nkpath
    key = (cob.name, d[0].tobytes(), d[1].tobytes(), d[2].tobytes(), np.array(cob.matrix_world).tobytes(),
           path.progress_signature(cob), s.target.name if s.target else "", s.bone)
    hit = _cache.get(cob.name)
    if hit is not None and hit[0] == key:
        return hit[1]
    line = core.dense(d[0], d[1], d[2], 24)[0]
    res_ = path.evaluate(cob)
    if res_ is None:
        res = (None, None, None, d[0], line)
    else:
        frames, pos, vf, _tan = res_
        res = (frames, pos, vf, d[0], line)
    _cache[cob.name] = (key, res)
    return res


def _visible_paths(context):
    from . import path
    for cob in path.path_objects():
        if cob.visible_get():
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
    region = context.region
    gpu.state.blend_set("ALPHA")
    gpu.state.depth_test_set("NONE")
    cur = context.scene.frame_current
    line_sh = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
    pt_sh = gpu.shader.from_builtin("POINT_UNIFORM_COLOR")
    scale = context.preferences.system.ui_scale or 1.0
    for cob in paths:
        try:
            d = _data(cob)
        except Exception:
            continue
        if d is None:
            continue
        frames, pos, vf, P, line = d
        col = tuple(cob.nkpath.color)
        sel = cob.select_get() or cob == context.active_object
        # the path in its color (over the curve's own wire)
        line_sh.bind()
        line_sh.uniform_float("viewportSize", (region.width, region.height))
        line_sh.uniform_float("lineWidth", (3.0 if sel else 2.0) * scale)
        line_sh.uniform_float("color", col + (0.95 if sel else 0.7,))
        batch_for_shader(line_sh, "LINE_STRIP", {"pos": [tuple(p) for p in line]}).draw(line_sh)
        if pos is None or not cob.nkpath.show_frames:
            continue
        light = tuple(min(1.0, c * 0.6 + 0.4) for c in col)
        pt_sh.bind()
        gpu.state.point_size_set((4.0 if sel else 3.0) * scale)
        pt_sh.uniform_float("color", light + (0.95 if sel else 0.6,))
        batch_for_shader(pt_sh, "POINTS", {"pos": [tuple(p) for p in pos]}).draw(pt_sh)
        i = cur - int(frames[0])
        if 0 <= i < len(pos):
            gpu.state.point_size_set(9.0 * scale)
            pt_sh.uniform_float("color", (1.0, 1.0, 1.0, 1.0))
            batch_for_shader(pt_sh, "POINTS", {"pos": [tuple(pos[i])]}).draw(pt_sh)
    gpu.state.point_size_set(1.0)
    gpu.state.blend_set("NONE")


def draw_px():
    import blf
    from bpy_extras.view3d_utils import location_3d_to_region_2d
    context = bpy.context
    region, rv3d = context.region, context.region_data
    if region is None or rv3d is None:
        return
    try:
        paths = list(_visible_paths(context))
    except Exception:
        return
    font = 0
    scale = context.preferences.system.ui_scale or 1.0       # follows the screen (Retina) and UI scale
    for cob in paths:
        if not (cob.select_get() or cob == context.active_object):
            continue
        try:
            d = _data(cob)
        except Exception:
            continue
        if d is None or d[2] is None:
            continue
        _frames, _pos, vf, P, _line = d
        col = tuple(min(1.0, c * 0.5 + 0.5) for c in cob.nkpath.color)
        blf.size(font, 11 * scale)
        blf.color(font, *col, 1.0)
        for p, f in zip(P, vf):
            if f != f:              # never reached
                continue
            xy = location_3d_to_region_2d(region, rv3d, p)
            if xy is None:
                continue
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
