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

import bpy
import numpy as np

AOV_ID = "nkn_id"      # object pass index (Surfaces) or direction number, from 1
AOV_LO = "nkn_lo"      # patch number % 1024
AOV_HI = "nkn_hi"      # patch number // 1024
AOV_NORMAL = "nkn_normal"
MAT_NAME = ".NK Normal Masks"
GN_NAME = ".NK Normal Islands"
MOD_NAME = "NK Normal Islands (temporary)"
ATTR = "nk_island"
OBJ_STRIDE = 2048  # EEVEE keeps passes in half floats: whole numbers only up to 2048
PATCH_SPLIT = 1024
ID_SHIFT = 1 << 20  # python side: id = first * 2^20 + hi * 1024 + lo
MAX_DIRECTIONS = 32
MAX_MASKS = 256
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

def _islands_group(angle):
    ng = bpy.data.node_groups.get(GN_NAME)
    if ng is None:
        ng = bpy.data.node_groups.new(GN_NAME, "GeometryNodeTree")
        ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
        ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
        N, L = ng.nodes, ng.links
        gi = N.new("NodeGroupInput")
        go = N.new("NodeGroupOutput")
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
        L.new(ea.outputs["Unsigned Angle"], cmp.inputs[0])
        L.new(cmp.outputs[0], fg.inputs["Boundary Edges"])
        L.new(gi.outputs[0], st.inputs["Geometry"])
        L.new(fg.outputs["Face Group ID"], st.inputs["Value"])
        L.new(st.outputs[0], go.inputs[0])
    ng.nodes["nk_angle"].inputs[1].default_value = float(angle)
    return ng


def _scene_objects(scene):
    return [o for o in scene.objects if o.type in RENDERABLE]


class Setup:
    """Temporary pass indices, islands modifiers, override material and AOVs.
    Everything is put back by restore()."""

    def __init__(self, scene, view_layer):
        self.scene, self.vl = scene, view_layer
        self.saved = []
        self.mods = []
        self.aovs = []
        self.objects = {}

    def _set(self, owner, attr, value):
        if hasattr(owner, attr):
            self.saved.append((owner, attr, getattr(owner, attr)))
            setattr(owner, attr, value)

    def apply(self, mode, angle, dirs, aovs=True):
        for i, ob in enumerate(_scene_objects(self.scene), start=1):
            if i >= OBJ_STRIDE:
                break
            self._set(ob, "pass_index", i)
            self.objects[i] = ob.name
            if mode == "ISLANDS" and ob.type == "MESH":
                m = ob.modifiers.new(MOD_NAME, "NODES")
                m.node_group = _islands_group(angle)
                m.show_in_editmode = True
                self.mods.append((ob, m.name))
        mat = build_material(mode, dirs, aovs)
        self._set(self.vl, "material_override", mat)
        if aovs:
            have = {a.name for a in self.vl.aovs}
            for name, typ in ((AOV_ID, "VALUE"), (AOV_LO, "VALUE"), (AOV_HI, "VALUE"),
                              (AOV_NORMAL, "COLOR")):
                if name not in have:
                    a = self.vl.aovs.add()
                    a.name, a.type = name, typ
                    self.aovs.append(name)
        return self

    def set_angle(self, angle):
        ng = bpy.data.node_groups.get(GN_NAME)
        if ng is not None:
            ng.nodes["nk_angle"].inputs[1].default_value = float(angle)

    def restore(self):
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


