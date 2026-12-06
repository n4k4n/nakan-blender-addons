# SPDX-License-Identifier: GPL-3.0-or-later
"""Normal Masks: masks by surface direction.

Two ways to group the faces:
- Surfaces (default): like Smooth by Angle. Faces joined by an edge sharper than the Angle
  are split apart, so every flat or gently curved patch of every object gets its own mask
  (the 3 coplanar faces on top of a T share one, the two fronts of the T do not).
- Direction: every face pointing the same way shares a mask, across all objects.

How it renders, without touching any material or mesh:
- A temporary Geometry Nodes modifier (Surfaces only) stores the patch number of every
  face ("Edges to Face Groups" split at the sharp edges); it is removed afterwards.
- Every object gets a temporary pass index, so patches of different objects differ.
- An override material writes the group id to an AOV, and the true normal to another.
- A quick EEVEE render at several times the resolution, without filtering, gives one exact
  id per sub-pixel; averaging the sub-pixels gives antialiased masks, however many groups.
The same override, with a color per group, is the viewport preview.
"""

import math
import re

import bpy
import numpy as np

from . import cover

# AOVs of the mask render. EEVEE keeps passes in half floats, which hold whole numbers
# exactly only up to 2048, so bigger numbers are split in two (lo = n % 1024, hi = n // 1024)
AOV_OBJ = "nkn_obj"     # object pass index (temporary), from 1
AOV_DIR = "nkn_dir"     # Direction mode: number of the closest direction, from 1
AOV_PLO, AOV_PHI = "nkn_plo", "nkn_phi"  # surface patch number
AOV_ILO, AOV_IHI = "nkn_ilo", "nkn_ihi"  # Geometry Nodes instance number + 1 (0 = no instance)
AOV_NORMAL = "nkn_normal"
AOV_RLO, AOV_RHI = "nkn_rlo", "nkn_rhi"  # Object Info Random, 2 x 11 bits (other instances)
VALUE_AOVS = (AOV_OBJ, AOV_DIR, AOV_PLO, AOV_PHI, AOV_ILO, AOV_IHI, AOV_RLO, AOV_RHI)
MAT_NAME = ".NK Normal Masks"
GN_NAME = ".NK Mask Ids"
MOD_NAME = "NK Paintover Masks (temporary)"
ATTR = "nk_island"
ATTR_INST = "nk_instance"
SPLIT = 1024
MAX_OBJECTS = 2047
MAX_DIRECTIONS = 32
MAX_MASKS = 2000
RENDERABLE = {"MESH", "CURVE", "SURFACE", "META", "FONT"}


# ---------------------------------------------------------------------------
# Direction groups (Direction mode)
# ---------------------------------------------------------------------------

def scene_faces(context):
    """(normals (N,3) world, areas (N,)) of the faces the camera can see the front of."""
    scene = context.scene
    dg = context.evaluated_depsgraph_get()
    cam = scene.camera
    cam_pos = np.array(cam.matrix_world.translation) if cam else None
    ortho = cam is not None and cam.data.type == "ORTHO"
    cam_fwd = -np.array(cam.matrix_world.to_3x3().col[2]) if cam else None
    normals, areas = [], []
    for inst in dg.object_instances:
        ob = inst.object
        if ob.type not in RENDERABLE or not ob.visible_camera:
            continue
        try:
            me = ob.to_mesh()
        except RuntimeError:
            continue
        try:
            n = len(me.polygons)
            if not n:
                continue
            nr = np.empty(n * 3, np.float32)
            ar = np.empty(n, np.float32)
            ce = np.empty(n * 3, np.float32)
            me.polygons.foreach_get("normal", nr)
            me.polygons.foreach_get("area", ar)
            me.polygons.foreach_get("center", ce)
        finally:
            ob.to_mesh_clear()
        mw = np.array(inst.matrix_world, np.float64)
        m3 = mw[:3, :3]
        nw = nr.reshape(-1, 3) @ np.linalg.inv(m3)  # normals: inverse transpose
        ln = np.linalg.norm(nw, axis=1)
        ok = ln > 1e-12
        nw = nw[ok] / ln[ok, None]
        ar = ar[ok] * abs(np.linalg.det(m3)) ** (2.0 / 3.0)
        cw = ce.reshape(-1, 3)[ok] @ m3.T + mw[:3, 3]
        if cam is not None:  # keep the faces turned towards the camera
            view = np.broadcast_to(cam_fwd, cw.shape) if ortho else cw - cam_pos
            front = (nw * view).sum(1) < 0
            nw, ar = nw[front], ar[front]
        normals.append(nw)
        areas.append(ar)
    if not normals:
        return np.zeros((0, 3)), np.zeros(0)
    return np.concatenate(normals), np.concatenate(areas)


