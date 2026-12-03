import sys, time, numpy as np, cProfile, pstats
sys.path.insert(0, (__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/../.."))
import bpy, bmesh
bpy.ops.wm.read_factory_settings(use_empty=True)
import nakan_mograph_live as A
A.register()
from nakan_mograph_live import runtime
sc = bpy.context.scene
N = int(sys.argv[-1]) if sys.argv[-1].isdigit() else 5000
# GN grid of N cubes
me = bpy.data.meshes.new("s"); src = bpy.data.objects.new("Grid", me); sc.collection.objects.link(src)
t = bpy.data.node_groups.new("G", "GeometryNodeTree"); t.is_modifier = True
t.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
t.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
Nn, L = t.nodes, t.links
go = Nn.new("NodeGroupOutput"); g = Nn.new("GeometryNodeMeshGrid")
k = int(N ** 0.5); g.inputs["Vertices X"].default_value = k; g.inputs["Vertices Y"].default_value = k
g.inputs["Size X"].default_value = k * 0.3; g.inputs["Size Y"].default_value = k * 0.3
cube = Nn.new("GeometryNodeMeshCube"); cube.inputs["Size"].default_value = (0.2, 0.2, 0.2)
iop = Nn.new("GeometryNodeInstanceOnPoints")
L.new(g.outputs[0], iop.inputs["Points"]); L.new(cube.outputs[0], iop.inputs["Instance"]); L.new(iop.outputs[0], go.inputs[0])
src.modifiers.new("GN", "NODES").node_group = t
bpy.context.view_layer.objects.active = src; src.select_set(True)
sc.nakan_mograph.source_type = "OBJECT"
t0 = time.perf_counter(); bpy.ops.nakan_mograph.generate(); print("generate", round(time.perf_counter() - t0, 3))
out = bpy.context.object; s = out.nakan_mograph
for kind in ("PLAIN", "RANDOM", "NOISE"):
    bpy.ops.nakan_mograph.effector_add(kind=kind)
e = s.effectors[0]; e.position = (0, 0, 2)
bpy.ops.nakan_mograph.falloff_add(shape="SPHERE") if hasattr(bpy.ops.nakan_mograph, "falloff_add") else None
emp = [o for o in bpy.data.objects if o.type == "EMPTY"]
if emp:
    emp[0].location = (0, 0, 0); emp[0].keyframe_insert("location", frame=1)
    emp[0].location = (k * 0.3, 0, 0); emp[0].keyframe_insert("location", frame=50)
print("clones", len(runtime.rt(out).pipeline.clones), "time_dep", runtime.time_dependent(out))
for f in (2, 3): sc.frame_set(f)   # warm
T = []
pr = cProfile.Profile(); pr.enable()
for f in range(4, 34):
    t0 = time.perf_counter(); sc.frame_set(f); T.append(time.perf_counter() - t0)
pr.disable()
print("frame_set ms: mean %.1f max %.1f" % (np.mean(T) * 1000, np.max(T) * 1000))
print("write_live ms", round(runtime.rt(out).stats["write_seconds"] * 1000, 1))
pstats.Stats(pr).sort_stats(sys.argv[-2] if len(sys.argv)>2 else "cumulative").print_stats(30)
