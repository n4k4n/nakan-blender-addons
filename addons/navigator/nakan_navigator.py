bl_info = {
    "name": "Nakan Navigator",
    "description": "Menus at the mouse that organize loose lists into groups: scenes and view layers "
                   "everywhere, actions in the Dope Sheet, Graph Editor and NLA",
    "version": (2, 1, 1),
    "blender": (4, 0, 0),
    "category": "Interface",
}

import bpy
from bpy.types import Operator, Menu, AddonPreferences, PropertyGroup
from bpy.props import StringProperty, BoolProperty, EnumProperty, CollectionProperty, PointerProperty


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def visible_scenes():
    # Scenes whose name starts with "." are internal/hidden (e.g. SceneBoost)
    return [s for s in bpy.data.scenes if not s.name.startswith(".")]


def has_view_layers(sc):
    """True when the scene has more than the default single view layer."""
    return len(sc.view_layers) > 1


class NKSCENE_GroupItem(PropertyGroup):
    # Group registry (allows empty groups). Uses the default "name".
    parent: StringProperty(default="")


def group_items():
    """{name: item} for every registered group (may be empty)."""
    d = {}
    for s in bpy.data.scenes:
        for it in s.nk_groups:
            if it.name and it.name not in d:
                d[it.name] = it
    return d


def group_names():
    names = {s.nk_scene_group for s in visible_scenes() if s.nk_scene_group}
    names |= set(group_items())
    return sorted(names)


def register_group(name, parent=None):
    # Stored in every scene so the group doesn't vanish if a scene is deleted.
    # parent=None keeps the current parent; a string sets it.
    if parent is None:
        it = group_items().get(name)
        parent = it.parent if it else ""
    for s in bpy.data.scenes:
        found = False
        for it in s.nk_groups:
            if it.name == name:
                it.parent = parent
                found = True
        if not found:
            it = s.nk_groups.add()
            it.name = name
            it.parent = parent


def group_tree():
    """{group: parent group} (\"\" = top level). Missing parents and cycles go to the top."""
    items = group_items()
    names = set(group_names())
    tree = {}
    for n in names:
        p = items[n].parent if n in items else ""
        tree[n] = p if (p in names and p != n) else ""
    for n in names:
        seen, c = {n}, tree[n]
        while c:
            if c in seen:
                tree[n] = ""
                break
            seen.add(c)
            c = tree[c]
    return tree


def child_groups(tree, parent):
    return sorted(g for g, p in tree.items() if p == parent)


def group_and_descendants(tree, group):
    out, todo = set(), [group]
    while todo:
        g = todo.pop()
        if g not in out:
            out.add(g)
            todo.extend(child_groups(tree, g))
    return out


def group_path(tree, group):
    parts, g = [], group
    while g:
        parts.append(g)
        g = tree.get(g, "")
    return "  /  ".join(reversed(parts))


def unique_group_name(name):
    names = set(group_names())
    if name not in names:
        return name
    i = 1
    while f"{name}.{i:03d}" in names:
        i += 1
    return f"{name}.{i:03d}"


def group_pointer(group, items, scenes):
    """RNA pointer used to pass a group to a submenu: its registry item, or a member scene."""
    if group in items:
        return items[group]
    for s in scenes:
        if s.nk_scene_group == group:
            return s
    return None


def group_from_pointer(ptr):
    if ptr is None:
        return None
    if isinstance(ptr, bpy.types.Scene):
        return ptr.nk_scene_group or None
    return ptr.name or None


def unregister_group(name):
    for s in bpy.data.scenes:
        for i in reversed(range(len(s.nk_groups))):
            if s.nk_groups[i].name == name:
                s.nk_groups.remove(i)


def get_prefs():
    try:
        return bpy.context.preferences.addons[__name__].preferences
    except Exception:
        return None


def use_scene_submenus():
    p = get_prefs()
    return p.scene_submenus if p else False


def is_active(context, sc):
    return sc == context.window.scene


def draw_scene_item(layout, context, sc):
    icon = 'CHECKMARK' if is_active(context, sc) else 'SCENE_DATA'
    if use_scene_submenus():
        layout.context_pointer_set("nk_scene_ref", sc)
        layout.menu("NKSCENE_MT_scene", text=sc.name, icon=icon)
    elif has_view_layers(sc):
        layout.context_pointer_set("nk_scene_ref", sc)
        layout.menu("NKSCENE_MT_view_layers", text=sc.name, icon=icon)
    else:
        layout.operator("nk_scene.switch_to", text=sc.name, icon=icon).name = sc.name


def draw_view_layer_items(layout, context, sc):
    win = context.window
    for vl in sc.view_layers:
        active = is_active(context, sc) and win.view_layer == vl
        op = layout.operator("nk_scene.switch_to", text=vl.name,
                             icon='CHECKMARK' if active else 'RENDERLAYERS')
        op.name = sc.name
        op.view_layer = vl.name


def draw_new_view_layer(layout, sc):
    layout.context_pointer_set("nk_scene_ref", sc)
    layout.menu("NKSCENE_MT_new_view_layer", text="New View Layer", icon='ADD')


def draw_group_options(layout, sc):
    cur = sc.nk_scene_group
    tree = group_tree()
    groups = sorted(tree, key=lambda g: group_path(tree, g).lower())
    for g in groups:
        icon = 'CHECKMARK' if g == cur else 'FILE_FOLDER'
        op = layout.operator("nk_scene.set_group", text=group_path(tree, g), icon=icon)
        op.scene = sc.name
        op.group = g
    if groups:
        layout.separator()
    layout.operator("nk_scene.new_group", text="New group...", icon='NEWFOLDER').scene = sc.name
    if cur:
        op = layout.operator("nk_scene.set_group", text="Remove from group", icon='REMOVE')
        op.scene = sc.name
        op.group = ""


# ---------------------------------------------------------------------------
# Operators
# ---------------------------------------------------------------------------

class NKSCENE_OT_switch_to(Operator):
    bl_idname = "nk_scene.switch_to"
    bl_label = "Switch scene"
    bl_description = ("Click: switch to this scene / view layer.\n"
                      "Shift/Cmd/Ctrl+Click: group and view layer options")
    bl_options = {'INTERNAL'}
    name: StringProperty()
    view_layer: StringProperty()

    def invoke(self, context, event):
        if event.ctrl or event.oskey or event.shift:
            context.window_manager.nk_scene_target = self.name
            context.window_manager.nk_vl_target = self.view_layer
            bpy.ops.wm.call_menu('INVOKE_DEFAULT', name="NKSCENE_MT_move")
            return {'FINISHED'}
        return self.execute(context)

    def execute(self, context):
        sc = bpy.data.scenes.get(self.name)
        if not sc:
            return {'CANCELLED'}
        win = context.window
        win.scene = sc
        if self.view_layer:
            vl = sc.view_layers.get(self.view_layer)
            if vl:
                win.view_layer = vl
        return {'FINISHED'}


class NKSCENE_OT_add_view_layer(Operator):
    bl_idname = "nk_scene.add_view_layer"
    bl_label = "New View Layer"
    bl_description = "Switches to the scene and adds a view layer to it"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    scene: StringProperty()
    type: EnumProperty(items=[
        ('NEW', "New", "Add a new view layer"),
        ('COPY', "Copy Settings", "Copy settings of the current view layer"),
        ('EMPTY', "Blank", "Add a new view layer with all collections disabled"),
    ])

    def execute(self, context):
        sc = bpy.data.scenes.get(self.scene)
        if not sc:
            return {'CANCELLED'}
        context.window.scene = sc
        with context.temp_override(window=context.window, scene=sc):
            bpy.ops.scene.view_layer_add(type=self.type)
        return {'FINISHED'}


