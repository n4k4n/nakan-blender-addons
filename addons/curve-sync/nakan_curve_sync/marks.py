"""Sync Curves: channels marked in a scene so they can be shown in the VSE."""

import bpy

from .core import action_fcurves, _split_path


AXIS_LETTERS = {
    "location": "XYZ", "delta_location": "XYZ",
    "rotation_euler": "XYZ", "delta_rotation_euler": "XYZ",
    "scale": "XYZ", "delta_scale": "XYZ",
    "rotation_quaternion": "WXYZ", "delta_rotation_quaternion": "WXYZ",
    "rotation_axis_angle": "WXYZ",
    "color": "RGBA", "default_value": "XYZW",
}


def redraw_all(self=None, context=None):
    wm = bpy.context.window_manager
    for win in wm.windows:
        for area in win.screen.areas:
            if area.type in {"GRAPH_EDITOR", "SEQUENCE_EDITOR", "DOPESHEET_EDITOR"}:
                area.tag_redraw()


class NKCS_Curve(bpy.types.PropertyGroup):
    id: bpy.props.PointerProperty(type=bpy.types.ID)
    data_path: bpy.props.StringProperty()
    array_index: bpy.props.IntProperty()
    show: bpy.props.BoolProperty(
        name="Show", default=True, update=redraw_all,
        description="Show this curve on scene strips in the Video Sequencer")
    color: bpy.props.FloatVectorProperty(
        name="Color", subtype="COLOR", size=3, min=0.0, max=1.0,
        default=(1.0, 0.6, 0.2), update=redraw_all)


def curve_label(item):
    idb = item.id
    if idb is None:
        return "(missing) " + item.data_path
    path = item.data_path
    owner_path, prop = _split_path(path)
    parts = []
    if path.startswith('pose.bones["'):
        parts.append(path[len('pose.bones["'):].split('"]', 1)[0])
    elif path.startswith('key_blocks["'):
        parts.append(path[len('key_blocks["'):].split('"]', 1)[0])
    if prop is None:
        name = path[path.rfind('["') + 2:-2]
    else:
        name = prop.replace("_", " ").title()
        try:
            owner = idb.path_resolve(owner_path) if owner_path else idb
            name = owner.bl_rna.properties[prop].name or name
            alen = getattr(owner.bl_rna.properties[prop], "array_length", 0) or 0
        except Exception:
            alen = 0
        if alen > 1:
            letters = AXIS_LETTERS.get(prop)
            if letters and item.array_index < len(letters):
                name = f"{letters[item.array_index]} {name}"
            else:
                name = f"{name} [{item.array_index}]"
    parts.append(name)
    return f"{idb.name}: " + " › ".join(parts)


def find_mark(scene, idb, path, index):
    for i, m in enumerate(scene.nkcs_curves):
        if m.id == idb and m.data_path == path and m.array_index == index:
            return i
    return -1


def _id_collections():
    d = bpy.data
    for name in ("objects", "meshes", "shape_keys", "materials", "cameras", "lights",
                 "curves", "armatures", "worlds", "node_groups", "grease_pencils",
                 "scenes", "textures", "particles", "hair_curves", "lattices",
                 "metaballs", "speakers", "volumes", "pointclouds", "linestyles",
                 "masks", "movieclips", "cache_files"):
        coll = getattr(d, name, None)
        if coll is not None:
            yield coll


def fcurve_owners(fc):
    """Datablocks animated by this F-Curve (the IDs that use its action/slot)."""
    act = fc.id_data
    if not isinstance(act, bpy.types.Action):
        return []
    slot = None
    for layer in getattr(act, "layers", []):
        for strip in layer.strips:
            for cb in strip.channelbags:
                for f in cb.fcurves:
                    if f == fc:
                        slot = cb.slot
                        break
    owners = []
    if slot is not None:
        try:
            owners = list(slot.users())
        except Exception:
            owners = []
    if not owners:
        for coll in _id_collections():
            for idb in coll:
                ad = getattr(idb, "animation_data", None)
                if ad is None:
                    continue
                if ad.action == act:
                    owners.append(idb)
                    continue
                for t in ad.nla_tracks:
                    if any(s.action == act for s in t.strips):
                        owners.append(idb)
                        break
    return owners


def selected_fcurves(context):
    fcs = getattr(context, "selected_visible_fcurves", None)
    if fcs is None:
        fcs = getattr(context, "selected_editable_fcurves", None)
    return [fc for fc in (fcs or []) if isinstance(fc.id_data, bpy.types.Action)]


def _channel_color(fc):
    c = tuple(fc.color)
    if max(c) < 0.05:
        return (1.0, 0.6, 0.2)
    return tuple(min(1.0, v * 0.6 + 0.4) for v in c)


