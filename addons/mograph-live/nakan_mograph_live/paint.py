"""Pincel de peso dos clones (como o MoGraph Weight Paint Brush do C4D).

O peso pintado é uma camada de falloff "Paint". Fica guardado no objeto MoGraph, por ID de clone
(sobrevive a mudar a quantidade de clones e vai junto no .blend):
    ob["nmg_paint"][chave] = {"ids": [...], "w": [...], "v": versão}
"""
import uuid

import bpy
import numpy as np
from bpy.props import FloatProperty, IntProperty, StringProperty

from . import runtime

PROP = "nmg_paint"
_cache = {}          # (objeto, chave) → (versão, ids ordenados, pesos)


def new_key():
    return uuid.uuid4().hex[:10]


def _store(ob):
    d = ob.get(PROP)
    if d is None:
        ob[PROP] = {}
        d = ob[PROP]
    return d


def get_map(ob, key):
    d = ob.get(PROP)
    m = d.get(key) if d is not None and key else None
    if m is None:
        return np.zeros(0, np.int64), np.zeros(0), -1
    v = int(m.get("v", 0))
    ck = (ob.session_uid, key)
    hit = _cache.get(ck)
    if hit is not None and hit[0] == v:
        return hit[1], hit[2], v
    ids = np.asarray(m.get("ids", []), dtype=np.int64)
    w = np.asarray(m.get("w", []), dtype=np.float64)
    o = np.argsort(ids, kind="stable")
    ids, w = ids[o], w[o]
    _cache[ck] = (v, ids, w)
    return ids, w, v


def set_map(ob, key, ids, w):
    """Junta os pesos destes IDs ao mapa guardado (IDs que não estão aqui continuam)."""
    old_ids, old_w, v = get_map(ob, key)
    ids = np.asarray(ids, dtype=np.int64); w = np.clip(np.asarray(w, dtype=np.float64), 0.0, 1.0)
    keep = ~np.isin(old_ids, ids)
    all_ids = np.concatenate([old_ids[keep], ids]); all_w = np.concatenate([old_w[keep], w])
    nz = all_w > 1e-6                                   # peso 0 = não precisa guardar
    o = np.argsort(all_ids[nz], kind="stable")
    all_ids, all_w = all_ids[nz][o], all_w[nz][o]
    d = _store(ob)
    d[key] = {"ids": all_ids.astype(np.int32).tolist(), "w": all_w.astype(np.float32).tolist(), "v": v + 1}
    _cache[(ob.session_uid, key)] = (v + 1, all_ids, all_w)


def weights_for(ob, key, ids):
    """Peso pintado de cada clone (pelos IDs); quem não foi pintado = 0."""
    pids, pw, _v = get_map(ob, key)
    ids = np.asarray(ids, dtype=np.int64)
    out = np.zeros(len(ids))
    if len(pids):
        k = np.clip(np.searchsorted(pids, ids), 0, len(pids) - 1)
        hit = pids[k] == ids
        out[hit] = pw[k[hit]]
    return out


def field_key(ob, f):
    from .engine import falloff as _fo
    r = runtime.peek(ob)
    if r is None or r.pipeline is None or not f.paint_key:
        return None
    c = r.pipeline.clones
    ids = np.asarray(getattr(c, "ids", np.arange(len(c))))
    _i, _w, v = get_map(ob, f.paint_key)
    key = ("paint", ob.session_uid, f.paint_key, v, id(c), len(ids))
    if key not in _fo.FIELD_DATA:
        if len(_fo.FIELD_DATA) > 32:
            for k in list(_fo.FIELD_DATA)[:-16]:
                del _fo.FIELD_DATA[k]
        _fo.FIELD_DATA[key] = weights_for(ob, f.paint_key, ids)
    return key


def _falloff(ob, ei, fi):
    s = ob.nakan_mograph
    if 0 <= ei < len(s.effectors) and 0 <= fi < len(s.effectors[ei].falloffs):
        f = s.effectors[ei].falloffs[fi]
        if f.shape == "PAINT":
            if not f.paint_key:
                f.paint_key = new_key()
            return f
    return None


