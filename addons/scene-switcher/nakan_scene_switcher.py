bl_info = {
    "name": "Scene Switcher Menu",
    "description": "Scene menu at the mouse position, with groups and view layers as submenus",
    "version": (1, 5, 0),
    "blender": (4, 0, 0),
    "category": "Interface",
}

import bpy
from bpy.types import Operator, Menu, AddonPreferences, PropertyGroup
from bpy.props import StringProperty, BoolProperty, EnumProperty, CollectionProperty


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
    ("Graph Editor", 'GRAPH_EDITOR'),
    ("Dopesheet", 'DOPESHEET_EDITOR'),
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

    for name, space in KEYMAPS:
        km = kc.keymaps.new(name=name, space_type=space)
        kmi = km.keymap_items.new("wm.call_menu", key, 'PRESS', ctrl=ctrl, alt=alt, shift=shift)
        kmi.properties.name = NKSCENE_MT_switcher.bl_idname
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
        layout.separator()
        layout.label(text="Scene menu shortcut (works in every mode):")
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
)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.nk_scene_group = StringProperty(name="Scene group", default="")
    bpy.types.Scene.nk_groups = CollectionProperty(type=NKSCENE_GroupItem)
    bpy.types.WindowManager.nk_scene_target = StringProperty(default="")
    bpy.types.WindowManager.nk_vl_target = StringProperty(default="")
    register_keymaps()
    patch_vse_add()


def unregister():
    unpatch_vse_add()
    unregister_keymaps()
    del bpy.types.Scene.nk_scene_group
    del bpy.types.Scene.nk_groups
    del bpy.types.WindowManager.nk_scene_target
    del bpy.types.WindowManager.nk_vl_target
    for c in reversed(classes):
        bpy.utils.unregister_class(c)


if __name__ == "__main__":
    register()
