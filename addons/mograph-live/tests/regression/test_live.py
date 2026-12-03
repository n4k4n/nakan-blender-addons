import sys, numpy as np
sys.path.insert(0, (__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/../.."))
import bpy, bmesh
bpy.ops.wm.read_factory_settings(use_empty=True)
import nakan_mograph_live as A
A.register()
from nakan_mograph_live import runtime
sc = bpy.context.scene
me = bpy.data.meshes.new("c"); bm = bmesh.new(); bmesh.ops.create_cube(bm, size=2); bm.to_mesh(me); bm.free()
ob = bpy.data.objects.new("Cube", me); sc.collection.objects.link(ob)
bpy.context.view_layer.objects.active = ob; ob.select_set(True)
sc.nakan_mograph.source_type = "FRACTURE"
bpy.ops.nakan_mograph.generate()
out = bpy.context.object
s = out.nakan_mograph
bpy.ops.nakan_mograph.effector_add(kind="PLAIN")
e = s.effectors[-1]
e.position = (0, 0, 0)
e.keyframe_insert("position", frame=1)
e.position = (0, 0, 5)
e.keyframe_insert("position", frame=20)
def z(): 
    return np.array([v.co.z for v in out.data.vertices]).mean() if False else runtime.rt(out).last_pos[:, 2].mean()
sc.frame_set(1); print("f1", round(z(), 3), "time_dep", runtime.time_dependent(out))
sc.frame_set(20); print("f20", round(z(), 3))
s.live = False
sc.frame_set(10); print("live off f10 (unchanged)", round(z(), 3))
s.live = True
sc.frame_set(10); print("live on f10", round(z(), 3))
s.bake_start, s.bake_end = 1, 20
print(bpy.ops.nakan_mograph.bake())
print("showing bake", runtime.showing_bake(out), "is_live", runtime.is_live(out), out.data.name)
e.position = (0, 0, 9)   # edit -> stale
print("stale", s.bake_stale, "is_live", runtime.is_live(out))
sc.frame_set(20); print("live after edit f20", round(z(), 3), out.data.name)
bpy.ops.wm.save_as_mainfile(filepath=__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/live.blend")
print("after save data", out.data.name)
bpy.ops.wm.open_mainfile(filepath=__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/live.blend")
o = bpy.data.objects[out.name if False else "Cube_MoGraph"]
print("reopened data", o.data.name, "stale", o.nakan_mograph.bake_stale)
