import sys, os, traceback, numpy as np
sys.path.insert(0, (__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/../.."))
import bpy, aud
bpy.ops.wm.read_factory_settings(use_empty=True)
import nakan_mograph_live as A
A.register()
from nakan_mograph_live import runtime, marker, props, paint, output, gn_nodes
S = os.path.dirname(os.path.abspath(__file__))
sc = bpy.context.scene
BUGS = []
def bug(tag, e=None):
    msg = f"{tag}: {e!r}" if e is not None else tag
    if e is not None and not isinstance(e, str):
        msg += "\n" + "".join(traceback.format_exception(e))[-1500:]
    BUGS.append(msg); print("BUG", msg[:600])
def grid_source(nx=6, ny=6, name="Grid"):
    me = bpy.data.meshes.new(name); src = bpy.data.objects.new(name, me); sc.collection.objects.link(src)
    t = bpy.data.node_groups.new("G"+name, "GeometryNodeTree"); t.is_modifier = True
    t.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    t.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    N, L = t.nodes, t.links
    go = N.new("NodeGroupOutput"); g = N.new("GeometryNodeMeshGrid")
    g.inputs["Vertices X"].default_value = nx; g.inputs["Vertices Y"].default_value = ny
    g.inputs["Size X"].default_value = 5; g.inputs["Size Y"].default_value = 5
    cube = N.new("GeometryNodeMeshCube"); cube.inputs["Size"].default_value = (0.3,) * 3
    iop = N.new("GeometryNodeInstanceOnPoints")
    L.new(g.outputs[0], iop.inputs["Points"]); L.new(cube.outputs[0], iop.inputs["Instance"]); L.new(iop.outputs[0], go.inputs[0])
    src.modifiers.new("GN", "NODES").node_group = t
    return src
def generate(src, kind="OBJECT"):
    for o in bpy.context.view_layer.objects: o.select_set(False)
    bpy.context.view_layer.objects.active = src; src.select_set(True)
    sc.nakan_mograph.source_type = kind
    r = bpy.ops.nakan_mograph.generate()
    return bpy.context.view_layer.objects.active
def ov(out):
    return bpy.context.temp_override(object=out, active_object=out)
def eff(out, kind):
    with ov(out): bpy.ops.nakan_mograph.effector_add(kind=kind)
    return out.nakan_mograph.effectors[-1]
def fall(out, shape):
    with ov(out): bpy.ops.nakan_mograph.falloff_add(shape=shape)
    s = out.nakan_mograph
    return s.effectors[s.effector_index].falloffs[-1]
def clear(out):
    s = out.nakan_mograph
    while len(s.effectors): s.effectors.remove(0)
def check(out, tag):
    try:
        runtime.mark_dirty(out, user_edit=False)
        runtime.write_live(out)
        r = runtime.rt(out)
        P = r.last_pos
        if P is None: bug(tag + " last_pos None"); return None
        if not np.isfinite(P).all(): bug(tag + " NaN pos")
        if r.last_rot is not None and not np.isfinite(r.last_rot).all(): bug(tag + " NaN rot")
        if r.last_scl is not None and not np.isfinite(r.last_scl).all(): bug(tag + " NaN scl")
        dg = bpy.context.evaluated_depsgraph_get()
        gs = bpy.types.GeometrySet.from_evaluated_object(out.evaluated_get(dg))
        ip = gs.instances_pointcloud()
        n = len(ip.points) if ip else 0
        if n != len(P) and not out.nakan_mograph.output_points: bug(f"{tag} instances {n} != clones {len(P)}")
        return P
    except Exception as e:
        bug(tag, e)