def build_material(mode, dirs, aovs=True):
    """Override material: group id -> AOV nkn_id (and a color for the preview),
    true normal -> AOV nkn_normal."""
    mat = bpy.data.materials.get(MAT_NAME) or bpy.data.materials.new(MAT_NAME)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    N, L = nt.nodes, nt.links
    geo = N.new("ShaderNodeNewGeometry")
    out = N.new("ShaderNodeOutputMaterial")
    emit = N.new("ShaderNodeEmission")
    L.new(emit.outputs[0], out.inputs["Surface"])
    lo = hi = None
    if mode == "ISLANDS":
        oi = N.new("ShaderNodeObjectInfo")
        at = N.new("ShaderNodeAttribute")
        at.attribute_type = "GEOMETRY"
        at.attribute_name = ATTR
        md = N.new("ShaderNodeMath")
        md.operation = "FLOORED_MODULO"
        L.new(at.outputs["Fac"], md.inputs[0])
        md.inputs[1].default_value = PATCH_SPLIT
        dv = N.new("ShaderNodeMath")
        dv.operation = "DIVIDE"
        L.new(at.outputs["Fac"], dv.inputs[0])
        dv.inputs[1].default_value = PATCH_SPLIT
        fl = N.new("ShaderNodeMath")
        fl.operation = "FLOOR"
        L.new(dv.outputs[0], fl.inputs[0])
        lo, hi = md.outputs[0], fl.outputs[0]
        gid = oi.outputs["Object Index"]
        # preview color: one per patch of each object
        mix = N.new("ShaderNodeMath")
        mix.operation = "MULTIPLY_ADD"
        L.new(gid, mix.inputs[0])
        mix.inputs[1].default_value = 7919.0
        L.new(at.outputs["Fac"], mix.inputs[2])
        color_id = mix.outputs[0]
    else:
        dots = []
        for v in dirs:
            dn = N.new("ShaderNodeVectorMath")
            dn.operation = "DOT_PRODUCT"
            L.new(geo.outputs["True Normal"], dn.inputs[0])
            dn.inputs[1].default_value = tuple(float(x) for x in v)
            dots.append(dn.outputs["Value"])
        if not dots:
            gid = None
        else:
            one = N.new("ShaderNodeValue")
            one.outputs[0].default_value = 1.0
            best, bid = dots[0], one.outputs[0]
            for k in range(1, len(dots)):
                gt = N.new("ShaderNodeMath")  # dot_k > best ?
                gt.operation = "GREATER_THAN"
                L.new(dots[k], gt.inputs[0])
                L.new(best, gt.inputs[1])
                mx = N.new("ShaderNodeMath")
                mx.operation = "MAXIMUM"
                L.new(dots[k], mx.inputs[0])
                L.new(best, mx.inputs[1])
                mix = N.new("ShaderNodeMix")  # id = gt ? k+1 : id
                mix.data_type = "FLOAT"
                L.new(gt.outputs[0], mix.inputs["Factor"])
                L.new(bid, mix.inputs["A"])
                mix.inputs["B"].default_value = float(k + 1)
                best, bid = mx.outputs[0], mix.outputs["Result"]
            gid = bid
        color_id = gid
    if gid is None:
        emit.inputs["Color"].default_value = (0.5, 0.5, 0.5, 1)
        return mat
    noise = N.new("ShaderNodeTexWhiteNoise")
    noise.noise_dimensions = "1D"
    L.new(color_id, noise.inputs["W"])
    hsv = N.new("ShaderNodeHueSaturation")  # bright, saturated colors for the preview
    hsv.inputs["Saturation"].default_value = 1.6
    hsv.inputs["Value"].default_value = 1.3
    L.new(noise.outputs["Color"], hsv.inputs["Color"])
    L.new(hsv.outputs[0], emit.inputs["Color"])
    if aovs:
        for name, sock in ((AOV_ID, gid), (AOV_LO, lo), (AOV_HI, hi)):
            if sock is None:
                continue
            a = N.new("ShaderNodeOutputAOV")
            a.aov_name = name
            L.new(sock, a.inputs["Value"])
        b = N.new("ShaderNodeOutputAOV")
        b.aov_name = AOV_NORMAL
        L.new(geo.outputs["True Normal"], b.inputs["Color"])
    return mat


# ---------------------------------------------------------------------------
# Render
# ---------------------------------------------------------------------------

def supersampling(scene, max_pixels=48_000_000):
    r = scene.render
    w = r.resolution_x * r.resolution_percentage / 100.0
    h = r.resolution_y * r.resolution_percentage / 100.0
    for s in (4, 3, 2):
        if w * h * s * s <= max_pixels:
            return s
    return 1


