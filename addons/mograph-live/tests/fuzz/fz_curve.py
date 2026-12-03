import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
def settle():
    bpy.context.view_layer.update()
    for _ in range(5):
        if runtime._process() is None: break
bpy.ops.curve.primitive_bezier_curve_add(location=(0, 0, 0)); crv = bpy.context.object; crv.scale = (3, 3, 3)
bpy.ops.curve.primitive_bezier_circle_add(radius=2, location=(0, 0, 3)); circ = bpy.context.object
bpy.context.view_layer.objects.active = crv
for o in bpy.context.view_layer.objects: o.select_set(False)
crv.select_set(True)
sc.nakan_mograph.curve_points = 40
out = generate(crv)
s = out.nakan_mograph
print("out", out.name, "curve src", __import__("nakan_mograph_live.source", fromlist=["x"]).is_curve_source(s), "src hidden", crv.hide_get())
P = check(out, "curve gen")
print("n", len(P), "first", P[0].round(2), "last", P[-1].round(2))
L = np.linalg.norm(np.diff(P, axis=0), axis=1); print("spacing min/max", L.min().round(3), L.max().round(3))
# instâncias aparecem (vértice solto) e reader lê
dg = bpy.context.evaluated_depsgraph_get(); gs = bpy.types.GeometrySet.from_evaluated_object(out.evaluated_get(dg))
print("instances", len(gs.instances_pointcloud().points))
# editar a curva atualiza
crv.data.splines[0].bezier_points[0].co.z = 1.0; settle()
P2 = runtime.rt(out).last_pos; print("after edit first z", P2[0].round(2))
if abs(P2[0][2]) < 1e-3: bug("editing hidden curve didn't update")
# inheritance → círculo
ih = eff(out, "INHERIT"); ih.target = circ
P3 = check(out, "inherit circle")
cw = np.array(circ.matrix_world); M = np.linalg.inv(np.array(out.matrix_world)) @ cw
c_local = np.array([3 * 0, 0, 3])  # centro do círculo no mundo (0,0,3)
cen = (np.linalg.inv(np.array(out.matrix_world)) @ np.r_[0, 0, 3, 1])[:3]
d = np.linalg.norm(P3 - cen, axis=1); print("circle radius min/max", d.min().round(3), d.max().round(3), "first-last dist", np.linalg.norm(P3[0]-P3[-1]).round(4))
# tracer
with ov(out): print("tracer", bpy.ops.nakan_mograph.add_tracer())
# quantidade muda
s.curve_points = 10; settle(); print("n after 10:", len(runtime.rt(out).last_pos))
# salvar/reabrir
fn = os.path.join(S, "curve.blend"); bpy.ops.wm.save_as_mainfile(filepath=fn)
nm = out.name; bpy.ops.wm.open_mainfile(filepath=fn); out = bpy.data.objects[nm]
runtime.write_live(out); print("reopen n", len(runtime.rt(out).last_pos))
print("bugs", len(BUGS))
