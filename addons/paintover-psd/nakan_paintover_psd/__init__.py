# SPDX-License-Identifier: GPL-3.0-or-later
bl_info = {
    "name": "Nakan Paintover PSD",
    "author": "Nakan",
    "version": (1, 2, 0),
    "blender": (4, 2, 0),
    "location": "Properties > Output > Paintover PSD  |  Render > Render Paintover PSD",
    "description": "Render straight to a layered PSD with the render, flat colors, shadows and "
                   "a mask for every object and material, ready to paint over",
    "category": "Render",
}

import math
import os
import shutil
import tempfile
import time

import bpy
import numpy as np
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, IntProperty,
                       PointerProperty, StringProperty)
from bpy.types import Operator, Panel, PropertyGroup

from . import build, exr, extended, normals

# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

SHADOW_ITEMS = [
    ("AUTO", "Auto", "Shadow Catcher when the scene has one (Cycles), otherwise All Surfaces"),
    ("CATCHER", "Shadow Catcher",
     "Only the shadows that fall on objects marked as Shadow Catcher (Cycles), like a floor. "
     "One render; the catcher itself stays invisible in the Render layer"),
    ("FULL", "All Surfaces",
     "Shadows on every surface. Renders twice, with and without shadows, and keeps the "
     "difference"),
]


def _normal_update(self, context):
    if normals.preview_on(context):
        try:
            normals.preview_update(context, self)
        except Exception as e:  # never break the slider
            print("[Paintover PSD] preview:", e)


NORMAL_GROUP_ITEMS = [
    ("ISLANDS", "Surfaces",
     "Like Smooth by Angle: faces joined by an edge sharper than the Angle get separate masks. "
     "Every flat or gently curved patch of each object is one mask"),
    ("DIRECTION", "Direction",
     "Faces pointing the same way share a mask, even on different objects (all the tops, all "
     "the left sides...)"),
]


class NKPAINT_Frame(PropertyGroup):
    frame: IntProperty(name="Frame", description="A frame whose camera view goes into the canvas")


class NKPAINT_Settings(PropertyGroup):
    use_render: BoolProperty(name="Render", default=True,
                             description="The final image, as you see it in the render window")
    use_flat: BoolProperty(name="Flat Colors", default=True,
                           description="Base colors of the materials without light and shadow "
                                       "(Diffuse Color pass). Hidden in the PSD")
    use_object_masks: BoolProperty(name="Object Masks", default=True,
                                   description="One antialiased mask per object (Cryptomatte)")
    split_instances: BoolProperty(name="Split Instances", default=True,
                                  description="Objects whose Geometry Nodes make instances get "
                                              "one mask per instance instead of one for all. "
                                              "Adds a quick extra render when the scene has "
                                              "instances")
    use_material_masks: BoolProperty(name="Material Masks", default=True,
                                     description="One antialiased mask per material (Cryptomatte)")
    use_normal_masks: BoolProperty(name="Normal Masks", default=False,
                                   description="Masks by the direction of the surfaces (top, "
                                               "left, front...). Adds a quick extra render")
    normal_group: EnumProperty(name="Group", items=NORMAL_GROUP_ITEMS, default="ISLANDS",
                               update=_normal_update,
                               description="How faces are grouped into masks")
    normal_angle: bpy.props.FloatProperty(
        name="Angle", subtype="ANGLE", default=math.radians(30), min=0.0, max=math.pi,
        update=_normal_update,
        description="Faces whose directions differ by less than this share a mask. Higher = "
                    "fewer, bigger masks")
    use_shadows: BoolProperty(name="Shadows", default=True,
                              description="A black Shadows layer with the cast shadows")
    shadows: EnumProperty(name="Method", items=SHADOW_ITEMS, default="AUTO",
                          description="How the shadows are found")

    colored: BoolProperty(name="Colored Masks", default=True,
                          description="Each mask gets its own color. Turn the group on and click an "
                                      "object with the Move tool (Auto-Select) to jump to its layer")
    masks_visible: BoolProperty(name="Show Masks", default=False,
                                description="Open the PSD with the Object Masks group visible on top")
    skip_names: StringProperty(name="Skip",
                               description="Masks to leave out, separated by commas. Parts of names "
                                           "or wildcards, like 'Light, Camera*, *_helper'",
                               default="")
    directory: StringProperty(name="Folder", subtype="DIR_PATH", default="//",
                              description="Where the PSD is saved. // is the folder of the .blend")
    file_name: StringProperty(name="Name", default="",
                              description="File name without extension. Empty uses the .blend name "
                                          "and the frame number")
    open_folder: BoolProperty(name="Open Folder When Done", default=True)

    use_extended: BoolProperty(
        name="Extended Canvas", default=False,
        description="One PSD that covers what the camera sees on all the listed frames, at their "
                    "real place. Exact when the camera only rotates (perspective) or only "
                    "slides (orthographic). A perspective camera that moves is rendered from "
                    "the middle of its move")
    frames: CollectionProperty(type=NKPAINT_Frame)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def render_result():
    for img in bpy.data.images:
        if img.type == "RENDER_RESULT":
            return img
    return None


