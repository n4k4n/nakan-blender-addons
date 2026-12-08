# SPDX-License-Identifier: GPL-3.0-or-later
"""Nakan Motion Tools: an After Effects-style speed graph and keyframe tools in the
sidebar (N) of the Dope Sheet and the Graph Editor."""

import time

import bpy
from bpy.props import (BoolProperty, EnumProperty, FloatProperty, IntProperty, PointerProperty)

from . import core, graph, rowfx, tools

CATEGORY = "Nakan Motion"


# ---------------------------------------------------------------- live fields
def _model():
    return core.model_cached(bpy.context)


def _invalidate():
    core.invalidate()


def _get_side(seg_index_last, side, what):
    def get(self):
        m = _model()
        if not m.ok:
            return 0.0
        sg = m.segs[-1] if seg_index_last else m.segs[0]
        infl, sp = sg.read(side)
        return infl * 100.0 if what == "infl" else sp
    return get


def _set_side(seg_index_last, side, what):
    def set_(self, value):
        _invalidate()
        m = core.build_model(bpy.context)
        if not m.ok:
            return
        j = len(m.segs) - 1 if seg_index_last else 0
        if what == "infl":
            m.apply(j, side, infl=value / 100.0)
            if self.symmetric:
                m.apply(j, "in" if side == "out" else "out", infl=value / 100.0)
        else:
            m.apply(j, side, speed=value)
            if self.symmetric:
                m.apply(j, "in" if side == "out" else "out", speed=value)
        _invalidate()
        core.tag_redraw()
    return set_


class NakanMotionSettings(bpy.types.PropertyGroup):
    graph_mode: EnumProperty(name="Graph", items=[
        ("SPEED", "Speed", "Speed graph: easing between the selected keys", "IPO_EASE_IN_OUT", 0),
        ("CASCADE", "Cascade", "Offset curve: how the keys of each object/bone are staggered", "NLA", 1)],
        default="SPEED")
    graph_rows: IntProperty(name="Graph Height", default=7, min=4, max=20)
    symmetric: BoolProperty(name="Symmetric", default=False,
                            description="Edit in and out together (Alt while dragging inverts this)")

    out_influence: FloatProperty(name="Out", description="Outgoing influence of the first key (%)",
                                 min=0.1, max=100.0, precision=1, subtype="PERCENTAGE",
                                 get=_get_side(False, "out", "infl"), set=_set_side(False, "out", "infl"))
    in_influence: FloatProperty(name="In", description="Incoming influence of the last key (%)",
                                min=0.1, max=100.0, precision=1, subtype="PERCENTAGE",
                                get=_get_side(True, "in", "infl"), set=_set_side(True, "in", "infl"))
    out_speed: FloatProperty(name="Out Speed", description="Speed leaving the first key, in multiples of the average speed (0 = eased)",
                             soft_min=-2.0, soft_max=4.0, step=5, precision=2,
                             get=_get_side(False, "out", "speed"), set=_set_side(False, "out", "speed"))
    in_speed: FloatProperty(name="In Speed", description="Speed arriving at the last key, in multiples of the average speed (0 = eased)",
                            soft_min=-2.0, soft_max=4.0, step=5, precision=2,
                            get=_get_side(True, "in", "speed"), set=_set_side(True, "in", "speed"))

    cascade_x1: FloatProperty(default=0.42, min=0.0, max=1.0)
    cascade_y1: FloatProperty(default=0.0, soft_min=-0.5, soft_max=1.5)
    cascade_x2: FloatProperty(default=0.58, min=0.0, max=1.0)
    cascade_y2: FloatProperty(default=1.0, soft_min=-0.5, soft_max=1.5)
    cascade_frames: FloatProperty(name="Frames", default=2.0, min=0.0, soft_max=100.0, step=100, precision=1,
                                  description="Offset between items (Per Item) or for the whole cascade")
    cascade_per_item: BoolProperty(name="Per Item", default=True,
                                   description="Frames between two items; off: frames for the whole cascade")
    cascade_order: EnumProperty(name="Order", items=[
        ("SELECTION", "Selection Order", "The order you selected the objects or bones"),
        ("NAME", "Name", "Alphabetical"),
        ("TIME", "Current Time", "Keep the current order in time"),
        ("RANDOM", "Random", "Shuffled (change the seed for another order)")], default="SELECTION")
    cascade_reverse: BoolProperty(name="Reverse", default=False, description="Reverse the order")
    cascade_seed: IntProperty(name="Seed", default=0, min=0)
    cascade_align: BoolProperty(name="Align Starts", default=True,
                                description="Start every item from the earliest key before staggering (clicking again gives the same result); off: add the offsets to where the keys are now")
    cascade_round: BoolProperty(name="Whole Frames", default=True, description="Round the offsets to whole frames")

    time_frames: FloatProperty(name="Frames", default=1.0, min=0.0, soft_max=1000.0, step=100, precision=0,
                               description="Frames to add or remove (accepts expressions like 12*2)")
    paste_at: EnumProperty(name="Paste At", default="PLAYHEAD", items=[
        ("PLAYHEAD", "At Playhead", "The first copied key lands on the playhead"),
        ("SAME", "Same Frames", "Keys go to the same frames they were copied from"),
    ], description="Where Paste and Paste Flipped put the keys")
    time_scope: EnumProperty(name="Scope", items=[
        ("ALL", "Whole Scene", "Every animated object, material, world..."),
        ("VISIBLE", "Shown Channels", "Only what the editor shows (Only Show Selected, hidden...)")], default="ALL")
    time_markers: BoolProperty(name="Markers", default=True, description="Move the timeline markers too")
    time_nla: BoolProperty(name="NLA Strips", default=False, description="Move the NLA strips too")
    time_range: BoolProperty(name="Scene End", default=False, description="Extend/shrink the scene end with the keys after the playhead")


