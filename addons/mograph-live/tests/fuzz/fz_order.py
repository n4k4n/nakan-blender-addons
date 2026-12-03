import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
# ID Cascade com Order = Falloff: ponto a ponto pelo falloff de cima (Inheritance)
from nakan_mograph_live.engine import falloff as F
def apply(ob):
    for o in bpy.context.view_layer.objects: o.select_set(False)
    bpy.context.view_layer.objects.active = ob; ob.select_set(True)
    bpy.ops.nakan_mograph.apply(); return bpy.context.view_layer.objects.active
bpy.ops.mesh.primitive_grid_add(x_subdivisions=20, y_subdivisions=20, size=4); g = bpy.context.object
out = apply(g); s = out.nakan_mograph
bpy.ops.mesh.primitive_uv_sphere_add(radius=1.5, segments=20, ring_count=20, location=(10, 0, 0)); sph = bpy.context.object
sph_out = apply(sph)
bpy.context.view_layer.objects.active = out
e = eff(out, "INHERIT"); e.target = sph_out
f1 = fall(out, "SPHERE"); f1.empty.location = (2, 2, 0); f1.empty.empty_display_size = 3.0
f2 = fall(out, "CASCADE"); f2.cascade_mode = "OFFSET"; f2.cascade_order = "FALLOFF"; f2.cascade_width = 0.0; f2.cascade_ease = 0
bpy.context.view_layer.update()
res = {}
for off in (0.0, 0.2, 0.5, 1.0):
    f2.cascade_offset = off; runtime.mark_dirty(out); runtime.write_live(out)
    w = np.asarray(runtime.rt(out).last_weights[0]); res[off] = w
    print("offset", off, "moved", int((w > 0.99).sum()), "of", len(w))
# quem vai primeiro é quem está mais perto do Empty (peso maior)
P = runtime.rt(out).pipeline.clones.rest_pos
M = np.array(out.matrix_world.inverted()); ec = M[:3, :3] @ np.array(f1.empty.location) + M[:3, 3]
d = np.linalg.norm(P - ec, axis=1)
first = res[0.2] > 0.99; rest = res[0.2] < 0.01
print("mean dist first", d[first].mean().round(3), "rest", d[rest].mean().round(3))
if not (first.any() and d[first].mean() < d[rest].mean()): bug("falloff order")
if res[0.0].max() > 1e-6: bug("offset 0 not zero")
if res[1.0].min() < 0.999: bug("offset 1 not all")
# monotônico: offset maior → pelo menos os mesmos
if ((res[0.2] > 0.99) & ~(res[0.5] > 0.99)).any(): bug("not monotonic")
# ordem ID continua igual ao anterior
f2.cascade_order = "ID"; f2.cascade_offset = 0.2; runtime.mark_dirty(out); runtime.write_live(out)
w = np.asarray(runtime.rt(out).last_weights[0]); idmoved = np.nonzero(w > 0.99)[0]
print("ID order first ids", idmoved[:5], "count", len(idmoved))
# falloff como primeira camada (sem nada acima) → ordem do ID, sem erro
s.effectors[0].falloffs.move(1, 0); f2 = s.effectors[0].falloffs[0]; f2.cascade_order = "FALLOFF"
runtime.mark_dirty(out); check(out, "cascade first layer")
# ordem aleatória: mesma seed → mesma ordem; outra seed → outra ordem
s.effectors[0].falloffs.move(0, 1); f2 = s.effectors[0].falloffs[1]
f2.cascade_order = "RANDOM"; f2.cascade_offset = 0.3; f2.noise_seed = 1
runtime.mark_dirty(out); runtime.write_live(out); a = np.asarray(runtime.rt(out).last_weights[0]) > 0.99
runtime.mark_dirty(out); runtime.write_live(out); b = np.asarray(runtime.rt(out).last_weights[0]) > 0.99
f2.noise_seed = 2; runtime.mark_dirty(out); runtime.write_live(out); c = np.asarray(runtime.rt(out).last_weights[0]) > 0.99
ida = np.nonzero(a)[0]
print("random first", ida[:6], "same seed equal", (a == b).all(), "other seed differs", (a != c).any())
if not (a == b).all() or not (a != c).any(): bug("random seed")
if len(ida) > 5 and (np.diff(ida[:20]) == 1).all(): bug("random looks sequential")
print("BUGS", len(BUGS))