def group_directions(normals, areas, angle):
    """Group directions (K,3), largest area first. Faces within `angle` (radians) of a
    group's first face join it; its direction is their area-weighted mean."""
    if not len(normals):
        return np.zeros((0, 3))
    q = np.round(normals, 3)  # same directions add up
    uq, inv = np.unique(q, axis=0, return_inverse=True)
    inv = inv.reshape(-1)
    w = np.bincount(inv, weights=areas, minlength=len(uq))
    s = np.zeros((len(uq), 3))
    for c in range(3):
        s[:, c] = np.bincount(inv, weights=normals[:, c] * areas, minlength=len(uq))
    d = s / np.maximum(np.linalg.norm(s, axis=1, keepdims=True), 1e-12)
    left = w > 0
    cos_a = math.cos(min(max(angle, 0.0), math.pi))
    dirs = []
    while left.any() and len(dirs) < MAX_DIRECTIONS:
        seed = np.argmax(np.where(left, w, -1.0))
        near = left & ((d @ d[seed]) >= cos_a - 1e-9)
        m = (d[near] * w[near, None]).sum(0)
        dirs.append(m / max(np.linalg.norm(m), 1e-12))
        left &= ~near
    return np.array(dirs)


def direction_name(v, camera):
    """Top, Bottom, Front (facing the camera), Back, Left, Right, or two of them."""
    up = np.array([0.0, 0.0, 1.0])
    if camera is not None:
        m3 = np.array(camera.matrix_world.to_3x3())
        right, front = m3[:, 0], m3[:, 2]  # camera X, and towards the camera
    else:
        right, front = np.array([1.0, 0, 0]), np.array([0, -1.0, 0])
    front = front - up * (front @ up)
    front /= max(np.linalg.norm(front), 1e-9)
    right = right - up * (right @ up)
    right /= max(np.linalg.norm(right), 1e-9)
    parts = [(v @ up, "Top", "Bottom"), (v @ front, "Front", "Back"), (v @ right, "Right", "Left")]
    strong = sorted(range(3), key=lambda i: -abs(parts[i][0]))
    keep = sorted(i for i in strong[:2] if abs(parts[i][0]) > 0.38) or strong[:1]
    return " ".join(parts[i][1] if parts[i][0] > 0 else parts[i][2] for i in keep)


# ---------------------------------------------------------------------------
# Temporary scene setup
# ---------------------------------------------------------------------------

def _ids_group(angle):
    """Geometry Nodes added at the end of the stack, only while masks render or preview:
    number the instances (nk_instance = index + 1), realize them, then number the surface
    patches split at edges sharper than the angle (nk_island)."""
    ng = bpy.data.node_groups.get(GN_NAME)
    if ng is None:
        ng = bpy.data.node_groups.new(GN_NAME, "GeometryNodeTree")
        ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
        ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
        N, L = ng.nodes, ng.links
        gi = N.new("NodeGroupInput")
        go = N.new("NodeGroupOutput")
        idx = N.new("GeometryNodeInputIndex")
        one = N.new("FunctionNodeIntegerMath") if hasattr(bpy.types, "FunctionNodeIntegerMath") \
            else N.new("ShaderNodeMath")
        one.operation = "ADD"
        L.new(idx.outputs[0], one.inputs[0])
        one.inputs[1].default_value = 1
        si = N.new("GeometryNodeStoreNamedAttribute")
        si.data_type = "INT"
        si.domain = "INSTANCE"
        si.inputs["Name"].default_value = ATTR_INST
        ri = N.new("GeometryNodeRealizeInstances")
        ea = N.new("GeometryNodeInputMeshEdgeAngle")
        cmp = N.new("FunctionNodeCompare")
        cmp.name = "nk_angle"
        cmp.data_type = "FLOAT"
        cmp.operation = "GREATER_THAN"
        fg = N.new("GeometryNodeEdgesToFaceGroups")
        st = N.new("GeometryNodeStoreNamedAttribute")
        st.data_type = "INT"
        st.domain = "FACE"
        st.inputs["Name"].default_value = ATTR
        L.new(gi.outputs[0], si.inputs["Geometry"])
        L.new(one.outputs[0], si.inputs["Value"])
        L.new(si.outputs[0], ri.inputs["Geometry"])
        L.new(ri.outputs[0], st.inputs["Geometry"])
        L.new(ea.outputs["Unsigned Angle"], cmp.inputs[0])
        L.new(cmp.outputs[0], fg.inputs["Boundary Edges"])
        L.new(fg.outputs["Face Group ID"], st.inputs["Value"])
        L.new(st.outputs[0], go.inputs[0])
    ng.nodes["nk_angle"].inputs[1].default_value = float(angle)
    return ng


GN_TYPES = {"MESH", "CURVE", "CURVES", "POINTCLOUD", "FONT", "SURFACE", "VOLUME", "GREASEPENCIL"}


def _scene_objects(scene):
    return [o for o in scene.objects if o.type in RENDERABLE or o.type in GN_TYPES]


def instancers(context):
    """Names of the objects whose Geometry Nodes make instances (of objects or collections)."""
    out = set()
    dg = context.evaluated_depsgraph_get()
    for inst in dg.object_instances:
        if not inst.is_instance or inst.parent is None:
            continue
        par = inst.parent.original
        if any(m.type == "NODES" for m in getattr(par, "modifiers", ())):
            out.add(par.name)
    return out


