import sys, numpy as np
sys.path.insert(0, (__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/../.."))
import bpy, bmesh
bpy.ops.wm.read_factory_settings(use_empty=True)
import nakan_mograph_live as A
A.register()
from nakan_mograph_live import runtime
sc = bpy.context.scene
me = bpy.data.meshes.new("c"); bm = bmesh.new(); bmesh.ops.create_cube(bm, size=2); bm.to_mesh(me); bm.free()
ob = bpy.data.objects.new("Cube", me); sc.collection.objects.link(ob)
bpy.context.view_layer.objects.active = ob; ob.select_set(True)
sc.nakan_mograph.source_type = "FRACTURE"
print("fracture:", bpy.ops.nakan_mograph.generate())
out = bpy.context.object
r = runtime.ensure_pipeline(out)
print("pieces:", len(r.pipeline.clones), "channels:", r.channels)
bpy.ops.nakan_mograph.effector_add(kind="PUSH_APART")
P, Q, S = runtime.evaluate(out)
print("push apart ok:", P.shape)
# GN antigo: só Seleção (sem Principal/Canal gravados) -> todas marcadas viram clones
me2 = bpy.data.meshes.new("s"); s2 = bpy.data.objects.new("Old", me2); sc.collection.objects.link(s2)
t = bpy.data.node_groups.new("OldGN", "GeometryNodeTree"); t.is_modifier = True
t.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
t.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
N, L = t.nodes, t.links
go = N.new("NodeGroupOutput"); line = N.new("GeometryNodeMeshLine"); line.inputs["Count"].default_value = 4
cube = N.new("GeometryNodeMeshCube"); iop = N.new("GeometryNodeInstanceOnPoints")
L.new(line.outputs[0], iop.inputs["Points"]); L.new(cube.outputs[0], iop.inputs["Instance"])
st = N.new("GeometryNodeStoreNamedAttribute"); st.data_type = "BOOLEAN"; st.domain = "INSTANCE"
st.inputs["Name"].default_value = "nmg_mark"; st.inputs["Value"].default_value = True
L.new(iop.outputs[0], st.inputs["Geometry"]); L.new(st.outputs[0], go.inputs[0])
s2.modifiers.new("GN", "NODES").node_group = t
bpy.context.view_layer.objects.active = s2
for o in sc.objects: o.select_set(False)
s2.select_set(True)
sc.nakan_mograph.source_type = "OBJECT"
print("old marked:", bpy.ops.nakan_mograph.generate())
o2 = bpy.context.object
print("old-style clones:", len(runtime.ensure_pipeline(o2).pipeline.clones))
