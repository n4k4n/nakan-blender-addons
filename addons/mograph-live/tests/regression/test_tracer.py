import sys, numpy as np
sys.path.insert(0, (__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/../.."))
import bpy
import nakan_mograph_live as A
A.register()
bpy.ops.wm.open_mainfile(filepath=__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/channels.blend")
from nakan_mograph_live import marker, runtime
sc = bpy.context.scene
out = bpy.data.objects["Src_MoGraph"]
bpy.context.view_layer.objects.active = out
sc.frame_set(40)
runtime.write_live(out)
dg = bpy.context.evaluated_depsgraph_get()
gs = bpy.types.GeometrySet.from_evaluated_object(out.evaluated_get(dg))
ip = gs.instances_pointcloud()
print("instances shown in output:", len(ip.points) if ip else 0)
# tracer
res = bpy.ops.nakan_mograph.add_tracer()
print("add_tracer:", res)
tr = bpy.context.scene.objects[out.name + "_Tracer"]
g = tr.modifiers["Tracer"].node_group.nodes[[n.name for n in tr.modifiers["Tracer"].node_group.nodes if n.bl_idname=="GeometryNodeGroup"][0]]
def curve_info():
    dg = bpy.context.evaluated_depsgraph_get(); dg.update()
    gs = bpy.types.GeometrySet.from_evaluated_object(tr.evaluated_get(dg))
    c = gs.curves; m = gs.mesh
    if c is not None:
        pos = np.array([p.vector[:] for p in c.attributes["position"].data])
        return ("curve", len(pos), np.round(pos[0],3).tolist(), np.round(pos[-1],3).tolist())
    if m is not None:
        return ("mesh", len(m.vertices))
    return None
print("suave:", curve_info())
g.inputs["Smooth"].default_value = False
print("retas:", curve_info())
g.inputs["Round Corners"].default_value = 0.3
print("arredondado:", curve_info())
g.inputs["End"].default_value = 0.5
print("fim 0.5:", curve_info())
g.inputs["End"].default_value = 1.0
g.inputs["Thickness"].default_value = 0.05
print("tubo:", curve_info())
g.inputs["Thickness"].default_value = 0.0
# curve follows animation
sc.frame_set(10); runtime.write_live(out); print("frame10 curve:", curve_info())
# bake
out.nakan_mograph.bake_start = 1; out.nakan_mograph.bake_end = 40
r = bpy.ops.nakan_mograph.bake()
print("bake:", r, "baked:", out.nakan_mograph.is_baked, out.nakan_mograph.baked_count)
sc.frame_set(22); dg = bpy.context.evaluated_depsgraph_get(); dg.update()
gs = bpy.types.GeometrySet.from_evaluated_object(out.evaluated_get(dg)); ip = gs.instances_pointcloud()
tr_ = np.array([v.value[:] for v in ip.attributes["instance_transform"].data]) if ip else None
print("baked frame22 instances:", len(ip.points) if ip else 0)
print("tracer at 22 (from bake):", curve_info())
bpy.ops.wm.save_as_mainfile(filepath=__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/tracer.blend")