def save_render(scene, path, kind, depth="32", codec="ZIP"):
    """Save the Render Result as a multilayer EXR (all passes, linear) or as
    an 8-bit PNG (with the scene's color management, like the render window)."""
    st = scene.render.image_settings
    keys = ["media_type", "file_format", "color_mode", "color_depth", "exr_codec",
            "color_management"]
    saved = {k: getattr(st, k) for k in keys if hasattr(st, k)}
    try:
        if hasattr(st, "color_management"):
            st.color_management = "FOLLOW_SCENE"
        if kind == "EXR":
            if hasattr(st, "media_type"):
                st.media_type = "MULTI_LAYER_IMAGE"
            st.file_format = "OPEN_EXR_MULTILAYER"
            st.color_depth = depth
            st.exr_codec = codec
        else:
            if hasattr(st, "media_type"):
                st.media_type = "IMAGE"
            st.file_format = "PNG"
            st.color_mode = "RGBA"
            st.color_depth = "8"
        img = render_result()
        if img is None:
            raise RuntimeError("There is no render yet")
        img.save_render(path, scene=scene)
    finally:
        for k, v in saved.items():
            try:
                setattr(st, k, v)
            except (TypeError, AttributeError):
                pass
    if not os.path.exists(path):
        raise RuntimeError("Blender could not save the render")


def load_png_rgba(path):
    img = bpy.data.images.load(path, check_existing=False)
    try:
        w, h = img.size
        buf = np.empty(w * h * 4, np.float32)
        img.pixels.foreach_get(buf)
    finally:
        bpy.data.images.remove(img)
    return build.to_u8(buf.reshape(h, w, 4)[::-1])


def find_rgb(f, layer_prefix, pass_name):
    """[R, G, B] channel names of a pass, or None. An empty pass name means the
    plain R, G, B channels some apps write."""
    for case in (str.upper, str.lower):
        parts = [p for p in (layer_prefix, pass_name) if p]
        names = [".".join(parts + [case(c)]) for c in "rgb"]
        if all(n in f.index for n in names):
            return names
    return None


def find_alpha(f, layer_prefix):
    for n in ("%s.Combined.A" % layer_prefix, "%s.Combined.a" % layer_prefix, "A", "a"):
        if n in f.index:
            return n
    return None


def pass_rgb(f, names):
    return np.stack([f.channel(n) for n in names], axis=-1)


RENDERABLE = {"MESH", "CURVE", "SURFACE", "META", "FONT", "CURVES", "POINTCLOUD", "VOLUME"}


def scene_catchers(scene):
    return [o for o in scene.objects if o.type in RENDERABLE
            and getattr(o, "is_shadow_catcher", False) and not o.hide_render]


