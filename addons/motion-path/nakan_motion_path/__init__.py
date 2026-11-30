"""Nakan Motion Path — an editable motion path as a real curve.

Make a rough position animation, click Create Motion Path, and get a smooth Bezier
curve through your poses. Edit its points and handles in Edit Mode and the animation
follows. Alt+S (point radius) controls easing: a bigger radius makes the object
slow down near that point, the rest speeds up, and the total duration stays the same.
Targets with a parent get a trace-only curve (spline from movement).
"""
import bpy
import numpy as np
from bpy.props import (BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty,
                       StringProperty)

from . import anim, core, path, overlay, retime


def _resync(self, context):
    ob = self.id_data
    if isinstance(ob, bpy.types.Object) and self.is_path and self.linked and self.live:
        path.sync(ob)


def _frames_changed(self, context):
    if self.frame_end <= self.frame_start:
        return
    _resync(self, context)


class NKPATH_Settings(bpy.types.PropertyGroup):
    is_path: BoolProperty(default=False)
    target: PointerProperty(type=bpy.types.Object, name="Target")
    bone: StringProperty(name="Bone")
    frame_start: IntProperty(name="Start", default=1, update=_frames_changed,
                             description="Frame where the motion starts at the first point")
    frame_end: IntProperty(name="End", default=100, update=_frames_changed,
                           description="Frame where the motion reaches the last point")
    linked: BoolProperty(name="Linked", default=False,
                         description="The curve drives the target's location animation")
    live: BoolProperty(name="Live", default=True, update=_resync,
                       description="Rewrite the animation while you edit the curve")
    show_frames: BoolProperty(name="Show Frames", default=True,
                              description="Draw a dot per frame along the curve and the frame at each point")
    rough_action: PointerProperty(type=bpy.types.Action, name="Rough Animation")
    retime_mode: EnumProperty(name="Time Shift", update=_resync, items=[
        ("RIPPLE", "Ripple", "Ctrl+T: the points after the one you drag move by the same amount"),
        ("LOCAL", "Local", "Ctrl+T moves only the selected points (and the proportional falloff); neighbors are pushed only when bumped"),
    ])
    frames_per_degree: FloatProperty(name="Frames per Degree", default=1.0, min=0.01, soft_max=10.0, update=_resync,
                                     description="Ctrl+T: how many frames one degree of tilt shifts a point")
    written_start: IntProperty(default=0)
    written_end: IntProperty(default=0)
    key_times: StringProperty(default="", description="Frames of the original poses (one per point)")


# ------------------------------------------------------------------ operators
class NKPATH_OT_create(bpy.types.Operator):
    bl_idname = "nkpath.create"
    bl_label = "Create Motion Path"
    bl_description = ("Create a smooth curve from the movement of the active object or pose bone. "
                      "Without a parent, the curve then drives the animation")
    bl_options = {"REGISTER", "UNDO"}

    frame_range: EnumProperty(name="Range", items=[
        ("KEYS", "Keyframes", "From the first to the last location key"),
        ("SCENE", "Scene", "Scene start to end"),
        ("PREVIEW", "Preview", "Preview range (or scene range when it is off)"),
    ], default="KEYS")
    control: EnumProperty(name="Points", items=[
        ("KEYS", "Keyframes", "One curve point per location keyframe (your rough poses)"),
        ("AUTO", "Automatic", "Points placed where the movement bends (for motion from parents)"),
    ], default="KEYS")
    detail: FloatProperty(name="Detail", default=1.0, min=0.05, soft_max=10.0,
                          description="Automatic points: smaller = more points, closer to the movement")
    smooth: FloatProperty(name="Smoothness", default=1.0, min=0.0, soft_max=2.0,
                          description="Handle length: 0 = straight lines between poses, 1 = smooth")

    @classmethod
    def poll(cls, context):
        ob, bone = anim.target_from_context(context)
        return ob is not None and not ob.nkpath.is_path

    def invoke(self, context, event):
        return self.execute(context)

    def execute(self, context):
        ob, bone = anim.target_from_context(context)
        sc = context.scene
        if self.frame_range == "KEYS":
            rng = anim.action_frame_range(ob, bone)
            if rng is None or rng[1] <= rng[0]:
                rng = (sc.frame_start, sc.frame_end)
        elif self.frame_range == "PREVIEW" and sc.use_preview_range:
            rng = (sc.frame_preview_start, sc.frame_preview_end)
        else:
            rng = (sc.frame_start, sc.frame_end)
        mode = context.mode
        if mode == "POSE":
            bpy.ops.object.mode_set(mode="OBJECT")
        try:
            cob, linked, n = path.create(context, ob, bone, rng[0], rng[1], self.control, self.detail, self.smooth)
        finally:
            if mode == "POSE":
                context.view_layer.objects.active = ob
                bpy.ops.object.mode_set(mode="POSE")
        if cob is None:
            self.report({"WARNING"}, "The target does not move and has a parent: nothing to trace or drive.")
            return {"CANCELLED"}
        if linked:
            self.report({"INFO"}, f"Motion path with {n} points. Edit the curve to change the animation.")
        else:
            self.report({"INFO"}, f"Trace with {n} points (the target has a parent, so it is not linked).")
        return {"FINISHED"}


