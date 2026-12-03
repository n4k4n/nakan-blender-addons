import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
from types import SimpleNamespace
from mathutils import Matrix
src = grid_source(6, 6); out = generate(src)
# --- pincel: simula pinceladas com uma câmera de cima
e = eff(out, "PLAIN"); e.position = (0, 0, 1); f = fall(out, "PAINT")
check(out, "paint init")
from mathutils import Matrix
import math
proj = Matrix(((0.2,0,0,0),(0,0.2,0,0),(0,0,-0.01,0),(0,0,0,1)))   # ortho de cima, mundo ±5 → ndc ±1
fake = SimpleNamespace(ob_name=out.name, effector=0, falloff=0, rv3d=SimpleNamespace(perspective_matrix=proj),
                       region=SimpleNamespace(width=1000, height=1000), mouse=(500, 500), radius=120.0, strength=1.0, subtract=False)
try:
    for _ in range(4): paint.NMG_OT_paint_weights._dab(fake, bpy.context)
    P = runtime.rt(out).last_pos; rest = runtime.rt(out).pipeline.clones.rest_pos
    up = int(((P - rest)[:, 2] > 0.5).sum()); print("painted center up", up)
    if up == 0 or up == len(P): bug(f"paint dab affected {up}")
    fake.subtract = True
    for _ in range(10): paint.NMG_OT_paint_weights._dab(fake, bpy.context)
    P = runtime.rt(out).last_pos; up2 = int(((P - rest)[:, 2] > 0.01).sum())
    if up2: bug(f"erase left {up2}")
except Exception as ex: bug("paint dab", ex)
clear(out)
# --- nomes estranhos de effector
for nm in ("Plain 1", "Plain 1", "çãó acento", "a/b:c", "", "x" * 80):
    ee = eff(out, "PLAIN"); ee.name = nm
check(out, "weird names")
me = out.data; print("attrs", [a.name for a in me.attributes if a.name.startswith("w_")])
clear(out)
# --- frames estranhos / fps
sc.frame_start = -10; sc.frame_end = 20
eff(out, "TIME").rotation = (0, 0, 1); eff(out, "SPRING"); n_ = eff(out, "NOISE"); n_.noise_speed = 1; n_.position = (0,0,1)
for fr in (-10, -9, -3, 0, 5, -10):
    sc.frame_set(fr); check(out, f"neg frame {fr}")
sc.render.fps = 60; sc.frame_set(3); check(out, "fps60")
sc.render.fps = 24; sc.frame_start = 1
clear(out)
# --- bake com quantidade variável + Display + trails + percent, e leitor
gn = src.modifiers["GN"].node_group.nodes["Grid"]
fc = gn.inputs["Vertices X"].driver_add("default_value"); fc.driver.expression = "max(2, frame)"
sc.frame_start, sc.frame_end = 1, 8
eff(out, "PLAIN").position = (0, 0, 0.5)
out.nakan_mograph.trail_frames = 3
try:
    for fr in range(1, 9): sc.frame_set(fr); runtime.rt(out).source_dirty = True; check(out, f"var count {fr}")
    with ov(out): out.nakan_mograph.bake_start = 1; out.nakan_mograph.bake_end = 8; bpy.ops.nakan_mograph.bake()
    s = out.nakan_mograph
    rd = marker.get_reader()
    t = bpy.data.node_groups.new("RD", "GeometryNodeTree"); t.is_modifier = True
    t.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    t.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    g = t.nodes.new("GeometryNodeGroup"); g.node_tree = rd; g.inputs[0].default_value = out
    go = t.nodes.new("NodeGroupOutput"); t.links.new(g.outputs["Points"], go.inputs[0])
    ro = bpy.data.objects.new("RO", bpy.data.meshes.new("rm")); sc.collection.objects.link(ro); ro.modifiers.new("R","NODES").node_group = t
    for mode in ("FULL", "BOX", "POINTS"):
        s.display_mode = mode; s.display_percent = 50
        for fr in (2, 5, 8):
            sc.frame_set(fr)
            dg = bpy.context.evaluated_depsgraph_get()
            gs = bpy.types.GeometrySet.from_evaluated_object(ro.evaluated_get(dg)); pc = gs.pointcloud
            n = len(pc.points) if pc else 0
            if n != max(2, fr) * 6: bug(f"bake var {mode} f{fr} reader {n} != {max(2,fr)*6}")
    s.display_mode = "FULL"; s.display_percent = 100
except Exception as ex: bug("bake var", ex)
fc.driver.expression = "6"; gn.inputs["Vertices X"].driver_remove("default_value")
# --- operadores de texto/fratura
try:
    bpy.ops.object.text_add(location=(0, 10, 0)); tx = bpy.context.object; tx.data.body = "AB C"
    sc.nakan_mograph.text_split = "LETTER" if any(i.identifier == "LETTER" for i in props.TEXT_SPLIT and [] or []) else sc.nakan_mograph.text_split
    sc.nakan_mograph.text_fracture = True
    to = generate(tx, "TEXT"); check(to, "text fractured")
    for it in bpy.types.NMG_OT_text_preset.bl_rna.properties["preset"].enum_items if hasattr(bpy.types, "NMG_OT_text_preset") else []:
        pass
except Exception as ex: bug("text fracture", ex)
try:
    pr = [p for p in dir(bpy.ops.nakan_mograph) if "preset" in p]
    op = getattr(bpy.ops.nakan_mograph, "text_preset")
    items = op.get_rna_type().properties["preset"].enum_items.keys() if "preset" in op.get_rna_type().properties else []
    for it in items:
        with ov(to): op(preset=it)
        for fr in (1, 15, 40): sc.frame_set(fr); check(to, f"preset {it} f{fr}")
except Exception as ex: bug("text presets", ex)
try:
    bpy.ops.mesh.primitive_monkey_add(location=(10, 10, 0)); mk = bpy.context.object
    scn = sc.nakan_mograph
    scn.max_pieces = 40
    for attr, val in (("cut_noise", 0.05), ("cluster_cells", 3), ("watertight", True)):
        if hasattr(scn, attr): setattr(scn, attr, val)
    fo = generate(mk, "FRACTURE"); check(fo, "fracture monkey watertight")
    s = fo.nakan_mograph
    for attr, val in (("seed", 3), ("max_pieces", 10), ("gap", 0.02)):
        fr_ = s.fracture
        if hasattr(fr_, attr): setattr(fr_, attr, val); runtime.rt(fo).fracture_dirty = True; check(fo, f"refracture {attr}")
except Exception as ex: bug("fracture ops", ex)
# --- desligar/religar o addon
try:
    A.unregister(); A.register(); check(out, "after re-register")
    import bpy as _b
    names = [h.__name__ for h in _b.app.handlers.frame_change_post]
    if len([n for n in names if n == "on_frame_change"]) > 1: bug(f"duplicate handlers {names}")
except Exception as ex: bug("re-register", ex)
print("bugs", len(BUGS))