class NKCS_OT_mark(bpy.types.Operator):
    bl_idname = "nkcs.mark_curves"
    bl_label = "Mark as Sync Curves"
    bl_description = ("Mark the selected channels so they can be shown on this scene's "
                      "strips in the Video Sequencer")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return bool(selected_fcurves(context))

    def execute(self, context):
        scene = context.scene
        added = 0
        for fc in selected_fcurves(context):
            for idb in fcurve_owners(fc):
                if find_mark(scene, idb, fc.data_path, fc.array_index) >= 0:
                    continue
                m = scene.nkcs_curves.add()
                m.id = idb
                m.data_path = fc.data_path
                m.array_index = fc.array_index
                m.color = _channel_color(fc)
                added += 1
        scene.nkcs_curves_index = len(scene.nkcs_curves) - 1
        self.report({"INFO"}, f"{added} sync curve(s) added to '{scene.name}'")
        redraw_all()
        return {"FINISHED"}


class NKCS_OT_unmark(bpy.types.Operator):
    bl_idname = "nkcs.unmark_curves"
    bl_label = "Unmark Sync Curves"
    bl_description = "Remove the selected channels from this scene's Sync Curves"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return bool(selected_fcurves(context))

    def execute(self, context):
        scene = context.scene
        removed = 0
        for fc in selected_fcurves(context):
            for idb in fcurve_owners(fc):
                i = find_mark(scene, idb, fc.data_path, fc.array_index)
                if i >= 0:
                    scene.nkcs_curves.remove(i)
                    removed += 1
        scene.nkcs_curves_index = min(scene.nkcs_curves_index, len(scene.nkcs_curves) - 1)
        self.report({"INFO"}, f"{removed} sync curve(s) removed")
        redraw_all()
        return {"FINISHED"}


class NKCS_OT_remove(bpy.types.Operator):
    bl_idname = "nkcs.remove_curve"
    bl_label = "Remove Sync Curve"
    bl_description = "Remove this curve from the scene's Sync Curves"
    bl_options = {"REGISTER", "UNDO", "INTERNAL"}

    scene_name: bpy.props.StringProperty()
    index: bpy.props.IntProperty()

    def execute(self, context):
        scene = bpy.data.scenes.get(self.scene_name) or context.scene
        if 0 <= self.index < len(scene.nkcs_curves):
            scene.nkcs_curves.remove(self.index)
            scene.nkcs_curves_index = min(scene.nkcs_curves_index, len(scene.nkcs_curves) - 1)
        redraw_all()
        return {"FINISHED"}


def marked_pairs(scene, only_index=-1):
    """[(fcurve, mark)] for the F-Curves (active action and NLA strips)
    that drive the scene's Sync Curves."""
    out = []
    seen = set()
    for i, m in enumerate(scene.nkcs_curves):
        if only_index >= 0 and i != only_index:
            continue
        idb = m.id
        ad = getattr(idb, "animation_data", None) if idb is not None else None
        if ad is None:
            continue
        actions = []
        if ad.action is not None:
            actions.append((ad.action, ad.action_slot))

        def strips(seq):
            for st in seq:
                if st.type == "META":
                    yield from strips(st.strips)
                elif st.action is not None:
                    yield st
        for t in ad.nla_tracks:
            for st in strips(t.strips):
                actions.append((st.action, st.action_slot))
        for act, slot in actions:
            for fc in action_fcurves(act, slot):
                if fc.data_path == m.data_path and fc.array_index == m.array_index \
                        and fc.as_pointer() not in seen:
                    seen.add(fc.as_pointer())
                    out.append((fc, m))
    return out


def marked_fcurves(scene, only_index=-1):
    """{fcurve pointer: mark}"""
    return {fc.as_pointer(): m for fc, m in marked_pairs(scene, only_index)}


def editor_fcurves(context):
    fcs = getattr(context, "visible_fcurves", None)
    if fcs is None:
        fcs = getattr(context, "editable_fcurves", None)
    return [fc for fc in (fcs or []) if isinstance(fc.id_data, bpy.types.Action)]


class NKCS_OT_toggle(bpy.types.Operator):
    bl_idname = "nkcs.toggle_curves"
    bl_label = "Toggle Sync Curves"
    bl_description = ("Mark the selected channels as Sync Curves, or unmark them "
                      "if they are all marked already")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return bool(selected_fcurves(context))

    def execute(self, context):
        scene = context.scene
        pairs = [(idb, fc) for fc in selected_fcurves(context) for idb in fcurve_owners(fc)]
        if pairs and all(find_mark(scene, i, f.data_path, f.array_index) >= 0 for i, f in pairs):
            return bpy.ops.nkcs.unmark_curves()
        return bpy.ops.nkcs.mark_curves()


