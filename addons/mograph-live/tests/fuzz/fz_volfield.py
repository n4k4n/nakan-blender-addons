import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
# effector Volume: dentro/fora certo também com malha aberta e normais invertidas
import bmesh, time
src = grid_source(30, 30); out = generate(src)
bpy.ops.mesh.primitive_uv_sphere_add(radius=1.2, location=(0, 0, 0)); sph = bpy.context.object
P0 = runtime.rt(out).pipeline.clones.rest_pos.copy()
M = np.array(out.matrix_world); Pw = P0 @ M[:3, :3].T + M[:3, 3]
truth = np.linalg.norm(Pw, axis=1) < 1.2
edge = np.abs(np.linalg.norm(Pw, axis=1) - 1.2) < 0.08
e = eff(out, "VOLUME"); e.target = sph; e.position = (0, 0, 1)
if hasattr(e, "volume_edge"): e.volume_edge = 0.0
def moved():
    runtime.mark_dirty(out); t = time.perf_counter(); runtime.write_live(out); dt = time.perf_counter() - t
    return (runtime.rt(out).last_pos[:, 2] - P0[:, 2]) > 0.5, dt
for label in ("closed", "inverted", "open"):
    if label == "inverted":
        bm = bmesh.new(); bm.from_mesh(sph.data); bmesh.ops.reverse_faces(bm, faces=bm.faces); bm.to_mesh(sph.data); bm.free(); sph.data.update()
    if label == "open":
        bm = bmesh.new(); bm.from_mesh(sph.data)
        bmesh.ops.delete(bm, geom=[f for f in bm.faces if f.calc_center_median().z > 1.0], context="FACES_ONLY"); bm.to_mesh(sph.data); bm.free(); sph.data.update()
    from nakan_mograph_live.engine import falloff as _F; _F.FIELD_DATA.clear()
    m, dt = moved(); acc = (m == truth)[~edge].mean()
    print(label, "accuracy", round(float(acc), 4), f"{dt*1000:.0f} ms")
    if acc < 0.999: bug(f"volume {label} {acc}")
print("BUGS", len(BUGS))
