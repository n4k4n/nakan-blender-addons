"""Viewport: a dot per frame along each motion path, the current frame highlighted, the
frame number at each curve point and the marks. Graph Editor: each mark as a line at its
point's % and the frame where Path Progress passes it."""
import bpy

_handles = []
_graph = []
_cache = {}


def _data(cob):
    from . import path
    d = path.read_curve(cob)
    if d is None:
        return None
    s = cob.nkpath
    key = (cob.name, d[0].tobytes(), d[1].tobytes(), d[2].tobytes(), tuple(cob.matrix_world.col[3]),
           path.progress_signature(cob), s.target.name if s.target else "", s.bone)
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
    import math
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
    scale = bpy.context.preferences.system.ui_scale or 1.0       # follows the screen (Retina) and UI scale
    for cob in paths:
        d = _data(cob)
        if d is None:
            continue
        frames, pos, vf, P = d
        if cob.select_get():
            blf.size(font, 11 * scale)
            for p, f in zip(P, vf):
                if f != f:              # never reached
                    continue
                xy = location_3d_to_region_2d(region, rv3d, p)
                if xy is None:
                    continue
                blf.color(font, 1.0, 0.85, 0.4, 1.0)
                blf.position(font, xy.x + 7 * scale, xy.y + 7 * scale, 0)
                blf.draw(font, f"{f:.0f}")
        # marks: a colored ring and the name at their point
        marks = [(m, P[m.vertex]) for m in cob.nkpath.marks if 0 <= m.vertex < len(P)]
        if not marks:
            continue
        import gpu
        from gpu_extras.batch import batch_for_shader
        sh = gpu.shader.from_builtin("UNIFORM_COLOR")
        gpu.state.blend_set("ALPHA")
        blf.size(font, 11 * scale)
        for m, p in marks:
            xy = location_3d_to_region_2d(region, rv3d, p)
            if xy is None:
                continue
            r0, r1 = 6.0 * scale, 8.0 * scale
            ring = []
            for i in range(20):
                a, b = 2 * math.pi * i / 20, 2 * math.pi * (i + 1) / 20
                pa0 = (xy.x + math.cos(a) * r0, xy.y + math.sin(a) * r0)
                pa1 = (xy.x + math.cos(a) * r1, xy.y + math.sin(a) * r1)
                pb0 = (xy.x + math.cos(b) * r0, xy.y + math.sin(b) * r0)
                pb1 = (xy.x + math.cos(b) * r1, xy.y + math.sin(b) * r1)
                ring += [pa0, pa1, pb1, pa0, pb1, pb0]
            sh.bind()
            sh.uniform_float("color", tuple(m.color))
            batch_for_shader(sh, "TRIS", {"pos": ring}).draw(sh)
            blf.color(font, *m.color[:3], 1.0)
            blf.position(font, xy.x + 11 * scale, xy.y - 15 * scale, 0)
            blf.draw(font, m.name)
        gpu.state.blend_set("NONE")


def draw_graph():
    """Graph Editor: for each target shown, its marks as a line at the point's % and a dot
    where Path Progress passes it (with the frame)."""
    import blf
    import gpu
    from gpu_extras.batch import batch_for_shader
    from . import path
    context = bpy.context
    region, space = context.region, context.space_data
    if region is None or space is None:
        return
    v2d = region.view2d
    scale = context.preferences.system.ui_scale or 1.0
    norm = getattr(space, "use_normalization", False)
    try:
        cobs = [c for c in path.path_objects() if len(c.nkpath.marks) and c.nkpath.target is not None
                and c.nkpath.target.select_get()]
    except Exception:
        return
    if not cobs:
        return
    sh = gpu.shader.from_builtin("UNIFORM_COLOR")
    gpu.state.blend_set("ALPHA")
    gpu.state.line_width_set(1.5 * scale)
    font = 0
    blf.size(font, 11 * scale)
    W, H = region.width, region.height
    for cob in cobs:
        d = _data(cob)
        if d is None:
            continue
        frames, pos, vf, P = d
        from . import progress
        pct = progress.Arc(*progress.local_points(cob)).vertex_pct()
        for m in cob.nkpath.marks:
            if not 0 <= m.vertex < len(pct):
                continue
            col = tuple(m.color[:3])
            f = vf[m.vertex]
            y = None
            if not norm:
                y = v2d.view_to_region(0.0, float(pct[m.vertex]), clip=False)[1]
                sh.bind()
                sh.uniform_float("color", col + (0.55,))
                batch_for_shader(sh, "LINES", {"pos": [(0, y), (W, y)]}).draw(sh)
            if f == f:
                x = v2d.view_to_region(float(f), 0.0, clip=False)[0]
                sh.bind()
                sh.uniform_float("color", col + (0.8,))
                batch_for_shader(sh, "LINES", {"pos": [(x, 0), (x, H)]}).draw(sh)
                if y is not None:
                    r = 4.5 * scale
                    import math
                    tri = []
                    for i in range(16):
                        a, b = 2 * math.pi * i / 16, 2 * math.pi * (i + 1) / 16
                        tri += [(x, y), (x + math.cos(a) * r, y + math.sin(a) * r), (x + math.cos(b) * r, y + math.sin(b) * r)]
                    sh.uniform_float("color", col + (1.0,))
                    batch_for_shader(sh, "TRIS", {"pos": tri}).draw(sh)
            blf.color(font, *col, 1.0)
            label = f"{m.name}  {pct[m.vertex]:.1f}%" + (f"  · {f:.1f}" if f == f else "")
            if y is not None:
                blf.position(font, 46 * scale, y + 4 * scale, 0)        # past the value scale
            elif f == f:
                blf.position(font, x + 5 * scale, H - 40 * scale, 0)
            else:
                continue
            blf.draw(font, label)
    gpu.state.line_width_set(1.0)
    gpu.state.blend_set("NONE")


def enable():
    if _handles:
        return
    _handles.append(bpy.types.SpaceView3D.draw_handler_add(draw_view, (), "WINDOW", "POST_VIEW"))
    _handles.append(bpy.types.SpaceView3D.draw_handler_add(draw_px, (), "WINDOW", "POST_PIXEL"))
    _graph.append(bpy.types.SpaceGraphEditor.draw_handler_add(draw_graph, (), "WINDOW", "POST_PIXEL"))


def disable():
    while _handles:
        h = _handles.pop()
        try:
            bpy.types.SpaceView3D.draw_handler_remove(h, "WINDOW")
        except Exception:
            pass
    while _graph:
        h = _graph.pop()
        try:
            bpy.types.SpaceGraphEditor.draw_handler_remove(h, "WINDOW")
        except Exception:
            pass
    _cache.clear()
