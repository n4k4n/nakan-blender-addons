import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
src = grid_source(6, 6); out = generate(src)
def setgrid(nx, ny):
    gn = src.modifiers["GN"].node_group.nodes["Grid"]
    gn.inputs["Vertices X"].default_value = nx; gn.inputs["Vertices Y"].default_value = ny
    src.update_tag(); r = runtime.rt(out); r.source_dirty = True
# pilha com memória + paint + inheritance + trails
out2 = generate(grid_source(3, 3, "Small"))
bpy.context.view_layer.objects.active = out
e = eff(out, "PLAIN"); e.position = (0,0,1); f = fall(out, "PAINT")
ids = paint._clone_ids(out); paint.set_map(out, f.paint_key, ids, np.ones(len(ids)))
eff(out, "SPRING"); ei = eff(out, "INHERIT"); ei.target = out2; ei.strength = 0.5
eff(out, "PUSH_APART")
out.nakan_mograph.trail_frames = 4
for fr in (1,2,3): sc.frame_set(fr); check(out, f"base {fr}")
for nx, ny in ((3, 3), (8, 8), (1, 1), (6, 6)):
    setgrid(nx, ny)
    for fr in (4, 5, 20):
        sc.frame_set(fr); P = check(out, f"grid {nx}x{ny} f{fr}")
        if P is not None and len(P) != nx*ny: bug(f"count {len(P)} != {nx*ny}")
# 0 clones
setgrid(0, 0)
try: sc.frame_set(21); check(out, "zero clones")
except Exception as ex: bug("zero", ex)
setgrid(6, 6); sc.frame_set(1); check(out, "back 6x6")
# apagar coisas referenciadas
clear(out)
t = eff(out, "TARGET"); sp = eff(out, "SPLINE"); vo = eff(out, "VOLUME"); fsph = fall(out, "SPHERE")
ih = eff(out, "INHERIT"); ih.target = out2
check(out, "before deletes")
for ob_ in [t.target, sp.target, vo.target, fsph.empty, out2]:
    try:
        nm = ob_.name; bpy.data.objects.remove(ob_)
        check(out, f"after deleting {nm}")
    except Exception as ex: bug("delete ref", ex)
# auto-referência / ciclo
clear(out)
out3 = generate(grid_source(4, 4, "C3"))
a = eff(out, "INHERIT"); a.target = out
check(out, "inherit self")
a.target = out3; b = eff(out3, "INHERIT"); b.target = out
check(out, "cycle A"); check(out3, "cycle B")
clear(out); clear(out3)
# formula ruim / divisão por zero
fo = eff(out, "FORMULA"); fo.position = (0,0,1)
for txt in ("1/0", "sqrt(-1)", "log(0)", "x/y", "nonsense(", "__import__('os')", "", "1e308*1e308"):
    fo.formula = txt; check(out, f"formula '{txt}'")
clear(out)
# escala 0 + push apart, e todos no mesmo lugar
p = eff(out, "PLAIN"); p.scale = (0,0,0); eff(out, "PUSH_APART")
check(out, "scale0 push")
clear(out)
p = eff(out, "PLAIN"); p.position = (0,0,0); p.scale = (1,1,1)
s0 = eff(out, "SPLINE")
cu = bpy.data.curves.new("one", "CURVE"); spl = cu.splines.new("POLY"); oc = bpy.data.objects.new("one", cu); sc.collection.objects.link(oc)
s0.target = oc; check(out, "spline 1 point")
s0.target = bpy.data.objects["Small"] if "Small" in bpy.data.objects else src; check(out, "spline target mesh")
clear(out)
# softness 0 em todas as formas
pl = eff(out, "PLAIN"); pl.position = (0,0,1)
for shp in ("SPHERE","BOX","CYLINDER","CONE","LINEAR","RADIAL","TORUS","CAPSULE","NOISE"):
    ff = fall(out, shp); ff.softness = 0.0
    if shp == "TORUS": ff.ring = 0.001
    check(out, f"soft0 {shp}")
clear(out)
# dinâmica
try:
    out.nakan_mograph.dynamics.enabled = True
    for fr in (1,2,3,10): sc.frame_set(fr); check(out, f"dynamics {fr}")
    out.nakan_mograph.dynamics.enabled = False
except Exception as ex: bug("dynamics", ex)
# duplicar o MoGraph
try:
    for o in bpy.context.view_layer.objects: o.select_set(False)
    out.select_set(True); bpy.context.view_layer.objects.active = out
    eff(out, "PLAIN").position = (0,0,1)
    bpy.ops.object.duplicate()
    dup = bpy.context.view_layer.objects.active
    print("dup", dup.name, dup.data.name, out.data.name)
    check(dup, "dup live"); check(out, "orig after dup")
    dup.nakan_mograph.effectors[0].position = (0,0,5)
    Pd = check(dup, "dup edit"); Po = check(out, "orig after dup edit")
    if Pd is not None and Po is not None and np.allclose(Pd, Po): bug("dup and orig share result")
    if dup.data == out.data: bug("dup shares data mesh with original")
except Exception as ex: bug("duplicate", ex)
# renomear
try:
    out.name = "Renamed"; check(out, "renamed")
    g2 = eff(out, "GN")
    with ov(out): bpy.ops.nakan_mograph.gnfx_new()
    check(out, "gn after rename"); out.name = "Renamed2"; check(out, "gn after rename2")
except Exception as ex: bug("rename", ex)
# GN nodes com entradas vazias
try:
    t = bpy.data.node_groups.new("E", "GeometryNodeTree"); t.is_modifier = True
    t.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    t.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    go = t.nodes.new("NodeGroupOutput"); j = t.nodes.new("GeometryNodeJoinGeometry"); t.links.new(j.outputs[0], go.inputs[0])
    for fn_ in (gn_nodes.get_mospline, gn_nodes.get_effector, marker.get_reader, marker.get_info, marker.get_nearest, marker.get_tracer):
        n = t.nodes.new("GeometryNodeGroup"); n.node_tree = fn_()
        geo_out = [o for o in n.outputs if o.type == "GEOMETRY"]
        if geo_out: t.links.new(geo_out[0], j.inputs[0])
    fld = t.nodes.new("GeometryNodeGroup"); fld.node_tree = gn_nodes.get_field()
    eo = bpy.data.objects.new("EmptyTest", bpy.data.meshes.new("e")); sc.collection.objects.link(eo)
    eo.modifiers.new("x", "NODES").node_group = t
    dg = bpy.context.evaluated_depsgraph_get(); eo.evaluated_get(dg)
except Exception as ex: bug("gn empty inputs", ex)
print("bugs", len(BUGS))
