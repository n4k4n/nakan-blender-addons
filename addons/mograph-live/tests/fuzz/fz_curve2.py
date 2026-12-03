import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
bpy.ops.curve.primitive_bezier_curve_add(); crv = bpy.context.object
bpy.ops.curve.primitive_bezier_circle_add(radius=2, location=(0, 0, 3)); circ = bpy.context.object
for o in bpy.context.view_layer.objects: o.select_set(False)
bpy.context.view_layer.objects.active = crv; crv.select_set(True)
out = generate(crv)
tr = [o for o in bpy.data.objects if o.name.endswith("_Tracer")]
print("tracer", [o.name for o in tr])
m = tr[0].modifiers[0]
names = [it.name for it in m.node_group.interface.items_tree if getattr(it, "item_type", "") == "SOCKET" and it.in_out == "INPUT"]
print("modifier inputs", names)
def ncurve():
    dg = bpy.context.evaluated_depsgraph_get(); gs = bpy.types.GeometrySet.from_evaluated_object(tr[0].evaluated_get(dg))
    c = gs.curves; return (len(c.points) if c else 0), (gs.mesh and len(gs.mesh.vertices))
print("curve pts", ncurve())
for it in m.node_group.interface.items_tree:
    if getattr(it, "item_type", "") == "SOCKET" and it.name == "End": getattr(m.properties.inputs, it.identifier).value = 0.5
    if getattr(it, "item_type", "") == "SOCKET" and it.name == "Thickness": getattr(m.properties.inputs, it.identifier).value = 0.05
tr[0].update_tag(); print("after End .5 + thickness", ncurve())
print("bugs", len(BUGS))
from nakan_mograph_live import marker
with ov(out): bpy.ops.nakan_mograph.add_mospline()
g = marker.generators_of(out)
print("gens", [(o.name, k) for o, k, m in g])
for o, k, m in g:
    for nm in ("End", "Thickness", "Smooth", "Length", "Weight Attribute", "Tube"):
        v = marker.mod_input(m, nm); print(" ", k, nm, None if v is None else v.value)
bpy.ops.nakan_mograph.generator_remove(name=g[1][0].name)
print("after remove", [(o.name, k) for o, k, m in marker.generators_of(out)])
