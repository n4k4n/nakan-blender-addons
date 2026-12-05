import sys,os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
# o objeto original vai para "<MoGraph> Helpers", escondido; Show Original continua funcionando
bpy.ops.mesh.primitive_cube_add(); cube = bpy.context.object
for o in bpy.data.objects: o.select_set(False)
bpy.context.view_layer.objects.active = cube; cube.select_set(True); bpy.ops.nakan_mograph.apply()
out = bpy.context.view_layer.objects.active
print("cube in", [c.name for c in cube.users_collection], "hidden", cube.hide_get(), cube.hide_render)
if [c.get("nmg_helpers_of") for c in cube.users_collection] != [out.name]: bug("original not in Helpers")
if not cube.hide_get(): bug("original visible")
with ov(out): bpy.ops.nakan_mograph.toggle_original()
if cube.hide_get(): bug("Show Original did not show it")
with ov(out): bpy.ops.nakan_mograph.toggle_original()
print("after toggle hidden", cube.hide_get())
n = len(runtime.rt(out).pipeline.clones); print("clones", n)
# um segundo MoGraph do mesmo objeto não tira ele do primeiro Helpers
bpy.context.view_layer.objects.active = cube; cube.hide_set(False); cube.select_set(True); bpy.ops.nakan_mograph.apply()
print("cube in after 2nd", [c.name for c in cube.users_collection])
print("BUGS", len(BUGS))