def resolve_shadow_mode(scene, mode, use=True):
    if not use:
        return "NONE"
    cycles = scene.render.engine == "CYCLES"
    if mode == "AUTO":
        return "CATCHER" if cycles and scene_catchers(scene) else "FULL"
    if mode == "CATCHER" and not cycles:
        return "FULL"
    return mode


class ShadowsOff:
    """Turn every shadow off for one render: lights stop casting shadows and
    objects stop blocking shadow rays (that covers the world light too)."""

    def __init__(self, scene):
        self.scene = scene
        self.saved = []

    def __enter__(self):
        for ob in self.scene.objects:
            if ob.type == "LIGHT":
                light = ob.data
                if hasattr(light, "use_shadow"):
                    self.saved.append((light, "use_shadow", light.use_shadow))
                    light.use_shadow = False
                cyc = getattr(light, "cycles", None)
                if cyc is not None and hasattr(cyc, "cast_shadow"):
                    self.saved.append((cyc, "cast_shadow", cyc.cast_shadow))
                    cyc.cast_shadow = False
            if hasattr(ob, "visible_shadow"):
                self.saved.append((ob, "visible_shadow", ob.visible_shadow))
                ob.visible_shadow = False
        return self

    def __exit__(self, *exc):
        for owner, attr, value in reversed(self.saved):
            try:
                setattr(owner, attr, value)
            except (AttributeError, ReferenceError):
                pass
        return False


class PassesOn:
    """Enable the passes the PSD needs and put everything back afterwards."""

    def __init__(self, view_layer, flat, crypto_obj, crypto_mat, catcher):
        self.vl = view_layer
        self.want = [(view_layer, "use_pass_diffuse_color", flat),
                     (view_layer, "use_pass_cryptomatte_object", crypto_obj),
                     (view_layer, "use_pass_cryptomatte_material", crypto_mat)]
        cyc = getattr(view_layer, "cycles", None)
        if cyc is not None and hasattr(cyc, "use_pass_shadow_catcher"):
            self.want.append((cyc, "use_pass_shadow_catcher", catcher))
        self.saved = []

    def __enter__(self):
        for owner, attr, on in self.want:
            if on and hasattr(owner, attr) and not getattr(owner, attr):
                self.saved.append((owner, attr))
                setattr(owner, attr, True)
        return self

    def __exit__(self, *exc):
        for owner, attr in self.saved:
            setattr(owner, attr, False)
        return False


def output_path(context, settings):
    folder = bpy.path.abspath(settings.directory or "//")
    if not folder or (settings.directory.startswith("//") and not bpy.data.filepath):
        raise RuntimeError("Save the .blend first, or pick an output folder")
    os.makedirs(folder, exist_ok=True)
    name = settings.file_name.strip()
    if not name:
        base = bpy.path.display_name_from_filepath(bpy.data.filepath) or "untitled"
        name = "%s_paintover_%04d" % (base, context.scene.frame_current)
    return os.path.join(folder, bpy.path.clean_name(name, replace="_") + ".psd")