def other_instanced(context):
    """Names of objects that show up as instances of something that is not Geometry Nodes:
    collection instances (Empties), particles, instancing by vertices or faces. Their copies
    are told apart by Object Info > Random."""
    out = set()
    dg = context.evaluated_depsgraph_get()
    for inst in dg.object_instances:
        if not inst.is_instance or inst.parent is None:
            continue
        par = inst.parent.original
        if any(m.type == "NODES" for m in getattr(par, "modifiers", ())):
            continue
        out.add(inst.object.original.name)
    return out


class Setup:
    """Temporary pass indices, Geometry Nodes ids, override material and AOVs.
    Everything is put back by restore()."""

    def __init__(self, scene, view_layer):
        self.scene, self.vl = scene, view_layer
        self.saved = []
        self.mods = []
        self.aovs = []
        self.objects = {}
        self.injected = []
        self.appended = []

    def _set(self, owner, attr, value):
        if hasattr(owner, attr):
            self.saved.append((owner, attr, getattr(owner, attr)))
            setattr(owner, attr, value)

    def apply(self, mode, angle, dirs, aovs=True, gn_objects=None, extra=(), inject_ids=False):
        """gn_objects: names that get the ids modifier (None = every mesh, for Surfaces).
        extra: more object names that need a pass index (objects only seen as instances,
        from collections that are not in the scene)."""
        obs = _scene_objects(self.scene)
        have = {o.name for o in obs}
        obs += [bpy.data.objects[n] for n in extra if n in bpy.data.objects and n not in have]
        for i, ob in enumerate(obs, start=1):
            if i > MAX_OBJECTS:
                break
            self._set(ob, "pass_index", i)
            self.objects[i] = ob.name
            want = ob.name in gn_objects if gn_objects is not None else \
                (mode == "ISLANDS" and ob.type == "MESH")
            if want and ob.type in GN_TYPES:
                m = ob.modifiers.new(MOD_NAME, "NODES")
                m.node_group = _ids_group(angle)
                m.show_in_editmode = True
                self.mods.append((ob, m.name))
        if inject_ids:
            self._inject(mode, dirs, obs)
        else:
            mat = build_material(mode, dirs, aovs)
            self._set(self.vl, "material_override", mat)
        if aovs:
            have = {a.name for a in self.vl.aovs}
            for name in VALUE_AOVS + (AOV_NORMAL,):
                if aovs is not True and name not in aovs:
                    continue  # fewer passes = a lighter EXR to write and read
                if name not in have:
                    a = self.vl.aovs.add()
                    a.name, a.type = name, ("COLOR" if name == AOV_NORMAL else "VALUE")
                    self.aovs.append(name)
        return self

    def _inject(self, mode, dirs, obs):
        """The ids go into the scene's own materials (alpha and cut-outs are kept); objects
        without a material get the plain id material in an empty or extra slot."""
        mats = set()
        if self.vl.material_override is not None:
            mats.add(self.vl.material_override)
        else:
            dg = bpy.context.evaluated_depsgraph_get()
            for inst in dg.object_instances:
                ob = inst.object
                for slot in ob.material_slots:
                    if slot.material is not None:
                        mats.add(slot.material.original)
                for m in getattr(getattr(ob, "data", None), "materials", ()) or ():
                    if m is not None:
                        mats.add(m.original)
        for m in mats:
            if m.node_tree is None or m.name == MAT_NAME:
                continue
            inject(m, mode, dirs)
            self.injected.append(m)
            if getattr(m, "surface_render_method", "") == "BLENDED":
                self._set(m, "surface_render_method", "DITHERED")  # Blended skips the passes
        if self.vl.material_override is not None:
            return
        plain = None
        done = set()
        for ob in obs:
            data = getattr(ob, "data", None)
            if data is None or not hasattr(data, "materials"):
                continue
            empty = [s for s in ob.material_slots if s.material is None]
            if not ob.material_slots and data.as_pointer() not in done:
                plain = plain or build_material(mode, dirs, aovs=True)
                data.materials.append(plain)
                self.appended.append(data)
                done.add(data.as_pointer())
            for slot in empty:
                plain = plain or build_material(mode, dirs, aovs=True)
                self._set(slot, "material", plain)

    def set_angle(self, angle):
        ng = bpy.data.node_groups.get(GN_NAME)
        if ng is not None:
            ng.nodes["nk_angle"].inputs[1].default_value = float(angle)

    def restore(self):
        for m in self.injected:
            try:
                eject(m)
            except ReferenceError:
                pass
        self.injected = []
        for data in self.appended:
            try:
                if len(data.materials) and data.materials[-1] is not None and \
                        data.materials[-1].name == MAT_NAME:
                    if len(data.materials) == 1:
                        data.materials.clear()  # pop() leaves an empty slot on the objects
                    else:
                        data.materials.pop()
            except ReferenceError:
                pass
        self.appended = []
        for ob, name in self.mods:
            try:
                m = ob.modifiers.get(name)
                if m is not None:
                    ob.modifiers.remove(m)
            except ReferenceError:
                pass
        self.mods = []
        for owner, attr, value in reversed(self.saved):
            try:
                setattr(owner, attr, value)
            except (AttributeError, ReferenceError, TypeError):
                pass
        self.saved = []
        for name in self.aovs:
            for a in self.vl.aovs:
                if a.name == name:
                    self.vl.aovs.remove(a)
                    break
        self.aovs = []
        for coll, name in ((bpy.data.materials, MAT_NAME), (bpy.data.node_groups, GN_NAME)):
            d = coll.get(name)
            if d is not None and d.users == 0:
                coll.remove(d)