# ---------------------------------------------------------------- small operators
class NMT_OT_cascade_preset(bpy.types.Operator):
    """Shape of the cascade curve"""
    bl_idname = "nakan_motion.cascade_preset"
    bl_label = "Cascade Curve"
    bl_options = {"REGISTER", "UNDO", "INTERNAL"}
    preset: EnumProperty(items=[("LINEAR", "Linear", "Same offset between every item"),
                                ("IN", "Ease In", "Starts close, spreads at the end"),
                                ("OUT", "Ease Out", "Spreads at the start, bunches at the end"),
                                ("INOUT", "Ease In Out", "Close at both ends")])

    def execute(self, context):
        st = context.scene.nakan_motion
        st.cascade_x1, st.cascade_y1, st.cascade_x2, st.cascade_y2 = {
            "LINEAR": (0.0, 0.0, 1.0, 1.0), "IN": (0.55, 0.0, 1.0, 0.45),
            "OUT": (0.0, 0.55, 0.45, 1.0), "INOUT": (0.42, 0.0, 0.58, 1.0)}[self.preset]
        core.tag_redraw()
        return {"FINISHED"}


# ---------------------------------------------------------------- panels
class _Base:
    bl_region_type = "UI"
    bl_category = CATEGORY


class _MotionPanel(_Base):
    bl_label = "Nakan Motion"
    bl_order = 0

    def draw_header_preset(self, context):
        self.layout.prop(context.scene.nakan_motion, "graph_mode", expand=True, icon_only=True)

    def draw(self, context):
        st = context.scene.nakan_motion
        graph._shown[context.region.as_pointer()] = True
        layout = self.layout
        g = layout.column()
        g.scale_y = st.graph_rows
        g.label(text="")  # space for the graph (drawn on top)
        if st.graph_mode == "CASCADE":
            self._cascade(layout, st)
        else:
            self._speed(context, layout, st)

    def _speed(self, context, layout, st):
        m = _model()
        row = layout.row(align=True)
        sub = row.row(align=True)
        sub.enabled = m.ok
        sub.prop(st, "out_influence", text="")
        mid = row.row(align=True)
        mid.scale_x = 1.15
        for mode, icon in (("AUTO", "IPO_BEZIER"), ("LINEAR", "IPO_LINEAR"), ("HOLD", "IPO_CONSTANT")):
            mid.operator("nakan_motion.interpolation", text="", icon=icon).mode = mode
        sub = row.row(align=True)
        sub.enabled = m.ok
        sub.prop(st, "in_influence", text="")
        row = layout.row(align=True)
        sub = row.row(align=True)
        sub.enabled = m.ok
        sub.prop(st, "out_speed", text="")
        row.prop(st, "symmetric", text="", icon="LINKED" if st.symmetric else "UNLINKED")
        sub = row.row(align=True)
        sub.enabled = m.ok
        sub.prop(st, "in_speed", text="")

    def _cascade(self, layout, st):
        row = layout.row(align=True)
        for p, icon in (("LINEAR", "IPO_LINEAR"), ("IN", "IPO_EASE_IN"), ("OUT", "IPO_EASE_OUT"), ("INOUT", "IPO_EASE_IN_OUT")):
            row.operator("nakan_motion.cascade_preset", text="", icon=icon).preset = p
        row = layout.row(align=True)
        row.prop(st, "cascade_frames")
        row.prop(st, "cascade_per_item", toggle=True)
        row = layout.row(align=True)
        row.prop(st, "cascade_order", text="")
        if st.cascade_order == "RANDOM":
            row.prop(st, "cascade_seed", text="")
        row.prop(st, "cascade_reverse", text="", icon="ARROW_LEFTRIGHT")
        row = layout.row(align=True)
        row.prop(st, "cascade_align", toggle=True)
        row.prop(st, "cascade_round", toggle=True)
        row = layout.row()
        row.scale_y = 1.3
        row.operator("nakan_motion.cascade", icon="NLA")


