import sys, time, numpy as np, cProfile, pstats
sys.argv = ["x", "10000"]
exec(open("test_perf.py").read().split("for kind in")[0])
from nakan_mograph_live import runtime
with bpy.context.temp_override(object=out, active_object=out):
    bpy.ops.nakan_mograph.effector_add(kind="GN")
e = s.effectors[-1]
with bpy.context.temp_override(object=out, active_object=out):
    bpy.ops.nakan_mograph.gnfx_new()
print("ng", e.node_group)
runtime.write_live(out)
e.keyframe_insert("strength", frame=1); e.strength = 0.5; e.keyframe_insert("strength", frame=40)
T = []
pr = cProfile.Profile(); pr.enable()
for f in range(5, 25):
    t0 = time.perf_counter(); sc.frame_set(f); T.append(time.perf_counter() - t0)
pr.disable()
print("gn effector frame ms", round(np.mean(T) * 1000, 1))
pstats.Stats(pr).sort_stats("tottime").print_stats(12)
