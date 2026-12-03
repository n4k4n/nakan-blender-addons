import sys
sys.path.insert(0, (__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/../.."))
import bpy
import nakan_mograph_live as A
A.register()
bpy.ops.wm.open_mainfile(filepath=__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/old_tracer.blend")
from nakan_mograph_live import runtime, output
print("groups:", sorted(g.name for g in bpy.data.node_groups))
out = bpy.data.objects["Src_MoGraph"]
r = runtime.ensure_pipeline(out); runtime.write_live(out)
print("mods:", [(m.name, m.node_group.name, m.show_expanded) for m in out.modifiers])
print("clones", len(r.pipeline.clones), "channels", {k: len(v[0]) for k, v in r.channels.items()})
tr = [o for o in bpy.data.objects if o.name.endswith("_Tracer")][0]
g = [n for n in tr.modifiers[0].node_group.nodes if n.bl_idname == "GeometryNodeGroup"][0]
print("tracer inputs:", [(i.name, i.default_value if hasattr(i, "default_value") and not hasattr(i.default_value, "name") else "") for i in g.inputs])
bpy.context.scene.frame_set(30)
ev = tr.evaluated_get(bpy.context.evaluated_depsgraph_get())
gs = bpy.types.GeometrySet.from_evaluated_object(ev)
print("tracer eval:", gs.curves is not None or gs.mesh is not None)
