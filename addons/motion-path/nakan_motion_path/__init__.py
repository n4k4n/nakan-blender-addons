"""Nakan Motion Path — an editable motion path as a real curve.

Make a rough position animation, click Create Motion Path, and get a smooth Bezier
curve through your poses. Edit its points and handles in Edit Mode and the animation
follows. The timing is one animatable property on the object or bone, Path Progress
(0–100 % along the path, like Trim Paths in After Effects): edit its curve in the Graph
Editor. Mark points to see in the Graph Editor when the target passes them.
"""
import bpy
import numpy as np
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty, FloatVectorProperty,
                       IntProperty, PointerProperty, StringProperty)

from . import anim, core, path, overlay, progress


def _resync(self, context):
    if path._busy:
        return
    ob = self.id_data
    if isinstance(ob, bpy.types.Object) and self.is_path and self.linked and self.live:
        path.sync(ob)


def _frames_changed(self, context):
    """New Start/End: the Progress keys are stretched into the new range."""
    if self.frame_end <= self.frame_start or path._busy or not self.is_path:
        return
    fc = progress.fcurve(self.target, self.bone)
    rng = progress.key_range(fc)
    if rng is not None and rng[1] > rng[0]:
        progress.stretch(fc, rng, (self.frame_start, self.frame_end))
    _resync(self, context)


def _follow_changed(self, context):
    ob = self.id_data
    if not (isinstance(ob, bpy.types.Object) and self.is_path and self.target is not None):
        return
    if not self.follow_curve:
        anim.remove_follow(ob, self.target, self.bone)
    _resync(self, context)


def _freeze_changed(self, context):
    ob = self.id_data
    if not (isinstance(ob, bpy.types.Object) and self.is_path):
        return
    if path.freeze(ob, self.freeze_parent):
        _resync(self, context)
    elif self.freeze_parent:
        self.freeze_parent = False          # only a local curve, linked to its parent, can be frozen


def _mark_changed(self, context):
    ob = self.id_data
    if isinstance(ob, bpy.types.Object) and ob.nkpath.is_path and path.can_drive(ob):
        path.sync(ob)


class NKPATH_Mark(bpy.types.PropertyGroup):
    name: StringProperty(name="Name", default="Mark", update=_mark_changed)
    color: FloatVectorProperty(name="Color", subtype="COLOR", size=4, min=0.0, max=1.0,
                               default=(1.0, 0.75, 0.2, 1.0))
    vertex: IntProperty(name="Point", default=0)
    marker: StringProperty(default="")