class _KeysPanel(_Base):
    bl_label = "Nakan Keys"
    bl_order = 1
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        col = layout.column(align=True)
        row = col.row(align=True)
        row.operator("nakan_motion.easy_ease", text="Easy Ease", icon="IPO_EASE_IN_OUT").side = "BOTH"
        row = col.row(align=True)
        row.operator("nakan_motion.easy_ease", text="Ease In", icon="IPO_EASE_IN").side = "IN"
        row.operator("nakan_motion.easy_ease", text="Ease Out", icon="IPO_EASE_OUT").side = "OUT"
        col = layout.column(align=True)
        row = col.row(align=True)
        row.operator("nakan_motion.clone", text="Clone", icon="DUPLICATE").mirror = False
        row.operator("nakan_motion.clone", text="Clone Mirror", icon="MOD_MIRROR").mirror = True
        col.operator("nakan_motion.reverse", text="Time-Reverse", icon="ARROW_LEFTRIGHT")
        col = layout.column(align=True)
        row = col.row(align=True)
        row.operator("nakan_motion.copy_keys", text="Copy", icon="COPYDOWN")
        row.operator("nakan_motion.paste_keys", text="Paste", icon="PASTEDOWN").flipped = False
        row.operator("nakan_motion.paste_keys", text="Flipped", icon="PASTEFLIPDOWN").flipped = True
        col.prop(context.scene.nakan_motion, "paste_at", text="")
        layout.label(text="Align")
        row = layout.row(align=True)
        row.operator("nakan_motion.align", text="Start", icon="ALIGN_LEFT").to = "PLAYHEAD"
        row.operator("nakan_motion.align", text="End", icon="ALIGN_RIGHT").to = "PLAYHEAD_END"
        row.operator("nakan_motion.align", text="Left", icon="ANCHOR_LEFT").to = "LEFT"
        row.operator("nakan_motion.align", text="Right", icon="ANCHOR_RIGHT").to = "RIGHT"
        layout.operator("nakan_motion.delete_static", icon="TRASH")


class _EasePanel(_Base):
    bl_label = "Nakan Ease Copy"
    bl_order = 2
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        layout = self.layout
        row = layout.row(align=True)
        row.operator("nakan_motion.copy_ease", text="Copy", icon="COPYDOWN")
        sub = row.row(align=True)
        sub.operator("nakan_motion.paste_ease", text="Paste", icon="PASTEDOWN").side = "BOTH"
        sub.operator("nakan_motion.paste_ease", text="In").side = "IN"
        sub.operator("nakan_motion.paste_ease", text="Out").side = "OUT"
        row = layout.row(align=True)
        row.operator("nakan_motion.copy_values", text="Copy Values", icon="COPYDOWN")
        row.operator("nakan_motion.paste_values", text="Paste Values", icon="PASTEDOWN")


class _TimePanel(_Base):
    bl_label = "Nakan Time Offset"
    bl_order = 3
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        st = context.scene.nakan_motion
        layout = self.layout
        row = layout.row(align=True)
        row.scale_y = 1.2
        b = row.operator("nakan_motion.time_offset", text="", icon="REW")
        b.where, b.sign = "BEFORE", -1
        b = row.operator("nakan_motion.time_offset", text="", icon="FF")
        b.where, b.sign = "BEFORE", 1
        row.prop(st, "time_frames", text="")
        b = row.operator("nakan_motion.time_offset", text="", icon="REW")
        b.where, b.sign = "AFTER", -1
        b = row.operator("nakan_motion.time_offset", text="", icon="FF")
        b.where, b.sign = "AFTER", 1
        row = layout.row(align=True)
        row.label(text="Before")
        r = row.row()
        r.alignment = "RIGHT"
        r.label(text="After")
        row = layout.row(align=True)
        row.prop(st, "time_scope", text="")
        row.prop(st, "time_markers", text="", icon="MARKER_HLT")
        row.prop(st, "time_nla", text="", icon="NLA")
        row.prop(st, "time_range", text="", icon="PREVIEW_RANGE")
        info = tools.selection_info(context)
        if info:
            frames, keys, items = info
            layout.label(text="Selection: %g frames · %d keys · %d items" % (round(frames, 2), keys, items), icon="TIME")