def _clone_ids(ob):
    r = runtime.rt(ob)
    if r.pipeline is None:
        runtime.evaluate(ob)
    c = r.pipeline.clones
    return np.asarray(getattr(c, "ids", np.arange(len(c))))


def _refresh(ob):
    runtime.mark_dirty(ob)
    try:
        runtime.write_live(ob)
    except Exception as e:                      # o timer tenta de novo
        print("Nakan MoGraph Live: paint refresh", e)
    for a in bpy.context.screen.areas if bpy.context.screen else []:
        if a.type == "VIEW_3D":
            a.tag_redraw()


# ------------------------------------------------------------------ pincel
_draw = {"handle": None, "op": None}


def _draw_px():
    op = _draw["op"]
    if op is None:
        return
    try:                                      # só na viewport onde está pintando
        if bpy.context.region is None or bpy.context.region.as_pointer() != op.region.as_pointer():
            return
    except Exception:
        return
    import gpu
    from gpu_extras.batch import batch_for_shader
    import math
    x, y = op.mouse
    r = op.radius
    pts = [(x + r * math.cos(t * math.tau / 48), y + r * math.sin(t * math.tau / 48)) for t in range(49)]
    sh = gpu.shader.from_builtin("UNIFORM_COLOR")
    col = (0.25, 0.55, 1.0, 0.9) if op.subtract else (1.0, 0.85, 0.2, 0.9)
    gpu.state.blend_set("ALPHA")
    gpu.state.line_width_set(2.0)
    sh.uniform_float("color", col)
    batch_for_shader(sh, "LINE_STRIP", {"pos": pts}).draw(sh)
    # anel interno = força
    ri = r * max(min(op.strength, 1.0), 0.05)
    pts = [(x + ri * math.cos(t * math.tau / 32), y + ri * math.sin(t * math.tau / 32)) for t in range(33)]
    sh.uniform_float("color", (col[0], col[1], col[2], 0.4))
    batch_for_shader(sh, "LINE_STRIP", {"pos": pts}).draw(sh)
    gpu.state.line_width_set(1.0)
    gpu.state.blend_set("NONE")


_PASS = {"MIDDLEMOUSE", "WHEELUPMOUSE", "WHEELDOWNMOUSE", "TRACKPADPAN", "TRACKPADZOOM", "MOUSEROTATE",
         "MOUSESMARTZOOM", "NDOF_MOTION", "NUMPAD_0", "NUMPAD_1", "NUMPAD_2", "NUMPAD_3", "NUMPAD_4", "NUMPAD_5",
         "NUMPAD_6", "NUMPAD_7", "NUMPAD_8", "NUMPAD_9", "NUMPAD_PERIOD", "SPACE", "LEFT_ARROW", "RIGHT_ARROW",
         "UP_ARROW", "DOWN_ARROW"}


def locate(screen, mx, my):
    """(área, região WINDOW, region_3d) da 3D View sob o mouse (coordenadas da janela), ou None se o
    mouse está fora de uma 3D View ou em cima da UI dela (sidebar, toolbar, cabeçalhos)."""
    if screen is None:
        return None
    for area in screen.areas:
        if area.type != "VIEW_3D":
            continue
        if not (area.x <= mx < area.x + area.width and area.y <= my < area.y + area.height):
            continue
        win = None
        for rg in area.regions:
            inside = rg.x <= mx < rg.x + rg.width and rg.y <= my < rg.y + rg.height
            if not inside or rg.width <= 1 or rg.height <= 1:
                continue
            if rg.type == "WINDOW":
                win = rg
            else:
                return None                     # sidebar/toolbar/cabeçalho por cima da viewport
        if win is None:
            return None
        return area, win, area.spaces.active.region_3d
    return None