def _active_path(context):
    ob = context.active_object
    if ob is not None and ob.type == "CURVE" and ob.nkpath.is_path:
        return ob
    return None


class NKPATH_OT_update(bpy.types.Operator):
    bl_idname = "nkpath.update"
    bl_label = "Update Animation"
    bl_description = "Rewrite the target's animation from the curve now"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        c = _active_path(context)
        return c is not None and path.can_drive(c)

    def execute(self, context):
        path.sync(_active_path(context))
        return {"FINISHED"}


class NKPATH_OT_even_speed(bpy.types.Operator):
    bl_idname = "nkpath.even_speed"
    bl_label = "Even Speed"
    bl_description = "Set every point radius to 1: constant speed along the whole path"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _active_path(context) is not None

    def execute(self, context):
        c = _active_path(context)
        sp = c.data.splines[0]
        sp.bezier_points.foreach_set("radius", np.ones(len(sp.bezier_points)))
        sp.bezier_points.foreach_set("tilt", np.zeros(len(sp.bezier_points)))
        c.data.update_tag()
        path.sync(c)
        return {"FINISHED"}


class NKPATH_OT_match_timing(bpy.types.Operator):
    bl_idname = "nkpath.match_timing"
    bl_label = "Match Original Timing"
    bl_description = ("Set the radii so the target passes each point on the frame of the original pose "
                      "(only while the point count is the same as when the path was created)")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        c = _active_path(context)
        if c is None or not c.nkpath.key_times:
            return False
        return len(c.nkpath.key_times.split(",")) == len(c.data.splines[0].bezier_points)

    def execute(self, context):
        c = _active_path(context)
        data = path.read_curve(c)
        P, HL, HR, _r = data
        kt = [float(x) for x in c.nkpath.key_times.split(",")]
        r = core.fit_radii(P, HL, HR, kt)
        c.data.splines[0].bezier_points.foreach_set("radius", r)
        c.data.splines[0].bezier_points.foreach_set("tilt", np.zeros(len(r)))
        c.nkpath.frame_start, c.nkpath.frame_end = int(kt[0]), int(kt[-1])
        c.data.update_tag()
        path.sync(c)
        return {"FINISHED"}


