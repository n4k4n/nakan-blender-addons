import sys,os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from nakan_mograph_live import materials
import mathutils
# Effector > Material: onde o peso passa de 0.5 o clone troca de material; Color aparece no material
bpy.ops.mesh.primitive_cube_add(size=0.4); cube = bpy.context.object
base = bpy.data.materials.new("Base"); cube.data.materials.append(base)
red = bpy.data.materials.new("Red")
for o in bpy.data.objects: o.select_set(False)
bpy.context.view_layer.objects.active = cube; cube.select_set(True); bpy.ops.nakan_mograph.apply()
out = bpy.context.view_layer.objects.active; s = out.nakan_mograph
with ov(out): bpy.ops.nakan_mograph.add_generator(kind="CLONER")
s.clone_layout = "GRID"; s.grid_count = (6, 1, 1) if hasattr(s, "grid_count") else None
runtime.rt(out).source_dirty = True; runtime.mark_dirty(out); runtime.write_live(out)
n = len(runtime.rt(out).pipeline.clones); print("clones", n)
bpy.context.view_layer.objects.active = out
e = eff(out, "PLAIN"); e.position = (0, 0, 0)
fo = fall(out, "LINEAR"); fo.softness = 0.0
fo.empty.location = out.matrix_world @ mathutils.Vector((0, 0, 0)); fo.empty.rotation_euler = (0, 1.5708, 0)
def instances():
    dg = bpy.context.evaluated_depsgraph_get()
    res = []
    for inst in dg.object_instances:
        if inst.is_instance and inst.parent and inst.parent.original == out:
            o = inst.instance_object.original
            m = o.material_slots[0].material if o.material_slots else None
            res.append((tuple(round(v, 3) for v in inst.matrix_world.translation), m.name if m else None))
    return sorted(res)
before = instances(); print("before", {m for _, m in before}, len(before))
e.affect_material = True; e.material = red; e.material_blend = False
runtime.mark_dirty(out); runtime.write_live(out)
after = instances()
mats = [m for _, m in after]
print("after: Red", mats.count("Red"), "Base", mats.count("Base"), "of", len(after))
w = runtime.rt(out).last_weights[0]; print("weights", np.round(w[:8], 2))
exp_red = int((np.asarray(w) >= 0.5).sum())
if mats.count("Red") != exp_red or mats.count("Red") == 0: bug(f"expected {exp_red} red clones")
if len(after) != len(before): bug("clone count changed")
print("pos before", [p for p,_ in before][:3]); print("pos after", [p for p,_ in after][:3])
if [p for p, _ in after] != [p for p, _ in before]: bug("positions changed")
if cube.data.materials[0] is not base: bug("source material was changed")
# desligar: volta tudo para Base e as variantes saem
e.affect_material = False; runtime.mark_dirty(out); runtime.write_live(out)
mats = [m for _, m in instances()]
if mats.count("Red"): bug("red stays after turning Material off")
if [o for o in s.pieces_collection.objects if o.name.startswith(materials.VAR_PREFIX)]: bug("variants left")
# bake com material
e.affect_material = True; runtime.mark_dirty(out); runtime.write_live(out)
with ov(out): r_ = bpy.ops.nakan_mograph.bake()
for _ in range(400):
    if s.is_baked: break
    import time; time.sleep(0.01)
    try: bpy.app.timers  # noqa
    except Exception: pass
print("baked", s.is_baked)
# Smooth: mistura os dois materiais pelo peso (Mix Shader), clone com peso 0 fica no original
red.use_nodes = True
tex = red.node_tree.nodes.new("ShaderNodeTexNoise")
red.node_tree.links.new(tex.outputs["Color"], red.node_tree.nodes["Principled BSDF"].inputs["Base Color"])
base.use_nodes = True
e.material_blend = True; fo.softness = 1.0
runtime.mark_dirty(out); runtime.write_live(out)
w = np.asarray(runtime.rt(out).last_weights[0]); print("soft weights", np.round(w, 2))
got = [m for _, m in instances()]
mixed = [m for m in got if m and "~" in m]
print("materials", sorted(set(got)))
exp = int((w > 1e-4).sum())
if len(mixed) != exp: bug(f"expected {exp} blended clones, got {len(mixed)}")
if mixed:
    bm = bpy.data.materials[mixed[0]]; nt = bm.node_tree
    kinds = [n.bl_idname for n in nt.nodes]
    at = [n for n in nt.nodes if n.bl_idname == "ShaderNodeAttribute"]
    print("blend nodes", kinds)
    if "ShaderNodeMixShader" not in kinds: bug("no mix shader")
    if not at or at[0].attribute_name != runtime.rt(out).weight_names[0] or at[0].attribute_type != "INSTANCER": bug("weight attribute wrong")
    if "ShaderNodeTexNoise" not in kinds: bug("effector material nodes not copied")
    outn = [n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"]
    if len(outn) != 1 or not outn[0].inputs["Surface"].links or outn[0].inputs["Surface"].links[0].from_node.bl_idname != "ShaderNodeMixShader": bug("output not mixed")
    if any(n.label == "MoGraph Material" for n in base.node_tree.nodes): bug("original material changed")
    # mudar o material do effector refaz a mistura
    red.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.123
    runtime.mark_dirty(out); runtime.write_live(out)
    bm2 = [m for _, m in instances() if m and "~" in m][0]
    pr = [n for n in bpy.data.materials[bm2].node_tree.nodes if n.bl_idname == "ShaderNodeBsdfPrincipled"]
    if not any(abs(n.inputs["Roughness"].default_value - 0.123) < 1e-4 for n in pr): bug("blend not refreshed after editing the effector material")
# a fonte é relida (tira as variantes da collection): as variantes voltam
runtime.rt(out).source_dirty = True; runtime.mark_dirty(out); runtime.write_live(out)
if not [m for _, m in instances() if m and "~" in m]: bug("variants lost after the source was read again")
# Smooth desligado: troca seca na metade
e.material_blend = False; runtime.mark_dirty(out); runtime.write_live(out)
got = [m for _, m in instances()]
if got.count("Red") != int((w >= 0.5).sum()): bug("switch mode count")
print("BUGS", len(BUGS))