class NKPATH_Settings(bpy.types.PropertyGroup):
    is_path: BoolProperty(default=False)
    target: PointerProperty(type=bpy.types.Object, name="Target")
    bone: StringProperty(name="Bone")
    frame_start: IntProperty(name="Start", default=1, update=_frames_changed,
                             description="First Progress key. Changing it stretches the timing")
    frame_end: IntProperty(name="End", default=100, update=_frames_changed,
                           description="Last Progress key. Changing it stretches the timing")
    linked: BoolProperty(name="Linked", default=False,
                         description="The curve drives the target's location animation")
    live: BoolProperty(name="Live Update", default=True, update=_resync,
                       description="Rewrite the animation while you edit the curve. Turn off for very long paths and press Rewrite Keys Now")
    show_frames: BoolProperty(name="Show Frames", default=True,
                              description="Draw a dot per frame along the curve and the frame at each point")
    rough_action: PointerProperty(type=bpy.types.Action, name="Rough Animation")
    space: EnumProperty(name="Space", default="WORLD", items=[
        ("WORLD", "World", "The curve stays put in the world, even if the target's parent moves"),
        ("PARENT", "Local", "The curve hangs from the target's parent and moves with it"),
    ])
    freeze_parent: BoolProperty(name="Freeze Parent", default=False, update=_freeze_changed,
                                description=("Hold this local curve still (the parent's movement taken off) so it's easy "
                                             "to edit. The animation stays the same. Turn off to hang it from the parent again"))
    bake_tolerance: FloatProperty(name="Tolerance", default=0.002, min=0.00001, soft_max=0.1, precision=4,
                                  subtype="DISTANCE",
                                  description="How far the baked animation may drift from the path. Bigger = fewer keys")
    bake_merge: IntProperty(name="Merge Frames", default=4, min=0, soft_max=24,
                            description=("Keys of X, Y and Z closer than this many frames are put on the same frame, "
                                         "so they line up in the Graph Editor. 0 = each channel on its own"))
    edit_from_target: BoolProperty(name="Edit from Target", default=True,
                                   description=("Moving the object/bone by hand (Object or Pose Mode) edits the path: "
                                                "the point on that frame moves, or a new point is made on that frame"))
    follow_curve: BoolProperty(name="Follow Curve", default=False, update=_follow_changed,
                               description=("The target turns with the path, as if parented to something that follows "
                                            "it: its forward axis points where it goes, its up axis toward the curve's Z. "
                                            "Your own rotation stays free to animate on top"))
    forward_axis: EnumProperty(name="Forward", default="Y", update=_resync, items=[
        ("X", "X", ""), ("Y", "Y", ""), ("Z", "Z", ""), ("-X", "-X", ""), ("-Y", "-Y", ""), ("-Z", "-Z", "")],
        description="Axis of the target that points along the path")
    up_axis: EnumProperty(name="Up", default="Z", update=_resync, items=[
        ("X", "X", ""), ("Y", "Y", ""), ("Z", "Z", ""), ("-X", "-X", ""), ("-Y", "-Y", ""), ("-Z", "-Z", "")],
        description="Axis of the target that points up (toward the curve's Z)")
    only_with_target: BoolProperty(name="Show Only With Target", default=True,
                                   description="The path is hidden until its object or bone is selected, so the viewport stays clean")
    follow_helper: PointerProperty(type=bpy.types.Object, name="Follow Helper",
                                   description="Hidden empty that turns with the path (bones, Axis Angle objects)")
    written_start: IntProperty(default=0)
    written_end: IntProperty(default=0)
    key_times: StringProperty(default="", description="Frames of the original poses (one per point)")
    marks: CollectionProperty(type=NKPATH_Mark)
    mark_index: IntProperty(default=0)


# ------------------------------------------------------------------ operators
class NKPATH_OT_create(bpy.types.Operator):
    bl_idname = "nkpath.create"
    bl_label = "Create Motion Path"
    bl_description = ("Turn the movement of the active object or pose bone (its location keys) into a Bezier "
                      "curve plus a Path Progress timing. From then on the curve drives its location")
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
    space: EnumProperty(name="Space", default="LOCAL", items=[
        ("LOCAL", "Local", "The curve is the movement relative to the parent, hangs from it and moves with it"),
        ("WORLD", "World", "The curve is where it goes in the world (parent's movement included) and stays put"),
    ], description="Only matters when the object or bone has a parent")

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
                                         self.space == "LOCAL")
            if cob is not None and self.path_smoothing > 0:
                path.smooth_path(cob, self.path_smoothing, 4)
            if cob is not None and linked:
                # always: the smoothest handles through your points (points stay), then the
                # smoothest Progress handles (keys stay)
                path.smooth_path(cob, 0.5, keep_points=True)
                fc = progress.fcurve(ob, bone)
                if fc is not None and len(fc.keyframe_points) >= 2:
                    progress.smooth_fcurve(fc, 1.0, only_selected=False, keep_ends=True)
                    path.sync(cob)
        finally:
            if mode == "POSE":
                context.view_layer.objects.active = ob
                bpy.ops.object.mode_set(mode="POSE")
        if cob is None:
            self.report({"WARNING"}, "The target does not move: nothing to trace.")
            return {"CANCELLED"}
        where = "local, moving with the parent" if cob.nkpath.space == "PARENT" else "world"
        self.report({"INFO"}, f"Motion path with {n} points ({where}). It now drives the location; "
                              "Path Progress is the timing. Your keys are backed up.")
        return {"FINISHED"}


def _active_path(context):
    ob = context.active_object
    if ob is not None and ob.type == "CURVE" and ob.nkpath.is_path:
        return ob
    return None


class NKPATH_OT_update(bpy.types.Operator):
    bl_idname = "nkpath.update"
    bl_label = "Rewrite Keys Now"
    bl_description = ("Rewrite the target's animation from the curve now (for a world curve, the parent's movement "
                      "is read again — use it after changing the parent's constraints or drivers)")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        c = _active_path(context)
        return c is not None and path.can_drive(c)

    def execute(self, context):
        c = _active_path(context)
        path._dcache.pop(c.name, None)          # world space: sample the parent's movement again
        path.sync(c)
        return {"FINISHED"}