def _math(N, L, op, a, b):
    n = N.new("ShaderNodeMath")
    n.operation = op
    for i, v in enumerate((a, b)):
        if isinstance(v, (int, float)):
            n.inputs[i].default_value = float(v)
        else:
            L.new(v, n.inputs[i])
    return n.outputs[0]


TAG = "NKPO_"  # nodes added to the user's materials (removed afterwards)


def _id_graph(nt, mode, dirs, aovs=True, color=True):
    """Add the id nodes to a node tree: AOVs (object, direction, patch, instance, copy,
    true normal) and, if color, a preview color. Returns the color socket or None."""
    N, L = nt.nodes, nt.links
    geo = N.new("ShaderNodeNewGeometry")
    oi = N.new("ShaderNodeObjectInfo")
    obj = oi.outputs["Object Index"]

    def attr(name):
        a = N.new("ShaderNodeAttribute")
        a.attribute_type = "GEOMETRY"
        a.attribute_name = name
        return a.outputs["Fac"]
    patch, inst = attr(ATTR), attr(ATTR_INST)

    d = None
    if mode == "DIRECTION" and dirs is not None and len(dirs):
        dots = []
        for v in dirs:
            dn = N.new("ShaderNodeVectorMath")
            dn.operation = "DOT_PRODUCT"
            L.new(geo.outputs["True Normal"], dn.inputs[0])
            dn.inputs[1].default_value = tuple(float(x) for x in v)
            dots.append(dn.outputs["Value"])
        one = N.new("ShaderNodeValue")
        one.outputs[0].default_value = 1.0
        best, d = dots[0], one.outputs[0]
        for k in range(1, len(dots)):
            gt = _math(N, L, "GREATER_THAN", dots[k], best)
            best = _math(N, L, "MAXIMUM", dots[k], best)
            mix = N.new("ShaderNodeMix")  # id = gt ? k+1 : id
            mix.data_type = "FLOAT"
            L.new(gt, mix.inputs["Factor"])
            L.new(d, mix.inputs["A"])
            mix.inputs["B"].default_value = float(k + 1)
            d = mix.outputs["Result"]
        color_id = d
    else:
        # one color per patch of each instance of each object
        color_id = _math(N, L, "ADD", _math(N, L, "MULTIPLY", obj, 7919.0),
                         _math(N, L, "ADD", _math(N, L, "MULTIPLY", inst, 131.0), patch))
    out = None
    if color:
        noise = N.new("ShaderNodeTexWhiteNoise")
        noise.noise_dimensions = "1D"
        L.new(color_id, noise.inputs["W"])
        hsv = N.new("ShaderNodeHueSaturation")  # bright, saturated colors for the preview
        hsv.inputs["Saturation"].default_value = 1.6
        hsv.inputs["Value"].default_value = 1.3
        L.new(noise.outputs["Color"], hsv.inputs["Color"])
        out = hsv.outputs[0]
    if aovs:
        def lo(x):
            return _math(N, L, "FLOORED_MODULO", x, SPLIT)

        def hi(x):
            return _math(N, L, "FLOOR", _math(N, L, "DIVIDE", x, SPLIT), 0.0)
        r = _math(N, L, "MULTIPLY", oi.outputs["Random"], 2048.0)
        r2 = _math(N, L, "FLOOR", _math(N, L, "MULTIPLY", _math(N, L, "FRACT", r, 0.0), 2048.0), 0.0)
        for name, sock in ((AOV_RLO, _math(N, L, "FLOOR", r, 0.0)), (AOV_RHI, r2),
                           (AOV_OBJ, obj), (AOV_DIR, d), (AOV_PLO, lo(patch)), (AOV_PHI, hi(patch)),
                           (AOV_ILO, lo(inst)), (AOV_IHI, hi(inst))):
            if sock is None:
                continue
            a = N.new("ShaderNodeOutputAOV")
            a.aov_name = name
            L.new(sock, a.inputs["Value"])
        b = N.new("ShaderNodeOutputAOV")
        b.aov_name = AOV_NORMAL
        L.new(geo.outputs["True Normal"], b.inputs["Color"])
    return out


def build_material(mode, dirs, aovs=True):
    """Override / fallback material: the id nodes and an emission color per group (the
    preview)."""
    mat = bpy.data.materials.get(MAT_NAME) or bpy.data.materials.new(MAT_NAME)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emit = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(emit.outputs[0], out.inputs["Surface"])
    col = _id_graph(nt, mode, dirs, aovs, color=True)
    if col is not None:
        nt.links.new(col, emit.inputs["Color"])
    return mat


