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
clear()
e = eff("PUSH_APART"); e.distance = 2.0
f = fall("SPHERE"); em = f.empty
print("empty", tuple(em.location), em.empty_display_size)
def moved():
    runtime.mark_dirty(out, user_edit=False); runtime.write_live(out); d = np.linalg.norm(P() - rest, axis=1); return int((d > 1e-3).sum()), round(float(d.max()), 3)
em.location = (-2.5, -2.5, 0); em.empty_display_size = 1.0; bpy.context.view_layer.update()
print("corner", moved())
for x in (-1.0, 0.5, 2.0):
    em.location = (x, x, 0); bpy.context.view_layer.update(); print("at", x, moved())
em.location = (50, 50, 0); bpy.context.view_layer.update(); print("far", moved())
from nakan_mograph_live.engine.falloff import combine
for x in (-2.5, 0.0, 50):
    em.location = (x, x, 0); bpy.context.view_layer.update()
    specs = runtime.effector_specs(out)
    sp = specs[0] if not isinstance(specs, tuple) or not isinstance(specs[0], tuple) else specs[0]
    es = [z for z in (specs if isinstance(specs, (list, tuple)) else []) ]
    print("x", x, type(specs), [getattr(z, "kind", None) for z in es][:3])
    e0 = [z for z in es if getattr(z, "kind", "") == "PUSH_APART"][0]
    w = combine(rest, list(e0.falloffs)); print("  w>0", int((w > 0.01).sum()), "push dist", e0.push.distance)
    runtime.mark_dirty(out, user_edit=False); runtime.write_live(out); d = np.linalg.norm(P() - rest, axis=1); print("  moved", int((d>1e-3).sum()), round(float(d.max()),3), "n", len(rest), len(P()))
