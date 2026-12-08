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

from . import anim, core, path, overlay, progress, trail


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
    elif self.freeze_parent and ob.get(path.DREF_KEY) is None:
        self.freeze_parent = False          # only a local curve, linked to its parent, can be frozen


def _color_changed(self, context):
    ob = self.id_data
    if isinstance(ob, bpy.types.Object):
        ob.color = (*self.color, 1.0)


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
    pinned: BoolProperty(name="Always Show", default=False,
                         description="Keep this path visible even when its object or bone isn't selected")
    color: FloatVectorProperty(name="Color", subtype="COLOR", size=3, min=0.0, max=1.0, default=(1.0, 0.55, 0.1),
                               update=_color_changed, description="Color of this path in the viewport")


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
        existing = path_for(ob, bone) if ob is not None else None
        if existing is not None and path.can_drive(existing):
            self.report({"WARNING"}, f"{anim.label(ob, bone)} already has a motion path ({existing.name}). "
                                     "Use Edit Path, or delete that curve first.")
            return {"CANCELLED"}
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
            exact = self.control == "AUTO" or (anim.has_parent(ob, bone) and self.space == "WORLD")
            if cob is not None and linked and not exact:
                # from your poses: the smoothest handles through your points (points stay), then
                # the smoothest Progress handles (keys stay). An exact fit of the movement is left as is.
                path.smooth_path(cob, 0.5, keep_points=True)
                fc = progress.fcurve(ob, bone)
                if fc is not None and len(fc.keyframe_points) >= 2:
                    progress.smooth_fcurve(fc, 1.0, only_selected=False, keep_ends=True)
                    path.sync(cob)
        finally:
            if mode == "POSE":
                context.view_layer.objects.active = ob
                with context.temp_override(active_object=ob, object=ob, selected_objects=[ob]):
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


def _ctx_path(context):
    """The active path curve, or the driving path of the selected object/bone."""
    c = _active_path(context)
    if c is not None:
        return c
    ob, bone = anim.target_from_context(context)
    if ob is None:
        return None
    c = path_for(ob, bone)
    return c if c is not None and path.can_drive(c) else None


def _restore_pose(context, c, was_pose):
    """Back to Pose Mode on the bone after an operator had to switch to Object Mode."""
    s = c.nkpath
    if was_pose and s.target is not None and s.target.type == "ARMATURE":
        with context.temp_override(active_object=s.target, object=s.target, selected_objects=[s.target]):
            bpy.ops.object.mode_set(mode="POSE")


class NKPATH_OT_update(bpy.types.Operator):
    bl_idname = "nkpath.update"
    bl_label = "Rewrite Keys Now"
    bl_description = ("Rewrite the target's animation from the curve now (for a world curve, the parent's movement "
                      "is read again — use it after changing the parent's constraints or drivers)")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        c = _ctx_path(context)
        return c is not None and path.can_drive(c)

    def execute(self, context):
        c = _ctx_path(context)
        path._dcache.pop(c.name, None)          # world space: sample the parent's movement again
        path.sync(c)
        return {"FINISHED"}


def _driving_path(context):
    c = _ctx_path(context)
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
        c = _ctx_path(context)
        return c is not None and c.nkpath.linked and c.nkpath.rough_action is not None

    def execute(self, context):
        c = _ctx_path(context)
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
        return _ctx_path(context) is not None

    def execute(self, context):
        c = _ctx_path(context)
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
                      "With Rotate Along Path on, the turn and your own rotation are baked together into the "
                      "rotation keys (the helper and constraint go away). The curve stops driving and stays as a reference")
    bl_options = {"REGISTER", "UNDO"}

    tolerance: FloatProperty(name="Tolerance", default=0.002, min=0.00001, soft_max=0.1, precision=4, subtype="DISTANCE",
                             description="How far the baked animation may drift from the path. Bigger = fewer keys")
    merge: IntProperty(name="Merge Frames", default=4, min=0, soft_max=24,
                       description="Keys of X, Y and Z closer than this many frames share one frame. 0 = each channel on its own")

    @classmethod
    def poll(cls, context):
        c = _ctx_path(context)
        return c is not None and path.can_drive(c)

    def invoke(self, context, event):
        s = _ctx_path(context).nkpath
        self.tolerance, self.merge = s.bake_tolerance, s.bake_merge
        return self.execute(context)

    def execute(self, context):
        c = _ctx_path(context)
        s = c.nkpath
        s.bake_tolerance, s.bake_merge = self.tolerance, self.merge
        was_pose = context.mode == "POSE"
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        n_frames = max(1, s.written_end - s.written_start + 1)
        counts = path.bake(c, self.tolerance, self.merge)
        _restore_pose(context, c, was_pose)
        if counts is None:
            self.report({"WARNING"}, "Nothing to bake.")
            return {"CANCELLED"}
        self.report({"INFO"}, f"Baked: X {counts[0]}, Y {counts[1]}, Z {counts[2]} keys (was {n_frames} per channel). "
                              "The curve is now a reference.")
        return {"FINISHED"}