def inject(mat, mode, dirs):
    """Add the id AOVs to one of the user's materials, so the mask render keeps its own
    alpha (cut-out leaves...). The nodes are tagged and removed by eject()."""
    nt = mat.node_tree
    before = set(n.as_pointer() for n in nt.nodes)
    _id_graph(nt, mode, dirs, aovs=True, color=False)
    for n in nt.nodes:
        if n.as_pointer() not in before:
            n.name = TAG + n.name
            n.select = False


def eject(mat):
    nt = getattr(mat, "node_tree", None)
    if nt is None:
        return
    for n in [n for n in nt.nodes if n.name.startswith(TAG)]:
        nt.nodes.remove(n)


def cleanup_leftovers():
    """Remove id nodes left in materials by a crash in the middle of a render."""
    for m in bpy.data.materials:
        if m.node_tree is not None and any(n.name.startswith(TAG) for n in m.node_tree.nodes):
            eject(m)


# ---------------------------------------------------------------------------
# Render
# ---------------------------------------------------------------------------

def supersampling(scene, max_pixels=24_000_000):
    """Sub-pixels per side for the mask render: 3 for Full HD, 2 for 4K. The edges between
    objects come from the real render's Cryptomatte, so this only shapes the edges between
    surfaces and instances; more would cost memory and time for no visible gain."""
    r = scene.render
    w = r.resolution_x * r.resolution_percentage / 100.0
    h = r.resolution_y * r.resolution_percentage / 100.0
    for s in (4, 3, 2):
        if w * h * s * s <= max_pixels:
            return s
    return 2 if w * h * 4 <= 40_000_000 else 1


class MaskRender:
    """Result of the mask render: per sub-pixel numbers (int arrays at s x resolution)."""

    def __init__(self, obj, inst, patch, direction, normal, s, objects, dirs, inst_names,
                 rand=None, rand_names=()):
        self.obj, self.inst, self.patch, self.dir = obj, inst, patch, direction
        self.normal, self.s, self.objects, self.dirs = normal, s, objects, dirs
        self.inst_names = inst_names
        self.rand, self.rand_names = rand, set(rand_names)


def render(context, settings, save_exr, normal=True, split=(), rand_split=()):
    """One quick EEVEE render with the ids. save_exr() saves the Render Result and returns an
    EXRFile. normal: Normal Masks wanted. split: instancer names whose instances get a mask
    each. Returns a MaskRender."""
    scene, vl = context.scene, context.view_layer
    mode = settings.normal_group if normal else "NONE"
    dirs = None
    if mode == "DIRECTION":
        dirs = group_directions(*scene_faces(context), settings.normal_angle)
    inst_all = set(split)
    gn = set(split)
    if mode == "ISLANDS":
        gn |= {o.name for o in _scene_objects(scene) if o.type == "MESH"}
        gn |= set(inst_all)  # instanced shapes get their own patches too
    s = supersampling(scene)
    setup = Setup(scene, vl)
    r = scene.render
    need = {AOV_OBJ}
    if split or mode == "ISLANDS":
        need |= {AOV_ILO, AOV_IHI}
    if rand_split or mode == "ISLANDS":
        need |= {AOV_RLO, AOV_RHI}
    if mode == "ISLANDS":
        need |= {AOV_PLO, AOV_PHI, AOV_NORMAL}
    elif mode == "DIRECTION":
        need |= {AOV_DIR, AOV_NORMAL}
    try:
        setup.apply(mode, settings.normal_angle, dirs, aovs=need, gn_objects=gn,
                    extra=rand_split, inject_ids=True)
        # only the ids: no Cryptomatte, Diffuse Color... in this render (they are huge at
        # this resolution and the real render makes them anyway)
        for owner in (vl, getattr(vl, "eevee", None), getattr(vl, "cycles", None)):
            if owner is None:
                continue
            for k in dir(owner):
                if k.startswith("use_pass_") and k != "use_pass_combined":
                    try:
                        if getattr(owner, k) is True:
                            setup._set(owner, k, False)
                    except (AttributeError, TypeError):
                        pass
        engines = {e.identifier for e in r.bl_rna.properties["engine"].enum_items}
        setup._set(r, "engine", "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines
                   else "BLENDER_EEVEE")  # 4.2-4.4 call it EEVEE Next
        setup._set(scene.eevee, "taa_render_samples", 1)
        setup._set(r, "filter_size", 0.0)
        setup._set(r, "resolution_percentage", int(round(r.resolution_percentage * s)))
        setup._set(r, "use_motion_blur", False)
        setup._set(r, "use_compositing", False)
        setup._set(r, "use_sequencer", False)
        bpy.ops.render.render(layer=vl.name)
        f = save_exr()
    finally:
        setup.restore()
    names = f.channel_names()

    def chan(tag):
        c = next((c for c in names if (tag + ".") in c or c.endswith(tag)), None)
        return None if c is None else np.clip(np.rint(f.channel(c)), 0, None).astype(np.int32)
    obj = chan(AOV_OBJ)
    if obj is None:
        raise RuntimeError("The mask render has no id pass")
    zero = np.zeros_like(obj)

    def pair(a, b):
        lo, hi = chan(a), chan(b)
        return (zero if lo is None else lo) + (zero if hi is None else hi) * SPLIT
    nch = {c.rsplit(".", 1)[-1].upper(): c for c in names if (AOV_NORMAL + ".") in c}
    nrm = np.stack([f.channel(nch[k]) for k in "RGB"], axis=-1) if all(k in nch for k in "RGB") \
        else None
    d = chan(AOV_DIR)
    rl, rh = chan(AOV_RLO), chan(AOV_RHI)
    rand = None if rl is None or rh is None else rl * 2048 + rh
    return MaskRender(obj, pair(AOV_ILO, AOV_IHI), pair(AOV_PLO, AOV_PHI),
                      zero if d is None else d, nrm, s, setup.objects, dirs, inst_all,
                      rand, rand_split)


