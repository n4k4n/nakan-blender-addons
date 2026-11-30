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
    bl_description = ("Scale the radius (easing) of the selected points: bigger = slower around them. The points "
                      "keep their frames. Ctrl: steps of 0.1, Shift: precise, type a number, O / mouse wheel: proportional")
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
        # radius 0/negative means "natural" (1); below MIN_EASE nothing changes on screen,
        # so scaling starts from there and never sinks into a range where Alt+S looks dead
        base = np.where(self.r0 <= 0.0, 1.0, np.maximum(self.r0, core.MIN_EASE))
        r = np.maximum(base * (1.0 + self.w * (f - 1.0)), core.MIN_EASE)
        r = np.where(self.w > 0, r, self.r0)
        self.sp.bezier_points.foreach_set("radius", r)
        self.cob.data.update_tag()
        path.sync(self.cob)
        for a in context.screen.areas:
            if a.type in {"VIEW_3D", "DOPESHEET_EDITOR", "GRAPH_EDITOR", "TIMELINE"}:
                a.tag_redraw()

    def _header(self, context):
        ts = context.scene.tool_settings
        typed = f"  [{self.typed}]" if self.typed else ""
        prop = (f"   Proportional: {ts.proportional_size:.2f}" + (" along the path" if self.cob.nkpath.along_path else "")
                if ts.use_proportional_edit else "")
        context.area.header_text_set(f"Easing (radius) ×{self.factor:.3f}{typed}{prop}"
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
        self.r0 = np.empty(n); bp.foreach_get("radius", self.r0)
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
            self.sp.bezier_points.foreach_set("radius", self.r0)
            self.cob.data.update_tag()
            path.sync(self.cob)
            context.area.header_text_set(None)
            for a in context.screen.areas:
                a.tag_redraw()
            return {"CANCELLED"}
        return {"RUNNING_MODAL"}

    def execute(self, context):
        """Redo panel / direct call with a factor."""
        self.cob = context.active_object
        self.sp = self.cob.data.splines[0]
        n = len(self.sp.bezier_points)
        self.r0 = np.empty(n); self.sp.bezier_points.foreach_get("radius", self.r0)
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