class NKSCENE_OT_remove_view_layer(Operator):
    bl_idname = "nk_scene.remove_view_layer"
    bl_label = "Delete View Layer"
    bl_description = "Deletes this view layer from the scene"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    scene: StringProperty()
    view_layer: StringProperty()

    def invoke(self, context, event):
        return context.window_manager.invoke_confirm(
            self, event, title="Delete View Layer",
            message=f"Delete view layer \"{self.view_layer}\" from \"{self.scene}\"?",
            confirm_text="Delete", icon='WARNING')

    def execute(self, context):
        sc = bpy.data.scenes.get(self.scene)
        vl = sc.view_layers.get(self.view_layer) if sc else None
        if vl is None:
            return {'CANCELLED'}
        if len(sc.view_layers) < 2:
            self.report({'WARNING'}, "A scene needs at least one view layer")
            return {'CANCELLED'}
        fallback = next(l for l in sc.view_layers if l != vl)
        # Windows showing this layer move to another one before it is removed
        for win in context.window_manager.windows:
            if win.scene == sc and win.view_layer == vl:
                win.view_layer = fallback
        sc.view_layers.remove(vl)
        return {'FINISHED'}


class NKSCENE_OT_rename_view_layer(Operator):
    bl_idname = "nk_scene.rename_view_layer"
    bl_label = "Rename View Layer"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    scene: StringProperty(options={'HIDDEN'})
    view_layer: StringProperty(options={'HIDDEN'})
    new_name: StringProperty(name="Name")

    def invoke(self, context, event):
        self.new_name = self.view_layer
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        sc = bpy.data.scenes.get(self.scene)
        vl = sc.view_layers.get(self.view_layer) if sc else None
        new = self.new_name.strip()
        if vl is None or not new:
            return {'CANCELLED'}
        vl.name = new
        return {'FINISHED'}


class NKSCENE_OT_duplicate_view_layer(Operator):
    bl_idname = "nk_scene.duplicate_view_layer"
    bl_label = "Duplicate View Layer"
    bl_description = "Creates a copy of this view layer (same collections and settings) and switches to it"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    scene: StringProperty()
    view_layer: StringProperty()

    def execute(self, context):
        sc = bpy.data.scenes.get(self.scene)
        vl = sc.view_layers.get(self.view_layer) if sc else None
        if vl is None:
            return {'CANCELLED'}
        win = context.window
        win.scene = sc
        win.view_layer = vl
        with context.temp_override(window=win, scene=sc):
            bpy.ops.scene.view_layer_add(type='COPY')
        return {'FINISHED'}


_clone_group_items = []


def _clone_group_enum(self, context):
    # Keep a reference to the list: Blender needs the strings to stay alive
    global _clone_group_items
    tree = group_tree()
    groups = sorted(tree, key=lambda g: group_path(tree, g).lower())
    _clone_group_items = [("__NONE__", "(No group)", "Outside any group", 'BLANK1', 0)] + [
        (g, group_path(tree, g), "", 'FILE_FOLDER', i + 1) for i, g in enumerate(groups)]
    return _clone_group_items


class NKSCENE_OT_clone_scene(Operator):
    bl_idname = "nk_scene.clone_scene"
    bl_label = "Clone Scene"
    bl_description = "Makes a copy of this scene with the name and group you choose"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    scene: StringProperty(options={'HIDDEN'})
    new_name: StringProperty(name="Name")
    group: EnumProperty(name="Group", items=_clone_group_enum)
    copy_type: EnumProperty(name="Copy", default='FULL_COPY', items=[
        ('FULL_COPY', "Full Copy", "Independent copy of everything (objects, data, materials)"),
        ('LINK_COPY', "Linked Copy", "New objects that share the same data (mesh, materials...)"),
        ('EMPTY', "Copy Settings", "Only the scene settings, with no objects"),
    ])

    def invoke(self, context, event):
        sc = bpy.data.scenes.get(self.scene)
        if sc is None:
            return {'CANCELLED'}
        self.new_name = sc.name + " copy"
        _clone_group_enum(self, context)
        if sc.nk_scene_group and any(i[0] == sc.nk_scene_group for i in _clone_group_items):
            self.group = sc.nk_scene_group
        else:
            self.group = "__NONE__"
        return context.window_manager.invoke_props_dialog(self, width=320)

    def draw(self, context):
        layout = self.layout
        layout.prop(self, "new_name")
        layout.prop(self, "group")
        layout.prop(self, "copy_type")

    def execute(self, context):
        sc = bpy.data.scenes.get(self.scene)
        if sc is None:
            return {'CANCELLED'}
        win = context.window
        win.scene = sc
        with context.temp_override(window=win, scene=sc):
            bpy.ops.scene.new(type=self.copy_type)
        new = win.scene
        if new == sc:
            return {'CANCELLED'}
        name = self.new_name.strip()
        if name:
            new.name = name
        group = "" if self.group == "__NONE__" else self.group
        new.nk_scene_group = group
        if group:
            register_group(group)
        return {'FINISHED'}


class NKSCENE_OT_set_group(Operator):
    bl_idname = "nk_scene.set_group"
    bl_label = "Move scene to group"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    scene: StringProperty()
    group: StringProperty()

    def execute(self, context):
        sc = bpy.data.scenes.get(self.scene)
        if not sc:
            return {'CANCELLED'}
        sc.nk_scene_group = self.group.strip()
        if sc.nk_scene_group:
            register_group(sc.nk_scene_group)
        return {'FINISHED'}


class NKSCENE_OT_new_group(Operator):
    bl_idname = "nk_scene.new_group"
    bl_label = "New group"
    bl_description = "Creates a new group (empty, or already with the chosen scene)"
    bl_options = {'REGISTER', 'UNDO'}
    scene: StringProperty(options={'HIDDEN'})
    parent: StringProperty(options={'HIDDEN'})
    name: StringProperty(name="Name", default="Group")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        name = self.name.strip()
        if not name:
            self.report({'WARNING'}, "Empty name")
            return {'CANCELLED'}
        name = unique_group_name(name)
        if self.parent:
            register_group(self.parent)  # make sure the parent has a registry entry
        register_group(name, parent=self.parent)
        sc = bpy.data.scenes.get(self.scene) if self.scene else None
        if sc:
            sc.nk_scene_group = name
        return {'FINISHED'}


class NKSCENE_OT_rename_group(Operator):
    bl_idname = "nk_scene.rename_group"
    bl_label = "Rename group"
    bl_options = {'REGISTER', 'UNDO'}
    old_name: StringProperty(options={'HIDDEN'})
    new_name: StringProperty(name="New name")

    def invoke(self, context, event):
        self.new_name = self.old_name
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        new = self.new_name.strip()
        if not new:
            self.report({'WARNING'}, "Empty name")
            return {'CANCELLED'}
        if new == self.old_name:
            return {'CANCELLED'}
        if new in group_names():
            self.report({'WARNING'}, f"A group named \"{new}\" already exists")
            return {'CANCELLED'}
        register_group(self.old_name)
        for sc in bpy.data.scenes:
            if sc.nk_scene_group == self.old_name:
                sc.nk_scene_group = new
            for it in sc.nk_groups:
                if it.name == self.old_name:
                    it.name = new
                if it.parent == self.old_name:
                    it.parent = new
        return {'FINISHED'}


class NKSCENE_OT_ungroup(Operator):
    bl_idname = "nk_scene.ungroup"
    bl_label = "Delete group"
    bl_description = ("Deletes the group. Its scenes and subgroups move up one level "
                      "(no scene is deleted)")
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    group: StringProperty()

    def execute(self, context):
        up = group_tree().get(self.group, "")
        for sc in bpy.data.scenes:
            if sc.nk_scene_group == self.group:
                sc.nk_scene_group = up
            for it in sc.nk_groups:
                if it.parent == self.group:
                    it.parent = up
        unregister_group(self.group)
        return {'FINISHED'}