def masks_from_labels(lab, nrm, s, min_pixels=4.0):
    """{label: (Crop coverage, mean normal or None)} from a supersampled int label image
    (0 = nothing). Pixels whose sub-pixels all agree (most of them) are taken whole; only
    the mixed ones (edges) are counted sub-pixel by sub-pixel."""
    H, W = lab.shape[0] // s, lab.shape[1] // s
    lab = lab[:H * s, :W * s]
    ss = s * s
    blocks = lab.reshape(H, s, W, s).transpose(0, 2, 1, 3).reshape(H * W, ss)
    first = blocks[:, 0]
    uni = (blocks == first[:, None]).all(axis=1) if ss > 1 else np.ones(H * W, bool)
    pu = np.flatnonzero(uni & (first != 0))
    pm = np.flatnonzero(~uni)
    sub = blocks[pm].reshape(-1)
    keep = sub != 0
    labels = np.concatenate([first[pu], sub[keep]])
    pixels = np.concatenate([pu, np.repeat(pm, ss)[keep]])
    weights = np.concatenate([np.ones(len(pu)), np.full(int(keep.sum()), 1.0 / ss)])
    extra = []
    if nrm is not None:
        nb = nrm[:H * s, :W * s].reshape(H, s, W, s, 3).transpose(0, 2, 1, 3, 4).reshape(H * W, ss, 3)
        nn = np.concatenate([nb[pu].sum(axis=1), nb[pm].reshape(-1, 3)[keep]])
        extra = [nn[:, 0], nn[:, 1], nn[:, 2]]
    found = []
    for key, arrs in cover.grouped(labels, pixels, weights, *extra):
        area = float(arrs[1].sum())
        if area >= min_pixels:
            found.append((area, int(key), arrs))
    found.sort(key=lambda t: -t[0])
    out = {}
    for area, key, arrs in found[:MAX_MASKS]:
        crop = cover.from_pixels(arrs[0], arrs[1], (H, W))
        np.clip(crop.a, 0.0, 1.0, out=crop.a)
        n = None
        if extra:
            v = np.array([arrs[2].sum(), arrs[3].sum(), arrs[4].sum()])
            n = v / max(np.linalg.norm(v), 1e-12)
        out[key] = (crop, n)
    return out


SH_I, SH_O = 1 << 21, 1 << 42  # label = object * 2^42 + instance * 2^21 + patch


def _natural(name):
    return [int(x) if x.isdigit() else x for x in re.split(r"(\d+)", name.lower())]


def _unique(names):
    out, seen = [], {}
    for name, cov in names:
        seen[name] = seen.get(name, 0) + 1
        out.append((name if seen[name] == 1 else "%s %d" % (name, seen[name]), cov))
    return sorted(out, key=lambda t: _natural(t[0]))


def _instance_label(mr, obj_name, n):
    return "%s %d" % (obj_name, n)


def normal_masks(context, settings, mr):
    """[(name, coverage)] for the Normal Masks group."""
    cam = context.scene.camera
    out = []
    if settings.normal_group == "DIRECTION":
        for gid, (cov, n) in masks_from_labels(mr.dir, mr.normal, mr.s).items():
            k = gid - 1
            v = mr.dirs[k] if mr.dirs is not None and 0 <= k < len(mr.dirs) else n
            out.append((direction_name(v, cam) if v is not None else "Group %d" % gid, "", cov))
        return out
    num = copy_numbers(mr)
    inst = np.where(num > 0, num, mr.inst)  # copies from collection instances count too
    lab = mr.obj.astype(np.int64) * SH_O + inst.astype(np.int64) * SH_I + mr.patch
    lab[mr.obj == 0] = 0
    for gid, (cov, n) in masks_from_labels(lab, mr.normal, mr.s).items():
        o, i = gid // SH_O, (gid // SH_I) % SH_I
        name = mr.objects.get(o, "Object")
        if i:
            name = _instance_label(mr, name, i)
        out.append((name, direction_name(n, cam) if n is not None else "", cov))
    return out