class NKPATH_OT_convert(bpy.types.Operator):
    bl_idname = "nkpath.convert"
    bl_label = "Make Motion Path"
    bl_description = ("Turn this curve into a motion path. If another object is selected too, it is linked "
                      "to the curve right away (for an armature, its active bone)")
    bl_options = {"REGISTER", "UNDO"}

    frame_range: EnumProperty(name="Frames", items=[
        ("SCENE", "Scene Range", "Use the scene start and end"),
        ("PREVIEW", "Preview Range", "Use the preview range"),
    ])

    @classmethod
    def poll(cls, context):
        ob = context.active_object
        return ob is not None and ob.type == "CURVE" and not ob.nkpath.is_path and len(ob.data.splines) > 0

    def execute(self, context):
        cob = context.active_object
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        sc = context.scene
        if self.frame_range == "PREVIEW" and sc.use_preview_range:
            rng = (sc.frame_preview_start, sc.frame_preview_end)
        else:
            rng = (sc.frame_start, sc.frame_end)
        notes = path.adopt_curve(cob)
        if notes is None:
            self.report({"WARNING"}, "The curve needs at least 2 points.")
            return {"CANCELLED"}
        s = cob.nkpath
        s.frame_start, s.frame_end = int(rng[0]), int(rng[1])
        res = path.evaluate(cob)
        s.key_times = ",".join(f"{t:.3f}" for t in res[2])
        others = [o for o in context.selected_objects if o != cob]
        msg = "Motion path ready. Pick a Target and press Link to Target."
        if len(others) == 1:
            ob = others[0]
            bone = ""
            if ob.type == "ARMATURE" and ob.data.bones.active is not None:
                bone = ob.data.bones.active.name
            s.target, s.bone = ob, bone
            if anim.has_parent(ob, bone):
                msg = f"{anim.label(ob, bone)} has a parent: clear it, then press Link to Target."
            else:
                s.rough_action = anim.backup_action(ob)
                s.linked = True
                path.sync(cob)
                msg = f"{anim.label(ob, bone)} now follows the curve."
        self.report({"INFO"}, " ".join([msg] + notes))
        return {"FINISHED"}


class NKPATH_OT_reset_shifts(bpy.types.Operator):
    bl_idname = "nkpath.reset_shifts"
    bl_label = "Reset Time Shifts"
    bl_description = "Clear every Ctrl+T time shift (tilt back to 0)"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _active_path(context) is not None

    def execute(self, context):
        c = _active_path(context)
        sp = c.data.splines[0]
        sp.bezier_points.foreach_set("tilt", np.zeros(len(sp.bezier_points)))
        c.data.update_tag()
        path.sync(c)
        return {"FINISHED"}


class NKPATH_OT_restore(bpy.types.Operator):
    bl_idname = "nkpath.restore"
    bl_label = "Restore Rough Animation"
    bl_description = "Put back the original location keys and unlink the curve (it stays as a trace)"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        c = _active_path(context)
        return c is not None and c.nkpath.linked and c.nkpath.rough_action is not None

    def execute(self, context):
        c = _active_path(context)
        s = c.nkpath
        ok = anim.restore_location(s.target, s.bone, s.rough_action)
        s.linked = False
        self.report({"INFO"} if ok else {"WARNING"},
                    "Rough animation restored." if ok else "Could not find the rough keys; the curve was unlinked.")
        return {"FINISHED"}


class NKPATH_OT_relink(bpy.types.Operator):
    bl_idname = "nkpath.relink"
    bl_label = "Link to Target"
    bl_description = "Let the curve drive the target's animation again"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        c = _active_path(context)
        if c is None or c.nkpath.linked or c.nkpath.target is None:
            return False
        return not anim.has_parent(c.nkpath.target, c.nkpath.bone)

    def execute(self, context):
        c = _active_path(context)
        s = c.nkpath
        if s.rough_action is None:
            s.rough_action = anim.backup_action(s.target)
        s.linked = True
        path.sync(c)
        return {"FINISHED"}


class NKPATH_OT_select_target(bpy.types.Operator):
    bl_idname = "nkpath.select_target"
    bl_label = "Select Target"
    bl_description = "Select the object (or bone) this path belongs to"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        c = _active_path(context)
        return c is not None and c.nkpath.target is not None and context.mode == "OBJECT"

    def execute(self, context):
        c = _active_path(context)
        ob = c.nkpath.target
        for o in context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        if c.nkpath.bone and ob.type == "ARMATURE":
            bpy.ops.object.mode_set(mode="POSE")
            for b in ob.data.bones:
                b.select = b.name == c.nkpath.bone
            ob.data.bones.active = ob.data.bones.get(c.nkpath.bone)
        return {"FINISHED"}


