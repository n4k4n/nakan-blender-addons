import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
sc.frame_start, sc.frame_end = 1, 12
outs = {}
# FRACTURE
try:
    bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 0)); cube = bpy.context.object
    sc.nakan_mograph.max_pieces = 30
    outs["FRACTURE"] = generate(cube, "FRACTURE")
except Exception as e: bug("gen fracture", e)
# TEXT
try:
    bpy.ops.object.text_add(location=(0, 6, 0)); tx = bpy.context.object; tx.data.body = "Hi Nakan"
    outs["TEXT"] = generate(tx, "TEXT")
except Exception as e: bug("gen text", e)
# POINTS
try:
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=5, y_subdivisions=5, size=4, location=(6, 0, 0)); gp = bpy.context.object
    bpy.ops.mesh.primitive_cone_add(radius1=0.2, depth=0.4, location=(20, 20, 0)); cone = bpy.context.object
    sc.nakan_mograph.clone_object = cone
    outs["POINTS"] = generate(gp, "POINTS")
except Exception as e: bug("gen points", e)
# COLLECTION
try:
    col = bpy.data.collections.new("Things"); sc.collection.children.link(col)
    for i in range(5):
        o = bpy.data.objects.new(f"T{i}", bpy.data.meshes.new(f"tm{i}")); col.objects.link(o); o.location = (i, -6, 0)
        import bmesh; bm = bmesh.new(); bmesh.ops.create_cube(bm, size=0.5); bm.to_mesh(o.data); bm.free()
    sc.nakan_mograph.source_collection = col
    bpy.context.view_layer.objects.active = None
    for o in bpy.context.view_layer.objects: o.select_set(False)
    sc.nakan_mograph.source_type = "COLLECTION"
    bpy.ops.nakan_mograph.generate(); outs["COLLECTION"] = bpy.context.view_layer.objects.active
except Exception as e: bug("gen collection", e)
# OBJECT (GN)
try:
    g = grid_source(5, 5); g.location = (-8, 0, 0); outs["OBJECT"] = generate(g)
except Exception as e: bug("gen object", e)
print("outputs", {k: (v.name if v else None, len(runtime.rt(v).pipeline.clones) if v and runtime.rt(v).pipeline else None) for k, v in outs.items()})
fn = os.path.join(S, "flow.blend")
for kind, out in outs.items():
    if out is None or not out.nakan_mograph.is_output: bug(f"{kind}: no output object"); continue
    bpy.context.view_layer.objects.active = out
    e = eff(out, "RANDOM"); e.position = (0.3, 0.3, 0.3)
    e = eff(out, "PLAIN"); e.position = (0, 0, 1); f = fall(out, "LINEAR")
    e = eff(out, "PUSH_APART"); e.distance = 0.2
    e = eff(out, "DELAY")
    out.nakan_mograph.trail_frames = 3
    for fr in range(1, 8):
        sc.frame_set(fr); check(out, f"{kind} play {fr}")
    sc.frame_set(10); check(out, f"{kind} jump 10")
    # bake
    try:
        with ov(out):
            out.nakan_mograph.bake_start = 1; out.nakan_mograph.bake_end = 12
        with ov(out): r = bpy.ops.nakan_mograph.bake()
        s = out.nakan_mograph
        if not s.is_baked: bug(f"{kind} bake not baked ({r})")
        for fr in (1, 6, 12, 20):
            sc.frame_set(fr)
            dg = bpy.context.evaluated_depsgraph_get(); gs = bpy.types.GeometrySet.from_evaluated_object(out.evaluated_get(dg))
            ip = gs.instances_pointcloud()
            if ip is None or not len(ip.points): bug(f"{kind} baked frame {fr} empty")
        for mode in ("BOX", "POINTS", "FULL"):
            s.display_mode = mode
            dg = bpy.context.evaluated_depsgraph_get(); gs = bpy.types.GeometrySet.from_evaluated_object(out.evaluated_get(dg))
            ip = gs.instances_pointcloud()
            if ip is None or not len(ip.points): bug(f"{kind} baked display {mode} empty")
        if s.bake_stale: bug(f"{kind} display change made bake stale")
    except Exception as ex: bug(f"{kind} bake", ex)
try:
    bpy.ops.wm.save_as_mainfile(filepath=fn)
    names = {k: v.name for k, v in outs.items() if v}
    bpy.ops.wm.open_mainfile(filepath=fn)
    for k, nm in names.items():
        out = bpy.data.objects[nm]; s = out.nakan_mograph
        if not s.is_baked: bug(f"{k} reopened not baked")
        sc = bpy.context.scene
        sc.frame_set(5)
        dg = bpy.context.evaluated_depsgraph_get(); gs = bpy.types.GeometrySet.from_evaluated_object(out.evaluated_get(dg))
        ip = gs.instances_pointcloud()
        if ip is None or not len(ip.points): bug(f"{k} reopened bake empty")
        # editar volta ao vivo
        s.effectors[1].position = (0, 0, 2)
        check(out, f"{k} edit after reopen")
        if not s.bake_stale: bug(f"{k} edit after reopen not stale")
        with ov(out): bpy.ops.nakan_mograph.clear_bake()
        check(out, f"{k} after clear")
        # remover effector do meio / mover
        with ov(out):
            s.effector_index = 1; bpy.ops.nakan_mograph.effector_remove()
            s.effector_index = 0; bpy.ops.nakan_mograph.effector_move(direction="DOWN")
        check(out, f"{k} after remove/move")
        # realize
        with ov(out):
            try: bpy.ops.nakan_mograph.realize()
            except Exception as ex: bug(f"{k} realize", ex)
except Exception as ex: bug("save/reopen", ex)
print("bugs", len(BUGS))