class NMT_PT_rows_dope(bpy.types.Panel):
    bl_space_type = "DOPESHEET_EDITOR"
    bl_region_type = "UI"
    bl_category = CATEGORY
    bl_label = "Nakan Rows"
    bl_idname = "NMT_PT_rows_dope"
    bl_order = 4
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        prefs = context.preferences.addons[__package__].preferences
        layout = self.layout
        row = layout.row(align=True)
        row.prop(prefs, "clean_rows", toggle=True, icon="ALIGN_JUSTIFY")
        sub = row.row(align=True)
        sub.active = prefs.clean_rows
        sub.prop(prefs, "keep_summary", text="", icon="PRESET")
        row = layout.row(align=True)
        row.prop(prefs, "object_gaps", toggle=True, icon="ALIGN_TOP")
        sub = row.row(align=True)
        sub.active = prefs.object_gaps
        sub.prop(prefs, "gap_darkness", text="")
        why = rowfx.status(context.area)
        if why and (prefs.clean_rows or prefs.object_gaps) and context.space_data.mode in rowfx.SPACES:
            layout.label(text="Off here: " + why, icon="INFO")


def _make(base, space, suffix):
    name = "NMT_PT_%s_%s" % (base.__name__.strip("_").lower(), suffix)
    return type(name, (base, bpy.types.Panel), {"bl_space_type": space, "bl_idname": name})


PANELS = []
for _space, _sfx in (("DOPESHEET_EDITOR", "dope"), ("GRAPH_EDITOR", "graph")):
    for _b in (_MotionPanel, _KeysPanel, _EasePanel, _TimePanel):
        PANELS.append(_make(_b, _space, _sfx))
PANELS.append(NMT_PT_rows_dope)


# ---------------------------------------------------------------- preferences / keys
class NakanMotionPrefs(bpy.types.AddonPreferences):
    bl_idname = __package__
    ae_keys: BoolProperty(name="After Effects shortcuts (F9 / Shift F9 / Ctrl Shift F9)", default=True,
                          description="Easy Ease, Ease In and Ease Out on F9 in the Dope Sheet and Graph Editor",
                          update=lambda self, ctx: (_keys_off(), _keys_on()))

    clean_rows: BoolProperty(name="Clean Rows", default=True,
                             description="In the Dope Sheet, an open row (object, action, group...) hides its keys and "
                                         "can't be clicked: each key shows only once, on the deepest open row",
                             update=lambda self, ctx: rowfx.tag_redraw())
    keep_summary: BoolProperty(name="Keep Summary", default=True,
                               description="The Summary row keeps its keys even when open, to move everything at once",
                               update=lambda self, ctx: rowfx.tag_redraw())
    object_gaps: BoolProperty(name="Object Gaps", default=True,
                              description="A dark divider above each object in the Dope Sheet, to tell the objects apart "
                                          "when they are open",
                              update=lambda self, ctx: rowfx.tag_redraw())
    gap_darkness: IntProperty(name="Darkness", default=120, min=5, max=120, subtype="FACTOR",
                              description="How dark the divider between objects is",
                              update=lambda self, ctx: rowfx.tag_redraw())

    def draw(self, context):
        self.layout.prop(self, "ae_keys")
        col = self.layout.column(heading="Dope Sheet")
        col.prop(self, "clean_rows")
        sub = col.row()
        sub.active = self.clean_rows
        sub.prop(self, "keep_summary")
        col.prop(self, "object_gaps")


_kmis = []


def _keys_on():
    kc = bpy.context.window_manager.keyconfigs.addon
    try:
        prefs = bpy.context.preferences.addons[__package__].preferences
        if not prefs.ae_keys:
            return
    except Exception:
        pass
    if not kc:
        return
    for name, space in (("Dopesheet", "DOPESHEET_EDITOR"), ("Graph Editor", "GRAPH_EDITOR")):
        km = kc.keymaps.new(name=name, space_type=space)
        for side, shift, ctrl in (("BOTH", False, False), ("IN", True, False), ("OUT", True, True)):
            kmi = km.keymap_items.new("nakan_motion.easy_ease", "F9", "PRESS", shift=shift, ctrl=ctrl)
            kmi.properties.side = side
            _kmis.append((km, kmi))


def _keys_off():
    for km, kmi in _kmis:
        try:
            km.keymap_items.remove(kmi)
        except Exception:
            pass
    _kmis.clear()


def _redraw_on_change(scene, depsgraph=None):
    _invalidate()


CLASSES = [NakanMotionSettings, NMT_OT_cascade_preset, NakanMotionPrefs] + PANELS


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    bpy.types.Scene.nakan_motion = PointerProperty(type=NakanMotionSettings)
    tools.register()
    graph.register()
    rowfx.register()
    _keys_on()
    if _redraw_on_change not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(_redraw_on_change)


def unregister():
    if _redraw_on_change in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_redraw_on_change)
    _keys_off()
    rowfx.unregister()
    graph.unregister()
    tools.unregister()
    del bpy.types.Scene.nakan_motion
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