class NKCS_OT_select(bpy.types.Operator):
    bl_idname = "nkcs.select_curves"
    bl_label = "Select Sync Curves"
    bl_description = ("Select the channels marked as Sync Curves in this scene "
                      "(Shift: add to the selection)")
    bl_options = {"REGISTER", "UNDO"}

    index: bpy.props.IntProperty(default=-1, options={"SKIP_SAVE"})
    extend: bpy.props.BoolProperty(default=False, options={"SKIP_SAVE"})

    @classmethod
    def poll(cls, context):
        return context.area is not None and context.area.type in {"GRAPH_EDITOR", "DOPESHEET_EDITOR"}

    def invoke(self, context, event):
        self.extend = self.extend or event.shift
        return self.execute(context)

    def execute(self, context):
        scene = context.scene
        if not self.extend:
            for fc in editor_fcurves(context):
                fc.select = False
        # select the objects that own the curves, so their channels show up
        # when the editor only shows selected objects
        owners = set()
        for i, m in enumerate(scene.nkcs_curves):
            if (self.index < 0 or i == self.index) and m.id is not None:
                owners.add(m.id.as_pointer())
        vl = context.view_layer
        for ob in vl.objects:
            data = getattr(ob, "data", None)
            keys = getattr(data, "shape_keys", None) if data is not None else None
            if ob.as_pointer() in owners or \
                    (data is not None and data.as_pointer() in owners) or \
                    (keys is not None and keys.as_pointer() in owners):
                try:
                    ob.select_set(True)
                except RuntimeError:
                    pass
        pairs = marked_pairs(scene, self.index)
        for fc, _m in pairs:
            fc.select = True
        if not pairs:
            self.report({"INFO"}, "No animated channels found for these Sync Curves")
        redraw_all()
        return {"FINISHED"}


class NKCS_OT_clear(bpy.types.Operator):
    bl_idname = "nkcs.clear_curves"
    bl_label = "Remove All Sync Curves"
    bl_description = "Unmark every Sync Curve of this scene"
    bl_options = {"REGISTER", "UNDO", "INTERNAL"}

    scene_name: bpy.props.StringProperty()

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(self, event)

    def execute(self, context):
        scene = bpy.data.scenes.get(self.scene_name) or context.scene
        n = len(scene.nkcs_curves)
        scene.nkcs_curves.clear()
        scene.nkcs_curves_index = -1
        self.report({"INFO"}, f"{n} sync curve(s) removed from '{scene.name}'")
        redraw_all()
        return {"FINISHED"}


class NKCS_UL_curves(bpy.types.UIList):
    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        row = layout.row(align=True)
        row.prop(item, "show", text="", emboss=False,
                 icon="HIDE_OFF" if item.show else "HIDE_ON")
        sub = row.row(align=True)
        sub.scale_x = 0.3
        sub.prop(item, "color", text="")
        row.label(text=curve_label(item), icon="NONE" if item.id else "ERROR")
        area = context.area
        if area is not None and area.type in {"GRAPH_EDITOR", "DOPESHEET_EDITOR"} \
                and data == context.scene:
            op = row.operator("nkcs.select_curves", text="", icon="RESTRICT_SELECT_OFF",
                              emboss=False)
            op.index = index
        op = row.operator("nkcs.remove_curve", text="", icon="X", emboss=False)
        op.scene_name = data.name
        op.index = index


def draw_curve_list(layout, scene, clear_text="Remove All"):
    layout.template_list("NKCS_UL_curves", "", scene, "nkcs_curves",
                         scene, "nkcs_curves_index", rows=3)
    if len(scene.nkcs_curves):
        op = layout.operator("nkcs.clear_curves", text=clear_text, icon="TRASH")
        op.scene_name = scene.name


def _channel_menu(self, context):
    self.layout.separator()
    self.layout.operator("nkcs.toggle_curves", icon="IPO_EASE_IN_OUT")
    self.layout.operator("nkcs.select_curves", icon="RESTRICT_SELECT_OFF")


classes = (NKCS_Curve, NKCS_OT_mark, NKCS_OT_unmark, NKCS_OT_remove, NKCS_OT_toggle,
           NKCS_OT_select, NKCS_OT_clear, NKCS_UL_curves)
_menus = ("GRAPH_MT_channel_context_menu", "DOPESHEET_MT_channel_context_menu",
          "GRAPH_MT_channel", "DOPESHEET_MT_channel")


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.nkcs_curves = bpy.props.CollectionProperty(type=NKCS_Curve)
    bpy.types.Scene.nkcs_curves_index = bpy.props.IntProperty(default=-1)
    for name in _menus:
        menu = getattr(bpy.types, name, None)
        if menu is not None:
            menu.append(_channel_menu)


def unregister():
    for name in _menus:
        menu = getattr(bpy.types, name, None)
        if menu is not None:
            try:
                menu.remove(_channel_menu)
            except Exception:
                pass
    del bpy.types.Scene.nkcs_curves_index
    del bpy.types.Scene.nkcs_curves
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