def name_after_objects(parts, object_masks):
    """Normal masks of the Surfaces mode take the name of the Object mask they sit on, so
    "KitBox 3 Front" matches the Object mask "KitBox 3" (pieces of collection instances,
    copies numbered after the Geometry Nodes instances, MoGraph pieces...).
    parts: [(base, direction, Crop)] -> [(name, Crop)]"""
    objs = [(n, cover.as_crop(c)) for n, c in object_masks]
    objs = [(n, c) for n, c in objs if c is not None]
    if objs and parts:
        h, w = objs[0][1].shape
        best = np.zeros((h, w), np.float32)
        owner = np.full((h, w), -1, np.int32)
        for k, (_n, c) in enumerate(objs):
            y0, x0, y1, x1 = c.box
            b = best[y0:y1, x0:x1]
            upd = c.a > b
            b[upd] = c.a[upd]
            owner[y0:y1, x0:x1][upd] = k
        named = []
        for base, d, cov in parts:
            if cov.shape == (h, w):
                y0, x0, y1, x1 = cov.box
                sel = cov.a > 0
                if sel.any():
                    wgt = cov.a[sel]
                    hist = np.bincount(owner[y0:y1, x0:x1][sel] + 1, weights=wgt,
                                       minlength=len(objs) + 1)
                    k = int(np.argmax(hist[1:]))
                    if hist[k + 1] > 0.5 * wgt.sum():
                        base = objs[k][0]
            named.append((base, d, cov))
        parts = named
    return _unique([(("%s %s" % (b, d)) if d else b, cov) for b, d, cov in parts])


def copy_numbers(mr):
    """Per sub-pixel copy number (1, 2...) of objects copied by collection instances or
    particles (told apart by Object Info Random), numbered per object, biggest first.
    0 elsewhere. Cached on the MaskRender."""
    if getattr(mr, "_copies", None) is not None:
        return mr._copies
    num = np.zeros_like(mr.obj)
    if mr.rand is not None and mr.rand_names:
        objs = [o for o, n in mr.objects.items() if n in mr.rand_names]
        sel = np.isin(mr.obj, objs)
        if sel.any():
            key = mr.obj[sel].astype(np.int64) * (1 << 23) + mr.rand[sel]
            u, inv, cnt = np.unique(key, return_inverse=True, return_counts=True)
            rank = np.zeros(len(u), np.int64)
            obj_of = u >> 23
            for o in np.unique(obj_of):
                idx = np.nonzero(obj_of == o)[0]
                order = idx[np.argsort(-cnt[idx])]
                rank[order] = np.arange(1, len(order) + 1)
            num[sel] = rank[inv.reshape(-1)]
    mr._copies = num
    return num


