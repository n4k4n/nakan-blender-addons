import sys, os, numpy as np
sys.path.insert(0, (__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/../.."))
import bpy, bmesh, aud
bpy.ops.wm.read_factory_settings(use_empty=True)
import nakan_mograph_live as A
A.register()
from nakan_mograph_live import runtime, marker
S = os.path.dirname(os.path.abspath(__file__))
sc = bpy.context.scene
# fonte: grid 6x6 de cubos via GN
me = bpy.data.meshes.new("s"); src = bpy.data.objects.new("Grid", me); sc.collection.objects.link(src)
t = bpy.data.node_groups.new("G", "GeometryNodeTree"); t.is_modifier = True
t.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
t.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
N, L = t.nodes, t.links
go = N.new("NodeGroupOutput"); g = N.new("GeometryNodeMeshGrid")
g.inputs["Vertices X"].default_value = 6; g.inputs["Vertices Y"].default_value = 6
g.inputs["Size X"].default_value = 5; g.inputs["Size Y"].default_value = 5
cube = N.new("GeometryNodeMeshCube"); cube.inputs["Size"].default_value = (0.2,) * 3
iop = N.new("GeometryNodeInstanceOnPoints")
L.new(g.outputs[0], iop.inputs["Points"]); L.new(cube.outputs[0], iop.inputs["Instance"]); L.new(iop.outputs[0], go.inputs[0])
src.modifiers.new("GN", "NODES").node_group = t
bpy.context.view_layer.objects.active = src; src.select_set(True)
sc.nakan_mograph.source_type = "OBJECT"
bpy.ops.nakan_mograph.generate()
out = bpy.context.view_layer.objects.active; s = out.nakan_mograph
def P(): return runtime.rt(out).last_pos
def eff(kind):
    with bpy.context.temp_override(object=out, active_object=out):
        bpy.ops.nakan_mograph.effector_add(kind=kind)
    return s.effectors[-1]
def clear():
    while len(s.effectors): s.effectors.remove(0)
def fall(shape):
    with bpy.context.temp_override(object=out, active_object=out):
        bpy.ops.nakan_mograph.falloff_add(shape=shape)
    return s.effectors[s.effector_index].falloffs[-1]
rest = runtime.rt(out).pipeline.clones.rest_pos.copy()
clear()
rest = runtime.rt(out).pipeline.clones.rest_pos.copy()
from nakan_mograph_live import gn_nodes
clear(); e = eff("PLAIN"); e.name = "Plain"; e.position = (0,0,0.5); f = fall("SPHERE"); f.empty.location = (-2.5,-2.5,0); f.empty.empty_display_size = 2
bpy.context.view_layer.update(); runtime.mark_dirty(out); runtime.write_live(out)
with bpy.context.temp_override(object=out, active_object=out):
    print(bpy.ops.nakan_mograph.add_mospline())
ms = bpy.data.objects[out.name + "_MoSpline"]; mod = ms.modifiers["MoSpline"]
def ev():
    dg = bpy.context.evaluated_depsgraph_get(); gs = bpy.types.GeometrySet.from_evaluated_object(ms.evaluated_get(dg))
    c = gs.curves if hasattr(gs, "curves") else None
    m = gs.mesh
    if c is not None and len(c.points):
        P_ = np.empty(len(c.points)*3, np.float32); c.attributes["position"].data.foreach_get("vector", P_); P_ = P_.reshape(-1,3)
        return "curves", len(c.curves), len(c.points), np.round(P_.min(0),2).tolist(), np.round(P_.max(0),2).tolist()
    if m is not None: return "mesh", len(m.vertices)
    return None
def setin(name, v):
    for it in mod.node_group.interface.items_tree:
        if getattr(it, "item_type", "") == "SOCKET" and it.in_out == "INPUT" and it.name == name:
            getattr(mod.properties.inputs, it.identifier).value = v
    ms.update_tag()
print("default", ev())
setin("Curl", 3.0); setin("Noise", 0.1); print("curl+noise", ev())
setin("Weight Attribute", "w_plain"); print("weight attr", ev())
setin("Tube", True); print("tube", ev())
