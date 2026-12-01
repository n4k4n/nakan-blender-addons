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

from . import easing, anim, core, path, overlay, retime


def _resync(self, context):
    if path._busy:
        return
    ob = self.id_data
    if isinstance(ob, bpy.types.Object) and self.is_path and self.linked and self.live:
        path.sync(ob)


def _along_changed(self, context):
    ob = self.id_data
    if context.mode == "EDIT_CURVE" and context.active_object == ob:
        context.scene.tool_settings.use_proportional_connected = self.along_path


def _frames_changed(self, context):
    if self.frame_end <= self.frame_start or path._busy:
        return
    ob = self.id_data
    f = path.stored_frames(ob)
    if f is not None and len(f) >= 2 and f[-1] > f[0]:
        # stretch the points' frames into the new range, keeping their spacing
        new = self.frame_start + (f - f[0]) / (f[-1] - f[0]) * (self.frame_end - self.frame_start)
        path.set_frames(ob, new)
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
    live: BoolProperty(name="Live Update", default=True, update=_resync,
                       description="Rewrite the animation while you edit the curve. Turn off for very long paths and press Rewrite Keys Now")
    show_frames: BoolProperty(name="Show Frames", default=True,
                              description="Draw a dot per frame along the curve and the frame at each point")
    rough_action: PointerProperty(type=bpy.types.Action, name="Rough Animation")
    retime_mode: EnumProperty(name="Time Shift", default="LOCAL", update=_resync, items=[
        ("RIPPLE", "Ripple", "The points after the ones you shift move by the same amount"),
        ("LOCAL", "Local", "Only the selected points move (and their proportional falloff). Neighbors move only when bumped"),
    ])
    frames_per_degree: FloatProperty(name="Frames per 1°", default=1.0, min=0.01, soft_max=10.0, update=_resync,
                                     description="Ctrl+T: how many frames one degree of tilt shifts a point")
    space: EnumProperty(name="Space", default="WORLD", items=[
        ("WORLD", "World", "The curve is in world space"),
        ("PARENT", "Parent", "The curve hangs from the target's parent and moves with it"),
    ])
    bake_tolerance: FloatProperty(name="Tolerance", default=0.002, min=0.00001, soft_max=0.1, precision=4,
                                  subtype="DISTANCE",
                                  description="How far the baked animation may drift from the path. Bigger = fewer keys")
    bake_merge: IntProperty(name="Merge Frames", default=4, min=0, soft_max=24,
                            description=("Keys of X, Y and Z closer than this many frames are put on the same frame, "
                                         "so they line up in the Graph Editor. 0 = each channel on its own"))
    edit_from_target: BoolProperty(name="Edit from Target", default=True,
                                   description=("Moving the object/bone by hand (Object or Pose Mode) edits the path: "
                                                "the point on that frame moves, or a new point is made on that frame"))
    retime_direction: EnumProperty(name="Direction", default="AHEAD", update=_resync, items=[
        ("AHEAD", "Ahead", "Ctrl+T with proportional editing reaches only the points after the selected ones (in the direction of the curve)"),
        ("BOTH", "Both Directions", "Ctrl+T with proportional editing reaches the points before and after the selected ones"),
    ])
    along_path: BoolProperty(name="Along the Path", default=True, update=_along_changed,
                             description=("Proportional editing (Alt+S and Ctrl+T) reaches the neighbour points in "
                                          "order along the path, not the nearest points in space. Only on motion paths"))
    written_start: IntProperty(default=0)
    written_end: IntProperty(default=0)
    key_times: StringProperty(default="", description="Frames of the original poses (one per point)")


