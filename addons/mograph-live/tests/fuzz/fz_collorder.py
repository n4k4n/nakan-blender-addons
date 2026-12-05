import sys,os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
# collection fora da ordem alfabética: cada clone instancia o objeto certo; a ordem dos clones segue a collection
col = bpy.data.collections.new("Mix"); sc.collection.children.link(col)
bpy.ops.mesh.primitive_cube_add(location=(5, 0, 0)); b = bpy.context.object; b.name = "B_cube"
bpy.ops.mesh.primitive_uv_sphere_add(location=(0, 5, 0)); a = bpy.context.object; a.name = "A_sphere"
bpy.ops.mesh.primitive_cone_add(location=(0, 0, 5)); c = bpy.context.object; c.name = "C_cone"
for o in (b, a, c):
    for cc in list(o.users_collection): cc.objects.unlink(o)
    col.objects.link(o)                 # ordem: B, A, C (não alfabética)
sc.nakan_mograph.source_type = "COLLECTION"; sc.nakan_mograph.source_collection = col
for o in bpy.data.objects: o.select_set(False)
bpy.ops.nakan_mograph.generate(); out = bpy.context.view_layer.objects.active
def inst():
    dg = bpy.context.evaluated_depsgraph_get()
    return {tuple(round(v, 2) for v in i.matrix_world.translation): i.instance_object.original.name
            for i in dg.object_instances if i.is_instance and i.parent and i.parent.original == out}
got = inst(); print(got)
for o in (a, b, c):
    nm = got.get(tuple(round(v, 2) for v in o.matrix_world.translation))
    if nm != o.name: bug(f"clone at {o.name} instances {nm}")
print("clone order", runtime.rt(out).names)
if runtime.rt(out).names[:3] != ["B_cube", "A_sphere", "C_cone"]: bug("clone order should follow the collection")
# reordenar a collection (como arrastar no Outliner): a ordem dos clones acompanha
col.objects.unlink(b); col.objects.link(b)
bpy.context.view_layer.update()
for _ in range(5):
    if runtime._process() is None: break
print("after reorder", runtime.rt(out).names)
if runtime.rt(out).names[:3] != ["A_sphere", "C_cone", "B_cube"]: bug("reorder not followed")
got = inst()
for o in (a, b, c):
    if got.get(tuple(round(v, 2) for v in o.matrix_world.translation)) != o.name: bug(f"after reorder {o.name} wrong")
print("BUGS", len(BUGS))