def _driving_path(context):
    c = _active_path(context)
    return c if c is not None and path.can_drive(c) else None


class NKPATH_OT_even_speed(bpy.types.Operator):
    bl_idname = "nkpath.even_speed"
    bl_label = "Even Speed"
    bl_description = "Constant speed along the whole path: Progress goes in a straight line from 0 to 100 % between its first and last key"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _driving_path(context) is not None

    def execute(self, context):
        c = _driving_path(context)
        s = c.nkpath
        fc = progress.fcurve(s.target, s.bone, create=True)
        rng = progress.key_range(fc) or (s.frame_start, s.frame_end)
        progress.set_keys(fc, [(rng[0], 0.0), (max(rng[1], rng[0] + 1), 100.0)], "LINEAR")
        path.sync(c)
        return {"FINISHED"}


class NKPATH_OT_match_timing(bpy.types.Operator):
    bl_idname = "nkpath.match_timing"
    bl_label = "Match Pose Timing"
    bl_description = ("A Progress key on the frame of each original pose, at its point. "
                      "Works while the curve has the same number of points it was created with")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        c = _driving_path(context)
        if c is None or not c.nkpath.key_times:
            return False
        return len(c.nkpath.key_times.split(",")) == len(c.data.splines[0].bezier_points)

    def execute(self, context):
        c = _driving_path(context)
        s = c.nkpath
        kt = [float(x) for x in s.key_times.split(",")]
        pct = progress.Arc(*progress.local_points(c)).vertex_pct()
        fc = progress.fcurve(s.target, s.bone, create=True)
        progress.set_keys(fc, list(zip(kt, pct)))
        path.sync(c)
        return {"FINISHED"}


class NKPATH_OT_mark(bpy.types.Operator):
    bl_idname = "nkpath.mark"
    bl_label = "Mark Point"
    bl_description = ("Mark the selected point: in the Graph Editor you see its % as a line and the frame where "
                      "Progress passes it, with this name and color (also a marker in the Timeline)")
    bl_options = {"REGISTER", "UNDO"}

    name: StringProperty(name="Name", default="")
    color: FloatVectorProperty(name="Color", subtype="COLOR", size=4, min=0.0, max=1.0, default=(1.0, 0.75, 0.2, 1.0))

    @classmethod
    def poll(cls, context):
        c = _active_path(context)
        return c is not None and context.mode == "EDIT_CURVE"

    def _selected(self, context):
        c = _active_path(context)
        c.update_from_editmode()
        bp = c.data.splines[0].bezier_points
        sel = np.zeros(len(bp), bool); bp.foreach_get("select_control_point", sel)
        return c, np.nonzero(sel)[0].tolist()

    def invoke(self, context, event):
        c, idx = self._selected(context)
        if not idx:
            self.report({"WARNING"}, "Select a point to mark.")
            return {"CANCELLED"}
        if not self.name:
            self.name = f"Mark {len(c.nkpath.marks) + 1}"
        palette = [(1.0, 0.75, 0.2, 1.0), (0.3, 0.75, 1.0, 1.0), (1.0, 0.35, 0.45, 1.0), (0.45, 0.9, 0.45, 1.0),
                   (0.8, 0.5, 1.0, 1.0)]
        self.color = palette[len(c.nkpath.marks) % len(palette)]
        return context.window_manager.invoke_props_dialog(self, width=260)

    def draw(self, context):
        col = self.layout.column()
        col.prop(self, "name")
        col.prop(self, "color")

    def execute(self, context):
        c, idx = self._selected(context)
        if not idx:
            self.report({"WARNING"}, "Select a point to mark.")
            return {"CANCELLED"}
        marks = c.nkpath.marks
        for j, k in enumerate(idx):
            m = next((x for x in marks if x.vertex == k), None)
            if m is None:
                m = marks.add()
                m.vertex = k
            nm = self.name or "Mark"
            m.name = nm if len(idx) == 1 else f"{nm} {j + 1}"
            m.color = self.color
        if path.can_drive(c):
            path.sync(c)
        self.report({"INFO"}, f"Marked {len(idx)} point{'s' if len(idx) > 1 else ''}. See it in the Graph Editor on the target's Path Progress.")
        return {"FINISHED"}