class NKSCENE_OT_new_scene_in_group(Operator):
    bl_idname = "nk_scene.new_scene_in_group"
    bl_label = "New scene in group"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    group: StringProperty()

    def execute(self, context):
        bpy.ops.scene.new(type='NEW')
        context.window.scene.nk_scene_group = self.group
        register_group(self.group)
        return {'FINISHED'}


class NKSCENE_OT_vse_add_scene(Operator):
    bl_idname = "nk_scene.vse_add_scene"
    bl_label = "Add Scene Strip"
    bl_description = "Adds a scene strip (using the chosen view layer)"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    scene: StringProperty()
    view_layer: StringProperty()

    def invoke(self, context, event):
        return self._add(context, 'INVOKE_DEFAULT')

    def execute(self, context):
        return self._add(context, 'EXEC_DEFAULT')

    def _add(self, context, mode):
        sc = bpy.data.scenes.get(self.scene)
        if not sc:
            return {'CANCELLED'}
        ret = bpy.ops.sequencer.scene_strip_add(mode, scene=sc.name)
        if 'FINISHED' not in ret:
            return {'CANCELLED'}
        if self.view_layer:
            # Blender 5.x: the sequencer edits the workspace's sequencer scene
            host = getattr(context, "sequencer_scene", None) or context.scene
            ed = host.sequence_editor if host else None
            strip = ed.active_strip if ed else None
            vl = sc.view_layers.get(self.view_layer)
            if strip and vl and getattr(strip, "scene", None) == sc and hasattr(strip, "view_layer"):
                strip.view_layer = vl
                strip.name = f"{sc.name} | {vl.name}"
        return {'FINISHED'}


# ---------------------------------------------------------------------------
# Menus — scene switcher
# ---------------------------------------------------------------------------

def draw_group_entries(layout, context, groups, tree, scenes):
    """Draws each group as a submenu. Returns how many were drawn."""
    items = group_items()
    active = context.window.scene
    for g in groups:
        family = group_and_descendants(tree, g)
        members = [s for s in scenes if s.nk_scene_group in family]
        icon = 'CHECKMARK' if active in members else 'FILE_FOLDER'
        ptr = group_pointer(g, items, scenes)
        if ptr is None:
            continue
        label = f"{g}  ({len(members)})"
        layout.context_pointer_set("nk_group_ptr", ptr)
        layout.menu("NKSCENE_MT_group", text=label, icon=icon)
    return len(groups)


class NKSCENE_MT_group(Menu):
    bl_idname = "NKSCENE_MT_group"
    bl_label = "Group"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        group = group_from_pointer(getattr(context, "nk_group_ptr", None))
        if not group:
            layout.label(text="Group unavailable")
            return

        scenes = visible_scenes()
        tree = group_tree()
        subs = draw_group_entries(layout, context, child_groups(tree, group), tree, scenes)
        members = [sc for sc in scenes if sc.nk_scene_group == group]
        if subs and members:
            layout.separator()
        for sc in members:
            draw_scene_item(layout, context, sc)
        if not members and not subs:
            layout.label(text="(empty group)")

        layout.separator()
        layout.operator("nk_scene.new_scene_in_group", text="New scene here", icon='ADD').group = group
        op = layout.operator("nk_scene.new_group", text="New group here...", icon='NEWFOLDER')
        op.scene = ""
        op.parent = group
        layout.operator("nk_scene.rename_group", text="Rename group...").old_name = group
        layout.operator("nk_scene.ungroup", text="Delete group", icon='X').group = group


class NKSCENE_MT_view_layers(Menu):
    """Submenu of a scene that has more than one view layer"""
    bl_idname = "NKSCENE_MT_view_layers"
    bl_label = "View Layers"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        sc = getattr(context, "nk_scene_ref", None)
        if sc is None:
            layout.label(text="Scene unavailable")
            return
        draw_view_layer_items(layout, context, sc)
        layout.separator()
        draw_new_view_layer(layout, sc)
        layout.context_pointer_set("nk_scene_ref", sc)
        layout.menu("NKSCENE_MT_scene_groups", text="Group", icon='FILE_FOLDER')
        layout.operator("nk_scene.clone_scene", text="Clone scene...", icon='DUPLICATE').scene = sc.name


class NKSCENE_MT_new_view_layer(Menu):
    bl_idname = "NKSCENE_MT_new_view_layer"
    bl_label = "New View Layer"

    def draw(self, context):
        layout = self.layout
        sc = getattr(context, "nk_scene_ref", None)
        if sc is None:
            layout.label(text="Scene unavailable")
            return
        for t, label in (('NEW', "New"), ('COPY', "Copy Settings"), ('EMPTY', "Blank")):
            op = layout.operator("nk_scene.add_view_layer", text=label)
            op.scene = sc.name
            op.type = t


class NKSCENE_MT_scene_groups(Menu):
    bl_idname = "NKSCENE_MT_scene_groups"
    bl_label = "Group"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        sc = getattr(context, "nk_scene_ref", None)
        if sc is None:
            layout.label(text="Scene unavailable")
            return
        draw_group_options(layout, sc)


class NKSCENE_MT_scene(Menu):
    bl_idname = "NKSCENE_MT_scene"
    bl_label = "Scene"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        sc = getattr(context, "nk_scene_ref", None)
        if sc is None:
            layout.label(text="Scene unavailable")
            return
        layout.operator("nk_scene.switch_to", text="Open scene", icon='FORWARD').name = sc.name
        layout.operator("nk_scene.clone_scene", text="Clone scene...", icon='DUPLICATE').scene = sc.name
        if has_view_layers(sc):
            layout.separator()
            draw_view_layer_items(layout, context, sc)
        draw_new_view_layer(layout, sc)
        layout.separator()
        draw_group_options(layout, sc)


class NKSCENE_MT_move(Menu):
    bl_idname = "NKSCENE_MT_move"
    bl_label = "Options"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        sc = bpy.data.scenes.get(context.window_manager.nk_scene_target)
        if sc is None:
            layout.label(text="Scene unavailable")
            return
        vl = sc.view_layers.get(context.window_manager.nk_vl_target)
        if vl is not None:
            layout.label(text=f"{sc.name}  /  {vl.name}", icon='RENDERLAYERS')
            layout.separator()
            op = layout.operator("nk_scene.rename_view_layer", text="Rename...", icon='GREASEPENCIL')
            op.scene = sc.name
            op.view_layer = vl.name
            op = layout.operator("nk_scene.duplicate_view_layer", text="Duplicate", icon='DUPLICATE')
            op.scene = sc.name
            op.view_layer = vl.name
            layout.separator()
            row = layout.row()
            row.enabled = len(sc.view_layers) > 1
            op = row.operator("nk_scene.remove_view_layer", text="Delete View Layer", icon='X')
            op.scene = sc.name
            op.view_layer = vl.name
            return
        layout.label(text=sc.name, icon='SCENE_DATA')
        layout.separator()
        layout.operator("nk_scene.clone_scene", text="Clone...", icon='DUPLICATE').scene = sc.name
        layout.separator()
        draw_group_options(layout, sc)
        layout.separator()
        draw_new_view_layer(layout, sc)


