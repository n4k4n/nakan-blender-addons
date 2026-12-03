import sys, numpy as np
sys.path.insert(0, (__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/../.."))
import bpy
bpy.ops.wm.read_factory_settings(use_empty=True)
import nakan_mograph_live as A
A.register()
from nakan_mograph_live import marker, runtime, source

sc = bpy.context.scene
sc.frame_start, sc.frame_end = 1, 60
me = bpy.data.meshes.new("src"); src = bpy.data.objects.new("Src", me); sc.collection.objects.link(src)
bpy.context.view_layer.objects.active = src; src.select_set(True)
t = bpy.data.node_groups.new("SrcGN", "GeometryNodeTree"); t.is_modifier = True
t.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
t.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
N, L = t.nodes, t.links
go = N.new("NodeGroupOutput")
def branch(offset_end, size, main, ch, arc=False):
    line = N.new("GeometryNodeMeshLine"); line.inputs["Count"].default_value = 5
    line.inputs["Offset"].default_value = offset_end
    geo = line.outputs[0]
    if arc:
        # arco: z = sin(index)
        sp = N.new("GeometryNodeSetPosition"); L.new(geo, sp.inputs["Geometry"])
        idx = N.new("GeometryNodeInputIndex"); m = N.new("ShaderNodeMath"); m.operation = "SINE"
        mm = N.new("ShaderNodeMath"); mm.operation = "MULTIPLY"; mm.inputs[1].default_value = 0.6
        L.new(idx.outputs[0], mm.inputs[0]); L.new(mm.outputs[0], m.inputs[0])
        cx = N.new("ShaderNodeCombineXYZ"); L.new(m.outputs[0], cx.inputs["Z"])
        sm = N.new("ShaderNodeVectorMath"); sm.operation = "SCALE"; sm.inputs["Scale"].default_value = 2.0
        L.new(cx.outputs[0], sm.inputs[0]); L.new(sm.outputs[0], sp.inputs["Offset"])
        geo = sp.outputs[0]
    cube = N.new("GeometryNodeMeshCube"); cube.inputs["Size"].default_value = (size,) * 3
    iop = N.new("GeometryNodeInstanceOnPoints")
    L.new(geo, iop.inputs["Points"]); L.new(cube.outputs[0], iop.inputs["Instance"])
    mk = N.new("GeometryNodeGroup"); mk.node_tree = marker.get_group()
    L.new(iop.outputs[0], mk.inputs["Geometry"])
    mk.inputs["Main"].default_value = main
    mk.inputs["Channel"].default_value = ch
    return mk.outputs[0]
a = branch((1.0, 0, 0), 0.3, True, 0)
b = branch((1.0, 0, 0), 0.15, False, 1, arc=True)
j = N.new("GeometryNodeJoinGeometry"); L.new(b, j.inputs[0]); L.new(a, j.inputs[0])
L.new(j.outputs[0], go.inputs[0])
src.modifiers.new("GN", "NODES").node_group = t

ins = [it.name for it in marker.get_group().interface.items_tree if it.item_type == "SOCKET"]
print("marker sockets:", ins)

sc.nakan_mograph.source_type = "OBJECT"
res = bpy.ops.nakan_mograph.generate()
print("generate:", res)
out = bpy.context.object
r = runtime.ensure_pipeline(out)
print("output:", out.name, "clones:", len(r.pipeline.clones), "ids:", list(r.pipeline.clones.ids))
print("channels:", {k: len(v[0]) for k, v in r.channels.items()})
print("target pos ch1:", np.round(r.channels[1][1], 3).tolist())
print("rest pos:", np.round(r.pipeline.clones.rest_pos, 3).tolist())

bpy.ops.nakan_mograph.effector_add(kind="INHERIT")
e = out.nakan_mograph.effectors[-1]
e.inherit_mode = "CHANNEL"; e.inherit_channel = 1
e.affect_rot = False; e.affect_scale = False
sc.frame_set(10)
bpy.ops.nakan_mograph.falloff_add(shape="CASCADE")
f = e.falloffs[-1]
print("cascade defaults:", f.cascade_start, f.cascade_spacing, f.cascade_duration, f.contour)
f.cascade_mode = "FRAMES"; f.cascade_start = 10; f.cascade_spacing = 3; f.cascade_duration = 12; f.contour = "NONE"
tgt = r.channels[1][1]; rest = r.pipeline.clones.rest_pos
for fr in (10, 16, 22, 40):
    sc.frame_set(fr)
    P, Q, S = runtime.evaluate(out)
    frac = np.linalg.norm(P - rest, axis=1) / np.maximum(np.linalg.norm(tgt - rest, axis=1), 1e-9)
    print("frame", fr, "progress per clone:", np.round(frac, 2).tolist())
sc.frame_set(40); P, Q, S = runtime.evaluate(out)
print("at end == targets:", np.allclose(P, tgt, atol=1e-5))
bpy.ops.wm.save_as_mainfile(filepath=__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/channels.blend")