# ------------------------------------------------------------------ operators
class NKPATH_OT_create(bpy.types.Operator):
    bl_idname = "nkpath.create"
    bl_label = "Create Motion Path"
    bl_description = ("Create a smooth curve from the movement of the active object or pose bone. "
                      "Editing the curve then changes the animation")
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
    smooth: FloatProperty(name="Handle Length", default=1.0, min=0.0, soft_max=2.0,
                          description="Handle length: 0 = straight lines between poses, 1 = smooth")
    path_smoothing: FloatProperty(name="Smooth Points", default=0.0, min=0.0, max=1.0, subtype="FACTOR",
                                  description=("Round off rough poses: points move toward their neighbours "
                                               "(the timing stays). You can also do it later with Smooth Path"))
    follow_parent: BoolProperty(name="Follow Parent", default=True,
                                description=("With a parent: the curve is the movement relative to the parent, hangs from it "
                                             "and drives the animation. Off: a reference trace of the world movement"))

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
            cob, linked, n = path.create(context, ob, bone, rng[0], rng[1], self.control, self.detail, self.smooth,
                                         self.follow_parent)
            if cob is not None and self.path_smoothing > 0:
                path.smooth_path(cob, self.path_smoothing, 4)
        finally:
            if mode == "POSE":
                context.view_layer.objects.active = ob
                bpy.ops.object.mode_set(mode="POSE")
        if cob is None:
            self.report({"WARNING"}, "The target does not move: nothing to trace.")
            return {"CANCELLED"}
        if linked and cob.nkpath.space == "PARENT":
            self.report({"INFO"}, f"Motion path with {n} points, following the parent. Edit the curve to change the animation.")
        elif linked:
            self.report({"INFO"}, f"Motion path with {n} points. Edit the curve to change the animation.")
        else:
            self.report({"INFO"}, f"Reference trace with {n} points (world movement, not linked).")
        return {"FINISHED"}


def _active_path(context):
    ob = context.active_object
    if ob is not None and ob.type == "CURVE" and ob.nkpath.is_path:
        return ob
    return None


class NKPATH_OT_update(bpy.types.Operator):
    bl_idname = "nkpath.update"
    bl_label = "Rewrite Keys Now"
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
    bl_description = "Constant speed along the whole path: every radius back to 1, time shifts cleared, and the points' frames spread by length"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _active_path(context) is not None

    def execute(self, context):
        c = _active_path(context)
        sp = c.data.splines[0]
        sp.bezier_points.foreach_set("radius", np.ones(len(sp.bezier_points)))
        sp.bezier_points.foreach_set("tilt", np.zeros(len(sp.bezier_points)))
        path.clear_frames(c)          # frames follow the length again: constant speed
        c.data.update_tag()
        path.ensure_frames(c)
        path.sync(c)
        return {"FINISHED"}


class NKPATH_OT_smooth_easing(bpy.types.Operator):
    bl_idname = "nkpath.smooth_easing"
    bl_label = "Smooth Easing"
    bl_description = ("Recalculate the radii so the speed flows through the points without jumps and the radii "
                      "change gently. Every point keeps its frame. In Edit Mode with points selected, only those")
    bl_options = {"REGISTER", "UNDO"}

    strength: FloatProperty(name="Even Radii", default=0.3, min=0.0, max=1.0, subtype="FACTOR",
                            description="0 = the smoothest speed only; higher also keeps the radii similar from point to point (easier to tweak by hand)")

    @classmethod
    def poll(cls, context):
        return _active_path(context) is not None

    def execute(self, context):
        c = _active_path(context)
        sp = c.data.splines[0]
        bp = sp.bezier_points
        n = len(bp)
        if n < 3:
            self.report({"WARNING"}, "The path needs at least 3 points.")
            return {"CANCELLED"}
        frames = path.ensure_frames(c)
        get = lambda key: (lambda a: (bp.foreach_get(key, a), a.reshape(-1, 3))[1])(np.empty(n * 3))
        P, HL, HR = get("co"), get("handle_left"), get("handle_right")
        r = np.empty(n); bp.foreach_get("radius", r)
        sel = np.zeros(n, bool); bp.foreach_get("select_control_point", sel)
        movable = sel if (context.mode == "EDIT_CURVE" and sel.any()) else None
        t = np.empty(n); bp.foreach_get("tilt", t)
        off = path.time_offsets(c, t)
        before = core.easing_roughness(P, HL, HR, frames, r, off)
        r2 = core.smooth_easing(P, HL, HR, frames, r, self.strength, movable, off)
        bp.foreach_set("radius", r2)
        c.data.update_tag()
        path.sync(c)
        after = core.easing_roughness(P, HL, HR, frames, r2, off)
        pct = 100.0 * (1 - after / before) if before > 0 else 0.0
        self.report({"INFO"}, f"Easing smoothed: {pct:.0f}% less speed change frame to frame. Frames kept.")
        return {"FINISHED"}


