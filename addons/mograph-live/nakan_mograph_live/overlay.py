"""Peso do falloff selecionado desenhado sobre os clones do MoGraph ativo."""
import bpy

_handle3d = None


def _weights_for(ob, r):
    """Peso a mostrar: falloff do effector selecionado; senão, o do Push Apart."""
    s = ob.nakan_mograph
    ws = r.last_weights or []
    smap = list(getattr(r, "spec_map", []) or [])
    if 0 <= s.effector_index < len(s.effectors) and s.effector_index in smap:
        e = s.effectors[s.effector_index]
        k = smap.index(s.effector_index)
        if len(e.falloffs) and k < len(ws):
            return ws[k]
    return None


def _draw3d():
    import gpu
    import numpy as np
    from gpu_extras.batch import batch_for_shader
    from . import runtime
    ob = bpy.context.view_layer.objects.active if bpy.context.view_layer else None
    for ob in ([ob] if ob is not None else []):
        if not runtime.is_live(ob) or not ob.nakan_mograph.show_weights:
            continue
        r = runtime.peek(ob)
        if r is None or r.last_pos is None:
            continue
        w = _weights_for(ob, r)
        if w is None or len(w) != len(r.last_pos):
            continue
        mw = np.array(ob.matrix_world)
        P = (r.last_pos @ mw[:3, :3].T + mw[:3, 3]).astype(np.float32)
        w = np.clip(np.asarray(w, dtype=np.float32), 0, 1)[:, None]
        cold = np.array([0.15, 0.35, 1.0, 1.0], np.float32); hot = np.array([1.0, 0.85, 0.1, 1.0], np.float32)
        C = cold * (1 - w) + hot * w
        try:
            sh = gpu.shader.from_builtin("POINT_FLAT_COLOR")
        except Exception:
            sh = gpu.shader.from_builtin("FLAT_COLOR")
        batch = batch_for_shader(sh, "POINTS", {"pos": P, "color": C})
        gpu.state.point_size_set(9.0)
        gpu.state.depth_test_set("NONE")
        gpu.state.blend_set("ALPHA")
        batch.draw(sh)
        gpu.state.point_size_set(1.0)
        gpu.state.blend_set("NONE")


def enable():
    global _handle3d
    if bpy.app.background:
        return
    if _handle3d is None:
        _handle3d = bpy.types.SpaceView3D.draw_handler_add(_draw3d, (), "WINDOW", "POST_VIEW")
    redraw_all()


def disable():
    global _handle3d
    if _handle3d is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_handle3d, "WINDOW")
        _handle3d = None


def redraw_all():
    wm = getattr(bpy.context, "window_manager", None)
    if wm is None:
        return
    for win in wm.windows:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()
