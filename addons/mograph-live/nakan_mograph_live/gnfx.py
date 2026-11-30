"""Effector Geometry Nodes: um node group seu age nos clones, dentro da pilha.

Os clones viram pontos num objeto auxiliar oculto, com atributos:
  position, rotation (QUATERNION), scale, color, weight (peso do falloff/Field),
  rest_position, clone_index, id, e os atributos que vieram do GN da fonte.
O node group roda como modificador desse objeto; o addon lê de volta position,
rotation, scale e color (se existirem) e mistura pelo peso do effector.
O node group não pode mudar a quantidade de pontos.
"""
import bpy
import numpy as np

from .engine import effectors as _ef

HELPER_COLL = "NMG Effectors GN (helper)"
running = False          # True enquanto o addon atualiza o auxiliar (o handler ignora)
TEMPLATE = "MoGraph Effector"


def _helper_collection(scene):
    coll = bpy.data.collections.get(HELPER_COLL)
    if coll is None:
        coll = bpy.data.collections.new(HELPER_COLL)
        coll.hide_render = True
    if coll.name not in scene.collection.children:
        try:
            scene.collection.children.link(coll)
        except RuntimeError:
            pass
    return coll


def helper_for(out_ob, ei, tree):
    """Objeto auxiliar (um por effector) com o node group como modificador."""
    name = f"NMG_GNFX_{out_ob.name}_{ei}"
    ob = bpy.data.objects.get(name)
    if ob is None:
        me = bpy.data.meshes.new(name)
        ob = bpy.data.objects.new(name, me)
        ob["nmg_helper"] = True
        ob.hide_render = True
    from . import output
    coll = output.helpers_collection(out_ob)
    if ob.name not in coll.objects:
        for c in list(ob.users_collection):
            c.objects.unlink(ob)
        coll.objects.link(ob)
    try:
        ob.hide_set(True)
    except RuntimeError:
        pass
    ob.matrix_world = out_ob.matrix_world
    mod = ob.modifiers.get("NMG GN") or ob.modifiers.new("NMG GN", "NODES")
    if mod.node_group != tree:
        mod.node_group = tree
    return ob, mod


_sent = {}    # (malha, atributo) → crc do que já está lá: não reescreve o que não mudou


def _set_attr(me, name, dtype, key, data):
    import zlib
    a = me.attributes
    if name in a and (a[name].data_type != dtype or a[name].domain != "POINT"):
        a.remove(a[name])
    data = np.ascontiguousarray(data)
    sk = (me.session_uid, name)
    crc = (zlib.crc32(data.view(np.uint8)), data.shape)
    if name not in a:
        a.new(name, dtype, "POINT")
    elif _sent.get(sk) == crc:
        return
    a[name].data.foreach_set(key, data.ravel())
    _sent[sk] = crc


def _get_attr(geo, name, k, key, dtype=np.float32):
    a = geo.attributes.get(name)
    if a is None:
        return None
    n = len(geo.attributes["position"].data)
    v = np.empty(n * k, dtype)
    try:
        a.data.foreach_get(key, v)
    except Exception:
        return None
    return v.reshape(n, k) if k > 1 else v


_cache = {}


def run(out_ob, ei, tree, pos, rot, scl, col, w, rest, attrs, ids):
    """Roda o node group nos clones. Retorna (pos, rot, scl, col) ou None (erro)."""
    n = len(pos)
    key = (out_ob.name, ei, tree.name, bpy.context.scene.frame_current, hash(pos.tobytes()), hash(rot.tobytes()),
           hash(scl.tobytes()), hash(np.asarray(w).tobytes()), _tree_stamp(tree, out_ob, ei))
    hit = _cache.get((out_ob.name, ei))
    if hit is not None and hit[0] == key:
        return hit[1]
    ob, mod = helper_for(out_ob, ei, tree)
    me = ob.data
    if len(me.vertices) != n or len(me.polygons) or len(me.edges):
        me.clear_geometry()
        me.vertices.add(n)
        for k in [k for k in _sent if k[0] == me.session_uid]:
            del _sent[k]
    me.vertices.foreach_set("co", np.asarray(pos, np.float32).ravel())
    _set_attr(me, "rotation", "QUATERNION", "value", np.asarray(rot, np.float32))
    _set_attr(me, "scale", "FLOAT_VECTOR", "vector", np.asarray(scl, np.float32))
    c4 = np.concatenate([np.asarray(col, np.float32), np.ones((n, 1), np.float32)], 1)
    _set_attr(me, "color", "FLOAT_COLOR", "color", c4)
    _set_attr(me, "weight", "FLOAT", "value", np.asarray(w, np.float32))
    _set_attr(me, "rest_position", "FLOAT_VECTOR", "vector", np.asarray(rest, np.float32))
    _set_attr(me, "clone_index", "INT", "value", np.arange(n, dtype=np.int32))
    _set_attr(me, "id", "INT", "value", np.asarray(ids, np.int64).astype(np.int32))
    for nm, arr in (attrs or {}).items():
        if nm in {"rotation", "scale", "color", "weight", "rest_position", "clone_index", "id", "position"}:
            continue
        arr = np.asarray(arr)
        if arr.ndim == 2 and arr.shape[1] == 4:
            _set_attr(me, nm, "FLOAT_COLOR", "color", arr.astype(np.float32))
        elif arr.ndim == 2 and arr.shape[1] == 3:
            _set_attr(me, nm, "FLOAT_VECTOR", "vector", arr.astype(np.float32))
        elif arr.dtype == bool:
            _set_attr(me, nm, "BOOLEAN", "value", arr)
        elif np.issubdtype(arr.dtype, np.integer):
            _set_attr(me, nm, "INT", "value", arr.astype(np.int32))
        else:
            _set_attr(me, nm, "FLOAT", "value", arr.astype(np.float32))
    me.update()
    dg = bpy.context.evaluated_depsgraph_get()
    dg.update()
    ev = ob.evaluated_get(dg)
    try:
        gs = bpy.types.GeometrySet.from_evaluated_object(ev)
    except Exception:
        gs = None
    geo = None
    if gs is not None:
        if gs.pointcloud is not None and len(gs.pointcloud.points) == n:
            geo = gs.pointcloud
        elif gs.mesh is not None and len(gs.mesh.vertices) == n:
            geo = gs.mesh
    if geo is None:
        run.last_error = "The node group changed the number of points (it must keep one point per clone)."
        _cache[(out_ob.name, ei)] = (key, None)
        return None
    run.last_error = ""
    p2 = _get_attr(geo, "position", 3, "vector")
    q2 = _get_attr(geo, "rotation", 4, "value")
    s2 = _get_attr(geo, "scale", 3, "vector")
    c2 = _get_attr(geo, "color", 4, "color")
    # o objeto auxiliar fica no lugar da saída: posições já no espaço dela
    res = (p2.astype(np.float64) if p2 is not None else pos,
           q2.astype(np.float64) if q2 is not None else rot,
           s2.astype(np.float64) if s2 is not None else scl,
           c2[:, :3].astype(np.float64) if c2 is not None else None)
    _cache[(out_ob.name, ei)] = (key, res)
    return res


