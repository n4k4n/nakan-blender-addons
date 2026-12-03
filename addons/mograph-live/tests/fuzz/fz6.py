import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
def settle():
    bpy.context.view_layer.update()
    for _ in range(5):
        if runtime._process() is None: break
src = grid_source(4, 4); out = generate(src)
s = out.nakan_mograph
# GN effector: helper some quando remove
g = eff(out, "GN")
with ov(out): bpy.ops.nakan_mograph.gnfx_new()
check(out, "gnfx")
helpers = [o.name for o in bpy.data.objects if o.name.startswith("NMG_GNFX")]
with ov(out): s.effector_index = 0; bpy.ops.nakan_mograph.effector_remove()
check(out, "gnfx removed")
left = [o.name for o in bpy.data.objects if o.name.startswith("NMG_GNFX")]
if left: bug(f"GN helper left after removing effector: {left}")
# Empty compartilhado não pode ser apagado
e1 = eff(out, "PLAIN"); f1 = fall(out, "SPHERE"); em = f1.empty
e2 = eff(out, "RANDOM"); f2 = e2.falloffs.add(); f2.shape = "SPHERE"; f2.empty = em
with ov(out): s.effector_index = 0; bpy.ops.nakan_mograph.falloff_remove(target="EFFECTOR", index=0)
if em.name not in bpy.data.objects: bug("shared Empty deleted with falloff")
check(out, "shared empty")
# bake/clear: meshes órfãs
nme = len(bpy.data.meshes)
for k in range(3):
    with ov(out): s.bake_start = 1; s.bake_end = 5; bpy.ops.nakan_mograph.bake()
    with ov(out): bpy.ops.nakan_mograph.clear_bake()
bake_meshes = [m.name for m in bpy.data.meshes if "bake" in m.name]
print("bake meshes after 3 bake/clear:", bake_meshes, "meshes", nme, "->", len(bpy.data.meshes))
if len(bake_meshes) > 1: bug(f"bake meshes pile up: {bake_meshes}")
# bake de novo sem limpar (rebake)
for k in range(3):
    with ov(out): bpy.ops.nakan_mograph.bake()
bake_meshes = [m.name for m in bpy.data.meshes if "bake" in m.name]
if len(bake_meshes) > 1: bug(f"rebake piles meshes: {bake_meshes}")
with ov(out): bpy.ops.nakan_mograph.clear_bake()
# regenerar (Generate de novo na mesma fonte) cria outro objeto? e o antigo?
n_before = len([o for o in bpy.data.objects if o.nakan_mograph.is_output])
for o in bpy.context.view_layer.objects: o.select_set(False)
src.hide_set(False); src.hide_viewport = False
try:
    out_b = generate(src); check(out_b, "regenerate same source")
except Exception as ex: bug("regenerate", ex)
# texto: mudar o corpo atualiza
bpy.ops.object.text_add(location=(0, 8, 0)); tx = bpy.context.object; tx.data.body = "AB"
to = generate(tx, "TEXT"); n1 = len(runtime.rt(to).pipeline.clones)
tx.data.body = "ABCD"; settle()
n2 = len(runtime.rt(to).pipeline.clones)
if n2 <= n1: bug(f"text edit didn't update clones {n1} -> {n2}")
# deletar o MoGraph: nada quebra
try:
    nm = out.name; bpy.data.objects.remove(out); settle(); sc.frame_set(3); runtime.on_frame_change(sc)
except Exception as ex: bug("delete mograph", ex)
# Realize
try:
    with ov(to): r = bpy.ops.nakan_mograph.realize()
    print("realize", r, len(bpy.data.objects))
except Exception as ex: bug("realize", ex)
print("bugs", len(BUGS))
