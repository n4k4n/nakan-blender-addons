import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
# pincel do Paint: qual viewport/região está sob o mouse (duas 3D Views, sidebar por cima)
from types import SimpleNamespace as NS
from nakan_mograph_live import paint
def rg(t, x, y, w, h): return NS(type=t, x=x, y=y, width=w, height=h)
def area(t, x, y, w, h, regions, tag): return NS(type=t, x=x, y=y, width=w, height=h, regions=regions, spaces=NS(active=NS(region_3d=tag)))
A = area("VIEW_3D", 0, 0, 800, 600, [rg("HEADER", 0, 576, 800, 24), rg("UI", 600, 0, 200, 576), rg("WINDOW", 0, 0, 800, 600), rg("TOOLS", 0, 0, 40, 576)], "rv3dA")
B = area("VIEW_3D", 800, 0, 800, 600, [rg("UI", 1600, 0, 1, 1), rg("WINDOW", 800, 0, 800, 600)], "rv3dB")
C = area("OUTLINER", 1600, 0, 300, 600, [rg("WINDOW", 1600, 0, 300, 600)], None)
scr = NS(areas=[A, B, C])
cases = [((300, 300), "rv3dA"), ((700, 300), None), ((20, 300), None), ((300, 590), None), ((1200, 300), "rv3dB"),
         ((1700, 300), None), ((5000, 5000), None)]
for (mx, my), want in cases:
    got = paint.locate(scr, mx, my); got = got[2] if got else None
    print((mx, my), got)
    if got != want: bug(f"locate {(mx, my)} {got} != {want}")
if paint.locate(None, 1, 1) is not None: bug("no screen")
# o dab pinta onde o mouse está (projeção com a viewport certa)
src = grid_source(8, 8); out = generate(src)
e = eff(out, "PLAIN"); e.position = (0, 0, 1)
f = fall(out, "PAINT")
runtime.mark_dirty(out); runtime.write_live(out)
from mathutils import Matrix
op = NS(ob_name=out.name, effector=0, falloff=0, radius=40.0, strength=1.0, subtract=False,
        region=NS(x=0, y=0, width=800, height=600), rv3d=NS(perspective_matrix=Matrix.Diagonal((0.2, 0.2, 0.2, 1.0))))
P = runtime.rt(out).last_pos; M = np.array(out.matrix_world)
Pw = P @ M[:3, :3].T + M[:3, 3]
k = int(np.argmin(np.linalg.norm(Pw[:, :2] - [1.0, 1.0], axis=1)))
sxy = ((Pw[k, 0] * 0.2) * 0.5 + 0.5) * 800, ((Pw[k, 1] * 0.2) * 0.5 + 0.5) * 600
op.mouse = sxy
paint.NMG_OT_paint_weights._dab(op, bpy.context)
ids = paint._clone_ids(out)
w = paint.weights_for(out, f.paint_key, ids)
print("painted", int((w > 0).sum()), "max at target", int(np.argmax(w)) == k)
if not (w > 0).any() or int(np.argmax(w)) != k: bug("dab position")
op.subtract = True
for _ in range(5): paint.NMG_OT_paint_weights._dab(op, bpy.context)
w2 = paint.weights_for(out, f.paint_key, ids); print("after erase max", float(w2.max()))
if w2.max() > 1e-6 or w2.min() < -1e-6: bug(f"erase {w2.min()} {w2.max()}")
print("BUGS", len(BUGS))