def assemble(settings, f, layer_prefix, render_png=None, noshadow_png=None,
             noshadow_exr=None, shadow_mode="NONE", progress=None):
    """Read the EXR (and the PNGs) and write the PSD. Returns a short summary."""
    w, h = f.size
    alpha_name = find_alpha(f, layer_prefix)
    alpha = f.channel(alpha_name) if alpha_name else np.ones((h, w), np.float32)

    render = None
    if render_png:
        render = load_png_rgba(render_png)

    extras = []
    if settings.use_flat:
        names = find_rgb(f, layer_prefix, "Diffuse Color")
        if names:
            col = build.linear_to_srgb(pass_rgb(f, names))
            extras.append(("Flat Colors", np.concatenate(
                [build.to_u8(col), build.to_u8(alpha)[..., None]], axis=-1), False))
    if noshadow_png:
        extras.append(("Render Without Shadows", load_png_rgba(noshadow_png), False))
    if progress:
        progress(0.15)

    shadows, shadows_visible = None, True
    if shadow_mode == "CATCHER":
        names = find_rgb(f, layer_prefix, "Shadow Catcher")
        if names:
            shadows = build.shadow_alpha(build.luminance(pass_rgb(f, names)))
            if not shadows.any():
                shadows = None
    elif shadow_mode == "FULL" and noshadow_exr is not None:
        with_s = find_rgb(f, layer_prefix, "Combined")
        without = find_rgb(noshadow_exr, layer_prefix, "Combined")
        if with_s and without:
            shadows = build.shadow_alpha(build.shadow_ratio(pass_rgb(f, with_s),
                                                            pass_rgb(noshadow_exr, without)))
            shadows_visible = False  # the Render already has them
    if progress:
        progress(0.3)

    kinds = set()
    if settings.use_object_masks:
        kinds.add("Object")
    if settings.use_material_masks:
        kinds.add("Material")
    groups = []
    if kinds:
        sub = (lambda x: progress(0.3 + 0.6 * x)) if progress else None
        groups = build.collect_masks(f, kinds, build.parse_patterns(settings.skip_names), sub)
        if layer_prefix:
            mine = [g for g in groups if "(" not in g[0]]
            groups = mine or groups
    return [w, h, render if settings.use_render else None, extras, shadows, shadows_visible,
            list(groups)]


def render_extra_masks(context, settings, tmp):
    """Quick extra render (EEVEE) for Normal Masks and per-instance masks.
    Returns (normal group or None, [(instance number, coverage)])."""
    scene = context.scene
    normal = settings.use_normal_masks
    split = []
    if settings.use_object_masks and settings.split_instances:
        split = sorted(normals.instancers(context))
        rand_split = sorted(normals.other_instanced(context))
    else:
        rand_split = []
    if not normal and not split and not rand_split:
        return None, []
    path = os.path.join(tmp, "masks.exr")

    def save():
        # ids and normals are exact in half float; uncompressed reads back fastest
        save_render(scene, path, "EXR", depth="16", codec="NONE")
        return exr.EXRFile(path)
    mr = normals.render(context, settings, save, normal=normal, split=split, rand_split=rand_split)
    skip = build.parse_patterns(settings.skip_names)
    group = None
    if normal:
        group = normals.normal_masks(context, settings, mr) or None
    inst = normals.instance_coverage(mr) if (split or rand_split) else []
    return group, inst


def merge_instances(groups, inst):
    """Object masks cut by Geometry Nodes instance: one mask per instance."""
    return [(t, normals.piece_names(normals.split_by_instance(m, inst) if inst else m)
             if t.startswith("Object Masks") else m) for t, m in groups]


def write(settings, path, parts, guides=(), note=""):
    w, h, render, extras, shadows, shadows_visible, groups = parts
    n = build.write_psd(path, w, h, render, extras, shadows, shadows_visible, groups,
                        masks_visible=settings.masks_visible, colored=settings.colored,
                        guides=guides)
    bits = []
    if guides:
        bits.append("%d x %d px, %d frames" % (w, h, len(guides)))
        if note:
            bits.append(note)
    if shadows is not None:
        bits.append("shadows")
    bits.append("%d masks" % n)
    return ", ".join(bits)


def open_folder(path):
    try:
        bpy.ops.wm.path_open(filepath=os.path.dirname(path))
    except RuntimeError:
        pass


class _MaybeCamera:
    """The Extended Canvas camera when there is a plan, otherwise nothing."""

    def __init__(self, context, plan):
        self.cm = extended.Camera(context, plan) if plan else None

    def __enter__(self):
        if self.cm:
            self.cm.__enter__()
        return self

    def __exit__(self, *exc):
        if self.cm:
            self.cm.__exit__(*exc)
        return False


class _Progress:
    def __init__(self, context):
        self.wm = context.window_manager

    def __enter__(self):
        self.wm.progress_begin(0, 100)
        return self

    def __call__(self, x):
        self.wm.progress_update(int(max(0, min(1, x)) * 100))

    def __exit__(self, *exc):
        self.wm.progress_end()
        return False