# ------------------------------------------------------------------ panel
class NKPATH_PT_main(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Motion Path"
    bl_label = "Nakan Motion Path"

    def draw(self, context):
        layout = self.layout
        c = _active_path(context)
        if c is not None:
            self.draw_path(layout, context, c)
            return
        act = context.active_object
        if act is not None and act.type == "CURVE" and context.mode in {"OBJECT", "EDIT_CURVE"}:
            box = layout.box()
            box.label(text=f"Curve: {act.name}", icon="CURVE_BEZCURVE")
            box.label(text="Use it as a motion path. To link an object now,")
            box.label(text="select the object first, then this curve.")
            layout.operator("nkpath.convert", icon="CON_FOLLOWPATH")
            layout.separator()
            layout.label(text="Or make a path from this curve's own motion:")
        ob, bone = anim.target_from_context(context)
        if ob is None:
            layout.label(text="Select an object or a pose bone.", icon="INFO")
            return
        box = layout.box()
        box.label(text=anim.label(ob, bone), icon="BONE_DATA" if bone else "OBJECT_DATA")
        if anim.has_parent(ob, bone):
            box.label(text="Has a parent: the curve will be a trace", icon="TRACKER")
        elif anim.action_frame_range(ob, bone) is None:
            box.label(text="No animation: a starter curve will be made", icon="CURVE_BEZCURVE")
        else:
            box.label(text="No parent: the curve will drive it", icon="LINKED")
        op = layout.operator("nkpath.create", icon="CURVE_BEZCURVE")
        layout.label(text="Tip: block the poses with a few location keys first.", icon="INFO")

    def draw_path(self, layout, context, c):
        s = c.nkpath
        box = layout.box()
        tgt = anim.label(s.target, s.bone) if s.target else "(missing)"
        box.label(text=tgt, icon="BONE_DATA" if s.bone else "OBJECT_DATA")
        if s.linked and path.can_drive(c):
            box.label(text="Linked: editing the curve changes the animation", icon="LINKED")
        elif s.linked:
            box.label(text="Linked, but the target now has a parent", icon="ERROR")
        else:
            box.label(text="Trace only (not driving the animation)", icon="TRACKER")
            col = box.column(align=True)
            col.prop(s, "target", text="Target")
            if s.target and s.target.type == "ARMATURE":
                col.prop_search(s, "bone", s.target.pose, "bones", text="Bone")
            if s.target and anim.has_parent(s.target, s.bone):
                box.label(text="Clear its parent to link it to this curve", icon="INFO")
        row = layout.row(align=True)
        row.prop(s, "frame_start"); row.prop(s, "frame_end")
        if s.written_end > s.written_start:
            layout.label(text=f"Animation: frames {s.written_start}–{s.written_end}", icon="TIME")
        row = layout.row(align=True)
        row.prop(s, "live", toggle=True, icon="REC")
        row.prop(s, "show_frames", toggle=True, icon="DOT")
        row = layout.row(align=True)
        row.prop(s, "retime_mode", expand=True)
        layout.prop(s, "frames_per_degree")
        col = layout.column(align=True)
        col.operator("nkpath.update", icon="FILE_REFRESH")
        col.operator("nkpath.even_speed", icon="IPO_LINEAR")
        col.operator("nkpath.reset_shifts", icon="LOOP_FORWARDS")
        col.operator("nkpath.match_timing", icon="KEYFRAME")
        col = layout.column(align=True)
        if s.linked:
            col.operator("nkpath.restore", icon="LOOP_BACK")
        else:
            col.operator("nkpath.relink", icon="LINKED")
        col.operator("nkpath.select_target", icon="RESTRICT_SELECT_OFF")
        help_ = layout.column(align=True)
        help_.label(text="Tab: edit points and handles", icon="EDITMODE_HLT")
        help_.label(text="Alt+S on a point: bigger = slower there", icon="IPO_EASE_IN_OUT")
        help_.label(text="Ctrl+T on points: drag them earlier/later in time", icon="TIME")
        help_.label(text="O: proportional editing for both", icon="PROP_ON")


classes = (NKPATH_Settings, NKPATH_OT_create, NKPATH_OT_update, NKPATH_OT_even_speed, NKPATH_OT_match_timing,
           NKPATH_OT_convert, NKPATH_OT_reset_shifts, NKPATH_OT_restore, NKPATH_OT_relink, NKPATH_OT_select_target, NKPATH_PT_main)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Object.nkpath = PointerProperty(type=NKPATH_Settings)
    if path.on_depsgraph_update not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(path.on_depsgraph_update)
    retime.register()
    overlay.enable()


def unregister():
    overlay.disable()
    retime.unregister()
    if path.on_depsgraph_update in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(path.on_depsgraph_update)
    del bpy.types.Object.nkpath
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