def _trail_path(context):
    """The active path, or the path of the selected object/bone (driving or already baked)."""
    c = _active_path(context)
    if c is not None:
        return c
    ob, bone = anim.target_from_context(context)
    return path_for(ob, bone) if ob is not None else None


class NKPATH_OT_make_trail(bpy.types.Operator):
    bl_idname = "nkpath.make_trail"
    bl_label = "Make Trail"
    bl_description = ("Copy the path as a new curve with a Geometry Nodes trim, keyed with the same Progress keys: "
                      "the trail grows behind the object. Trail Length, Thickness and Taper are in its modifier")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        c = _trail_path(context)
        return c is not None and c.nkpath.target is not None

    def execute(self, context):
        c = _trail_path(context)
        new, msg = trail.make(c, context)
        self.report({"INFO"}, f"{msg} Object: {new.name}")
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
            with context.temp_override(active_object=ob, object=ob, selected_objects=[ob]):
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
    """The Progress slider (keyable)."""
    s = c.nkpath
    o = progress.owner(s.target, s.bone)
    if o is None or progress.PROP not in o:
        return
    row = layout.row()
    row.scale_y = 1.3
    row.prop(o, f'["{progress.PROP}"]', text="Progress", slider=True)


def _path_header(layout, c):
    """Color and Always Show for a path, in one row."""
    row = layout.row(align=True)
    row.prop(c.nkpath, "color", text="")
    row.prop(c.nkpath, "pinned", text="Always Show", toggle=True, icon="PINNED" if c.nkpath.pinned else "UNPINNED")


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
            with context.temp_override(active_object=c, object=c, selected_objects=[c]):
                bpy.ops.object.mode_set(mode="EDIT")
            return {"FINISHED"}
        s = c.nkpath
        ob = s.target
        ob.hide_set(False)
        ob.select_set(True)
        vl.objects.active = ob
        if s.bone and ob.type == "ARMATURE":
            with context.temp_override(active_object=ob, object=ob, selected_objects=[ob]):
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
    bl_category = "Nakan Motion Path"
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
            box.label(text=act.name, icon="CURVE_BEZCURVE")
            box.operator("nkpath.convert", icon="CON_FOLLOWPATH")
            return
        ob, bone = anim.target_from_context(context)
        if ob is None:
            layout.label(text="Select an object, or a bone in Pose Mode", icon="INFO")
            return
        self.draw_target(layout, context, ob, bone)

    def draw_target(self, layout, context, ob, bone):
        c = path_for(ob, bone)
        name = anim.label(ob, bone)
        icon = "BONE_DATA" if bone else "OBJECT_DATA"
        box = layout.box()
        box.label(text=name, icon=icon)
        if c is not None and path.can_drive(c):
            box.label(text=c.name, icon="CURVE_BEZCURVE")
            draw_progress(box, context, c)
            _path_header(box, c)
            s = c.nkpath
            if s.space == "PARENT":
                box.prop(s, "freeze_parent", icon="FREEZE" if s.freeze_parent else "PINNED")
            row = layout.row()
            row.scale_y = 1.2
            row.operator("nkpath.edit_path", text="Edit Path  (Alt+Tab)", icon="EDITMODE_HLT")
            if s.rough_action is not None:
                layout.operator("nkpath.restore", text="Restore Keys", icon="LOOP_BACK")
            return
        if c is not None:
            box.label(text=c.name, icon="CURVE_BEZCURVE")
            box.operator("nkpath.make_trail", icon="GEOMETRY_NODES")
        sc = context.scene
        if anim.has_parent(ob, bone):
            col = box.column(align=True)
            col.label(text=f"Parent: {_parent_label(ob, bone)}", icon="LINKED")
            col.row().prop(sc, "nkpath_new_space", expand=True)
        col = layout.column()
        col.scale_y = 1.4
        moving = anim.action_frame_range(ob, bone) is not None
        text = "Location Keys → Motion Path" if moving else "New Motion Path (no keys yet)"
        op = col.operator("nkpath.create", text=text, icon="CURVE_BEZCURVE")
        op.space = sc.nkpath_new_space

    def draw_path(self, layout, context, c):
        s = c.nkpath
        box = layout.box()
        if s.target is None:
            box.label(text="No target", icon="ERROR")
        else:
            where = "Local" if s.space == "PARENT" else "World"
            box.label(text=f"Drives {anim.label(s.target, s.bone)}  ·  {where}",
                      icon="BONE_DATA" if s.bone else "OBJECT_DATA")
        _path_header(box, c)
        if path.can_drive(c):
            if s.space == "PARENT":
                box.prop(s, "freeze_parent", icon="FREEZE" if s.freeze_parent else "PINNED")
        else:
            box.label(text="Not driving" if s.linked else "Reference only", icon="ERROR" if s.linked else "UNLINKED")
            col = box.column(align=True)
            col.prop(s, "target", text="Target")
            if s.target and s.target.type == "ARMATURE":
                col.prop_search(s, "bone", s.target.pose, "bones", text="Bone")
            box.operator("nkpath.relink", icon="LINKED")
        if s.target is not None:
            row = layout.row()
            row.scale_y = 1.2
            row.operator("nkpath.edit_path", text=f"Back to {s.bone or s.target.name}  (Alt+Tab)", icon="LOOP_BACK")
        row = layout.row(align=True)
        row.operator("nkpath.select_target", icon="RESTRICT_SELECT_OFF")
        if s.linked and s.rough_action is not None:
            row.operator("nkpath.restore", text="Restore Keys", icon="LOOP_BACK")


