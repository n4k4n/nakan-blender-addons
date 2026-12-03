import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
from nakan_mograph_live import ops, source as SRC, marker, gn_nodes
def apply(ob):
    for o in bpy.context.view_layer.objects: o.select_set(False)
    bpy.context.view_layer.objects.active = ob; ob.select_set(True)
    print("  detect:", ops.detect_source(ob, bpy.context.evaluated_depsgraph_get()))
    r = bpy.ops.nakan_mograph.apply(); return bpy.context.view_layer.objects.active
def dmesh(o):
    dg = bpy.context.evaluated_depsgraph_get(); gs = bpy.types.GeometrySet.from_evaluated_object(o.evaluated_get(dg))
    m = gs.mesh; ip = gs.instances_pointcloud()
    return (len(m.vertices) if m else 0), (len(ip.points) if ip else 0), (np.array([v.co[:] for v in m.vertices]) if m else None)
# 1) mesh de uma parte só → vértices
bpy.ops.mesh.primitive_grid_add(x_subdivisions=10, y_subdivisions=10, size=4); g = bpy.context.object
out = apply(g); s = out.nakan_mograph
print("vertex src", SRC.is_vertex_source(s), "clones", len(runtime.rt(out).pipeline.clones), "src hidden", g.hide_get())
nv, ni, co0 = dmesh(out); print("mesh verts", nv, "instances", ni)
e = eff(out, "PLAIN"); e.position = (0, 0, 1); f = fall(out, "SPHERE"); f.empty.location = (2, 2, 0); f.empty.empty_display_size = 1.5
bpy.context.view_layer.update(); runtime.mark_dirty(out); runtime.write_live(out)
nv, ni, co1 = dmesh(out); print("deformed: verts", nv, "moved", int((np.abs(co1[:, 2] - co0[:, 2]) > 0.3).sum()))
e2 = eff(out, "NOISE"); e2.position = (0, 0, 0.3); runtime.write_live(out); _, _, a = dmesh(out)
e2.noise_w = 0.5; runtime.write_live(out); _, _, b = dmesh(out); print("noise W changes", not np.allclose(a, b))
print("time dependent (noise)", ops.needs_per_frame(out))
with ov(out): bpy.ops.nakan_mograph.add_generator(kind="TRACER")
print("tracer on vertices", [o.name for o in bpy.data.objects if o.name.endswith("_Tracer")])
# fracture (num cubo: plano não tem volume)
bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 40, 0)); cb = bpy.context.object
outc = apply(cb); print("cube vertex", SRC.is_vertex_source(outc.nakan_mograph), len(runtime.rt(outc).pipeline.clones))
eff(outc, "PLAIN").position = (0, 0, 1)
with ov(outc): print("cube fracture", bpy.ops.nakan_mograph.add_generator(kind="FRACTURE"), len(runtime.rt(outc).pipeline.clones), [x.kind for x in outc.nakan_mograph.effectors], "gen", outc.nakan_mograph.pieces_collection.get("nmg_native_key", "")[:20])
outc.nakan_mograph.fracture.max_pieces = 7; runtime.rt(outc).fracture_dirty = True; runtime.write_live(outc); print("  refracture 7", len(runtime.rt(outc).pipeline.clones))
bpy.context.view_layer.objects.active = out
with ov(out): print("fracture", bpy.ops.nakan_mograph.add_generator(kind="FRACTURE"))
print("  after fracture: clones", len(runtime.rt(out).pipeline.clones), "effectors", [x.kind for x in s.effectors], "vertex?", SRC.is_vertex_source(s))
# volta a vértices, depois cloner
with ov(out): bpy.ops.nakan_mograph.add_generator(kind="VERTICES")
print("  back to vertices: clones", len(runtime.rt(out).pipeline.clones), dmesh(out)[:2])
bpy.ops.mesh.primitive_cone_add(radius1=0.1, depth=0.2, location=(30, 0, 0)); cone = bpy.context.object
bpy.context.view_layer.objects.active = out
with ov(out): bpy.ops.nakan_mograph.add_generator(kind="CLONER")
s.clone_object = cone; runtime.rt(out).source_dirty = True; runtime.write_live(out)
print("  cloner: clones", len(runtime.rt(out).pipeline.clones), dmesh(out)[:2])
# 2) mesh com partes soltas
bpy.ops.mesh.primitive_cube_add(location=(10, 0, 0)); c1 = bpy.context.object
bpy.ops.mesh.primitive_cube_add(location=(13, 0, 0)); c2 = bpy.context.object
for o in bpy.context.view_layer.objects: o.select_set(False)
c1.select_set(True); c2.select_set(True); bpy.context.view_layer.objects.active = c1; bpy.ops.object.join()
o2 = apply(c1); print("islands now vertex", SRC.is_vertex_source(o2.nakan_mograph), len(runtime.rt(o2).pipeline.clones))
with ov(o2): print("parts", bpy.ops.nakan_mograph.add_generator(kind="PARTS"))
print("  parts clones", len(runtime.rt(o2).pipeline.clones), dmesh(o2)[:2])
if len(runtime.rt(o2).pipeline.clones) != 2: bug("parts count")
with ov(o2): bpy.ops.nakan_mograph.add_generator(kind="VERTICES")
print("  back vertices", len(runtime.rt(o2).pipeline.clones))
with ov(o2): bpy.ops.nakan_mograph.add_generator(kind="PARTS")
eff(o2, "PLAIN").position = (0, 0, 1); runtime.write_live(o2); print("  parts again", len(runtime.rt(o2).pipeline.clones))
# 3) texto, curva, GN
bpy.ops.object.text_add(location=(0, 10, 0)); tx = bpy.context.object; o3 = apply(tx); print("text clones", len(runtime.rt(o3).pipeline.clones))
bpy.ops.curve.primitive_bezier_curve_add(location=(0, -10, 0)); cv = bpy.context.object; o4 = apply(cv); print("curve clones", len(runtime.rt(o4).pipeline.clones))
gs_ = grid_source(4, 4, "GNsrc"); o5 = apply(gs_); print("gn clones", len(runtime.rt(o5).pipeline.clones))
# 4) collection
col = bpy.data.collections.new("Stuff"); sc.collection.children.link(col)
for i in range(3):
    o = bpy.data.objects.new(f"S{i}", bpy.data.meshes.new(f"s{i}")); col.objects.link(o)
    import bmesh; bm = bmesh.new(); bmesh.ops.create_cube(bm, size=0.5); bm.to_mesh(o.data); bm.free(); o.location = (i, 20, 0)
with bpy.context.temp_override(collection=col): print("coll", bpy.ops.nakan_mograph.apply_collection())
o6 = bpy.context.view_layer.objects.active; print("coll clones", len(runtime.rt(o6).pipeline.clones))
# 5) GN effector antigo com Noise Speed → W
t = gn_nodes.get_effector(); t["nmg_v"] = 1; t.interface.new_socket("Noise Speed", in_out="INPUT", socket_type="NodeSocketFloat")
marker.upgrade_existing(); print("gn effector sockets", [it.name for it in t.interface.items_tree if getattr(it, "item_type", "") == "SOCKET" and it.in_out == "INPUT"])
# 6) bake no modo vértices
bpy.context.view_layer.objects.active = out
with ov(out): bpy.ops.nakan_mograph.add_generator(kind="VERTICES")
s.bake_start = 1; s.bake_end = 5
with ov(out): bpy.ops.nakan_mograph.bake()
sc.frame_set(3); print("baked deform", dmesh(out)[:2])
print("bugs", len(BUGS))
