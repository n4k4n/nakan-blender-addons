import sys, numpy as np
sys.path.insert(0, (__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/../.."))
import bpy
bpy.ops.wm.read_factory_settings(use_empty=True)
import nakan_mograph_live as A
A.register()
from nakan_mograph_live import gn_nodes
from nakan_mograph_live.engine.falloff import FalloffSpec, single
sc = bpy.context.scene
em = bpy.data.objects.new("E", None); sc.collection.objects.link(em)
em.location = (0.3, -0.2, 0.1); em.rotation_euler = (0.4, 0.2, 0.7); em.scale = (1.5, 1.0, 0.8)
ob = bpy.data.objects.new("P", bpy.data.meshes.new("m")); sc.collection.objects.link(ob)
ob.location = (0.5, 0, 0)
t = bpy.data.node_groups.new("T", "GeometryNodeTree"); t.is_modifier = True
t.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
t.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
N, L = t.nodes, t.links
go = N.new("NodeGroupOutput")
pts = N.new("GeometryNodePoints"); pts.inputs["Count"].default_value = 2000
rv = N.new("FunctionNodeRandomValue"); rv.data_type = "FLOAT_VECTOR"; rv.inputs["Min"].default_value = (-2, -2, -2); rv.inputs["Max"].default_value = (2, 2, 2)
L.new(rv.outputs["Value"], pts.inputs["Position"])
fn = N.new("GeometryNodeGroup"); fn.node_tree = gn_nodes.get_field()
fn.inputs["Empty"].default_value = em
st = N.new("GeometryNodeStoreNamedAttribute"); st.data_type = "FLOAT"; st.domain = "POINT"; st.inputs["Name"].default_value = "w"
L.new(pts.outputs[0], st.inputs["Geometry"]); L.new(fn.outputs["Weight"], st.inputs["Value"]); L.new(st.outputs[0], go.inputs[0])
ob.modifiers.new("GN", "NODES").node_group = t
bpy.context.view_layer.update(); M = np.array(ob.matrix_world); E = np.array(em.matrix_world)
for shape in gn_nodes.SHAPES:
    fn.inputs["Shape"].default_value = shape
    fn.inputs["Softness"].default_value = 0.3
    fn.inputs["Angle"].default_value = 2.0
    dg = bpy.context.evaluated_depsgraph_get()
    gs_ = bpy.types.GeometrySet.from_evaluated_object(ob.evaluated_get(dg)); pc = gs_.pointcloud
    co = np.empty(len(pc.points) * 3, np.float32); pc.attributes["position"].data.foreach_get("vector", co)
    w = np.empty(len(pc.points), np.float32); pc.attributes["w"].data.foreach_get("value", w)
    Mi = np.linalg.inv(np.linalg.inv(M) @ E)       # local de ob -> local do Empty (size 1)
    spec = FalloffSpec(shape=shape.upper(), matrix_inv=tuple(Mi.ravel()), softness=0.3, angle=2.0)
    ref = single(co.reshape(-1, 3).astype(np.float64), spec)
    print(shape, "max err", round(float(np.abs(ref - w).max()), 4), "mean w", round(float(w.mean()), 3))
# effector
t2 = bpy.data.node_groups.new("T2", "GeometryNodeTree"); t2.is_modifier = True
t2.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
t2.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
N, L = t2.nodes, t2.links
go = N.new("NodeGroupOutput"); g = N.new("GeometryNodeMeshGrid"); g.inputs["Vertices X"].default_value = 10; g.inputs["Vertices Y"].default_value = 10
cube = N.new("GeometryNodeMeshCube"); iop = N.new("GeometryNodeInstanceOnPoints")
L.new(g.outputs[0], iop.inputs["Points"]); L.new(cube.outputs[0], iop.inputs["Instance"])
ef = N.new("GeometryNodeGroup"); ef.node_tree = gn_nodes.get_effector()
L.new(iop.outputs[0], ef.inputs["Instances"])
ef.inputs["Position"].default_value = (0, 0, 1)
f2 = N.new("GeometryNodeGroup"); f2.node_tree = gn_nodes.get_field(); f2.inputs["Empty"].default_value = em; f2.inputs["Shape"].default_value = "Sphere"
L.new(f2.outputs["Weight"], ef.inputs["Weight"])
L.new(ef.outputs["Instances"], go.inputs[0])
o2 = bpy.data.objects.new("O2", bpy.data.meshes.new("m2")); sc.collection.objects.link(o2)
o2.modifiers.new("GN", "NODES").node_group = t2
for mode in gn_nodes.MODES:
    ef.inputs["Mode"].default_value = mode
    dg = bpy.context.evaluated_depsgraph_get()
    gs = bpy.types.GeometrySet.from_evaluated_object(o2.evaluated_get(dg))
    inst = gs.instances_pointcloud()
    z = np.empty(len(inst.points) * 3, np.float32); inst.attributes["position"].data.foreach_get("vector", z)
    print("effector", mode, "n", len(inst.points), "z range", round(float(z[2::3].min()), 3), round(float(z[2::3].max()), 3))