class NKSCENE_MT_switcher(Menu):
    bl_idname = "NKSCENE_MT_switcher"
    bl_label = "Scenes"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        scenes = visible_scenes()
        tree = group_tree()

        # Top-level groups: each one opens a side submenu (subgroups nest inside)
        groups = child_groups(tree, "")
        draw_group_entries(layout, context, groups, tree, scenes)

        ungrouped = [s for s in scenes if not s.nk_scene_group]
        if groups and ungrouped:
            layout.separator()
        for sc in ungrouped:
            draw_scene_item(layout, context, sc)

        layout.separator()
        layout.operator_menu_enum("scene.new", "type", text="New Scene", icon='ADD')
        layout.operator("nk_scene.new_group", text="New Group...", icon='NEWFOLDER').scene = ""


# ---------------------------------------------------------------------------
# Menus — Video Sequencer: Add > Scene
# ---------------------------------------------------------------------------

def vse_candidate_scenes(context):
    cur = context.scene
    return [s for s in visible_scenes() if s != cur]


def draw_vse_scene_item(layout, sc):
    if has_view_layers(sc):
        layout.context_pointer_set("nk_vse_scene", sc)
        layout.menu("NKSCENE_MT_vse_view_layers", text=sc.name, icon='SCENE_DATA')
    else:
        layout.operator("nk_scene.vse_add_scene", text=sc.name, icon='SCENE_DATA').scene = sc.name


class NKSCENE_MT_vse_view_layers(Menu):
    bl_idname = "NKSCENE_MT_vse_view_layers"
    bl_label = "View Layers"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        sc = getattr(context, "nk_vse_scene", None)
        if sc is None:
            layout.label(text="Scene unavailable")
            return
        for vl in sc.view_layers:
            op = layout.operator("nk_scene.vse_add_scene", text=vl.name, icon='RENDERLAYERS')
            op.scene = sc.name
            op.view_layer = vl.name


def draw_vse_group_entries(layout, groups, tree, scenes):
    """Draws the groups that contain addable scenes (at any depth). Returns how many."""
    items = group_items()
    n = 0
    for g in groups:
        family = group_and_descendants(tree, g)
        members = [s for s in scenes if s.nk_scene_group in family]
        if not members:
            continue
        ptr = group_pointer(g, items, scenes)
        if ptr is None:
            continue
        layout.context_pointer_set("nk_vse_group_ptr", ptr)
        layout.menu("NKSCENE_MT_vse_group", text=f"{g}  ({len(members)})", icon='FILE_FOLDER')
        n += 1
    return n


class NKSCENE_MT_vse_group(Menu):
    bl_idname = "NKSCENE_MT_vse_group"
    bl_label = "Group"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        group = group_from_pointer(getattr(context, "nk_vse_group_ptr", None))
        if not group:
            layout.label(text="Group unavailable")
            return
        scenes = vse_candidate_scenes(context)
        tree = group_tree()
        subs = draw_vse_group_entries(layout, child_groups(tree, group), tree, scenes)
        members = [sc for sc in scenes if sc.nk_scene_group == group]
        if subs and members:
            layout.separator()
        for sc in members:
            draw_vse_scene_item(layout, sc)


class NKSCENE_MT_vse_add_scene(Menu):
    bl_idname = "NKSCENE_MT_vse_add_scene"
    bl_label = "Scene"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        scenes = vse_candidate_scenes(context)

        tree = group_tree()
        groups = draw_vse_group_entries(layout, child_groups(tree, ""), tree, scenes)

        ungrouped = [s for s in scenes if not s.nk_scene_group]
        if groups and ungrouped:
            layout.separator()
        for sc in ungrouped:
            draw_vse_scene_item(layout, sc)
        if not scenes:
            layout.label(text="No other scenes")

        layout.separator()
        layout.operator_menu_enum("sequencer.scene_strip_add_new", "type", text="New Scene", icon='ADD')


# The native "Scene" entry of Add (SEQUENCER_MT_add_scene) is a C menu that can't be
# replaced, so the Add menu's draw is wrapped and only that one entry is redirected.

class _LayoutProxy:
    def __init__(self, real):
        object.__setattr__(self, "_real", real)

    def __getattr__(self, name):
        return getattr(self._real, name)

    def __setattr__(self, name, value):
        setattr(self._real, name, value)

    def menu(self, menu, *args, **kwargs):
        if menu == "SEQUENCER_MT_add_scene":
            menu = NKSCENE_MT_vse_add_scene.bl_idname
        return self._real.menu(menu, *args, **kwargs)


class _SelfProxy:
    def __init__(self, real):
        self._real = real
        self.layout = _LayoutProxy(real.layout)

    def __getattr__(self, name):
        return getattr(self._real, name)


_vse_orig_draw = None


def _vse_add_draw(self, context):
    p = get_prefs()
    if p is None or p.vse_add_menu:
        _vse_orig_draw(_SelfProxy(self), context)
    else:
        _vse_orig_draw(self, context)


def patch_vse_add():
    global _vse_orig_draw
    cls = getattr(bpy.types, "SEQUENCER_MT_add", None)
    if cls is None or _vse_orig_draw is not None:
        return
    funcs = cls._dyn_ui_initialize()
    _vse_orig_draw = funcs[0]
    funcs[0] = _vse_add_draw


def unpatch_vse_add():
    global _vse_orig_draw
    cls = getattr(bpy.types, "SEQUENCER_MT_add", None)
    if cls is not None and _vse_orig_draw is not None:
        funcs = cls._dyn_ui_initialize()
        for i, f in enumerate(funcs):
            if f is _vse_add_draw:
                funcs[i] = _vse_orig_draw
    _vse_orig_draw = None



# ---------------------------------------------------------------------------
# Actions: Dope Sheet / Graph Editor / NLA
# Scene groups > scene > object > action groups (per object) > action
# ---------------------------------------------------------------------------

ANIM_EDITORS = {'DOPESHEET_EDITOR', 'GRAPH_EDITOR', 'NLA_EDITOR'}


def anim_editor(context):
    area = context.area
    t = area.type if area else None
    if t == 'DOPESHEET_EDITOR' and getattr(context.space_data, "mode", "") == 'TIMELINE':
        return None
    return t if t in ANIM_EDITORS else None


_ICONS = None


def _icon(name, fallback='OBJECT_DATA'):
    global _ICONS
    if _ICONS is None:
        try:
            _ICONS = set(bpy.types.UILayout.bl_rna.functions["prop"].parameters["icon"].enum_items.keys())
        except Exception:
            _ICONS = set()
    return name if name in _ICONS else fallback


def _iter_strips(strips):
    for st in strips:
        if st.type == 'META':
            yield from _iter_strips(st.strips)
        else:
            yield st


def object_actions(ob):
    """Actions of an object: active action, NLA strips, and actions kept for it (clones)."""
    out, seen = [], set()

    def add(a):
        if a is not None and a.as_pointer() not in seen and not a.name.startswith("."):
            seen.add(a.as_pointer())
            out.append(a)

    ad = ob.animation_data
    if ad is not None:
        add(ad.action)
        for t in ad.nla_tracks:
            for st in _iter_strips(t.strips):
                add(st.action)
    for a in bpy.data.actions:
        if a.nk_owner == ob:
            add(a)
    return sorted(out, key=lambda a: a.name.lower())


def anim_objects(sc):
    return sorted((ob for ob in sc.objects if object_actions(ob)), key=lambda o: o.name.lower())


def other_actions():
    used = set()
    for ob in bpy.data.objects:
        for a in object_actions(ob):
            used.add(a.as_pointer())
    return sorted((a for a in bpy.data.actions
                   if a.as_pointer() not in used and not a.name.startswith(".")),
                  key=lambda a: a.name.lower())


def action_group_names(ob, acts=None):
    acts = object_actions(ob) if acts is None else acts
    names = {it.name for it in ob.nk_action_groups if it.name}
    names |= {a.nk_action_group for a in acts if a.nk_action_group}
    return sorted(names, key=str.lower)