run.last_error = ""


def _tree_stamp(tree, out_ob, ei):
    """Muda quando o node group ou as entradas do modificador mudam."""
    ob = bpy.data.objects.get(f"NMG_GNFX_{out_ob.name}_{ei}")
    vals = []
    if ob is not None:
        mod = ob.modifiers.get("NMG GN")
        if mod is not None and mod.node_group is not None:
            try:
                for it in mod.node_group.interface.items_tree:
                    if getattr(it, "item_type", "") == "SOCKET" and it.in_out == "INPUT" and it.socket_type != "NodeSocketGeometry":
                        v = getattr(mod.properties.inputs, it.identifier).value
                        vals.append(repr(tuple(v) if hasattr(v, "__len__") and not isinstance(v, str) else v))
            except Exception:
                pass
    return (len(tree.nodes), len(tree.links), _tree_version.get(tree.name, 0), tuple(vals))


_tree_version = {}


def bump(tree_name):
    _tree_version[tree_name] = _tree_version.get(tree_name, 0) + 1


def remove_helpers(out_ob=None):
    for ob in list(bpy.data.objects):
        if ob.get("nmg_helper") and (out_ob is None or ob.name.startswith(f"NMG_GNFX_{out_ob.name}_")):
            me = ob.data
            bpy.data.objects.remove(ob)
            if me is not None and me.users == 0:
                bpy.data.meshes.remove(me)


def make_template():
    """Node group inicial: desloca os clones com ruído pelo peso (exemplo para editar)."""
    t = bpy.data.node_groups.new(TEMPLATE, "GeometryNodeTree")
    t.is_modifier = True
    t.description = ("Nakan MoGraph effector: one point per clone comes in (position, rotation, scale, color, weight, "
                     "rest_position, clone_index, id). Change anything and return the same points")
    io = t.interface
    io.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    s = io.new_socket("Strength", in_out="INPUT", socket_type="NodeSocketFloat"); s.default_value = 0.3
    s = io.new_socket("Noise Scale", in_out="INPUT", socket_type="NodeSocketFloat"); s.default_value = 1.0
    io.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    N, L = t.nodes, t.links
    gi = N.new("NodeGroupInput"); gi.location = (-700, 0)
    go = N.new("NodeGroupOutput"); go.location = (500, 0)
    nz = N.new("ShaderNodeTexNoise"); nz.location = (-450, -150)
    L.new(gi.outputs["Noise Scale"], nz.inputs["Scale"])
    sub = N.new("ShaderNodeVectorMath"); sub.operation = "SUBTRACT"; sub.location = (-250, -150)
    L.new(nz.outputs["Color"], sub.inputs[0]); sub.inputs[1].default_value = (0.5, 0.5, 0.5)
    sc = N.new("ShaderNodeVectorMath"); sc.operation = "SCALE"; sc.location = (-50, -150)
    L.new(sub.outputs[0], sc.inputs[0]); L.new(gi.outputs["Strength"], sc.inputs["Scale"])
    sp = N.new("GeometryNodeSetPosition"); sp.location = (250, 0)
    L.new(gi.outputs["Geometry"], sp.inputs["Geometry"]); L.new(sc.outputs[0], sp.inputs["Offset"])
    L.new(sp.outputs[0], go.inputs["Geometry"])
    fr = N.new("NodeFrame"); fr.label = "Point = clone · read rotation/scale/color/weight with Named Attribute"
    fr.location = (-700, 250)
    return t


class NMG_OT_gnfx_new(bpy.types.Operator):
    bl_idname = "nakan_mograph.gnfx_new"
    bl_label = "New Effector Node Group"
    bl_description = "Creates a starter node group (offsets with noise) for you to edit in Geometry Nodes"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        ob = context.object
        if ob is None or not ob.nakan_mograph.is_output:
            return {"CANCELLED"}
        s = ob.nakan_mograph
        if not (0 <= s.effector_index < len(s.effectors)):
            return {"CANCELLED"}
        e = s.effectors[s.effector_index]
        e.node_group = make_template()
        return {"FINISHED"}


classes = (NMG_OT_gnfx_new,)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
