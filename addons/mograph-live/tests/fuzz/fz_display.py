import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
# Viewport Display no modo Vertices (Deform): Full = malha, Box = caixa, Points = só vértices
def apply(ob):
    for o in bpy.context.view_layer.objects: o.select_set(False)
    bpy.context.view_layer.objects.active = ob; ob.select_set(True)
    bpy.ops.nakan_mograph.apply(); return bpy.context.view_layer.objects.active
def geo(o):
    dg = bpy.context.evaluated_depsgraph_get(); gs = bpy.types.GeometrySet.from_evaluated_object(o.evaluated_get(dg))
    m = gs.mesh; pc = gs.pointcloud; ip = gs.instances_pointcloud()
    return (len(m.vertices) if m else 0, len(m.polygons) if m else 0,
            len(pc.points) if pc else 0, len(ip.points) if ip else 0)
bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=3); src = bpy.context.object
nverts = len(src.data.vertices)
out = apply(src); s = out.nakan_mograph
e = eff(out, "PLAIN"); e.position = (0, 0, 1)
for mode in ("FULL", "BOX", "POINTS", "FULL"):
    s.display_mode = mode; runtime.mark_dirty(out); runtime.write_live(out)
    g = geo(out); print(mode, g)
    # g[3]: um vértice invisível por clone (Read Clones / Tracer leem por eles), em todos os modos
    if mode == "FULL" and (g[0] != nverts or g[2] or g[3] != nverts): bug(f"full {g}")
    if mode == "BOX" and (g[0] != 8 or g[2] or g[3] != nverts): bug(f"box {g}")
    if mode == "POINTS" and (g[0] or g[2] != nverts or g[3] != nverts): bug(f"points {g}")
s.display_mode = "POINTS"; s.display_percent = 50.0; runtime.write_live(out)
g = geo(out); print("points 50%", g)
if not (0.3 * nverts < g[2] < 0.7 * nverts): bug(f"pct {g}")
# clones normais continuam com instâncias em Points
src2 = grid_source(); out2 = generate(src2); out2.nakan_mograph.display_mode = "POINTS"
runtime.mark_dirty(out2); runtime.write_live(out2); g = geo(out2); print("grid points", g)
if g[3] != 36: bug(f"grid points {g}")
print("BUGS", len(BUGS))