class NMG_OT_paint_weights(bpy.types.Operator):
    bl_idname = "nakan_mograph.paint_weights"
    bl_label = "Paint Weight"
    bl_description = ("Paint the weight of this falloff on the clones in the viewport. LMB paints, Ctrl+LMB erases, "
                      "[ ] brush size, Shift+[ ] strength, Esc/Enter/RMB finishes")
    bl_options = {"REGISTER", "UNDO"}
    effector: IntProperty(default=-1, options={"HIDDEN"})
    falloff: IntProperty(default=-1, options={"HIDDEN"})
    radius: FloatProperty(default=60.0, options={"HIDDEN"})
    strength: FloatProperty(default=0.5, options={"HIDDEN"})

    @classmethod
    def poll(cls, context):
        ob = context.object
        return ob is not None and ob.nakan_mograph.is_output

    def invoke(self, context, event):
        ob = context.object
        area = context.area
        if area is None or area.type != "VIEW_3D":
            # chamado de outro editor: usa a maior 3D View da janela
            areas = [a for a in context.screen.areas if a.type == "VIEW_3D"] if context.screen else []
            if not areas:
                self.report({"ERROR"}, "Open a 3D Viewport to paint")
                return {"CANCELLED"}
            area = max(areas, key=lambda a: a.width * a.height)
        self.region = next((rg for rg in area.regions if rg.type == "WINDOW"), None)
        self.rv3d = area.spaces.active.region_3d
        self.area = area
        if _falloff(ob, self.effector, self.falloff) is None:
            self.report({"ERROR"}, "Pick a Paint falloff of an effector")
            return {"CANCELLED"}
        s = ob.nakan_mograph
        s.effector_index = self.effector
        s.show_weights = True                       # mostra o peso nos clones enquanto pinta
        self.ob_name = ob.name
        self.mouse = (event.mouse_x - self.region.x, event.mouse_y - self.region.y)
        self.painting = False
        self.subtract = False
        _draw["op"] = self
        if _draw["handle"] is None:
            _draw["handle"] = bpy.types.SpaceView3D.draw_handler_add(_draw_px, (), "WINDOW", "POST_PIXEL")
        context.window_manager.modal_handler_add(self)
        self._header(context)
        area.tag_redraw()
        return {"RUNNING_MODAL"}

    def _header(self, context):
        try:
            self.area.header_text_set(f"Paint Weight  ·  LMB paint · Ctrl erase · [ ] size {self.radius:.0f}px · "
                                      f"Shift+[ ] strength {self.strength:.2f} · Enter/Esc finish")
        except Exception:
            pass

    def _finish(self, context):
        _draw["op"] = None
        if _draw["handle"] is not None:
            bpy.types.SpaceView3D.draw_handler_remove(_draw["handle"], "WINDOW")
            _draw["handle"] = None
        try:
            self.area.header_text_set(None)
            self.area.tag_redraw()
        except Exception:
            pass

    def _dab(self, context):
        ob = bpy.data.objects.get(self.ob_name)
        f = _falloff(ob, self.effector, self.falloff) if ob is not None else None
        r = runtime.peek(ob) if ob is not None else None
        if f is None or r is None or r.last_pos is None:
            return
        ids = _clone_ids(ob)
        P = np.asarray(r.last_pos, dtype=np.float64)
        if len(P) != len(ids):
            return
        M = np.array(self.rv3d.perspective_matrix) @ np.array(ob.matrix_world)
        h = np.c_[P, np.ones(len(P))] @ M.T
        front = h[:, 3] > 1e-6
        ndc = h[:, :2] / np.where(front, h[:, 3], 1.0)[:, None]
        sx = (ndc[:, 0] * 0.5 + 0.5) * self.region.width
        sy = (ndc[:, 1] * 0.5 + 0.5) * self.region.height
        d = np.hypot(sx - self.mouse[0], sy - self.mouse[1]) / max(self.radius, 1.0)
        hit = front & (d < 1.0)
        if not hit.any():
            return
        fall = (1.0 - d[hit] ** 2) ** 2 * self.strength * 0.35
        cur = weights_for(ob, f.paint_key, ids[hit])
        new = cur - fall if self.subtract else cur + fall
        set_map(ob, f.paint_key, ids[hit], new)
        _refresh(ob)

    def modal(self, context, event):
        ob = bpy.data.objects.get(self.ob_name)
        if ob is None:
            self._finish(context)
            return {"CANCELLED"}
        if event.type in {"ESC", "RIGHTMOUSE", "RET", "NUMPAD_ENTER"} and event.value == "PRESS":
            self._finish(context)
            return {"FINISHED"}
        if event.type in _PASS and not (event.type.startswith("WHEEL") and event.ctrl):
            return {"PASS_THROUGH"}
        # o pincel segue a 3D View sob o mouse (com duas viewports, pinta na certa); em cima da
        # sidebar/cabeçalho os cliques vão para a UI
        loc = locate(context.screen, event.mouse_x, event.mouse_y)
        if loc is None:
            if event.type == "LEFTMOUSE" and event.value == "RELEASE":
                self.painting = False
            if event.type in {"LEFTMOUSE", "MOUSEMOVE"}:
                return {"PASS_THROUGH"}
        elif loc[1] != self.region:
            if self.area is not None and loc[0] != self.area:
                try:
                    self.area.header_text_set(None); self.area.tag_redraw()
                except Exception:
                    pass
            self.area, self.region, self.rv3d = loc
            self._header(context)
        if event.type == "MOUSEMOVE":
            self.mouse = (event.mouse_x - self.region.x, event.mouse_y - self.region.y)
            self.subtract = event.ctrl
            if self.painting:
                self._dab(context)
            self.area.tag_redraw()
            return {"RUNNING_MODAL"}
        if event.type == "LEFTMOUSE":
            if event.value == "PRESS":
                self.painting = True
                self.subtract = event.ctrl
                self._dab(context)
            elif event.value == "RELEASE":
                self.painting = False
            return {"RUNNING_MODAL"}
        if event.type in {"LEFT_BRACKET", "RIGHT_BRACKET"} and event.value == "PRESS":
            up = event.type == "RIGHT_BRACKET"
            if event.shift:
                self.strength = float(np.clip(self.strength + (0.05 if up else -0.05), 0.05, 1.0))
            else:
                self.radius = float(np.clip(self.radius * (1.15 if up else 1 / 1.15), 4.0, 2000.0))
            self._header(context)
            self.area.tag_redraw()
            return {"RUNNING_MODAL"}
        if event.type in {"LEFT_CTRL", "RIGHT_CTRL"}:
            self.subtract = event.value == "PRESS"
            self.area.tag_redraw()
        return {"RUNNING_MODAL"}


