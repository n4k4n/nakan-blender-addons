import sys,os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from nakan_mograph_live import ops, marker
# Geometry Nodes que saem só com pontos (Points + Set Position + MoGraph Mark): Apply = um clone por ponto
bpy.ops.mesh.primitive_plane_add(); ob = bpy.context.object
t = bpy.data.node_groups.new("GN", "GeometryNodeTree"); t.is_modifier = True
t.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
t.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
N = t.nodes; go = N.new("NodeGroupOutput")
pts = N.new("GeometryNodePoints"); pts.inputs["Count"].default_value = 246
rv = N.new("FunctionNodeRandomValue"); rv.data_type = "FLOAT_VECTOR"
rv.inputs[0].default_value = (-4.5, -4.5, -4.5); rv.inputs[1].default_value = (2.9, 2.9, 2.9)
sp = N.new("GeometryNodeSetPosition")
t.links.new(pts.outputs[0], sp.inputs["Geometry"]); t.links.new(rv.outputs["Value"], sp.inputs["Offset"])
mark = N.new("GeometryNodeGroup"); mark.node_tree = marker.get_group()
if mark.node_tree is not None:
    t.links.new(sp.outputs[0], mark.inputs[0]); t.links.new(mark.outputs[0], go.inputs[0])
else:
    t.links.new(sp.outputs[0], go.inputs[0])
ob.modifiers.new("GeometryNodes", "NODES").node_group = t
print("detect", ops.detect_source(ob, bpy.context.evaluated_depsgraph_get()))
r = bpy.ops.nakan_mograph.apply(); print(r)
outs = [o for o in bpy.data.objects if o.nakan_mograph.is_output]
if not outs: bug("no MoGraph made")
else:
    out = outs[0]; runtime.write_live(out)
    n = len(runtime.rt(out).pipeline.clones); print("clones", n)
    if n != 246: bug(f"expected 246 clones, got {n}")
    bpy.context.view_layer.objects.active = out
    e = eff(out, "PLAIN"); e.position = (0, 0, 1)
    runtime.mark_dirty(out); runtime.write_live(out); check(out, "plain")
    P = runtime.rt(out).last_pos; R = runtime.rt(out).pipeline.clones.rest_pos
    print("moved", float(np.abs(P - R).max()))
    if np.abs(P - R).max() < 0.5: bug("plain did not move points")
    dg = bpy.context.evaluated_depsgraph_get()
    gs = bpy.types.GeometrySet.from_evaluated_object(out.evaluated_get(dg))
    print("out", "pc", None if gs.pointcloud is None else len(gs.pointcloud.points), "mesh", None if gs.mesh is None else len(gs.mesh.vertices),
          "inst", len(gs.instances_pointcloud().points) if gs.instances_pointcloud() else None)
print("BUGS", len(BUGS))
# depois troca o GN para Instance on Points: o mesmo MoGraph passa a clonar as instâncias
iop = N.new("GeometryNodeInstanceOnPoints"); ico = N.new("GeometryNodeMeshIcoSphere")
t.links.new(sp.outputs[0], iop.inputs["Points"]); t.links.new(ico.outputs["Mesh"], iop.inputs["Instance"])
t.links.new(iop.outputs[0], mark.inputs[0])
out = outs[0]
runtime.rt(out).source_dirty = True; runtime.mark_dirty(out); runtime.write_live(out)
n = len(runtime.rt(out).pipeline.clones); s = out.nakan_mograph
print("after instance on points: clones", n, "vertices flag", bool(s.pieces_collection.get("nmg_vertices")),
      "pieces", [o.name for o in s.pieces_collection.objects][:3])
if n != 246 or s.pieces_collection.get("nmg_vertices"): bug("did not switch to instances")
check(out, "switched")
print("BUGS", len(BUGS))
