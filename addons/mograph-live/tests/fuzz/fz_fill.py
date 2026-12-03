import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
# Cloner > Object: preencher o volume de um objeto
import time
from nakan_mograph_live import source as SRC
def apply(ob):
    for o in bpy.context.view_layer.objects: o.select_set(False)
    bpy.context.view_layer.objects.active = ob; ob.select_set(True)
    bpy.ops.nakan_mograph.apply(); return bpy.context.view_layer.objects.active
def ninst(o):
    dg = bpy.context.evaluated_depsgraph_get(); gs = bpy.types.GeometrySet.from_evaluated_object(o.evaluated_get(dg))
    ip = gs.instances_pointcloud(); return len(ip.points) if ip else 0
bpy.ops.mesh.primitive_uv_sphere_add(radius=0.1, location=(20, 0, 0)); ball = bpy.context.object
out = apply(ball); s = out.nakan_mograph
with ov(out): bpy.ops.nakan_mograph.add_generator(kind="CLONER")
print("spacing default", tuple(round(v, 3) for v in s.fill_spacing))
bpy.ops.mesh.primitive_monkey_add(size=2, location=(0, 0, 0)); monkey = bpy.context.object
s.clone_layout = "VOLUME"; s.fill_object = monkey
runtime.rt(out).source_dirty = True
t = time.time(); runtime.write_live(out); dt = time.time() - t
n = len(runtime.rt(out).pipeline.clones); print("monkey fill", n, "clones", f"{dt:.2f}s", "instances", ninst(out))
if n < 200: bug(f"monkey fill too few {n}")
# todos os clones dentro da caixa do macaco (no mundo)
P = runtime.rt(out).last_pos; M = np.array(out.matrix_world); Pw = P @ M[:3, :3].T + M[:3, 3]
bb = np.array([monkey.matrix_world @ __import__("mathutils").Vector(c) for c in monkey.bound_box])
if (Pw < bb.min(0) - 1e-4).any() or (Pw > bb.max(0) + 1e-4).any(): bug("fill outside bbox")
# mexer no Fill Object atualiza
monkey.location.x = 5; bpy.context.view_layer.update(); runtime.on_depsgraph_update(sc, bpy.context.evaluated_depsgraph_get())
runtime.rt(out).source_dirty = True; runtime.write_live(out)
P2 = runtime.rt(out).last_pos; print("moved: dx", round(float((P2.mean(0) - P.mean(0))[0]), 3))
if abs((P2.mean(0) - P.mean(0))[0] - 5) > 0.2: bug("fill did not follow")
# rotação do fill: clones seguem os eixos
monkey.rotation_euler.z = 0.5; runtime.rt(out).source_dirty = True; runtime.write_live(out)
q = runtime.rt(out).last_rot[0]; print("rot", np.round(q, 3))
# Rotation e Scale por clone (não mexem nas posições)
P0 = runtime.rt(out).last_pos.copy(); n0 = len(P0); s.fill_rotation = (0.0, 0.0, 0.7)
runtime.rt(out).source_dirty = True; runtime.write_live(out)
if not np.allclose(runtime.rt(out).last_pos, P0): bug("rotation moved clones")
s.fill_scale = (0.5, 0.5, 0.5); runtime.rt(out).source_dirty = True; runtime.write_live(out)
r = runtime.rt(out); n1 = len(r.last_pos); print("rot/scale", np.round(r.last_rot[0], 3), np.round(r.last_scl[0], 3), "clones", n0, "->", n1)
if not np.allclose(r.last_scl[0], [0.5, 0.5, 0.5], atol=1e-4): bug(f"scale {r.last_scl[0]}")
if not (6 * n0 < n1 < 10 * n0): bug(f"scale 0.5 should give ~8x clones: {n0} -> {n1}")
import mathutils
qe = (mathutils.Euler((0, 0, 0.5)).to_quaternion() @ mathutils.Euler((0, 0, 0.7)).to_quaternion())
if not (np.allclose(r.last_rot[0], list(qe), atol=1e-4) or np.allclose(r.last_rot[0], [-v for v in qe], atol=1e-4)): bug(f"rot {r.last_rot[0]} vs {list(qe)}")
s.fill_scale = (0.0, 0.0, 0.0); runtime.rt(out).source_dirty = True; import time as _t; t = _t.time(); runtime.write_live(out)
print("scale 0 ->", len(runtime.rt(out).last_pos), f"{_t.time()-t:.2f}s")
s.fill_scale = (0.5, 0.5, 0.5)
s.fill_rotation = (0.0, 0.0, 0.0); s.fill_scale = (1.0, 1.0, 1.0)
# stagger, shell
s.fill_stagger = True; runtime.rt(out).source_dirty = True; runtime.write_live(out); n2 = len(runtime.rt(out).pipeline.clones)
s.fill_shell = 0.25; runtime.rt(out).source_dirty = True; runtime.write_live(out); n3 = len(runtime.rt(out).pipeline.clones)
print("stagger", n2, "shell", n3)
if not (0 < n3 < n2): bug(f"shell {n3} vs {n2}")
s.fill_shell = 0.0
# malha aberta, em partes: plano + 2 cubos sobrepostos sem tampa
bpy.ops.mesh.primitive_cube_add(size=2, location=(0, 30, 0)); c1 = bpy.context.object
bpy.ops.mesh.primitive_cube_add(size=2, location=(1, 30, 0)); c2 = bpy.context.object
for c in (c1, c2):
    me = c.data; import bmesh; bm = bmesh.new(); bm.from_mesh(me)
    top = [f for f in bm.faces if f.normal.z > 0.9]; bmesh.ops.delete(bm, geom=top, context="FACES_ONLY"); bm.to_mesh(me); bm.free()
c1.select_set(True); c2.select_set(True); bpy.context.view_layer.objects.active = c1; bpy.ops.object.join()
s.fill_object = c1; s.fill_spacing = (0.2, 0.2, 0.2); s.fill_stagger = False; runtime.rt(out).source_dirty = True; runtime.write_live(out)
n = len(runtime.rt(out).pipeline.clones); exp = 3 * 2 * 2 / 0.008
print("open multi-part", n, "expected ~", int(exp))
if not (0.75 * exp < n < 1.2 * exp): bug(f"open multipart {n}")
# vazio/None/ele mesmo
s.fill_object = None; runtime.rt(out).source_dirty = True; runtime.write_live(out); print("none", len(runtime.rt(out).pipeline.clones))
# effectors em cima do fill
s.fill_object = monkey; e = eff(out, "RANDOM"); f = fall(out, "SPHERE"); runtime.rt(out).source_dirty = True
check(out, "fill+random")
# spacing minúsculo não explode
s.fill_spacing = (0.0, 0.0, 0.0); runtime.rt(out).source_dirty = True; t = time.time(); runtime.write_live(out)
print("tiny spacing", len(runtime.rt(out).pipeline.clones), f"{time.time()-t:.2f}s")
# bake
s.fill_spacing = (0.3,) * 3; runtime.rt(out).source_dirty = True; runtime.write_live(out)
sc.frame_start = 1; sc.frame_end = 3; s.bake_start = 1; s.bake_end = 3
with ov(out): r = bpy.ops.nakan_mograph.bake()
print("bake", r, ninst(out))
print("BUGS", len(BUGS))