class NKPATH_OT_reset_easing(bpy.types.Operator):
    bl_idname = "nkpath.reset_easing"
    bl_label = "Reset Easing"
    bl_description = ("Radius back to 1 (natural flow through the point). In Edit Mode with points selected, only "
                      "those; otherwise the whole path. Frames are kept")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _active_path(context) is not None

    def execute(self, context):
        c = _active_path(context)
        bp = c.data.splines[0].bezier_points
        n = len(bp)
        path.ensure_frames(c)
        r = np.empty(n); bp.foreach_get("radius", r)
        sel = np.zeros(n, bool); bp.foreach_get("select_control_point", sel)
        mask = sel if (context.mode == "EDIT_CURVE" and sel.any()) else np.ones(n, bool)
        bp.foreach_set("radius", np.where(mask, 1.0, r))
        c.data.update_tag()
        path.sync(c)
        self.report({"INFO"}, f"Easing reset on {int(mask.sum())} points.")
        return {"FINISHED"}


class NKPATH_OT_match_timing(bpy.types.Operator):
    bl_idname = "nkpath.match_timing"
    bl_label = "Match Pose Timing"
    bl_description = ("Put every point back on the frame of your original pose, with natural easing (radius 1). "
                      "Works while the curve has the same number of points it was created with")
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
        r = np.ones(len(kt))
        c.data.splines[0].bezier_points.foreach_set("radius", r)
        c.data.splines[0].bezier_points.foreach_set("tilt", np.zeros(len(r)))
        c.nkpath.frame_start, c.nkpath.frame_end = int(kt[0]), int(kt[-1])
        path.set_frames(c, kt)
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
        msg = "Motion path ready. Pick a Target in the panel and press Link to Target."
        if len(others) == 1:
            ob = others[0]
            bone = ""
            if ob.type == "ARMATURE" and ob.data.bones.active is not None:
                bone = ob.data.bones.active.name
            s.target, s.bone = ob, bone
            if anim.has_parent(ob, bone):
                context.view_layer.update()
                path.attach_to_parent(cob, ob, bone)
            s.rough_action = anim.backup_action(ob)
            s.linked = True
            path.sync(cob)
            msg = f"{anim.label(ob, bone)} now follows the curve."
            if s.space == "PARENT":
                msg += " The curve was parented to its parent, so both move together."
        self.report({"INFO"}, " ".join([msg] + notes))
        return {"FINISHED"}


class NKPATH_OT_reset_shifts(bpy.types.Operator):
    bl_idname = "nkpath.reset_shifts"
    bl_label = "Clear Time Shifts"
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
    bl_label = "Restore Original Keys"
    bl_description = "Put back the location keys you had before the path, and unlink the curve (it stays as a reference)"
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
    bl_description = ("Let the curve drive the target's location. If the target has a parent, the curve is "
                      "parented to it too (keeping its current shape) and both move together")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        c = _active_path(context)
        if c is None or c.nkpath.target is None:
            return False
        return not path.can_drive(c)

    def execute(self, context):
        c = _active_path(context)
        s = c.nkpath
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        if anim.has_parent(s.target, s.bone):
            if not path.parent_matches(c, s.target, s.bone):
                context.view_layer.update()
                path.attach_to_parent(c, s.target, s.bone)
            s.space = "PARENT"
        elif s.space == "PARENT":
            path.detach_from_parent(c)
        if s.rough_action is None:
            s.rough_action = anim.backup_action(s.target)
        s.linked = True
        path.sync(c)
        return {"FINISHED"}