def render(context, settings, save_exr):
    """Render the ids. save_exr() saves the Render Result and returns an EXRFile.
    Returns (ids (H*s, W*s), normals (H*s, W*s, 3) or None, s, dirs, {pass index: name})."""
    scene, vl = context.scene, context.view_layer
    mode = settings.normal_group
    dirs = None
    if mode == "DIRECTION":
        dirs = group_directions(*scene_faces(context), settings.normal_angle)
    s = supersampling(scene)
    setup = Setup(scene, vl)
    r = scene.render
    try:
        setup.apply(mode, settings.normal_angle, dirs)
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
        return None if c is None else np.rint(f.channel(c)).astype(np.int64)
    first = chan(AOV_ID)
    if first is None:
        raise RuntimeError("The Normal Masks render has no id pass")
    ids = first * ID_SHIFT
    for tag, mul in ((AOV_HI, PATCH_SPLIT), (AOV_LO, 1)):
        c = chan(tag)
        if c is not None:
            ids += np.clip(c, 0, None) * mul
    ids[first <= 0] = 0
    nch = {c.rsplit(".", 1)[-1].upper(): c for c in names if (AOV_NORMAL + ".") in c}
    nrm = np.stack([f.channel(nch[k]) for k in "RGB"], axis=-1) if all(k in nch for k in "RGB") \
        else None
    return ids, nrm, s, dirs, setup.objects


def masks_from_ids(ids, nrm, s, min_pixels=4.0):
    """{id: (coverage (H, W) float32, mean normal)} from the supersampled id image."""
    H, W = ids.shape[0] // s, ids.shape[1] // s
    lab = ids[:H * s, :W * s]
    blocks = lab.reshape(H, s, W, s).transpose(0, 2, 1, 3).reshape(H * W, s * s)
    u, inv = np.unique(blocks, return_inverse=True)
    inv = inv.reshape(-1)
    K = len(u)
    key = np.repeat(np.arange(H * W, dtype=np.int64), s * s) * K + inv
    uk, cnt = np.unique(key, return_counts=True)
    p, k = uk // K, uk % K
    area = np.bincount(k, weights=cnt, minlength=K) / (s * s)
    order = [i for i in np.argsort(-area) if u[i] != 0 and area[i] >= min_pixels][:MAX_MASKS]
    mean_n = {}
    if nrm is not None:
        nr = nrm[:H * s, :W * s].reshape(-1, 3)
        flat = lab.reshape(-1)
        uu, ii = np.unique(flat, return_inverse=True)
        sums = np.stack([np.bincount(ii.reshape(-1), weights=nr[:, c], minlength=len(uu))
                         for c in range(3)], 1)
        for a, v in zip(uu, sums):
            mean_n[int(a)] = v / max(np.linalg.norm(v), 1e-12)
    out = {}
    for i in order:
        m = np.zeros(H * W, np.float32)
        sel = k == i
        m[p[sel]] = cnt[sel] / float(s * s)
        out[int(u[i])] = (m.reshape(H, W), mean_n.get(int(u[i])))
    return out


def named_masks(context, settings, ids, nrm, s, dirs, objects):
    """[(name, coverage)] sorted by name."""
    cam = context.scene.camera
    out, seen = [], {}
    for gid, (cov, n) in masks_from_ids(ids, nrm, s).items():
        if settings.normal_group == "DIRECTION":
            k = gid // ID_SHIFT - 1
            v = dirs[k] if dirs is not None and 0 <= k < len(dirs) else n
            name = direction_name(v, cam) if v is not None else "Group %d" % gid
        else:
            obj = objects.get(gid // ID_SHIFT, "Object")
            name = "%s %s" % (obj, direction_name(n, cam)) if n is not None else obj
        seen[name] = seen.get(name, 0) + 1
        out.append((name if seen[name] == 1 else "%s %d" % (name, seen[name]), cov))
    return sorted(out, key=lambda t: t[0].lower())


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
    setup = Setup(scene, context.view_layer).apply(mode, settings.normal_angle, dirs, aovs=False)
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