class NMG_OT_paint_fill(bpy.types.Operator):
    bl_idname = "nakan_mograph.paint_fill"
    bl_label = "Fill Paint"
    bl_description = "Sets the painted weight of every clone: Fill = 1, Clear = 0, Invert = 1 − weight"
    bl_options = {"REGISTER", "UNDO"}
    effector: IntProperty(default=-1, options={"HIDDEN"})
    falloff: IntProperty(default=-1, options={"HIDDEN"})
    mode: StringProperty(default="FILL", options={"HIDDEN"})

    def execute(self, context):
        ob = context.object
        f = _falloff(ob, self.effector, self.falloff) if ob is not None else None
        if f is None:
            return {"CANCELLED"}
        ids = _clone_ids(ob)
        if self.mode == "CLEAR":
            d = _store(ob)
            d[f.paint_key] = {"ids": [], "w": [], "v": get_map(ob, f.paint_key)[2] + 1}
            _cache.pop((ob.session_uid, f.paint_key), None)
        elif self.mode == "INVERT":
            set_map(ob, f.paint_key, ids, 1.0 - weights_for(ob, f.paint_key, ids))
        else:
            set_map(ob, f.paint_key, ids, np.ones(len(ids)))
        _refresh(ob)
        return {"FINISHED"}


classes = (NMG_OT_paint_weights, NMG_OT_paint_fill)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    if _draw["handle"] is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_draw["handle"], "WINDOW")
        _draw["handle"] = None
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