class NKPATH_OT_smooth(bpy.types.Operator):
    bl_idname = "nkpath.smooth"
    bl_label = "Smooth Path"
    bl_description = ("Make the path flow. Handles Only keeps every point where you placed it and makes the "
                      "smoothest curve through them; Points + Handles also moves the points. Every point keeps its "
                      "frame and your time shifts stay. In Edit Mode, only the selected points")
    bl_options = {"REGISTER", "UNDO"}

    mode: EnumProperty(name="Smooth", default="HANDLES", items=[
        ("HANDLES", "Handles Only", "Points stay exactly where they are; only the handles change (direction and length)"),
        ("POINTS", "Points + Handles", "Points also move toward their neighbours, for very rough poses"),
    ])

    strength: FloatProperty(name="Strength", default=0.5, min=0.0, max=1.0, subtype="FACTOR",
                            description="How much each pass pulls the points toward their neighbours")
    iterations: IntProperty(name="Passes", default=4, min=1, soft_max=30,
                            description="More passes = rounder path")
    round_handles: BoolProperty(name="Round Handles", default=True,
                                description="Recalculate the handles so the curve flows through the points")

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "mode", expand=True)
        layout.prop(self, "strength")
        if self.mode == "POINTS":
            layout.prop(self, "iterations")
            layout.prop(self, "round_handles")

    @classmethod
    def poll(cls, context):
        return _active_path(context) is not None

    def execute(self, context):
        c = _active_path(context)
        was_edit = context.mode == "EDIT_CURVE"
        if was_edit:
            bpy.ops.object.mode_set(mode="OBJECT")
        try:
            n = path.smooth_path(c, self.strength, self.iterations, only_selected=was_edit,
                                 round_handles=self.round_handles, keep_points=self.mode == "HANDLES")
        finally:
            if was_edit:
                bpy.ops.object.mode_set(mode="EDIT")
        if not n:
            self.report({"WARNING"}, "Nothing to smooth: the path needs at least 3 points (or select some).")
            return {"CANCELLED"}
        if self.mode == "HANDLES":
            self.report({"INFO"}, f"Smoothed the handles of {n} points. Points and timing kept.")
        else:
            self.report({"INFO"}, f"Smoothed {n} points. Timing kept.")
        return {"FINISHED"}


class NKPATH_OT_bake(bpy.types.Operator):
    bl_idname = "nkpath.bake"
    bl_label = "Bake Animation"
    bl_description = ("Replace the one-key-per-frame animation with the fewest Bezier keys that follow the path. "
                      "The curve stops driving and stays as a reference")
    bl_options = {"REGISTER", "UNDO"}

    tolerance: FloatProperty(name="Tolerance", default=0.002, min=0.00001, soft_max=0.1, precision=4, subtype="DISTANCE",
                             description="How far the baked animation may drift from the path. Bigger = fewer keys")
    merge: IntProperty(name="Merge Frames", default=4, min=0, soft_max=24,
                       description="Keys of X, Y and Z closer than this many frames share one frame. 0 = each channel on its own")

    @classmethod
    def poll(cls, context):
        c = _active_path(context)
        return c is not None and path.can_drive(c)

    def invoke(self, context, event):
        s = _active_path(context).nkpath
        self.tolerance, self.merge = s.bake_tolerance, s.bake_merge
        return self.execute(context)

    def execute(self, context):
        c = _active_path(context)
        s = c.nkpath
        s.bake_tolerance, s.bake_merge = self.tolerance, self.merge
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        n_frames = max(1, s.written_end - s.written_start + 1)
        counts = path.bake(c, self.tolerance, self.merge)
        if counts is None:
            self.report({"WARNING"}, "Nothing to bake.")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Baked: X {counts[0]}, Y {counts[1]}, Z {counts[2]} keys (was {n_frames} per channel). "
                              "The curve is now a reference.")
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