class NKPATH_OT_unmark(bpy.types.Operator):
    bl_idname = "nkpath.unmark"
    bl_label = "Remove Mark"
    bl_description = "Remove this mark (and its marker)"
    bl_options = {"REGISTER", "UNDO"}

    index: IntProperty(default=-1)

    @classmethod
    def poll(cls, context):
        return _active_path(context) is not None

    def execute(self, context):
        c = _active_path(context)
        if 0 <= self.index < len(c.nkpath.marks):
            progress.remove_mark(c, self.index)
        return {"FINISHED"}


class NKPATH_OT_select_mark(bpy.types.Operator):
    bl_idname = "nkpath.select_mark"
    bl_label = "Go to Mark"
    bl_description = "Jump to the frame where the target passes this mark"
    bl_options = {"REGISTER", "UNDO"}

    index: IntProperty(default=-1)

    @classmethod
    def poll(cls, context):
        return _active_path(context) is not None

    def execute(self, context):
        c = _active_path(context)
        res = path.evaluate(c)
        if res is None or not (0 <= self.index < len(c.nkpath.marks)):
            return {"CANCELLED"}
        f = progress.mark_frames(c, res[2])[self.index]
        if not np.isfinite(f):
            self.report({"WARNING"}, "Progress never reaches this point.")
            return {"CANCELLED"}
        context.scene.frame_set(int(round(f)))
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
        pct = progress.Arc(*progress.local_points(cob)).vertex_pct()
        s.key_times = ",".join(f"{rng[0] + p / 100.0 * (rng[1] - rng[0]):.3f}" for p in pct)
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
    bl_description = ("Let the curve drive the target's location again. A local curve is hung from the target's "
                      "parent (keeping its current shape); a world curve stays put")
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
        if anim.has_parent(s.target, s.bone) and s.space == "PARENT" and not s.freeze_parent:
            if not path.parent_matches(c, s.target, s.bone):
                context.view_layer.update()
                path.attach_to_parent(c, s.target, s.bone)
        elif not anim.has_parent(s.target, s.bone) and s.space == "PARENT":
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
                      "frame. In Edit Mode, only the selected points")
    bl_options = {"REGISTER", "UNDO"}

    mode: EnumProperty(name="Smooth", default="POINTS", items=[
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
            anim.select_only_bone(ob, c.nkpath.bone)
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


def path_for(ob, bone):
    for c in path.path_objects():
        if c.nkpath.target == ob and c.nkpath.bone == (bone or ""):
            return c
    return None


def draw_progress(layout, context, c):
    """The Progress slider (keyable) and the marks, for the path c."""
    s = c.nkpath
    o = progress.owner(s.target, s.bone)
    if o is None or progress.PROP not in o:
        return
    row = layout.row()
    row.scale_y = 1.3
    row.prop(o, f'["{progress.PROP}"]', text="Progress", slider=True)
    if len(s.marks):
        res = path.evaluate(c)
        frames = progress.mark_frames(c, res[2]) if res is not None else [float("nan")] * len(s.marks)
        col = layout.column(align=True)
        for i, (m, f) in enumerate(zip(s.marks, frames)):
            r = col.row(align=True)
            r.prop(m, "color", text="")
            op = r.operator("nkpath.select_mark", text=f"{m.name}  ·  {'—' if not np.isfinite(f) else f'{f:.0f}'}",
                            icon="MARKER_HLT")
            op.index = i


def _edit_path_target(context):
    """(path, going_in): from the object/bone into its path's Edit Mode, or back out."""
    c = _active_path(context)
    if c is not None and c.nkpath.target is not None:
        return c, False
    ob, bone = anim.target_from_context(context)
    if ob is not None and context.mode in {"OBJECT", "POSE"}:
        p = path_for(ob, bone)
        if p is not None:
            return p, True
    return None, False


class NKPATH_OT_edit_path(bpy.types.Operator):
    bl_idname = "nkpath.edit_path"
    bl_label = "Edit Path"
    bl_description = ("From the object or bone: straight into its motion path's Edit Mode. From the path: back to "
                      "the object or bone (Pose Mode for bones), selected")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _edit_path_target(context)[0] is not None

    def execute(self, context):
        c, going_in = _edit_path_target(context)
        vl = context.view_layer
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        for o in context.selected_objects:
            o.select_set(False)
        if going_in:
            try:
                c.hide_set(False)
            except RuntimeError:
                self.report({"WARNING"}, "The path is not in this view layer.")
                return {"CANCELLED"}
            c.select_set(True)
            vl.objects.active = c
            bpy.ops.object.mode_set(mode="EDIT")
            return {"FINISHED"}
        s = c.nkpath
        ob = s.target
        ob.hide_set(False)
        ob.select_set(True)
        vl.objects.active = ob
        if s.bone and ob.type == "ARMATURE":
            bpy.ops.object.mode_set(mode="POSE")
            anim.select_only_bone(ob, s.bone)
        return {"FINISHED"}


class NKPATH_OT_select_path(bpy.types.Operator):
    bl_idname = "nkpath.select_path"
    bl_label = "Select Path"
    bl_description = "Select the motion path curve of this object or bone"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        ob, bone = anim.target_from_context(context)
        return ob is not None and path_for(ob, bone) is not None

    def execute(self, context):
        ob, bone = anim.target_from_context(context)
        c = path_for(ob, bone)
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        for o in context.selected_objects:
            o.select_set(False)
        c.select_set(True)
        context.view_layer.objects.active = c
        return {"FINISHED"}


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
        c = path_for(ob, bone)
        name = anim.label(ob, bone)
        icon = "BONE_DATA" if bone else "OBJECT_DATA"
        if c is not None and path.can_drive(c):
            box = layout.box()
            box.label(text=name, icon=icon)
            where = "local, moves with the parent" if c.nkpath.space == "PARENT" else "world"
            _wrap(box, context, f"Its location comes from the curve {c.name} ({where}). The timing is Path Progress "
                  "below: key it and shape it in the Graph Editor.", "CON_FOLLOWPATH")
            draw_progress(box, context, c)
            row = layout.row()
            row.scale_y = 1.2
            row.operator("nkpath.edit_path", text="Edit Path  (Alt+Tab)", icon="EDITMODE_HLT")
            return
        box = layout.box()
        box.label(text=name, icon=icon)
        moving = anim.action_frame_range(ob, bone) is not None
        if moving:
            _wrap(box, context, f"From: the location keys of {name} (your rough poses).", "ANIM")
        else:
            _wrap(box, context, f"From: {name} has no location keys yet, so you get a starter curve from where it is.", "ANIM")
        _wrap(box, context, "To: a Bezier curve (the motion path) that drives its location, and a Path Progress "
              "property (0–100 %) that is the timing. Your keys are backed up.", "CURVE_BEZCURVE")
        sc = context.scene
        if anim.has_parent(ob, bone):
            col = layout.column(align=True)
            col.label(text=f"Parent: {_parent_label(ob, bone)}", icon="LINKED")
            col.row().prop(sc, "nkpath_new_space", expand=True)
            if sc.nkpath_new_space == "LOCAL":
                _wrap(layout, context, "Local: the curve is the movement relative to the parent. It hangs from the "
                      "parent and travels with it (use Freeze Parent to hold it still while editing).")
            else:
                _wrap(layout, context, "World: the curve is where it really goes, parent's movement included. It stays "
                      "put in the scene; the parent's movement is taken out on each frame.")
        col = layout.column()
        col.scale_y = 1.4
        op = col.operator("nkpath.create", text="Create Path from Movement", icon="CURVE_BEZCURVE")
        op.space = sc.nkpath_new_space
        if not moving:
            _wrap(layout, context, "Tip: block the poses with a few location keys first.")

    def draw_path(self, layout, context, c):
        s = c.nkpath
        box = layout.box()
        if s.target is None:
            box.label(text="No target", icon="ERROR")
        else:
            box.label(text=f"Drives: {anim.label(s.target, s.bone)}", icon="BONE_DATA" if s.bone else "OBJECT_DATA")
        if path.can_drive(c):
            if s.space == "PARENT":
                _wrap(box, context, f"Local: this curve is its movement relative to the parent "
                      f"({_parent_label(s.target, s.bone)}) and travels with it.", "LINKED")
                box.prop(s, "freeze_parent", icon="FREEZE" if s.freeze_parent else "PINNED")
                if s.freeze_parent:
                    _wrap(box, context, "Held still for editing (the parent's movement taken off). The target won't sit "
                          "on it while the parent moves; turn this off when you're done.", "INFO")
            elif anim.has_parent(s.target, s.bone):
                _wrap(box, context, f"World: this curve is where it really goes. It stays put; the parent "
                      f"({_parent_label(s.target, s.bone)}) is taken out on each frame.", "WORLD")
            else:
                _wrap(box, context, "This curve is its location; Path Progress is the timing.", "LINKED")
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
            if s.target and anim.has_parent(s.target, s.bone) and s.space == "PARENT":
                _wrap(box, context, "It has a parent: the curve will hang from it too and keep its current shape.")
            elif s.target and anim.has_parent(s.target, s.bone):
                _wrap(box, context, "World curve: it stays put and the parent's movement is taken out on each frame.")
            elif s.space == "PARENT":
                _wrap(box, context, "It has no parent anymore: the curve will be unparented and keep its current shape.")
        if s.target is not None:
            row = layout.row()
            row.scale_y = 1.2
            label = f"Back to {s.bone or s.target.name}  (Alt+Tab)"
            row.operator("nkpath.edit_path", text=label, icon="LOOP_BACK")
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
        _wrap(layout, context, "Very rough poses? Smooth Points pulls the points toward their neighbours and "
              "rounds the handles. Every point keeps its frame.", "SMOOTHCURVE")
        row = layout.row()
        row.scale_y = 1.2
        op = row.operator("nkpath.smooth", text="Smooth Points", icon="MOD_SMOOTH")
        op.mode = "POINTS"
        if context.mode == "EDIT_CURVE":
            _wrap(layout, context, "Only the selected points are smoothed.")


class NKPATH_PT_timing(_PathSub, bpy.types.Panel):
    bl_label = "Timing (Progress)"

    def draw(self, context):
        layout = self.layout
        c = _active_path(context)
        s = c.nkpath
        if not path.can_drive(c):
            _wrap(layout, context, "Link the curve to a target to time it.", "INFO")
            return
        _wrap(layout, context, "The timing is Path Progress on the target: 0 % = first point, 100 % = last. "
              "Key it and shape its curve in the Graph Editor, like Trim Paths in After Effects.", "GRAPH")
        draw_progress(layout, context, c)
        col = layout.column(align=True)
        col.prop(s, "frame_start", text="Frame Start")
        col.prop(s, "frame_end", text="End")
        col = layout.column(align=True)
        col.operator("nkpath.even_speed", icon="IPO_LINEAR")
        col.operator("nkpath.match_timing", icon="KEYFRAME")


class NKPATH_PT_rotation(_PathSub, bpy.types.Panel):
    bl_label = "Rotation"
    bl_options = {"DEFAULT_CLOSED"}

    def draw_header(self, context):
        self.layout.prop(_active_path(context).nkpath, "follow_curve", text="")

    def draw(self, context):
        layout = self.layout
        s = _active_path(context).nkpath
        _wrap(layout, context, "Follow Curve: the target turns with the path, as if parented to something "
              "that follows it. Its own rotation stays free: animate it on top.", "ORIENTATION_GIMBAL")
        col = layout.column()
        col.active = s.follow_curve
        row = col.row(align=True)
        row.label(text="Forward")
        row.prop(s, "forward_axis", text="")
        row = col.row(align=True)
        row.label(text="Up")
        row.prop(s, "up_axis", text="")
        if s.follow_curve and s.target is not None:
            if anim.follow_uses_delta(s.target, s.bone):
                _wrap(layout, context, "Stored in the object's Delta Rotation.", "INFO")
            else:
                _wrap(layout, context, "Stored in a hidden helper, used by the \"Path Follow\" constraint.", "INFO")
        if s.follow_curve and s.forward_axis.strip("-") == s.up_axis.strip("-"):
            _wrap(layout, context, "Forward and Up are the same axis: another Up is used.", "ERROR")


class NKPATH_PT_marks(_PathSub, bpy.types.Panel):
    bl_label = "Marks"

    def draw(self, context):
        layout = self.layout
        c = _active_path(context)
        s = c.nkpath
        _wrap(layout, context, "Mark a point to see in the Graph Editor when Progress passes it (a line at its %, "
              "with its name and color). Handy for putting the easing exactly there.", "MARKER_HLT")
        row = layout.row()
        row.scale_y = 1.2
        row.operator("nkpath.mark", icon="ADD")
        if context.mode != "EDIT_CURVE":
            _wrap(layout, context, "Tab into Edit Mode and select a point to mark it.")
        res = path.evaluate(c) if len(s.marks) else None
        frames = progress.mark_frames(c, res[2]) if res is not None else [float("nan")] * len(s.marks)
        for i, (m, f) in enumerate(zip(s.marks, frames)):
            box = layout.box()
            r = box.row(align=True)
            r.prop(m, "color", text="")
            r.prop(m, "name", text="")
            op = r.operator("nkpath.unmark", text="", icon="X")
            op.index = i
            r = box.row(align=True)
            op = r.operator("nkpath.select_mark", text=f"Point {m.vertex + 1}  ·  frame {'—' if not np.isfinite(f) else f'{f:.1f}'}",
                            icon="TIME")
            op.index = i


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
        col.prop(s, "only_with_target")
        col.prop(s, "live")
        col.prop(s, "edit_from_target")
        layout.operator("nkpath.update", icon="FILE_REFRESH")


class NKPATH_PT_shortcuts(_PathSub, bpy.types.Panel):
    bl_label = "Shortcuts"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        col = self.layout.column(align=True)
        for icon, text in (("EDITMODE_HLT", "Tab: edit points and handles"),
                           ("EDITMODE_HLT", "Alt+Tab: object/bone ↔ its path"),
                           ("GRAPH", "Graph Editor: Path Progress = timing"),
                           ("KEY_HLT", "I over Progress: key it"),
                           ("MARKER_HLT", "Mark Point: see it in the Graph Editor")):
            col.label(text=text, icon=icon)


classes = (NKPATH_Mark, NKPATH_Settings, NKPATH_OT_create, NKPATH_OT_update, NKPATH_OT_even_speed, NKPATH_OT_match_timing,
           NKPATH_OT_mark, NKPATH_OT_unmark, NKPATH_OT_select_mark, NKPATH_OT_select_path, NKPATH_OT_edit_path,
           NKPATH_OT_convert, NKPATH_OT_restore, NKPATH_OT_relink, NKPATH_OT_smooth, NKPATH_OT_bake, NKPATH_OT_select_target,
           NKPATH_PT_main, NKPATH_PT_shape, NKPATH_PT_timing, NKPATH_PT_rotation, NKPATH_PT_marks, NKPATH_PT_bake, NKPATH_PT_options,
           NKPATH_PT_shortcuts)


_keymaps = []


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Object.nkpath = PointerProperty(type=NKPATH_Settings)
    bpy.types.Scene.nkpath_new_space = EnumProperty(name="Space", default="LOCAL", items=[
        ("LOCAL", "Local", "The curve is the movement relative to the parent and travels with it"),
        ("WORLD", "World", "The curve is where it really goes and stays put in the scene"),
    ])
    if path.on_depsgraph_update not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(path.on_depsgraph_update)
    wm = bpy.context.window_manager
    kc = wm.keyconfigs.addon if wm else None
    if kc is not None:
        for name, space in (("Object Mode", "EMPTY"), ("Pose", "EMPTY"), ("Curve", "EMPTY")):
            km = kc.keymaps.new(name=name, space_type=space)
            _keymaps.append((km, km.keymap_items.new("nkpath.edit_path", "TAB", "PRESS", alt=True)))
    if not bpy.app.timers.is_registered(path.update_visibility):
        bpy.app.timers.register(path.update_visibility, first_interval=0.5, persistent=True)
    overlay.enable()


def unregister():
    overlay.disable()
    if bpy.app.timers.is_registered(path.update_visibility):
        bpy.app.timers.unregister(path.update_visibility)
    for km, kmi in _keymaps:
        try:
            km.keymap_items.remove(kmi)
        except Exception:
            pass
    _keymaps.clear()
    if path.on_depsgraph_update in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(path.on_depsgraph_update)
    del bpy.types.Object.nkpath
    del bpy.types.Scene.nkpath_new_space
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
