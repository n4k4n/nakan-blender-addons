import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
# Push Apart com Distance muito maior que os clones (o caso do Nakan): não pode travar; avisa
import time
def apply(ob):
    for o in bpy.context.view_layer.objects: o.select_set(False)
    bpy.context.view_layer.objects.active = ob; ob.select_set(True)
    bpy.ops.nakan_mograph.apply(); return bpy.context.view_layer.objects.active
bpy.ops.mesh.primitive_cube_add(size=2, location=(80, 0, 0)); cube = bpy.context.object
out = apply(cube); s = out.nakan_mograph
with ov(out): bpy.ops.nakan_mograph.add_generator(kind="CLONER")
bpy.ops.mesh.primitive_monkey_add(size=29); mk = bpy.context.object
s.clone_layout = "VOLUME"; s.fill_object = mk
pa = eff(out, "PUSH_APART"); pa.distance = 1.06; pa.collision = "HULL"
s.fill_scale = (0.223,) * 3                        # o Distance acompanha: 1,06 × 0,223
print("distance after scale", round(pa.distance, 4))
if abs(pa.distance - 1.06 * 0.223) > 1e-3: bug(f"distance did not follow scale {pa.distance}")
s.fill_scale = (0.446,) * 3; print("distance after scale x2", round(pa.distance, 4))
if abs(pa.distance - 1.06 * 0.446) > 1e-3: bug("distance x2")
s.fill_scale = (0.223,) * 3
runtime.rt(out).source_dirty = True; runtime.write_live(out)
n = len(runtime.rt(out).pipeline.clones); print("clones", n)
r = runtime.rt(out)
for dist in (1.06, 0.236, 0.02):
    pa.distance = dist; runtime.mark_dirty(out, user_edit=False); r.edit_t = 0.0
    t = time.perf_counter(); runtime.write_live(out); dt = time.perf_counter() - t
    stt = r.stats.get("push")
    print(f"distance {dist}: {dt*1000:.0f} ms too_dense={stt.too_dense} iters={stt.iterations_done} budget_hit={stt.budget_hit}")
    if dt > 1.5: bug(f"push took {dt:.1f}s at distance {dist}")
print("BUGS", len(BUGS))