def register_action_group(ob, name):
    if name and not any(it.name == name for it in ob.nk_action_groups):
        ob.nk_action_groups.add().name = name


def find_strip(ad, act, frame):
    """(track, strip) using `act`; prefers the strip under the current frame."""
    found = None
    for t in ad.nla_tracks:
        for st in t.strips:
            if st.action == act:
                if st.frame_start <= frame <= st.frame_end:
                    return t, st
                if found is None:
                    found = (t, st)
    return found


def assign_slot(owner, act, ob):
    """Give an AnimData or NLA strip a slot of `act` when Blender left it empty."""
    if not hasattr(owner, "action_slot") or owner.action_slot is not None:
        return
    slots = list(getattr(act, "slots", []))
    if not slots:
        return
    want = "OB" + ob.name
    slot = (next((s for s in slots if s.identifier == want), None)
            or next((s for s in slots if getattr(s, "target_id_type", 'OBJECT') == 'OBJECT'), None)
            or slots[0])
    try:
        owner.action_slot = slot
    except Exception:
        pass


def action_icon(ob, a):
    ad = ob.animation_data if ob else None
    if ad is not None and ad.action == a:
        return 'CHECKMARK'
    if ad is not None and any(st.action == a for t in ad.nla_tracks for st in _iter_strips(t.strips)):
        return 'NLA'
    return 'ACTION'


def draw_action_item(layout, sc, ob, a):
    op = layout.operator("nk_nav.action_pick", text=a.name, icon=action_icon(ob, a))
    op.action = a.name
    op.object = ob.name if ob else ""
    op.scene = sc.name if sc else ""


def draw_act_scene_item(layout, context, sc):
    objs = anim_objects(sc)
    icon = 'CHECKMARK' if is_active(context, sc) else 'SCENE_DATA'
    layout.context_pointer_set("nk_act_scene", sc)
    layout.menu("NKNAV_MT_act_scene", text=f"{sc.name}  ({len(objs)})", icon=icon)


def draw_act_group_entries(layout, context, groups, tree, scenes):
    items = group_items()
    active = context.window.scene
    n = 0
    for g in groups:
        family = group_and_descendants(tree, g)
        members = [s for s in scenes if s.nk_scene_group in family]
        ptr = group_pointer(g, items, scenes)
        if ptr is None:
            continue
        layout.context_pointer_set("nk_act_sgroup", ptr)
        layout.menu("NKNAV_MT_act_group", text=f"{g}  ({len(members)})",
                    icon='CHECKMARK' if active in members else 'FILE_FOLDER')
        n += 1
    return n


class NKNAV_MT_actions(Menu):
    bl_idname = "NKNAV_MT_actions"
    bl_label = "Actions"

    def draw(self, context):
        ed = anim_editor(context)
        if ed is None:  # e.g. the Timeline: keep the regular scene menu
            NKSCENE_MT_switcher.draw(self, context)
            return
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        hint = ("Click: add to the active object's NLA" if ed == 'NLA_EDITOR'
                else "Click: open the action for editing")
        col = layout.column()
        col.alert = True
        col.label(text=hint, icon='ACTION')
        col.label(text="Shift / Cmd + click: options", icon='BLANK1')
        layout.separator()

        scenes = visible_scenes()
        tree = group_tree()
        n = draw_act_group_entries(layout, context, child_groups(tree, ""), tree, scenes)
        ungrouped = [s for s in scenes if not s.nk_scene_group]
        if n and ungrouped:
            layout.separator()
        for sc in ungrouped:
            draw_act_scene_item(layout, context, sc)
        others = other_actions()
        if others:
            layout.separator()
            layout.menu("NKNAV_MT_act_other", text=f"Actions without object  ({len(others)})",
                        icon='ORPHAN_DATA')


class NKNAV_MT_act_group(Menu):
    bl_idname = "NKNAV_MT_act_group"
    bl_label = "Group"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        group = group_from_pointer(getattr(context, "nk_act_sgroup", None))
        if not group:
            layout.label(text="Group unavailable")
            return
        scenes = visible_scenes()
        tree = group_tree()
        n = draw_act_group_entries(layout, context, child_groups(tree, group), tree, scenes)
        members = [s for s in scenes if s.nk_scene_group == group]
        if n and members:
            layout.separator()
        for sc in members:
            draw_act_scene_item(layout, context, sc)
        if not n and not members:
            layout.label(text="(empty group)")


class NKNAV_MT_act_scene(Menu):
    bl_idname = "NKNAV_MT_act_scene"
    bl_label = "Objects"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        sc = getattr(context, "nk_act_scene", None)
        if sc is None:
            layout.label(text="Scene unavailable")
            return
        objs = anim_objects(sc)
        if not objs:
            layout.label(text="(no animated objects)")
        for ob in objs:
            icon = 'CHECKMARK' if ob == context.active_object else _icon('OUTLINER_OB_' + ob.type)
            layout.context_pointer_set("nk_act_scene", sc)
            layout.context_pointer_set("nk_act_object", ob)
            layout.menu("NKNAV_MT_act_object", text=f"{ob.name}  ({len(object_actions(ob))})", icon=icon)


class NKNAV_MT_act_object(Menu):
    bl_idname = "NKNAV_MT_act_object"
    bl_label = "Actions"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        sc = getattr(context, "nk_act_scene", None)
        ob = getattr(context, "nk_act_object", None)
        if ob is None:
            layout.label(text="Object unavailable")
            return
        acts = object_actions(ob)
        groups = action_group_names(ob, acts)
        items = {it.name: it for it in ob.nk_action_groups}
        for g in groups:
            members = [a for a in acts if a.nk_action_group == g]
            ptr = items.get(g) or (members[0] if members else None)
            if ptr is None:
                continue
            layout.context_pointer_set("nk_act_scene", sc)
            layout.context_pointer_set("nk_act_object", ob)
            layout.context_pointer_set("nk_act_agroup", ptr)
            layout.menu("NKNAV_MT_act_agroup", text=f"{g}  ({len(members)})", icon='FILE_FOLDER')
        loose = [a for a in acts if not a.nk_action_group]
        if groups and loose:
            layout.separator()
        for a in loose:
            draw_action_item(layout, sc, ob, a)
        layout.separator()
        op = layout.operator("nk_nav.action_new", text="New action...", icon='ADD')
        op.object = ob.name
        op.scene = sc.name if sc else ""
        op.group = ""
        op = layout.operator("nk_nav.action_new_group", text="New group...", icon='NEWFOLDER')
        op.object = ob.name
        op.action = ""


class NKNAV_MT_act_agroup(Menu):
    bl_idname = "NKNAV_MT_act_agroup"
    bl_label = "Group"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        sc = getattr(context, "nk_act_scene", None)
        ob = getattr(context, "nk_act_object", None)
        ptr = getattr(context, "nk_act_agroup", None)
        if ob is None or ptr is None:
            layout.label(text="Group unavailable")
            return
        group = ptr.nk_action_group if isinstance(ptr, bpy.types.Action) else ptr.name
        members = [a for a in object_actions(ob) if a.nk_action_group == group]
        for a in members:
            draw_action_item(layout, sc, ob, a)
        if not members:
            layout.label(text="(empty group)")
        layout.separator()
        op = layout.operator("nk_nav.action_new", text="New action here...", icon='ADD')
        op.object = ob.name
        op.scene = sc.name if sc else ""
        op.group = group
        op = layout.operator("nk_nav.action_rename_group", text="Rename group...")
        op.object = ob.name
        op.old_name = group
        op = layout.operator("nk_nav.action_delete_group", text="Delete group", icon='X')
        op.object = ob.name
        op.group = group


class NKNAV_MT_act_other(Menu):
    bl_idname = "NKNAV_MT_act_other"
    bl_label = "Actions without object"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        for a in other_actions():
            draw_action_item(layout, None, None, a)