class _PathSub:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Nakan Motion Path"
    bl_parent_id = "NKPATH_PT_main"

    @classmethod
    def poll(cls, context):
        return _ctx_path(context) is not None


class NKPATH_PT_shape(_PathSub, bpy.types.Panel):
    bl_label = "Shape"

    def draw(self, context):
        layout = self.layout
        text = "Smooth Selected Points" if context.mode == "EDIT_CURVE" else "Smooth Points"
        op = layout.operator("nkpath.smooth", text=text, icon="MOD_SMOOTH")
        op.mode = "POINTS"


class NKPATH_PT_timing(_PathSub, bpy.types.Panel):
    bl_label = "Timing (Progress)"

    def draw(self, context):
        layout = self.layout
        c = _ctx_path(context)
        s = c.nkpath
        if not path.can_drive(c):
            layout.label(text="Not driving", icon="UNLINKED")
            return
        if _active_path(context) is not None:
            draw_progress(layout, context, c)
        col = layout.column(align=True)
        col.prop(s, "frame_start", text="Frame Start")
        col.prop(s, "frame_end", text="End")
        col = layout.column(align=True)
        col.operator("nkpath.even_speed", icon="IPO_LINEAR")
        col.operator("nkpath.match_timing", icon="KEYFRAME")


class NKPATH_PT_rotation(_PathSub, bpy.types.Panel):
    bl_label = "Rotate Along Path"

    def draw_header(self, context):
        self.layout.prop(_ctx_path(context).nkpath, "follow_curve", text="")

    def draw(self, context):
        layout = self.layout
        s = _ctx_path(context).nkpath
        col = layout.column()
        col.active = s.follow_curve
        row = col.row(align=True)
        row.label(text="Forward")
        row.prop(s, "forward_axis", text="")
        row = col.row(align=True)
        row.label(text="Up")
        row.prop(s, "up_axis", text="")
        if s.follow_curve and s.forward_axis.strip("-") == s.up_axis.strip("-"):
            layout.label(text="Forward and Up are the same axis", icon="ERROR")


class NKPATH_PT_bake(_PathSub, bpy.types.Panel):
    bl_label = "Bake"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        c = _ctx_path(context)
        s = c.nkpath
        col = layout.column(align=True)
        col.prop(s, "bake_tolerance")
        col.prop(s, "bake_merge")
        row = layout.row()
        row.scale_y = 1.2
        row.operator("nkpath.bake", icon="ACTION")


class NKPATH_PT_trail(_PathSub, bpy.types.Panel):
    bl_label = "Trail (Geometry Nodes)"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        self.layout.operator("nkpath.make_trail", icon="GEOMETRY_NODES")



class NKPATH_PT_options(_PathSub, bpy.types.Panel):
    bl_label = "Options"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        s = _ctx_path(context).nkpath
        col = layout.column(align=True)
        col.prop(s, "show_frames", text="Frame Dots")
        col.prop(s, "only_with_target")
        col.prop(s, "pinned")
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
                           ("KEY_HLT", "I over Progress: key it")):
            col.label(text=text, icon=icon)


classes = (NKPATH_Settings, NKPATH_OT_create, NKPATH_OT_update, NKPATH_OT_even_speed, NKPATH_OT_match_timing,
           NKPATH_OT_select_path, NKPATH_OT_edit_path,
           NKPATH_OT_convert, NKPATH_OT_restore, NKPATH_OT_relink, NKPATH_OT_smooth, NKPATH_OT_bake, NKPATH_OT_make_trail, NKPATH_OT_select_target,
           NKPATH_PT_main, NKPATH_PT_shape, NKPATH_PT_timing, NKPATH_PT_rotation, NKPATH_PT_bake, NKPATH_PT_trail, NKPATH_PT_options,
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