# ------------------------------------------------------------------ panels
def _wrap(layout, context, text, icon="NONE"):
    """Label that wraps to the sidebar width (long texts never get cut)."""
    import textwrap
    width = context.region.width if context.region else 300
    chars = max(16, int((width - (48 if icon != "NONE" else 24)) / (7.0 * (context.preferences.system.ui_scale or 1.0))))
    col = layout.column(align=True)
    col.scale_y = 0.85
    for i, line in enumerate(textwrap.wrap(text, chars) or [""]):
        col.label(text=line, icon=icon if i == 0 else ("BLANK1" if icon != "NONE" else "NONE"))


def _parent_label(ob, bone):
    par, pbone = anim.parent_of(ob, bone)
    if par is None:
        return ""
    return f"{par.name} › {pbone}" if pbone else par.name


def _proportional_row(layout, context):
    """Proportional editing that follows the path (neighbours in order, not the nearest
    points in space). Stored on the path; in Edit Mode it drives Blender's Connected Only."""
    ts = context.scene.tool_settings
    s = _active_path(context).nkpath
    row = layout.row(align=True)
    row.prop(ts, "use_proportional_edit", text="", icon="PROP_ON" if ts.use_proportional_edit else "PROP_OFF")
    sub = row.row(align=True)
    sub.active = ts.use_proportional_edit
    sub.prop(s, "along_path", toggle=True, icon="CON_FOLLOWPATH")


class NKPATH_PT_main(bpy.types.Panel):
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Motion Path"
    bl_label = "Motion Path"

    def draw(self, context):
        layout = self.layout
        c = _active_path(context)
        if c is not None:
            self.draw_path(layout, context, c)
            return
        act = context.active_object
        if act is not None and act.type == "CURVE" and context.mode in {"OBJECT", "EDIT_CURVE"}:
            self.draw_curve(layout, context, act)
            return
        ob, bone = anim.target_from_context(context)
        if ob is None:
            _wrap(layout, context, "Select an object, or a bone in Pose Mode.", "INFO")
            return
        self.draw_target(layout, context, ob, bone)

    def draw_curve(self, layout, context, act):
        box = layout.box()
        box.label(text=act.name, icon="CURVE_BEZCURVE")
        _wrap(box, context, "Use this curve as a motion path.")
        _wrap(box, context, "To bind an object right away: select the object, then Shift-click this curve.", "INFO")
        layout.operator("nkpath.convert", icon="CON_FOLLOWPATH")

    def draw_target(self, layout, context, ob, bone):
        box = layout.box()
        box.label(text=anim.label(ob, bone), icon="BONE_DATA" if bone else "OBJECT_DATA")
        if anim.has_parent(ob, bone):
            _wrap(box, context, f"Moves with its parent ({_parent_label(ob, bone)}).", "LINKED")
            col = layout.column(align=True)
            col.scale_y = 1.3
            op = col.operator("nkpath.create", text="Create Motion Path", icon="CURVE_BEZCURVE")
            op.follow_parent = True
            _wrap(layout, context, "The curve hangs from the parent and drives the movement relative to it.")
            layout.separator()
            op = layout.operator("nkpath.create", text="Trace World Movement", icon="TRACKER")
            op.follow_parent = False
            _wrap(layout, context, "A reference curve of where it goes in the world. It doesn't drive anything.")
            return
        if anim.action_frame_range(ob, bone) is None:
            _wrap(box, context, "No animation yet: you'll get a starter curve to shape.", "INFO")
        else:
            _wrap(box, context, "Editing the curve will change its animation.", "LINKED")
        col = layout.column()
        col.scale_y = 1.3
        col.operator("nkpath.create", icon="CURVE_BEZCURVE")
        _wrap(layout, context, "Tip: block the poses with a few location keys first.")

    def draw_path(self, layout, context, c):
        s = c.nkpath
        box = layout.box()
        if s.target is None:
            box.label(text="No target", icon="ERROR")
        else:
            box.label(text=anim.label(s.target, s.bone), icon="BONE_DATA" if s.bone else "OBJECT_DATA")
        if path.can_drive(c):
            if s.space == "PARENT":
                _wrap(box, context, f"Drives the animation, following the parent ({_parent_label(s.target, s.bone)}).", "LINKED")
            else:
                _wrap(box, context, "Drives the animation.", "LINKED")
        else:
            if s.linked:
                _wrap(box, context, "Not driving: the target's parent changed.", "ERROR")
            else:
                _wrap(box, context, "Reference only: editing it doesn't change the animation.", "UNLINKED")
            col = box.column(align=True)
            col.prop(s, "target", text="Target")
            if s.target and s.target.type == "ARMATURE":
                col.prop_search(s, "bone", s.target.pose, "bones", text="Bone")
            box.operator("nkpath.relink", icon="LINKED")
            if s.target and anim.has_parent(s.target, s.bone):
                _wrap(box, context, "It has a parent: the curve will be parented to it too and keep its current shape.")
            elif s.space == "PARENT":
                _wrap(box, context, "It has no parent anymore: the curve will be unparented and keep its current shape.")
        row = layout.row(align=True)
        row.operator("nkpath.select_target", icon="RESTRICT_SELECT_OFF")
        if s.linked and s.rough_action is not None:
            row.operator("nkpath.restore", text="Restore Keys", icon="LOOP_BACK")