class NKNAV_MT_act_options(Menu):
    bl_idname = "NKNAV_MT_act_options"
    bl_label = "Action options"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        wm = context.window_manager
        a = bpy.data.actions.get(wm.nk_act_target)
        ob = bpy.data.objects.get(wm.nk_act_obj_target) if wm.nk_act_obj_target else None
        if a is None:
            layout.label(text="Action unavailable")
            return
        layout.label(text=a.name, icon='ACTION')
        layout.separator()
        op = layout.operator("nk_nav.action_clone", text="Clone...", icon='DUPLICATE')
        op.action = a.name
        op.object = ob.name if ob else ""
        layout.operator("nk_nav.action_rename", text="Rename...", icon='GREASEPENCIL').action = a.name
        if ob is None:
            return
        layout.separator()
        cur = a.nk_action_group
        groups = action_group_names(ob)
        for g in groups:
            op = layout.operator("nk_nav.action_set_group", text=g,
                                 icon='CHECKMARK' if g == cur else 'FILE_FOLDER')
            op.action = a.name
            op.object = ob.name
            op.group = g
        if groups:
            layout.separator()
        op = layout.operator("nk_nav.action_new_group", text="New group...", icon='NEWFOLDER')
        op.object = ob.name
        op.action = a.name
        if cur:
            op = layout.operator("nk_nav.action_set_group", text="Remove from group", icon='REMOVE')
            op.action = a.name
            op.object = ob.name
            op.group = ""


class NKNAV_OT_action_pick(Operator):
    bl_idname = "nk_nav.action_pick"
    bl_label = "Pick action"
    bl_description = ("Dope Sheet / Graph Editor: open this action for editing "
                      "(tweak mode when it is in the NLA).\n"
                      "NLA: add it as a strip to the active object's active track.\n"
                      "Shift/Cmd/Ctrl+Click: clone, rename and group options")
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    action: StringProperty()
    object: StringProperty()
    scene: StringProperty()

    def invoke(self, context, event):
        if event.shift or event.ctrl or event.oskey:
            wm = context.window_manager
            wm.nk_act_target = self.action
            wm.nk_act_obj_target = self.object
            bpy.ops.wm.call_menu('INVOKE_DEFAULT', name="NKNAV_MT_act_options")
            return {'FINISHED'}
        return self.run(context, grab=True)

    def execute(self, context):
        return self.run(context, grab=False)

    def run(self, context, grab):
        act = bpy.data.actions.get(self.action)
        if act is None:
            return {'CANCELLED'}
        if anim_editor(context) == 'NLA_EDITOR':
            return self.add_to_nla(context, act, grab)
        return self.open_for_edit(context, act)

    # -- Dope Sheet / Graph Editor ------------------------------------------

    def make_active(self, context, ob):
        vl = context.view_layer
        if vl.objects.get(ob.name) is None:
            return False
        cur = context.active_object
        if cur == ob:
            return True
        was_pose = cur is not None and cur.mode == 'POSE'
        if cur is not None and cur.mode != 'OBJECT':
            try:
                bpy.ops.object.mode_set(mode='OBJECT')
            except Exception:
                return False
        for o in context.selected_objects:
            o.select_set(False)
        try:
            ob.select_set(True)
        except Exception:
            pass
        vl.objects.active = ob
        if was_pose and ob.type == 'ARMATURE':
            try:
                bpy.ops.object.mode_set(mode='POSE')
            except Exception:
                pass
        return True

    def tweak(self, context, ad, track, strip):
        for t in ad.nla_tracks:
            t.select = False
            for s in t.strips:
                s.select = False
        track.select = True
        strip.select = True
        ad.nla_tracks.active = track
        ad.use_tweak_mode = True
        return ad.use_tweak_mode and ad.action == strip.action

    def open_for_edit(self, context, act):
        win = context.window
        sc = bpy.data.scenes.get(self.scene) if self.scene else None
        if sc is not None and win.scene != sc:
            win.scene = sc
        ob = bpy.data.objects.get(self.object) if self.object else context.active_object
        if ob is None:
            self.report({'WARNING'}, "Select an object to receive the action")
            return {'CANCELLED'}
        if not self.make_active(context, ob):
            self.report({'WARNING'}, f"\"{ob.name}\" is not in this view layer")
            return {'CANCELLED'}
        ad = ob.animation_data or ob.animation_data_create()
        if ad.use_tweak_mode and ad.action == act:
            pass  # already editing it
        else:
            if ad.use_tweak_mode:
                ad.use_tweak_mode = False
            found = find_strip(ad, act, context.scene.frame_current)
            if found and self.tweak(context, ad, *found):
                self.report({'INFO'}, f"Editing \"{act.name}\" in tweak mode")
            else:
                if ad.use_tweak_mode:
                    ad.use_tweak_mode = False
                ad.action = act
                assign_slot(ad, act, ob)
                self.report({'INFO'}, f"\"{act.name}\" is now the active action of \"{ob.name}\"")
        if act.nk_owner is None:
            act.nk_owner = ob
        space = context.space_data
        if context.area.type == 'DOPESHEET_EDITOR' and space.mode != 'ACTION':
            space.mode = 'ACTION'
        return {'FINISHED'}

    # -- NLA ----------------------------------------------------------------

    def add_to_nla(self, context, act, grab):
        ob = context.active_object
        if ob is None:
            self.report({'WARNING'}, "Select the object that gets the strip")
            return {'CANCELLED'}
        ad = ob.animation_data or ob.animation_data_create()
        if ad.use_tweak_mode:
            ad.use_tweak_mode = False
        frame = context.scene.frame_current
        track = ad.nla_tracks.active
        strip = None
        if track is not None and not track.lock:
            try:
                strip = track.strips.new(act.name, frame, act)
            except RuntimeError:
                strip = None  # no room at this frame
        if strip is None:
            track = ad.nla_tracks.new(prev=track)
            strip = track.strips.new(act.name, frame, act)
        ad.nla_tracks.active = track
        assign_slot(strip, act, ob)
        if ad.action == act:
            # Like Push Down: the action now lives in its strip. As the active
            # action it would play on top of the whole NLA and hide the strip.
            ad.action = None
            self.report({'INFO'}, f"\"{act.name}\" moved from the active action to the NLA")
        for o in context.view_layer.objects:
            a = o.animation_data
            if a is not None:
                for t in a.nla_tracks:
                    for s in t.strips:
                        s.select = False
        strip.select = True
        if grab:
            bpy.ops.transform.transform('INVOKE_DEFAULT', mode='TRANSLATION')
        return {'FINISHED'}



class NKNAV_OT_action_new(Operator):
    bl_idname = "nk_nav.action_new"
    bl_label = "New Action"
    bl_description = ("Creates an empty action and starts editing it on this object. "
                      "The action you were working on gets a fake user, so it is kept")
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    object: StringProperty(options={'HIDDEN'})
    scene: StringProperty(options={'HIDDEN'})
    group: StringProperty(options={'HIDDEN'})
    new_name: StringProperty(name="Name", default="Action")

    def invoke(self, context, event):
        ob = bpy.data.objects.get(self.object)
        if ob is None:
            return {'CANCELLED'}
        self.new_name = f"{ob.name} Action"
        return context.window_manager.invoke_props_dialog(self, width=320)

    def execute(self, context):
        ob = bpy.data.objects.get(self.object)
        if ob is None:
            return {'CANCELLED'}
        win = context.window
        sc = bpy.data.scenes.get(self.scene) if self.scene else None
        if sc is not None and win.scene != sc:
            win.scene = sc
        if not NKNAV_OT_action_pick.make_active(self, context, ob):
            self.report({'WARNING'}, f"\"{ob.name}\" is not in this view layer")
            return {'CANCELLED'}
        ad = ob.animation_data or ob.animation_data_create()
        if ad.use_tweak_mode:
            ad.use_tweak_mode = False  # the tweaked action lives in its strip
        old = ad.action
        if old is not None:
            old.use_fake_user = True
            if old.nk_owner is None:
                old.nk_owner = ob
        new = bpy.data.actions.new(self.new_name.strip() or "Action")
        new.nk_owner = ob
        new.nk_action_group = self.group
        register_action_group(ob, self.group)
        ad.action = new
        assign_slot(ad, new, ob)
        area = context.area
        if area is not None and area.type == 'DOPESHEET_EDITOR' and context.space_data.mode != 'ACTION':
            context.space_data.mode = 'ACTION'
        msg = f"Editing new action \"{new.name}\""
        if old is not None:
            msg += f" (\"{old.name}\" kept with a fake user)"
        self.report({'INFO'}, msg)
        return {'FINISHED'}

