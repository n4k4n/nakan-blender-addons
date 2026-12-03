import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
# MoGraph de uma collection → Generator > Cloner > Volume: os objetos da collection preenchem outro objeto
col = bpy.data.collections.new("Pecas"); sc.collection.children.link(col)
for i, (add, kw) in enumerate([(bpy.ops.mesh.primitive_cube_add, dict(size=0.4)),
                               (bpy.ops.mesh.primitive_uv_sphere_add, dict(radius=0.2)),
                               (bpy.ops.mesh.primitive_cone_add, dict(radius1=0.2, depth=0.4))]):
    add(location=(30 + i, 0, 0), **kw); o = bpy.context.object
    for c in o.users_collection: c.objects.unlink(o)
    col.objects.link(o)
sc.nakan_mograph.source_collection = col; sc.nakan_mograph.source_type = "COLLECTION"
bpy.ops.nakan_mograph.generate(); out = bpy.context.view_layer.objects.active; s = out.nakan_mograph
print("collection mograph clones", len(runtime.rt(out).pipeline.clones) if runtime.rt(out).pipeline else None)
with ov(out): r = bpy.ops.nakan_mograph.add_generator(kind="CLONER")
print("cloner from collection:", r, s.clone_mode, s.clone_collection.name if s.clone_collection else None,
      "spacing", tuple(round(v, 2) for v in s.fill_spacing))
if r != {"FINISHED"} or s.clone_mode != "COLLECTION": bug("cloner from collection")
bpy.ops.mesh.primitive_monkey_add(size=3); mk = bpy.context.object
s.clone_layout = "VOLUME"; s.fill_object = mk
for mode in ("RANDOM", "SEQUENCE"):
    s.variant = mode; runtime.rt(out).source_dirty = True; runtime.write_live(out)
    c = runtime.rt(out).pipeline.clones
    pidx = np.asarray(c.piece_index) if hasattr(c, "piece_index") else None
    counts = np.bincount(pidx, minlength=3) if pidx is not None else None
    print(mode, "clones", len(c), "per object", counts)
    if len(c) < 50 or counts is None or (counts[:3] == 0).any(): bug(f"{mode} fill {counts}")
# Sort por eixo: 1º objeto embaixo, último em cima (e invertido)
s.variant = "SORT"
for ax in ("Z", "-Z", "X"):
    s.sort_axis = ax; runtime.rt(out).source_dirty = True; runtime.write_live(out)
    c = runtime.rt(out).pipeline.clones; P = c.rest_pos; pidx = np.asarray(c.piece_index)
    k = "XYZ".index(ax[-1]); sign = -1 if ax.startswith("-") else 1
    means = [float((P[pidx == i, k] * sign).mean()) for i in range(3)]
    print("sort", ax, "mean position per object", np.round(means, 2), "counts", np.bincount(pidx, minlength=3))
    if not (means[0] < means[1] < means[2]): bug(f"sort {ax} {means}")
check(out, "collection volume")
with ov(out): r = bpy.ops.nakan_mograph.add_generator(kind="VERTICES")
print("back to collection:", r, s.source_type, len(runtime.rt(out).pipeline.clones))
if s.source_type != "COLLECTION" or len(runtime.rt(out).pipeline.clones) != 3: bug("back to collection")
print("BUGS", len(BUGS))
