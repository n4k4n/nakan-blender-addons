import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
# fonte GN parada não é relida a cada frame; fonte com Scene Time é; Fill Object animado anda no playback
from nakan_mograph_live import source as SRC
reads = [0]
orig = SRC.build_clones
def counting(*a, **k):
    reads[0] += 1; return orig(*a, **k)
SRC.build_clones = counting
src = grid_source(5, 5, "Still"); out = generate(src)
e = eff(out, "NOISE"); e.position = (0, 0, 1); e.keyframe_insert("noise_w", frame=1); e.noise_w = 5; e.keyframe_insert("noise_w", frame=50)
sc.frame_set(1); runtime.write_live(out); reads[0] = 0
P = []
for f in range(2, 8):
    sc.frame_set(f); P.append(runtime.rt(out).last_pos.copy())
print("still GN: rereads", reads[0], "moving", not np.allclose(P[0], P[-1]))
if reads[0] != 0: bug(f"static GN source reread {reads[0]}x")
if np.allclose(P[0], P[-1]): bug("noise W animation stopped")
# GN com Scene Time
src2 = grid_source(5, 5, "Timed"); t = src2.modifiers[0].node_group
N, L = t.nodes, t.links
iop = [n for n in N if n.bl_idname == "GeometryNodeInstanceOnPoints"][0]; go = [n for n in N if n.bl_idname == "NodeGroupOutput"][0]
st = N.new("GeometryNodeInputSceneTime"); tr = N.new("GeometryNodeTranslateInstances"); cx = N.new("ShaderNodeCombineXYZ")
L.new(st.outputs["Seconds"], cx.inputs[2]); L.new(iop.outputs[0], tr.inputs[0]); L.new(cx.outputs[0], tr.inputs["Translation"]); L.new(tr.outputs[0], go.inputs[0])
sc.frame_set(1)
out2 = generate(src2); sc.frame_set(1); runtime.write_live(out2)
z = []
for f in (2, 12, 24):
    sc.frame_set(f); z.append(float(runtime.rt(out2).pipeline.clones.rest_pos[:, 2].mean()))
print("timed GN z", np.round(z, 3))
if not (z[0] < z[1] < z[2]): bug(f"timed GN source not following {z}")
# Fill Object animado
bpy.ops.mesh.primitive_uv_sphere_add(radius=0.1, location=(50, 0, 0)); ball = bpy.context.object
for o in bpy.context.view_layer.objects: o.select_set(False)
bpy.context.view_layer.objects.active = ball; ball.select_set(True); bpy.ops.nakan_mograph.apply(); out3 = bpy.context.view_layer.objects.active
with ov(out3): bpy.ops.nakan_mograph.add_generator(kind="CLONER")
bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 0, 0)); box = bpy.context.object
s3 = out3.nakan_mograph; s3.clone_layout = "VOLUME"; s3.fill_object = box
box.keyframe_insert("location", frame=1); box.location.x = 10; box.keyframe_insert("location", frame=11)
sc.frame_set(1); runtime.rt(out3).time_dep = None; runtime.rt(out3).source_dirty = True; runtime.write_live(out3)
xs = []
for f in (1, 6, 11):
    sc.frame_set(f); P3 = runtime.rt(out3).last_pos; M = np.array(out3.matrix_world)
    xs.append(float((P3 @ M[:3, :3].T + M[:3, 3])[:, 0].mean()))
print("animated fill x", np.round(xs, 2), "n", len(P3))
if not (abs(xs[0]) < 0.2 and abs(xs[2] - 10) < 0.2 and xs[0] < xs[1] < xs[2]): bug(f"animated fill {xs}")
print("BUGS", len(BUGS))