_act_group_items = []


def _act_group_enum(self, context):
    global _act_group_items
    ob = bpy.data.objects.get(self.object) if self.object else None
    groups = action_group_names(ob) if ob else []
    _act_group_items = [("__NONE__", "(No group)", "Outside any group", 'BLANK1', 0)] + [
        (g, g, "", 'FILE_FOLDER', i + 1) for i, g in enumerate(groups)]
    return _act_group_items


class NKNAV_OT_action_clone(Operator):
    bl_idname = "nk_nav.action_clone"
    bl_label = "Clone Action"
    bl_description = "Makes a copy of this action, kept under the same object"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    action: StringProperty(options={'HIDDEN'})
    object: StringProperty(options={'HIDDEN'})
    new_name: StringProperty(name="Name")
    group: EnumProperty(name="Group", items=_act_group_enum)

    def invoke(self, context, event):
        a = bpy.data.actions.get(self.action)
        if a is None:
            return {'CANCELLED'}
        self.new_name = a.name + " copy"
        _act_group_enum(self, context)
        if a.nk_action_group and any(i[0] == a.nk_action_group for i in _act_group_items):
            self.group = a.nk_action_group
        else:
            self.group = "__NONE__"
        return context.window_manager.invoke_props_dialog(self, width=320)

    def draw(self, context):
        self.layout.prop(self, "new_name")
        if self.object:
            self.layout.prop(self, "group")

    def execute(self, context):
        a = bpy.data.actions.get(self.action)
        if a is None:
            return {'CANCELLED'}
        new = a.copy()
        if self.new_name.strip():
            new.name = self.new_name.strip()
        new.use_fake_user = True  # not used by anything yet: keep it when saving
        ob = bpy.data.objects.get(self.object) if self.object else None
        new.nk_owner = ob
        group = "" if self.group == "__NONE__" or ob is None else self.group
        new.nk_action_group = group
        if ob is not None:
            register_action_group(ob, group)
        self.report({'INFO'}, f"Created \"{new.name}\"")
        return {'FINISHED'}


class NKNAV_OT_action_rename(Operator):
    bl_idname = "nk_nav.action_rename"
    bl_label = "Rename Action"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    action: StringProperty(options={'HIDDEN'})
    new_name: StringProperty(name="Name")

    def invoke(self, context, event):
        self.new_name = self.action
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        a = bpy.data.actions.get(self.action)
        if a is None or not self.new_name.strip():
            return {'CANCELLED'}
        a.name = self.new_name.strip()
        return {'FINISHED'}


class NKNAV_OT_action_set_group(Operator):
    bl_idname = "nk_nav.action_set_group"
    bl_label = "Move action to group"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    action: StringProperty()
    object: StringProperty()
    group: StringProperty()

    def execute(self, context):
        a = bpy.data.actions.get(self.action)
        ob = bpy.data.objects.get(self.object)
        if a is None or ob is None:
            return {'CANCELLED'}
        a.nk_action_group = self.group
        register_action_group(ob, self.group)
        if a.nk_owner is None:
            a.nk_owner = ob
        return {'FINISHED'}


class NKNAV_OT_action_new_group(Operator):
    bl_idname = "nk_nav.action_new_group"
    bl_label = "New action group"
    bl_description = "Creates a group of actions that only exists inside this object"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    object: StringProperty(options={'HIDDEN'})
    action: StringProperty(options={'HIDDEN'})
    name: StringProperty(name="Name", default="Group")

    def invoke(self, context, event):
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        ob = bpy.data.objects.get(self.object)
        name = self.name.strip()
        if ob is None or not name:
            return {'CANCELLED'}
        existing = set(action_group_names(ob))
        base, i = name, 1
        while name in existing:
            name = f"{base}.{i:03d}"
            i += 1
        register_action_group(ob, name)
        a = bpy.data.actions.get(self.action) if self.action else None
        if a is not None:
            a.nk_action_group = name
            if a.nk_owner is None:
                a.nk_owner = ob
        return {'FINISHED'}


class NKNAV_OT_action_rename_group(Operator):
    bl_idname = "nk_nav.action_rename_group"
    bl_label = "Rename action group"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    object: StringProperty(options={'HIDDEN'})
    old_name: StringProperty(options={'HIDDEN'})
    new_name: StringProperty(name="New name")

    def invoke(self, context, event):
        self.new_name = self.old_name
        return context.window_manager.invoke_props_dialog(self)

    def execute(self, context):
        ob = bpy.data.objects.get(self.object)
        new = self.new_name.strip()
        if ob is None or not new or new == self.old_name:
            return {'CANCELLED'}
        if new in action_group_names(ob):
            self.report({'WARNING'}, f"A group named \"{new}\" already exists")
            return {'CANCELLED'}
        for a in object_actions(ob):
            if a.nk_action_group == self.old_name:
                a.nk_action_group = new
        for it in ob.nk_action_groups:
            if it.name == self.old_name:
                it.name = new
        register_action_group(ob, new)
        return {'FINISHED'}


class NKNAV_OT_action_delete_group(Operator):
    bl_idname = "nk_nav.action_delete_group"
    bl_label = "Delete action group"
    bl_description = "Deletes the group. Its actions stay in the object (no action is deleted)"
    bl_options = {'REGISTER', 'UNDO', 'INTERNAL'}
    object: StringProperty()
    group: StringProperty()

    def execute(self, context):
        ob = bpy.data.objects.get(self.object)
        if ob is None:
            return {'CANCELLED'}
        for a in object_actions(ob):
            if a.nk_action_group == self.group:
                a.nk_action_group = ""
        for i in reversed(range(len(ob.nk_action_groups))):
            if ob.nk_action_groups[i].name == self.group:
                ob.nk_action_groups.remove(i)
        return {'FINISHED'}


action_classes = (
    NKNAV_MT_actions,
    NKNAV_MT_act_group,
    NKNAV_MT_act_scene,
    NKNAV_MT_act_object,
    NKNAV_MT_act_agroup,
    NKNAV_MT_act_other,
    NKNAV_MT_act_options,
    NKNAV_OT_action_pick,
    NKNAV_OT_action_new,
    NKNAV_OT_action_clone,
    NKNAV_OT_action_rename,
    NKNAV_OT_action_set_group,
    NKNAV_OT_action_new_group,
    NKNAV_OT_action_rename_group,
    NKNAV_OT_action_delete_group,
)


# ---------------------------------------------------------------------------
# Shortcut (registered in every mode so it isn't "swallowed")
# ---------------------------------------------------------------------------

