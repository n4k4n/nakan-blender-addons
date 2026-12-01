"""Ctrl+T on a motion path: drag points earlier or later on the timeline.

Uses the scene's proportional editing settings (O, falloff, radius with the mouse wheel).
The shift is stored in each point's tilt (1° = Frames per Degree frames)."""
import math
import bpy
import numpy as np

from . import core, path


def _selected_and_dist(cob, along_path=False):
    """Distance from each point to the nearest selected one. along_path: measured along the
    curve through the neighbours (like Blender's Connected Only), not straight through space."""
    sp = cob.data.splines[0]
    n = len(sp.bezier_points)
    sel = np.zeros(n, bool)
    sp.bezier_points.foreach_get("select_control_point", sel)
    co = np.empty(n * 3); sp.bezier_points.foreach_get("co", co); co = co.reshape(-1, 3)
    M = np.array(cob.matrix_world)
    co = co @ M[:3, :3].T + M[:3, 3]
    if not sel.any():
        return sel, np.full(n, np.inf)
    if along_path:
        # same as Blender's Connected Only on curves: summed point-to-point distance
        s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(co, axis=0), axis=1))]
        d = np.min(np.abs(s[:, None] - s[sel][None]), axis=1)
    else:
        d = np.min(np.linalg.norm(co[:, None] - co[sel][None], axis=2), axis=1)
    return sel, d


_running = None     # name of the path while Ctrl+T is active (the overlay shows its influence)


def _ahead_dist(cob, along_path=False):
    """Like _selected_and_dist, but only the points after a selected one (in the direction of
    the curve) are reached; the ones before get no influence."""
    sel, _d = _selected_and_dist(cob, along_path)
    n = len(sel)
    if not sel.any():
        return sel, np.full(n, np.inf)
    sp = cob.data.splines[0]
    co = np.empty(n * 3); sp.bezier_points.foreach_get("co", co); co = co.reshape(-1, 3)
    M = np.array(cob.matrix_world)
    co = co @ M[:3, :3].T + M[:3, 3]
    s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(co, axis=0), axis=1))]
    d = np.full(n, np.inf)
    last = None
    for i in range(n):
        if sel[i]:
            last = i
        if last is not None:
            d[i] = (s[i] - s[last]) if along_path else float(np.linalg.norm(co[i] - co[last]))
    return sel, d


def shift_weights(cob, ts):
    """Influence of Ctrl+T on each point (1 = moves fully)."""
    if cob.nkpath.retime_direction == "AHEAD":
        sel, d = _ahead_dist(cob, cob.nkpath.along_path)
    else:
        sel, d = _selected_and_dist(cob, cob.nkpath.along_path)
    if ts.use_proportional_edit:
        w = core.falloff_weight(d, ts.proportional_size, ts.proportional_edit_falloff)
        w[~np.isfinite(d)] = 0.0
        w[sel] = 1.0
    else:
        w = sel.astype(float)
    return w


