"""Alt+S on a motion path: scale the easing (point radius) of the selected points.

Works like Blender's Alt+S (move the mouse away from / toward the points), but it is the
add-on's own tool so the proportional influence can follow the path and its colours can
update live while you scroll. Only on motion paths in Edit Mode; anywhere else Alt+S is
Blender's own."""
import bpy
import numpy as np
from bpy_extras.view3d_utils import location_3d_to_region_2d

from . import path
from .retime import _selected_and_dist
from . import core


_log = []      # last invocations, for troubleshooting from outside


def _note(**kw):
    import time
    kw["t"] = time.strftime("%H:%M:%S")
    _log.append(kw)
    del _log[:-20]


class NKPATH_OT_ease(bpy.types.Operator):
    bl_idname = "nkpath.ease"
    bl_label = "Scale Easing"
    bl_description = ("Ease: the frames stick to the selected points (bigger = closer). With proportional editing "
                      "the neighbour points also slide along the path toward them, by their influence, keeping the "
                      "drawing. Every point keeps its frame. Ctrl: steps of 0.1, Shift: precise, type a number")
    bl_options = {"REGISTER", "UNDO", "GRAB_CURSOR", "BLOCKING"}

    factor: bpy.props.FloatProperty(name="Scale", default=1.0, min=0.0)

    @classmethod
    def poll(cls, context):
        ob = context.active_object
        return (ob is not None and ob.type == "CURVE" and ob.nkpath.is_path and context.mode == "EDIT_CURVE"
                and len(ob.data.splines) and ob.data.splines[0].type == "BEZIER")

    def _weights(self, context):
        ts = context.scene.tool_settings
        sel, d = _selected_and_dist(self.cob, self.cob.nkpath.along_path)
        if ts.use_proportional_edit:
            w = core.falloff_weight(d, ts.proportional_size, ts.proportional_edit_falloff)
            w[sel] = 1.0
        else:
            w = sel.astype(float)
        return w

    def _apply(self, context):
        f = max(float(self.factor), 0.0)
        w = self.w
        sel = w >= 0.999
        # the selected points: radius = how hard the frames stick to them
        # (0/negative means natural = 1; below MIN_EASE nothing changes on screen)
        base = np.where(self.r0 <= 0.0, 1.0, np.maximum(self.r0, core.MIN_EASE))
        r = np.where(sel, np.clip(base * f, core.MIN_EASE, 100.0), self.r0)
        # proportional: the neighbour points slide along the path toward the selected ones,
        # by their influence; the curve keeps its drawing and every point keeps its frame
        P, HL, HR = self.P0, self.HL0, self.HR0
        n = len(w)
        slide = (w > 1e-4) & ~sel
        slide[0] = slide[-1] = False
        if slide.any() and abs(f - 1.0) > 1e-6 and sel.any():
            S0 = self.shape.S
            Sn = S0.copy()
            cs = S0[sel]
            for i in np.nonzero(slide)[0]:
                c = cs[np.argmin(np.abs(cs - S0[i]))]
                g = 1.0 / (1.0 + w[i] * (f - 1.0)) if f >= 1.0 else 1.0 + w[i] * (1.0 / max(f, 1e-3) - 1.0)
                Sn[i] = c + (S0[i] - c) * g
            eps = self.shape.total * 1e-4
            Sn[0], Sn[-1] = S0[0], S0[-1]
            for i in range(1, n):
                Sn[i] = max(Sn[i], Sn[i - 1] + eps)
            Sn[-1] = S0[-1]
            for i in range(n - 2, -1, -1):
                Sn[i] = min(Sn[i], Sn[i + 1] - eps)
            moved = np.abs(Sn - S0) > eps * 0.5
            if moved.any():
                P, HL, HR = core.slide_points(self.shape, Sn, self.HL0, self.HR0, moved)
        bp = self.sp.bezier_points
        bp.foreach_set("handle_left_type", np.full(n, self.FREE, np.int32))
        bp.foreach_set("handle_right_type", np.full(n, self.FREE, np.int32))
        bp.foreach_set("co", np.asarray(P, float).ravel())
        bp.foreach_set("handle_left", np.asarray(HL, float).ravel())
        bp.foreach_set("handle_right", np.asarray(HR, float).ravel())
        bp.foreach_set("handle_left_type", self.lt0)
        bp.foreach_set("handle_right_type", self.rt0)
        bp.foreach_set("radius", r)
        self.cob.data.update_tag()
        path.sync(self.cob)
        for a in context.screen.areas:
            if a.type in {"VIEW_3D", "DOPESHEET_EDITOR", "GRAPH_EDITOR", "TIMELINE"}:
                a.tag_redraw()

    def _capture(self):
        bp = self.sp.bezier_points
        n = len(bp)
        get = lambda key: (lambda a: (bp.foreach_get(key, a), a.reshape(-1, 3))[1])(np.empty(n * 3))
        self.P0, self.HL0, self.HR0 = get("co"), get("handle_left"), get("handle_right")
        self.r0 = np.empty(n); bp.foreach_get("radius", self.r0)
        self.lt0 = np.empty(n, np.int32); bp.foreach_get("handle_left_type", self.lt0)
        self.rt0 = np.empty(n, np.int32); bp.foreach_get("handle_right_type", self.rt0)
        self.FREE = bp[0].bl_rna.properties["handle_left_type"].enum_items["FREE"].value
        self.shape = core.Shape(self.P0, self.HL0, self.HR0)

    def _restore(self):
        bp = self.sp.bezier_points
        n = len(self.r0)
        bp.foreach_set("handle_left_type", np.full(n, self.FREE, np.int32))
        bp.foreach_set("handle_right_type", np.full(n, self.FREE, np.int32))
        bp.foreach_set("co", self.P0.ravel())
        bp.foreach_set("handle_left", self.HL0.ravel())
        bp.foreach_set("handle_right", self.HR0.ravel())
        bp.foreach_set("handle_left_type", self.lt0)
        bp.foreach_set("handle_right_type", self.rt0)
        bp.foreach_set("radius", self.r0)
        self.cob.data.update_tag()
        path.sync(self.cob)

    def _header(self, context):
        ts = context.scene.tool_settings
        typed = f"  [{self.typed}]" if self.typed else ""
        prop = (f"   Proportional: {ts.proportional_size:.2f}" + (" along the path" if self.cob.nkpath.along_path else "")
                if ts.use_proportional_edit else "")
        context.area.header_text_set(f"Ease ×{self.factor:.3f}{typed}{prop}"
                                     "   Ctrl: steps · Shift: precise · Wheel: size · Esc: cancel")

    def _mouse_factor(self, event):
        d = np.hypot(event.mouse_region_x - self.c[0], event.mouse_region_y - self.c[1])
        f = d / self.d0
        if event.shift:
            f = 1.0 + (f - 1.0) * 0.1
        if event.ctrl:
            f = round(f * 10.0) / 10.0
        return f

    def invoke(self, context, event):
        self.cob = context.active_object
        try:
            self.cob.update_from_editmode()     # read the selection as it is right now
        except Exception:
            pass
        self.sp = self.cob.data.splines[0]
        bp = self.sp.bezier_points
        n = len(bp)
        self._capture()
        sel = np.zeros(n, bool); bp.foreach_get("select_control_point", sel)
        _note(event="invoke", selected=[int(i) for i in np.nonzero(sel)[0]], radius=[round(float(x), 3) for x in self.r0[sel]])
        if not sel.any():
            # nothing selected as control point (e.g. only handles): let Blender's own Alt+S run
            return {"PASS_THROUGH"}
        path.ensure_frames(self.cob)
        co = np.empty(n * 3); bp.foreach_get("co", co); co = co.reshape(-1, 3)
        M = np.array(self.cob.matrix_world)
        center = (co[sel] @ M[:3, :3].T + M[:3, 3]).mean(0)
        xy = location_3d_to_region_2d(context.region, context.region_data, center)
        self.c = (xy.x, xy.y) if xy is not None else (context.region.width / 2, context.region.height / 2)
        self.d0 = max(np.hypot(event.mouse_region_x - self.c[0], event.mouse_region_y - self.c[1]), 10.0)
        self.w = self._weights(context)
        self.typed = ""
        self.factor = 1.0
        context.window_manager.modal_handler_add(self)
        self._header(context)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        ts = context.scene.tool_settings
        if event.type == "MOUSEMOVE" and not self.typed:
            self.factor = self._mouse_factor(event)
            self._apply(context); self._header(context)
        elif event.type in {"WHEELUPMOUSE", "PAGE_UP"} and ts.use_proportional_edit:
            ts.proportional_size /= 1.1
            self.w = self._weights(context); self._apply(context); self._header(context)
        elif event.type in {"WHEELDOWNMOUSE", "PAGE_DOWN"} and ts.use_proportional_edit:
            ts.proportional_size *= 1.1
            self.w = self._weights(context); self._apply(context); self._header(context)
        elif event.type == "O" and event.value == "PRESS":
            ts.use_proportional_edit = not ts.use_proportional_edit
            self.w = self._weights(context); self._apply(context); self._header(context)
        elif event.value == "PRESS" and event.unicode and event.unicode in "0123456789.":
            self.typed += event.unicode
            try:
                self.factor = float(self.typed)
            except ValueError:
                pass
            self._apply(context); self._header(context)
        elif event.type == "BACK_SPACE" and event.value == "PRESS" and self.typed:
            self.typed = self.typed[:-1]
            try:
                self.factor = float(self.typed) if self.typed not in {"", "."} else 1.0
            except ValueError:
                pass
            self._apply(context); self._header(context)
        elif event.type in {"LEFTMOUSE", "RET", "NUMPAD_ENTER"} and event.value == "PRESS":
            context.area.header_text_set(None)
            _note(event="confirm", factor=round(float(self.factor), 3))
            return {"FINISHED"}
        elif event.type in {"RIGHTMOUSE", "ESC"} and event.value == "PRESS":
            _note(event="cancel", key=event.type)
            self._restore()
            context.area.header_text_set(None)
            for a in context.screen.areas:
                a.tag_redraw()
            return {"CANCELLED"}
        return {"RUNNING_MODAL"}

    def execute(self, context):
        """Redo panel / direct call with a factor."""
        self.cob = context.active_object
        self.sp = self.cob.data.splines[0]
        self._capture()
        path.ensure_frames(self.cob)
        self.w = self._weights(context)
        self._apply(context)
        return {"FINISHED"}


_keymaps = []


def register():
    bpy.utils.register_class(NKPATH_OT_ease)
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc is not None:
        km = kc.keymaps.new(name="Curve", space_type="EMPTY")
        kmi = km.keymap_items.new("nkpath.ease", "S", "PRESS", alt=True)
        _keymaps.append((km, kmi))


def unregister():
    for km, kmi in _keymaps:
        try:
            km.keymap_items.remove(kmi)
        except Exception:
            pass
    _keymaps.clear()
    bpy.utils.unregister_class(NKPATH_OT_ease)