KEYMAPS = [
    ("Window", 'EMPTY'),
    ("Screen", 'EMPTY'),
    ("3D View", 'VIEW_3D'),
    ("Object Mode", 'EMPTY'),
    ("Mesh", 'EMPTY'),
    ("Curve", 'EMPTY'),
    ("Curves", 'EMPTY'),
    ("Armature", 'EMPTY'),
    ("Pose", 'EMPTY'),
    ("Lattice", 'EMPTY'),
    ("Metaball", 'EMPTY'),
    ("Font", 'EMPTY'),
    ("Sculpt", 'EMPTY'),
    ("Sculpt Curves", 'EMPTY'),
    ("Weight Paint", 'EMPTY'),
    ("Vertex Paint", 'EMPTY'),
    ("Image Paint", 'EMPTY'),
    ("Particle", 'EMPTY'),
    ("Grease Pencil", 'EMPTY'),
    ("Grease Pencil Edit Mode", 'EMPTY'),
    ("Grease Pencil Paint Mode", 'EMPTY'),
    ("Grease Pencil Sculpt Mode", 'EMPTY'),
    ("Grease Pencil Weight Paint", 'EMPTY'),
    ("Node Editor", 'NODE_EDITOR'),
    ("Graph Editor", 'GRAPH_EDITOR', 'ACTION'),
    ("Graph Editor Generic", 'GRAPH_EDITOR', 'ACTION'),
    ("Dopesheet", 'DOPESHEET_EDITOR', 'ACTION'),
    ("Dopesheet Generic", 'DOPESHEET_EDITOR', 'ACTION'),
    ("Animation Channels", 'EMPTY', 'ACTION'),
    ("NLA Editor", 'NLA_EDITOR', 'ACTION'),
    ("NLA Tracks", 'NLA_EDITOR', 'ACTION'),
    ("NLA Generic", 'NLA_EDITOR', 'ACTION'),
    ("Image", 'IMAGE_EDITOR'),
    ("UV Editor", 'EMPTY'),
    ("Sequencer", 'SEQUENCE_EDITOR'),
    ("Outliner", 'OUTLINER'),
]

KEY_ITEMS = [(k, k, "") for k in "ABCDEFGHIJKLMNOPQRSTUVWXYZ"] + \
            [(f"F{i}", f"F{i}", "") for i in range(1, 13)]

addon_keymaps = []


def register_keymaps():
    kc = bpy.context.window_manager.keyconfigs.addon
    if not kc:
        return
    p = get_prefs()
    if p:
        key, ctrl, alt, shift = p.key, p.ctrl, p.alt, p.shift
    else:
        key, ctrl, alt, shift = 'S', True, True, True

    use_actions = p.action_menu if p else True
    for entry in KEYMAPS:
        name, space = entry[0], entry[1]
        is_action = len(entry) > 2 and entry[2] == 'ACTION' and use_actions
        km = kc.keymaps.new(name=name, space_type=space)
        kmi = km.keymap_items.new("wm.call_menu", key, 'PRESS', ctrl=ctrl, alt=alt, shift=shift)
        kmi.properties.name = (NKNAV_MT_actions.bl_idname if is_action
                               else NKSCENE_MT_switcher.bl_idname)
        addon_keymaps.append((km, kmi))


def unregister_keymaps():
    for km, kmi in addon_keymaps:
        try:
            km.keymap_items.remove(kmi)
        except Exception:
            pass
    addon_keymaps.clear()


def _update_keymap(self, context):
    unregister_keymaps()
    register_keymaps()


class NKSCENE_Prefs(AddonPreferences):
    bl_idname = __name__

    key: EnumProperty(name="Key", items=KEY_ITEMS, default='S', update=_update_keymap)
    ctrl: BoolProperty(name="Ctrl", default=True, update=_update_keymap)
    alt: BoolProperty(name="Alt", default=True, update=_update_keymap)
    shift: BoolProperty(name="Shift", default=True, update=_update_keymap)
    scene_submenus: BoolProperty(
        name="Each scene as a submenu",
        description="On: hovering a scene opens Open scene + view layer + group options. "
                    "Off: clicking switches scene directly (Shift/Cmd+Click for options); "
                    "scenes with more than one view layer still open a view layer submenu",
        default=False,
    )
    action_menu: BoolProperty(
        name="Action menu in the Dope Sheet, Graph Editor and NLA",
        description="In animation editors the shortcut opens Actions: scenes > objects > "
                    "action groups > actions. Off: the regular scene menu",
        default=True, update=_update_keymap,
    )
    vse_add_menu: BoolProperty(
        name="Video Sequencer: Add > Scene with groups and view layers",
        description="Replaces the Scene list of the Sequencer's Add menu (Shift+A): "
                    "scenes with more than one view layer become submenus to pick the layer",
        default=True,
    )

    def draw(self, context):
        layout = self.layout
        layout.operator_context = 'INVOKE_REGION_WIN'
        layout.prop(self, "scene_submenus")
        layout.prop(self, "vse_add_menu")
        layout.prop(self, "action_menu")
        layout.separator()
        layout.label(text="Shortcut (works in every mode):")
        row = layout.row(align=True)
        row.prop(self, "ctrl", toggle=True)
        row.prop(self, "alt", toggle=True)
        row.prop(self, "shift", toggle=True)
        row.prop(self, "key", text="")


# ---------------------------------------------------------------------------

classes = (
    NKSCENE_GroupItem,
    NKSCENE_OT_switch_to,
    NKSCENE_OT_add_view_layer,
    NKSCENE_OT_remove_view_layer,
    NKSCENE_OT_rename_view_layer,
    NKSCENE_OT_duplicate_view_layer,
    NKSCENE_OT_clone_scene,
    NKSCENE_OT_set_group,
    NKSCENE_OT_new_group,
    NKSCENE_OT_rename_group,
    NKSCENE_OT_ungroup,
    NKSCENE_OT_new_scene_in_group,
    NKSCENE_OT_vse_add_scene,
    NKSCENE_MT_group,
    NKSCENE_MT_view_layers,
    NKSCENE_MT_new_view_layer,
    NKSCENE_MT_scene_groups,
    NKSCENE_MT_scene,
    NKSCENE_MT_move,
    NKSCENE_MT_switcher,
    NKSCENE_MT_vse_view_layers,
    NKSCENE_MT_vse_group,
    NKSCENE_MT_vse_add_scene,
    NKSCENE_Prefs,
) + action_classes


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.nk_scene_group = StringProperty(name="Scene group", default="")
    bpy.types.Scene.nk_groups = CollectionProperty(type=NKSCENE_GroupItem)
    bpy.types.WindowManager.nk_scene_target = StringProperty(default="")
    bpy.types.WindowManager.nk_vl_target = StringProperty(default="")
    bpy.types.Object.nk_action_groups = CollectionProperty(type=NKSCENE_GroupItem)
    bpy.types.Action.nk_action_group = StringProperty(name="Action group", default="")
    bpy.types.Action.nk_owner = PointerProperty(name="Owner object", type=bpy.types.Object)
    bpy.types.WindowManager.nk_act_target = StringProperty(default="")
    bpy.types.WindowManager.nk_act_obj_target = StringProperty(default="")
    register_keymaps()
    patch_vse_add()


def unregister():
    unpatch_vse_add()
    unregister_keymaps()
    del bpy.types.Scene.nk_scene_group
    del bpy.types.Scene.nk_groups
    del bpy.types.WindowManager.nk_scene_target
    del bpy.types.WindowManager.nk_vl_target
    del bpy.types.Object.nk_action_groups
    del bpy.types.Action.nk_action_group
    del bpy.types.Action.nk_owner
    del bpy.types.WindowManager.nk_act_target
    del bpy.types.WindowManager.nk_act_obj_target
    for c in reversed(classes):
        bpy.utils.unregister_class(c)


if __name__ == "__main__":
    register()