class NKPATH_OT_retime(bpy.types.Operator):
    bl_idname = "nkpath.retime"
    bl_label = "Shift Points in Time"
    bl_description = ("Drag the selected points earlier or later on the timeline. Ctrl snaps to whole frames, "
                      "type a number for exact frames, O/mouse wheel for proportional editing")
    bl_options = {"REGISTER", "UNDO", "GRAB_CURSOR", "BLOCKING"}

    delta: bpy.props.FloatProperty(name="Frames", default=0.0)

    @classmethod
    def poll(cls, context):
        ob = context.active_object
        return (ob is not None and ob.type == "CURVE" and ob.nkpath.is_path and context.mode == "EDIT_CURVE"
                and len(ob.data.splines) and ob.data.splines[0].type == "BEZIER")

    def _weights(self, context):
        return shift_weights(self.cob, context.scene.tool_settings)

    def _apply(self, context):
        s = self.cob.nkpath
        shift = core.retime_shift(self.w, self.delta, s.retime_mode == "RIPPLE")
        fpd = max(float(s.frames_per_degree), 1e-6)
        tilt = self.t0 + np.radians(shift / fpd)
        self.sp.bezier_points.foreach_set("tilt", tilt)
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
        mode = "Ripple" if self.cob.nkpath.retime_mode == "RIPPLE" else "Local"
        mode += ", ahead only" if self.cob.nkpath.retime_direction == "AHEAD" else ", both directions"
        context.area.header_text_set(f"Time shift: {self.delta:+.1f} frames{typed}   ({mode}){prop}"
                                     "   Ctrl: whole frames · Esc: cancel")

    def invoke(self, context, event):
        self.cob = context.active_object
        try:
            self.cob.update_from_editmode()     # read the selection as it is right now
        except Exception:
            pass
        self.sp = self.cob.data.splines[0]
        n = len(self.sp.bezier_points)
        self.t0 = np.empty(n); self.sp.bezier_points.foreach_get("tilt", self.t0)
        sel = np.zeros(n, bool); self.sp.bezier_points.foreach_get("select_control_point", sel)
        if not sel.any():
            self.report({"WARNING"}, "Select the points to shift.")
            return {"CANCELLED"}
        self.w = self._weights(context)
        self.x0 = event.mouse_x
        self.typed = ""
        self.delta = 0.0
        # sensibilidade: cruzar a largura da área ≈ a duração do caminho
        s = self.cob.nkpath
        span = max(s.written_end - s.written_start, s.frame_end - s.frame_start, 10)
        self.px = span / max(context.area.width, 100)
        global _running
        _running = self.cob.name
        context.window_manager.modal_handler_add(self)
        self._header(context)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        ts = context.scene.tool_settings
        if event.type == "MOUSEMOVE" and not self.typed:
            d = (event.mouse_x - self.x0) * self.px * (0.1 if event.shift else 1.0)
            self.delta = float(round(d)) if event.ctrl else d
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
        elif event.value == "PRESS" and (event.unicode in "0123456789.-" and event.unicode):
            self.typed += event.unicode
            try:
                self.delta = float(self.typed)
            except ValueError:
                pass
            self._apply(context); self._header(context)
        elif event.type == "BACK_SPACE" and event.value == "PRESS" and self.typed:
            self.typed = self.typed[:-1]
            try:
                self.delta = float(self.typed) if self.typed not in {"", "-", "."} else 0.0
            except ValueError:
                pass
            self._apply(context); self._header(context)
        elif event.type in {"LEFTMOUSE", "RET", "NUMPAD_ENTER"} and event.value == "PRESS":
            context.area.header_text_set(None)
            self._end(context)
            return {"FINISHED"}
        elif event.type in {"RIGHTMOUSE", "ESC"} and event.value == "PRESS":
            self.sp.bezier_points.foreach_set("tilt", self.t0)
            self.cob.data.update_tag()
            path.sync(self.cob)
            context.area.header_text_set(None)
            self._end(context)
            return {"CANCELLED"}
        return {"RUNNING_MODAL"}

    def _end(self, context):
        global _running
        _running = None
        for a in context.screen.areas:
            a.tag_redraw()

    def execute(self, context):
        """Repetir / redo panel / chamada direta com delta."""
        self.cob = context.active_object
        self.sp = self.cob.data.splines[0]
        n = len(self.sp.bezier_points)
        self.t0 = np.empty(n); self.sp.bezier_points.foreach_get("tilt", self.t0)
        self.w = self._weights(context)
        self._apply(context)
        return {"FINISHED"}


_keymaps = []


def register():
    bpy.utils.register_class(NKPATH_OT_retime)
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc is not None:
        km = kc.keymaps.new(name="Curve", space_type="EMPTY")
        kmi = km.keymap_items.new("nkpath.retime", "T", "PRESS", ctrl=True)
        _keymaps.append((km, kmi))


def unregister():
    for km, kmi in _keymaps:
        try:
            km.keymap_items.remove(kmi)
        except Exception:
            pass
    _keymaps.clear()
    bpy.utils.unregister_class(NKPATH_OT_retime)
