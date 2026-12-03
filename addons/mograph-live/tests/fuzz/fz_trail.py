import sys,os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from nakan_mograph_live import marker, ui
# Generator > Trail: um rastro atrás de cada clone (curva do clone para trás), com o tubo do hair shape
src = grid_source(3, 3)
for o in bpy.data.objects: o.select_set(False)
bpy.context.view_layer.objects.active = src; bpy.ops.nakan_mograph.apply()
out = [o for o in bpy.data.objects if o.nakan_mograph.is_output][0]
s = out.nakan_mograph
bpy.context.view_layer.objects.active = out
e = eff(out, "PLAIN"); e.position = (0, 0, 0)
e.keyframe_insert("position", frame=1); e.position = (0, 0, 5); e.keyframe_insert("position", frame=20)
with ov(out): bpy.ops.nakan_mograph.add_generator(kind="TRAIL")
bpy.context.view_layer.objects.active = out
gens = marker.generators_of(out); print("gens", [(g.name, k) for g, k, m in gens], "trail_frames", s.trail_frames)
if not gens or gens[0][1] != "TRAIL": bug("trail not found")
tob = gens[0][0]
for fr in range(1, 13):
    sc.frame_set(fr); runtime.write_live(out)
dg = bpy.context.evaluated_depsgraph_get()
gs = bpy.types.GeometrySet.from_evaluated_object(tob.evaluated_get(dg))
cv = gs.curves
n = len(runtime.rt(out).pipeline.clones)
print("curves", None if cv is None else (len(cv.curves), len(cv.points)), "clones", n)
if cv is None or len(cv.curves) != n: bug("one curve per clone")
else:
    co = np.empty(len(cv.points) * 3, np.float32); cv.attributes["position"].data.foreach_get("vector", co); co = co.reshape(-1, 3)
    off = np.empty(len(cv.curves) + 1, np.int32); cv.attributes  # noqa
    per = len(cv.points) // len(cv.curves)
    first = co[0]; last = co[per - 1]
    P = runtime.rt(out).last_pos
    print("curve0 first", np.round(first, 2), "last", np.round(last, 2))
    d0 = np.linalg.norm(P - first, axis=1).min()
    if d0 > 1e-3: bug(f"trail root not at a clone ({d0})")
    if not first[2] > last[2]: bug("tail should be behind (lower z)")
# tubo
m = gens[0][2]
marker.mod_input(m, "Tube").value = True
dg = bpy.context.evaluated_depsgraph_get()
me = tob.evaluated_get(dg).to_mesh(); print("tube verts", len(me.vertices)); 
if len(me.vertices) == 0: bug("tube empty")
tob.evaluated_get(dg).to_mesh_clear()
# curva curta com cap redondo e Tip Radius 0 não incha (início do rastro / clone parando)
for nm, v in (("Caps", True), ("Caps Type", "Round"), ("Tip Radius", 0.0), ("Scale", 0.1)):
    marker.mod_input(m, nm).value = v
sc.frame_set(1); runtime.write_live(out)
for fr in (2, 3):
    sc.frame_set(fr); runtime.write_live(out)
    dg = bpy.context.evaluated_depsgraph_get()
    gs = bpy.types.GeometrySet.from_evaluated_object(tob.evaluated_get(dg)); me = gs.mesh
    if me is None or not len(me.vertices): print("frame", fr, "no mesh"); continue
    co = np.empty(len(me.vertices) * 3, np.float32); me.attributes["position"].data.foreach_get("vector", co); co = co.reshape(-1, 3)
    P = runtime.rt(out).last_pos
    ext = co.max(0) - co.min(0); pext = P.max(0) - P.min(0)
    print("frame", fr, "tube extent", np.round(ext, 2), "clones extent", np.round(pext, 2))
    if (ext[:2] > pext[:2] + 0.21).any(): bug(f"tube swells on a short trail (frame {fr})")
# Whole Path: o rastro guarda tudo desde o começo
s.trail_frames = 3; s.trail_full = True
for fr in range(1, 15):
    sc.frame_set(fr); runtime.write_live(out)
dg = bpy.context.evaluated_depsgraph_get()
gsw = bpy.types.GeometrySet.from_evaluated_object(out.evaluated_get(dg)); cv = gsw.curves
print("whole path points per curve", None if cv is None else len(cv.points) // max(len(cv.curves), 1))
if cv is None or len(cv.points) // len(cv.curves) != 14: bug("whole path should keep all 14 frames")
s.trail_full = False
# painel
LAB = []
class L:
    def __getattr__(s_, nm):
        if nm in ("panel", "panel_prop"): return lambda *a, **k: (L(), L())
        def f(*a, **k):
            if "text" in k: LAB.append(k["text"])
            return L()
        return f
    def __setattr__(s_, a, b): pass
ui.Sec_generators.draw(type("X", (), {"layout": L()})(), bpy.context)
ui.Sec_generator.draw(type("X", (), {"layout": L()})(), bpy.context)
print(LAB[:12])
if "Trail Frames" not in LAB: bug("Trail Frames missing in panel")
print("BUGS", len(BUGS))
