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
           s.frame_end, s.retime_mode, s.frames_per_degree, tuple(cob.matrix_world.col[3]))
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


def draw_px():
    import blf
    from bpy_extras.view3d_utils import location_3d_to_region_2d
    context = bpy.context
    region, rv3d = context.region, context.region_data
    if region is None or rv3d is None:
        return
    try:
        paths = [c for c in _visible_paths(context) if c.select_get()]
    except Exception:
        return
    font = 0
    blf.size(font, 12)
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
            blf.position(font, xy.x + 8, xy.y + 8, 0)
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