class _PathSub:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Motion Path"
    bl_parent_id = "NKPATH_PT_main"

    @classmethod
    def poll(cls, context):
        return _active_path(context) is not None


class NKPATH_PT_shape(_PathSub, bpy.types.Panel):
    bl_label = "Shape"

    def draw(self, context):
        layout = self.layout
        _wrap(layout, context, "Rough poses? Smooth Path rounds the path and keeps the timing.", "SMOOTHCURVE")
        col = layout.column(align=True)
        col.scale_y = 1.2
        op = col.operator("nkpath.smooth", text="Smooth Handles (keep points)", icon="HANDLE_AUTO")
        op.mode = "HANDLES"
        op = col.operator("nkpath.smooth", text="Smooth Points + Handles", icon="MOD_SMOOTH")
        op.mode = "POINTS"
        if context.mode == "EDIT_CURVE":
            _wrap(layout, context, "Only the selected points are smoothed.")


class NKPATH_PT_timing(_PathSub, bpy.types.Panel):
    bl_label = "Timing"

    def draw(self, context):
        layout = self.layout
        s = _active_path(context).nkpath
        col = layout.column(align=True)
        col.prop(s, "frame_start", text="Frame Start")
        col.prop(s, "frame_end", text="End")
        if s.written_end > s.written_start and (s.written_start, s.written_end) != (s.frame_start, s.frame_end):
            _wrap(layout, context, f"With time shifts the keys go from {s.written_start} to {s.written_end}.", "TIME")
        _wrap(layout, context, "Alt+S on a point: bigger radius = slower around it. Only the easing changes: every point stays on its frame.", "IPO_EASE_IN_OUT")
        _proportional_row(layout, context)
        col = layout.column(align=True)
        col.operator("nkpath.smooth_easing", icon="IPO_SINE")
        col.operator("nkpath.reset_easing", icon="LOOP_BACK")
        col.operator("nkpath.even_speed", icon="IPO_LINEAR")
        col.operator("nkpath.match_timing", icon="KEYFRAME")