# ---------------------------------------------------------------------------
# Operators
# ---------------------------------------------------------------------------

class NKPAINT_OT_render(Operator):
    bl_idname = "nk_paintover.render"
    bl_label = "Render Paintover PSD"
    bl_description = ("Render the current frame and save a layered PSD with the render, flat "
                      "colors, shadows and a mask per object and material")

    def execute(self, context):
        scene, vl = context.scene, context.view_layer
        st = scene.nk_paintover
        if scene.camera is None:
            self.report({"ERROR"}, "The scene has no camera")
            return {"CANCELLED"}
        if not (st.use_render or st.use_flat or st.use_object_masks or st.use_material_masks
                or st.use_normal_masks or st.use_shadows):
            self.report({"ERROR"}, "Nothing to save: turn on at least one layer")
            return {"CANCELLED"}
        try:
            path = output_path(context, st)
        except RuntimeError as e:
            self.report({"ERROR"}, str(e))
            return {"CANCELLED"}
        mode = resolve_shadow_mode(scene, st.shadows, st.use_shadows)
        normals.preview_stop(context)
        plan = None
        if st.use_extended:
            frames = extended.parse_frames(st.frames)
            if len(frames) < 2:
                self.report({"ERROR"}, "Extended Canvas: list at least two frames")
                return {"CANCELLED"}
            try:
                samples = extended.sample(context, frames)
                plan = extended.plan(context, samples, extended.classify(samples))
            except extended.ExtendedError as e:
                self.report({"ERROR"}, "Extended Canvas: %s" % e)
                return {"CANCELLED"}
            if not st.file_name.strip():
                path = path[:-4] + "_extended.psd"
        tmp = tempfile.mkdtemp(prefix="nk_paintover_")
        t0 = time.time()
        try:
            with _Progress(context) as prog, _MaybeCamera(context, plan), PassesOn(
                    vl, st.use_flat, st.use_object_masks, st.use_material_masks,
                    mode == "CATCHER"):
                noshadow_exr = noshadow_png = None
                # first, so the render window ends on the real render
                normal_group, inst_masks = render_extra_masks(context, st, tmp)
                prog(0.05)
                if mode == "FULL":
                    with ShadowsOff(scene):
                        bpy.ops.render.render(layer=vl.name)
                        save_render(scene, os.path.join(tmp, "noshadow.exr"), "EXR")
                        save_render(scene, os.path.join(tmp, "noshadow.png"), "PNG")
                    noshadow_exr = exr.EXRFile(os.path.join(tmp, "noshadow.exr"))
                    noshadow_png = os.path.join(tmp, "noshadow.png")
                    prog(0.1)
                bpy.ops.render.render(layer=vl.name)
                save_render(scene, os.path.join(tmp, "render.exr"), "EXR")
                save_render(scene, os.path.join(tmp, "render.png"), "PNG")
            f = exr.EXRFile(os.path.join(tmp, "render.exr"))
            parts = assemble(st, f, vl.name, render_png=os.path.join(tmp, "render.png"),
                             noshadow_png=noshadow_png, noshadow_exr=noshadow_exr,
                             shadow_mode=mode)
            parts[-1] = merge_instances(parts[-1], inst_masks)
            if normal_group:
                objs = [] if st.normal_group == "DIRECTION" else next(
                    (m for t, m in parts[-1] if t.startswith("Object Masks")), [])
                skip = build.parse_patterns(st.skip_names)
                named = [(n, m) for n, m in normals.name_after_objects(normal_group, objs)
                         if not build._skip(n, skip)]
                if named:
                    parts[-1].append(("Normal Masks", named))
            guides = extended.outline_masks(plan) if plan else ()
            note = ""
            if plan and plan["mode"] == "MOVING":
                note = "seen from the middle of the move, frames lined up at %.3g m" % plan["depth"]
            summary = write(st, path, parts, guides, note)
        except (RuntimeError, exr.EXRError, OSError) as e:
            self.report({"ERROR"}, "Paintover PSD: %s" % e)
            return {"CANCELLED"}
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
        self.report({"INFO"}, "Saved %s (%s, %.0fs)" % (os.path.basename(path), summary,
                                                         time.time() - t0))
        if st.open_folder:
            open_folder(path)
        return {"FINISHED"}


