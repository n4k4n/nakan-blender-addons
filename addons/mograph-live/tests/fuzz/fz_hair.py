import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
from nakan_mograph_live import marker
bpy.ops.curve.primitive_bezier_curve_add(); crv = bpy.context.object; crv.scale = (3, 3, 3)
for o in bpy.context.view_layer.objects: o.select_set(False)
bpy.context.view_layer.objects.active = crv; crv.select_set(True)
out = generate(crv)
with ov(out): bpy.ops.nakan_mograph.add_mospline()
g = marker.generators_of(out); print("gens", [(o.name, k) for o, k, m in g])
def ev(o):
    dg = bpy.context.evaluated_depsgraph_get(); gs = bpy.types.GeometrySet.from_evaluated_object(o.evaluated_get(dg))
    return ("curves", len(gs.curves.points)) if gs.curves else None, ("mesh", len(gs.mesh.vertices), list(gs.mesh.attributes.keys())[:8]) if gs.mesh else None
for o, k, m in g:
    print(k, "inputs", [ (it.name, it.item_type) for it in m.node_group.interface.items_tree][:60])
    print(k, "curve", ev(o))
    marker.mod_input(m, "Tube").value = True
    if k == "TRACER": marker.mod_input(m, "Scale").value = 0.05
    marker.mod_input(m, "Tip Radius").value = 0.2; marker.mod_input(m, "Twist").value = 3.0
    o.update_tag(); print(k, "tube", ev(o))
print("bugs", len(BUGS))