class NKPATH_PT_time_shift(_PathSub, bpy.types.Panel):
    bl_label = "Time Shift (Ctrl+T)"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        s = _active_path(context).nkpath
        _wrap(layout, context, "Ctrl+T on points drags them earlier or later in time.", "TIME")
        _wrap(layout, context, "With proportional on (O), points turn red by how much they will move. Mouse wheel during Ctrl+T or Alt+S: size.")
        layout.row().prop(s, "retime_mode", expand=True)
        if s.retime_mode == "RIPPLE":
            _wrap(layout, context, "The points after them move too, by the same amount.")
        else:
            _wrap(layout, context, "Only the selected points move (plus the proportional falloff). A neighbor moves only when bumped.")
        _proportional_row(layout, context)
        row = layout.row(align=True)
        row.label(text="Proportional reaches:")
        layout.row().prop(s, "retime_direction", expand=True)
        layout.prop(s, "frames_per_degree")
        layout.operator("nkpath.reset_shifts", icon="LOOP_FORWARDS")


class NKPATH_PT_bake(_PathSub, bpy.types.Panel):
    bl_label = "Bake"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        c = _active_path(context)
        s = c.nkpath
        _wrap(layout, context, "When you're done: the fewest keys and handles that follow the path.", "KEYFRAME_HLT")
        col = layout.column(align=True)
        col.prop(s, "bake_tolerance")
        col.prop(s, "bake_merge")
        row = layout.row()
        row.scale_y = 1.2
        row.operator("nkpath.bake", icon="ACTION")
        if not path.can_drive(c):
            _wrap(layout, context, "Link the curve to bake it again.")


class NKPATH_PT_options(_PathSub, bpy.types.Panel):
    bl_label = "Options"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        s = _active_path(context).nkpath
        col = layout.column(align=True)
        col.prop(s, "show_frames", text="Show Frame Dots")
        col.prop(s, "live")
        col.prop(s, "edit_from_target")
        layout.operator("nkpath.update", icon="FILE_REFRESH")


class NKPATH_PT_shortcuts(_PathSub, bpy.types.Panel):
    bl_label = "Shortcuts"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        col = self.layout.column(align=True)
        for icon, text in (("EDITMODE_HLT", "Tab: edit points and handles"),
                           ("IPO_EASE_IN_OUT", "Alt+S: easing (radius)"),
                           ("TIME", "Ctrl+T: shift in time"),
                           ("PROP_ON", "O: proportional (red = moves more)"),
                           ("MOUSE_MMB", "Wheel during Alt+S/Ctrl+T: size"),
                           ("CON_FOLLOWPATH", "Along the Path: neighbours first")):
            col.label(text=text, icon=icon)


classes = (NKPATH_Settings, NKPATH_OT_create, NKPATH_OT_update, NKPATH_OT_even_speed, NKPATH_OT_smooth_easing, NKPATH_OT_reset_easing, NKPATH_OT_match_timing,
           NKPATH_OT_convert, NKPATH_OT_reset_shifts, NKPATH_OT_restore, NKPATH_OT_relink, NKPATH_OT_smooth, NKPATH_OT_bake, NKPATH_OT_select_target,
           NKPATH_PT_main, NKPATH_PT_shape, NKPATH_PT_timing, NKPATH_PT_time_shift, NKPATH_PT_bake, NKPATH_PT_options, NKPATH_PT_shortcuts)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Object.nkpath = PointerProperty(type=NKPATH_Settings)
    if path.on_depsgraph_update not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(path.on_depsgraph_update)
    retime.register()
    easing.register()
    overlay.enable()


def unregister():
    overlay.disable()
    easing.unregister()
    retime.unregister()
    if path.on_depsgraph_update in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(path.on_depsgraph_update)
    del bpy.types.Object.nkpath
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