class NKPAINT_OT_frame_add(Operator):
    bl_idname = "nk_paintover.frame_add"
    bl_label = "Add Frame"
    bl_description = "Add a frame to the Extended Canvas (starts at the current frame)"
    bl_options = {"REGISTER", "UNDO", "INTERNAL"}

    def execute(self, context):
        st = context.scene.nk_paintover
        st.frames.add().frame = context.scene.frame_current
        return {"FINISHED"}


class NKPAINT_OT_frame_remove(Operator):
    bl_idname = "nk_paintover.frame_remove"
    bl_label = "Remove Frame"
    bl_description = "Remove this frame from the Extended Canvas"
    bl_options = {"REGISTER", "UNDO", "INTERNAL"}

    index: IntProperty()

    def execute(self, context):
        st = context.scene.nk_paintover
        if 0 <= self.index < len(st.frames):
            st.frames.remove(self.index)
        return {"FINISHED"}


class NKPAINT_OT_preview_normals(Operator):
    bl_idname = "nk_paintover.preview_normals"
    bl_label = "Preview Normal Masks"
    bl_description = ("Color the scene by Normal Mask in the viewport (Material Preview). Move "
                      "the Angle until the groups look right, then click again to go back. "
                      "Nothing in the scene is changed")

    def execute(self, context):
        if normals.preview_on(context):
            normals.preview_stop(context)
            return {"FINISHED"}
        normals.preview_start(context, context.scene.nk_paintover)
        return {"FINISHED"}


class NKPAINT_OT_make_catcher(Operator):
    bl_idname = "nk_paintover.make_catcher"
    bl_label = "Selected as Shadow Catcher"
    bl_description = ("Mark the selected objects (a floor, a wall) as Shadow Catcher: they vanish "
                      "from the render and only the shadows on them stay, in the Shadows layer")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return bool(context.selected_objects)

    def execute(self, context):
        n = 0
        for ob in context.selected_objects:
            if ob.type in RENDERABLE and hasattr(ob, "is_shadow_catcher"):
                ob.is_shadow_catcher = True
                n += 1
        self.report({"INFO"}, "%d object(s) now catch shadows" % n)
        return {"FINISHED"}


# ---------------------------------------------------------------------------
# UI
# ---------------------------------------------------------------------------

class NKPAINT_PT_panel(Panel):
    bl_label = "Paintover PSD"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "output"

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        st = scene.nk_paintover
        layout.use_property_split = True
        layout.use_property_decorate = False

        box = layout.column(heading="Layers")
        box.prop(st, "use_render")
        box.prop(st, "use_flat")
        box.prop(st, "use_object_masks")
        if st.use_object_masks:
            box.prop(st, "split_instances")
        box.prop(st, "use_material_masks")
        box.prop(st, "use_normal_masks")
        if st.use_normal_masks:
            sub = box.column(align=True)
            sub.row(align=True).prop(st, "normal_group", expand=True)
            row = sub.row(align=True)
            row.prop(st, "normal_angle")
            on = normals.preview_on(context)
            row.operator("nk_paintover.preview_normals", text="", icon="HIDE_OFF" if on else "HIDE_ON",
                         depress=on)
        box.prop(st, "use_shadows")
        if st.use_shadows:
            box.prop(st, "shadows")
        mode = resolve_shadow_mode(scene, st.shadows, st.use_shadows)
        if st.use_shadows:
            info = layout.column(align=True)
            if mode == "CATCHER" and not scene_catchers(scene):
                info.label(text="No Shadow Catcher in the scene", icon="ERROR")
                info.operator("nk_paintover.make_catcher", icon="SHADING_SOLID")
            elif mode == "CATCHER":
                info.label(text="Shadows on: " + ", ".join(o.name for o in scene_catchers(scene)[:3]),
                           icon="LIGHT_SUN")
            elif mode == "FULL":
                info.label(text="Renders twice: with and without shadows", icon="TIME")
                if st.shadows == "AUTO" and scene.render.engine == "CYCLES":
                    info.operator("nk_paintover.make_catcher", icon="SHADING_SOLID")

        col = layout.column(heading="Masks")
        col.active = st.use_object_masks or st.use_material_masks or st.use_normal_masks
        col.prop(st, "colored")
        col.prop(st, "masks_visible")
        col.prop(st, "skip_names")