def instance_coverage(mr):
    """[(number, coverage (H, W), only_for)] of every instance seen. Geometry Nodes
    instances apply to every Object mask (only_for None); copies from collection instances
    or particles apply only to the object they copy."""
    sel = np.isin(mr.obj, [o for o, n in mr.objects.items() if n in mr.inst_names]) & (mr.inst > 0)
    lab = np.where(sel, mr.obj.astype(np.int64) * SH_I + mr.inst, 0)
    out = [(gid % SH_I, cov, None) for gid, (cov, _n) in
           masks_from_labels(lab, None, mr.s, min_pixels=0.5).items()]
    num = copy_numbers(mr)
    if num.any():
        lab = np.where(num > 0, mr.obj.astype(np.int64) * SH_I + num, 0)
        for gid, (cov, _n) in masks_from_labels(lab, None, mr.s, min_pixels=0.5).items():
            out.append((gid % SH_I, cov, mr.objects.get(gid // SH_I)))
    return out


def _is_copy(cov_win, ic, min_pixels):
    """Does this Object mask really hold this instance, or only touch its antialiased edge
    (touching pieces)? It holds it when it covers the instance's inside pixels."""
    inner = ic.a > 0.99
    n_inner = int(inner.sum())
    if n_inner:
        return int((inner & (cov_win > 0.5)).sum()) >= max(1, int(0.1 * n_inner))
    piece = cov_win * ic.a
    return float(piece.sum()) >= min_pixels and float(piece.max()) > 0.5


def split_by_instance(masks, inst_cov, min_pixels=2.0):
    """Cut every Object mask by the instances it covers: 'Box' -> 'Box 1', 'Box 2'...
    The Cryptomatte mask already tells Box from Ball; the id render tells instance 1 from
    instance 2. What is not inside an instance keeps the plain name.
    inst_cov: [(number, Crop, only_for)]."""
    if not inst_cov:
        return masks
    gn_all = [(n, ic) for n, ic, only in inst_cov if only is None]
    gn_box = np.array([ic.box for _n, ic in gn_all], np.int64).reshape(-1, 4)
    out = []
    for name, cov in masks:
        cov = cover.as_crop(cov)
        if cov is None:
            continue
        box = cov.box
        if len(gn_box):
            hit = ((gn_box[:, 0] < box[2]) & (box[0] < gn_box[:, 2]) &
                   (gn_box[:, 1] < box[3]) & (box[1] < gn_box[:, 3]))
            gn = [gn_all[i] for i in np.flatnonzero(hit)]
        else:
            gn = []
        own = [(n, ic) for n, ic, only in inst_cov if only == name]
        if not gn and not own:
            out.append((name, cov))
            continue
        y0, x0, y1, x1 = box

        def sub(ic):
            iy0, ix0 = max(y0, ic.y0), max(x0, ic.x0)
            iy1, ix1 = min(y1, ic.y1), min(x1, ic.x1)
            return iy0, ix0, iy1, ix1

        # genuine copies (not just a shared edge), GN first: their numbers come first
        def real(lst):
            keep = []
            for n, ic in lst:
                iy0, ix0, iy1, ix1 = sub(ic)
                if iy1 <= iy0 or ix1 <= ix0:
                    continue
                cw = ic.window(iy0, ix0, iy1, ix1)
                if not cw.any():
                    continue
                part = cov.a[iy0 - y0:iy1 - y0, ix0 - x0:ix1 - x0]
                c_in = cover.Crop(iy0, ix0, cw, ic.shape)
                keep.append((n, ic, _is_copy(part, c_in, min_pixels)))
            return keep
        gn_k = real(gn)
        top = max((n for n, _ic, ok in gn_k if ok), default=0)
        own_k = [(n + top, ic, ok) for n, ic, ok in real(own)]
        mine = gn_k + own_k
        if not any(ok for _n, _ic, ok in mine):
            out.append((name, cov))
            continue
        total = np.zeros(cov.a.shape, np.float32)
        for _n, ic, _ok in mine:
            total += ic.window(y0, x0, y1, x1)
        inside = total > 1e-6
        norm = np.where(inside, 1.0 / np.maximum(total, 1e-6), 0.0).astype(np.float32)
        parts, slivers = [], np.zeros_like(total)
        for n, ic, ok in mine:
            piece = cov.a * ic.window(y0, x0, y1, x1) * norm  # the renders' edges differ a little
            if ok:
                parts.append(["%s %d" % (name, n), piece, float(piece.sum())])
            else:  # an antialiased edge shared with a neighbour, not a copy
                slivers += piece
        big = max(parts, key=lambda p: p[2])
        big[1] = big[1] + slivers
        if len(parts) == 1:
            parts[0][0] = name  # one copy only (a fracture piece...): no number needed
        for n, piece, _s in parts:
            c = cover.from_dense(piece)
            if c is not None:
                out.append((n, cover.Crop(c.y0 + y0, c.x0 + x0, c.a, cov.shape)))
        rest = np.where(inside, 0.0, cov.a).astype(np.float32)
        if rest.sum() >= min_pixels and rest.max() > 0.5:
            c = cover.from_dense(rest)
            out.append((name, cover.Crop(c.y0 + y0, c.x0 + x0, c.a, cov.shape)))
    return _unique(out)


# ---------------------------------------------------------------------------
# Viewport preview
# ---------------------------------------------------------------------------

_preview = {}


def preview_on(context=None):
    return bool(_preview)


def preview_update(context, settings):
    if settings.normal_group != _preview["mode"]:
        preview_stop(context)
        return preview_start(context, settings)
    if settings.normal_group == "ISLANDS":
        _preview["setup"].set_angle(settings.normal_angle)
        return None
    dirs = group_directions(*scene_faces(context), settings.normal_angle)
    build_material("DIRECTION", dirs, aovs=False)
    return len(dirs)


def preview_start(context, settings):
    if _preview:
        return preview_update(context, settings)
    scene = context.scene
    mode = settings.normal_group
    dirs = group_directions(*scene_faces(context), settings.normal_angle) \
        if mode == "DIRECTION" else None
    gn = None
    if mode == "ISLANDS":
        gn = {o.name for o in _scene_objects(scene) if o.type == "MESH"} | instancers(context)
    setup = Setup(scene, context.view_layer).apply(mode, settings.normal_angle, dirs, aovs=False,
                                                   gn_objects=gn)
    _preview.update(setup=setup, mode=mode, shading=[])
    vs = scene.view_settings
    setup._set(vs, "view_transform", "Standard")  # Filmic/AgX would wash the colors out
    setup._set(vs, "look", "None")
    for win in context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                sp = area.spaces.active
                if sp.shading.type in {"SOLID", "WIREFRAME"}:
                    _preview["shading"].append((sp, sp.shading.type))
                    sp.shading.type = "MATERIAL"
    return len(dirs) if dirs is not None else None


def preview_stop(context=None):
    if not _preview:
        return
    _preview["setup"].restore()
    for sp, typ in _preview.get("shading", []):
        try:
            sp.shading.type = typ
        except (ReferenceError, AttributeError, TypeError):
            pass
    _preview.clear()


_PIECE = re.compile(r"^NMG_(.+?)(?:_MoGraph)?_0*(\d+)((?: \d+)?)$")


def piece_names(masks):
    """Pieces made by Nakan MoGraph Live (Fracture/Parts objects "NMG_<name>_MoGraph_00012")
    get a readable name: "<name> Piece 12"."""
    out = []
    for name, cov in masks:
        m = _PIECE.match(name)
        out.append(("%s Piece %s%s" % (m.group(1), m.group(2), m.group(3)), cov) if m else (name, cov))
    return out
