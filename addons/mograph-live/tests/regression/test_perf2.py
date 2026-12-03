import sys, time, numpy as np, cProfile, pstats
sys.path.insert(0, (__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/../.."))
import bpy, bmesh
bpy.ops.wm.read_factory_settings(use_empty=True)
import nakan_mograph_live as A
A.register()
from nakan_mograph_live import runtime
sc = bpy.context.scene
me = bpy.data.meshes.new("c"); bm = bmesh.new(); bmesh.ops.create_icosphere(bm, subdivisions=3, radius=2); bm.to_mesh(me); bm.free()
ob = bpy.data.objects.new("S", me); sc.collection.objects.link(ob)
bpy.context.view_layer.objects.active = ob; ob.select_set(True)
scn = sc.nakan_mograph; scn.source_type = "FRACTURE"
scn.max_pieces = int(sys.argv[-1]) if sys.argv[-1].isdigit() else 600; scn.cell_size = 0.1
t0=time.perf_counter(); bpy.ops.nakan_mograph.generate(); print("gen", round(time.perf_counter()-t0,2))
out = bpy.context.object; s = out.nakan_mograph
print("clones", len(runtime.rt(out).pipeline.clones), [e.kind for e in s.effectors])
push = [e for e in s.effectors if e.kind == "PUSH_APART"][0]
pr = cProfile.Profile(); pr.enable()
T=[]
for d in np.linspace(0.0, 0.2, 10):
    push.distance = float(d)
    t0=time.perf_counter(); runtime.write_live(out); T.append(time.perf_counter()-t0)
pr.disable()
print("edit ms", [round(x*1000) for x in T], runtime.rt(out).stats.get("push"))
pstats.Stats(pr).sort_stats("cumulative").print_stats(25)
import bpy as _b
T=[]
for d in np.linspace(0.0, 0.2, 5):
    push.distance = float(d)
    t0=time.perf_counter(); dg=_b.context.evaluated_depsgraph_get(); t1=time.perf_counter()
    runtime.write_live(out); t2=time.perf_counter(); T.append((round((t1-t0)*1000,1), round((t2-t1)*1000,1)))
print("depsgraph vs write", T)
