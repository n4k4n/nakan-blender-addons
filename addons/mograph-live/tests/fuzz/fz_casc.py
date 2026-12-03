import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
from nakan_mograph_live import curves_store, ops
def settle():
    bpy.context.view_layer.update()
    for _ in range(5):
        if runtime._process() is None: break
src = grid_source(10, 1); out = generate(src)
e = eff(out, "PLAIN"); e.position = (0, 0, 1)
f = fall(out, "CASCADE")
print("mode", f.cascade_mode, "contour", f.contour, "time dep", ops.needs_per_frame(out))
rest = runtime.rt(out).pipeline.clones.rest_pos
def z(): runtime.mark_dirty(out, user_edit=False); runtime.write_live(out); return np.round((runtime.rt(out).last_pos - rest)[:, 2], 2).tolist()
f.contour = "NONE"
for off in (0.0, 0.3, 0.6, 1.0):
    f.cascade_offset = off; print("offset", off, z())
f.cascade_width = 1.0; f.cascade_offset = 0.5; print("width1 off.5", z())
f.cascade_width = 0.2
curves_store._watch(); f.contour = "CURVE"; n = curves_store.node_for(f, create=False); print("curve node", n is not None, "lut", curves_store.lut(f)[:5])
f.cascade_offset = 0.5; print("curve default", z()); curves_store._watch()
# desenha uma curva em degrau: 0 até .5, depois 1
c = n.mapping.curves[0]
c.points[1].location = (0.5, 0.0); c.points[2].location = (0.55, 1.0)
for p in c.points: p.handle_type = "VECTOR"
n.mapping.update()
curves_store._watch(); settle()
print("after curve edit (auto)", np.round((runtime.rt(out).last_pos - rest)[:, 2], 2).tolist())
fn = os.path.join(S, "casc.blend"); bpy.ops.wm.save_as_mainfile(filepath=fn)
nm = out.name; bpy.ops.wm.open_mainfile(filepath=fn); out = bpy.data.objects[nm]
runtime.write_live(out); r = runtime.rt(out); print("reopen", np.round((r.last_pos - r.pipeline.clones.rest_pos)[:, 2], 2).tolist())
print("bugs", len(BUGS))