class NKPAINT_PT_extended(Panel):
    bl_label = "Extended Canvas"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "output"
    bl_parent_id = "NKPAINT_PT_panel"
    bl_options = {"DEFAULT_CLOSED"}

    def draw_header(self, context):
        self.layout.prop(context.scene.nk_paintover, "use_extended", text="")

    def draw(self, context):
        layout = self.layout
        st = context.scene.nk_paintover
        layout.active = st.use_extended
        col = layout.column(align=True)
        for i, it in enumerate(st.frames):
            row = col.row(align=True)
            row.prop(it, "frame")
            row.operator("nk_paintover.frame_remove", text="", icon="REMOVE").index = i
        col.operator("nk_paintover.frame_add", text="Add Frame", icon="ADD")
        info = layout.column(align=True)
        info.scale_y = 0.8
        info.label(text="Exact when the camera only rotates", icon="INFO")
        info.label(text="A moving camera is seen from the middle")
        info.label(text="Objects as on the current frame")


class NKPAINT_PT_output(Panel):
    bl_label = "Paintover PSD Output"
    bl_space_type = "PROPERTIES"
    bl_region_type = "WINDOW"
    bl_context = "output"
    bl_parent_id = "NKPAINT_PT_panel"
    bl_options = {"HIDE_HEADER"}

    def draw(self, context):
        layout = self.layout
        st = context.scene.nk_paintover
        layout.use_property_split = True
        layout.use_property_decorate = False
        col = layout.column()
        col.prop(st, "directory")
        col.prop(st, "file_name")
        col.prop(st, "open_folder")

        col = layout.column()
        col.scale_y = 1.4
        col.operator("nk_paintover.render", icon="RENDER_STILL")


def menu_render(self, context):
    self.layout.separator()
    self.layout.operator("nk_paintover.render", icon="RENDER_STILL")


classes = (NKPAINT_Frame, NKPAINT_Settings, NKPAINT_OT_render, NKPAINT_OT_frame_add,
           NKPAINT_OT_frame_remove, NKPAINT_OT_preview_normals, NKPAINT_OT_make_catcher,
           NKPAINT_PT_panel, NKPAINT_PT_extended, NKPAINT_PT_output)


@bpy.app.handlers.persistent
def _stop_preview(*_):
    normals.preview_stop()


@bpy.app.handlers.persistent
def _cleanup(*_):
    normals.cleanup_leftovers()


def register():
    for h in (bpy.app.handlers.save_pre, bpy.app.handlers.load_pre):
        if _stop_preview not in h:
            h.append(_stop_preview)
    if _cleanup not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_cleanup)
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.nk_paintover = PointerProperty(type=NKPAINT_Settings)
    bpy.types.TOPBAR_MT_render.append(menu_render)


def unregister():
    normals.preview_stop()
    for h in (bpy.app.handlers.save_pre, bpy.app.handlers.load_pre):
        if _stop_preview in h:
            h.remove(_stop_preview)
    if _cleanup in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_cleanup)
    bpy.types.TOPBAR_MT_render.remove(menu_render)
    del bpy.types.Scene.nk_paintover
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
