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
import time
def inst():
    dg = bpy.context.evaluated_depsgraph_get()
    gs = bpy.types.GeometrySet.from_evaluated_object(out.evaluated_get(dg))
    ins = gs.instances_pointcloud(); refs = gs.instance_references()
    n = len(ins.points)
    h = np.empty(n, np.int32); ins.attributes[".reference_index"].data.foreach_get("value", h)
    a = ins.attributes.get("instance_transform")
    tf = np.empty(n * 16, np.float32); a.data.foreach_get("value", tf)
    inst.T = tf.reshape(-1, 4, 4); inst.refs = [str(r)[:60] for r in refs]
    return n, refs, h, ins
def tfs(ins):
    a = ins.attributes.get("instance_transform")
    tf = np.empty(len(ins.points) * 16, np.float32); a.data.foreach_get("value", tf); return tf.reshape(-1, 4, 4)
for mode in ("FULL", "BOX", "POINTS"):
    s.display_mode = mode; s.display_percent = 100; runtime.write_live(out)
    n, refs, h, ins = inst()
    T = inst.T; refs = inst.refs
    print(mode, "n", n, "refs", [str(r)[:60] for r in refs], "idx", sorted(set(h.tolist())), "T0", np.round(T[0], 3).ravel()[[0, 5, 10, 12, 13, 14]].tolist())
for p in (30, 0):
    s.display_mode = "FULL"; s.display_percent = p
    n, refs, h, ins = inst()
    print("percent", p, "refs", inst.refs, "counts", np.bincount(h).tolist())
s.display_percent = 100
# Clone Info/Points continuam certos nos modos Box/Points
rd = marker.get_reader()
t2 = bpy.data.node_groups.new("RD", "GeometryNodeTree"); t2.is_modifier = True
t2.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
t2.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
g = t2.nodes.new("GeometryNodeGroup"); g.node_tree = rd; g.inputs[0].default_value = out
go2 = t2.nodes.new("NodeGroupOutput"); t2.links.new(g.outputs["Points"], go2.inputs[0])
ro = bpy.data.objects.new("RO", bpy.data.meshes.new("rm")); sc.collection.objects.link(ro); ro.matrix_world = out.matrix_world
ro.modifiers.new("R", "NODES").node_group = t2
def readpts():
    dg = bpy.context.evaluated_depsgraph_get(); m = ro.evaluated_get(dg).data if False else None
    gs = bpy.types.GeometrySet.from_evaluated_object(ro.evaluated_get(dg)); pc = gs.pointcloud
    n = len(pc.points); p = np.empty(n*3, np.float32); pc.attributes["position"].data.foreach_get("vector", p)
    sc_ = np.empty(n*3, np.float32); pc.attributes["scale"].data.foreach_get("vector", sc_)
    return p.reshape(-1,3), sc_.reshape(-1,3)
e = eff("PLAIN"); e.scale = (1.5,1.5,1.5); e.position = (0,0,0.3); runtime.write_live(out)
for mode in ("FULL", "BOX", "POINTS"):
    s.display_mode = mode; runtime.write_live(out)
    p, sc_ = readpts(); print("reader", mode, len(p), np.round(p[0],3).tolist(), np.round(sc_[0],3).tolist())
s.display_mode = "FULL"
clear()
e1 = eff("PLAIN"); e1.position = (0, 0, 1)
e2 = eff("PLAIN"); e2.position = (0, 0, 2)
re = eff("REEFFECTOR")
print("re falloffs", [f.shape for f in re.falloffs], "empty", re.falloffs[0].empty is not None if len(re.falloffs) else None)
fe = re.falloffs[0].empty; fe.location = (-2.5, -2.5, 0); fe.empty_display_size = 0.5; bpy.context.view_layer.update()
runtime.mark_dirty(out); runtime.write_live(out)
dz = (P() - rest)[:, 2]; print("re all: corner dz", round(float(dz[0]), 3), "others", round(float(np.median(dz)), 3))
re.re_range = 1; runtime.mark_dirty(out); runtime.write_live(out)
dz = (P() - rest)[:, 2]; print("re range1: corner dz", round(float(dz[0]), 3), "(expect 1)")
clear()
for sh in ("TORUS", "CAPSULE"):
    e = eff("PLAIN"); e.position = (0, 0, 1); f = fall(sh); f.empty.location = (0, 0, 0); f.empty.empty_display_size = 2.0
    bpy.context.view_layer.update(); runtime.mark_dirty(out); runtime.write_live(out)
    print(sh, "moved", int(((P() - rest)[:, 2] > 0.5).sum()))
    clear()
from nakan_mograph_live import paint
clear()
e = eff("PLAIN"); e.position = (0, 0, 1)
f = fall("PAINT"); print("paint key", f.paint_key)
runtime.write_live(out); print("paint empty moved", int(((P() - rest)[:, 2] > 0.5).sum()))
with bpy.context.temp_override(object=out, active_object=out):
    bpy.ops.nakan_mograph.paint_fill(effector=0, falloff=0, mode="FILL")
print("fill moved", int(((P() - rest)[:, 2] > 0.5).sum()))
ids = paint._clone_ids(out); paint.set_map(out, f.paint_key, ids[:5], np.zeros(5)); paint._refresh(out)
print("after zeroing 5 moved", int(((P() - rest)[:, 2] > 0.5).sum()))
with bpy.context.temp_override(object=out, active_object=out):
    bpy.ops.nakan_mograph.paint_fill(effector=0, falloff=0, mode="INVERT")
print("invert moved", int(((P() - rest)[:, 2] > 0.5).sum()))
fn = __import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/paint.blend"
bpy.ops.wm.save_as_mainfile(filepath=fn)
oname = out.name; bpy.ops.wm.open_mainfile(filepath=fn)
out = bpy.data.objects[oname]; runtime.write_live(out)
r = runtime.rt(out); print("reopened moved", int(((r.last_pos - rest)[:, 2] > 0.5).sum()))
