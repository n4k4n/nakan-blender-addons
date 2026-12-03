import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
# Push Apart + Plain com cascata (clones voando por dentro dos que já pousaram): o empurrão do warm start
# não pode acumular. No fim (todos pousados), o resultado tem que ficar perto do cálculo do zero.
def apply(ob):
    for o in bpy.context.view_layer.objects: o.select_set(False)
    bpy.context.view_layer.objects.active = ob; ob.select_set(True)
    bpy.ops.nakan_mograph.apply(); return bpy.context.view_layer.objects.active
bpy.ops.mesh.primitive_cube_add(size=2, location=(30, 0, 0)); cube = bpy.context.object
out = apply(cube); s = out.nakan_mograph
with ov(out): bpy.ops.nakan_mograph.add_generator(kind="CLONER")
bpy.ops.mesh.primitive_monkey_add(size=10); mk = bpy.context.object
s.clone_layout = "VOLUME"; s.fill_object = mk; s.fill_spacing = (2, 2, 2)
runtime.rt(out).source_dirty = True; runtime.write_live(out)
e = eff(out, "PLAIN"); e.position = (0, 0, 12.63)
f = fall(out, "CASCADE"); f.cascade_mode = "OFFSET"; f.cascade_order = "RANDOM"; f.invert = True
f.cascade_offset = 0.0; f.keyframe_insert("cascade_offset", frame=1); f.cascade_offset = 1.0; f.keyframe_insert("cascade_offset", frame=40)
p = eff(out, "PUSH_APART"); p.distance = 0.053; p.collision = "HULL"; p.iterations = 300; p.stabilize = 0.5
print("clones", len(runtime.rt(out).pipeline.clones))
prevoff = None; jumps = []
for fr in range(1, 61):
    sc.frame_set(fr)
    rr = runtime.rt(out); off = rr.last_pos - rr.pipeline.clones.rest_pos
    if prevoff is not None and fr > 41:
        jumps.append(float(np.linalg.norm(off - prevoff, axis=1).max()))
    prevoff = off.copy()
print("frame-to-frame change after landing (max)", max(jumps))
if max(jumps) > 0.1: bug(f"pops after landing {max(jumps):.3f}")
r = runtime.rt(out); rest = r.pipeline.clones.rest_pos
played = np.linalg.norm(r.last_pos - rest, axis=1)
r.pipeline._prev.clear(); r.pipeline.invalidate(); runtime.mark_dirty(out); runtime.write_live(out)
fresh = np.linalg.norm(r.last_pos - rest, axis=1)
print("after playing: max offset %.3f mean %.3f | fresh: max %.3f mean %.3f" % (played.max(), played.mean(), fresh.max(), fresh.mean()))
if played.max() > max(3 * fresh.max(), 0.5): bug(f"push warm start accumulated: {played.max():.2f} vs fresh {fresh.max():.2f}")
# parado num frame: tocar o mesmo frame de novo não deve mexer
sc.frame_set(60); a = r.last_pos.copy(); sc.frame_set(59); sc.frame_set(60); b = r.last_pos.copy()
print("jitter at rest", float(np.abs(a - b).max()))
if np.abs(a - b).max() > 0.05: bug("jitter at rest")

# tocar vs pular: o mesmo frame tem que dar o mesmo resultado
r.edit_t = 0.0                     # sem edição recente (a edição acima ainda contaria por 0,3 s)
for fr in range(1, 46): sc.frame_set(fr)
played = r.last_pos.copy()
sc.frame_set(3); sc.frame_set(45); jumped = r.last_pos.copy()
print("played vs jumped (cascade) %.6f" % np.abs(played - jumped).max())
if np.abs(played - jumped).max() > 1e-4: bug("frame depends on how you got there")
# Noise animado + Push Apart (o caso do teste rápido)
n3 = eff(out, "NOISE"); n3.position = (1.5, 1.5, 1.5); n3.noise_w = 0; n3.keyframe_insert("noise_w", frame=1); n3.noise_w = 6; n3.keyframe_insert("noise_w", frame=60)
s.effectors.move(len(s.effectors) - 1, 0)
runtime.mark_dirty(out, user_edit=False); r.edit_t = 0.0
for fr in range(1, 41): sc.frame_set(fr)
played = r.last_pos.copy()
sc.frame_set(5); sc.frame_set(40); jumped = r.last_pos.copy()
r.pipeline.reset_history(); r.pipeline._prev.clear(); runtime.mark_dirty(out, user_edit=False); r.edit_t = 0.0
sc.frame_set(40); jumped2 = r.last_pos.copy()
print("noise: played vs jumped %.6f | vs cold jump %.6f | preroll %s" % (np.abs(played - jumped).max(), np.abs(played - jumped2).max(), r.stats.get("preroll")))
if np.abs(played - jumped).max() > 1e-4 or np.abs(played - jumped2).max() > 1e-4: bug("noise+push not deterministic")
# Stabilize 0: sem memória, também determinístico
for e in s.effectors:
    if e.kind == "PUSH_APART": e.stabilize = 0.0
r.edit_t = 0.0
for fr in range(1, 31): sc.frame_set(fr)
a = r.last_pos.copy(); sc.frame_set(2); sc.frame_set(30); b = r.last_pos.copy()
print("stabilize 0: played vs jumped %.6f" % np.abs(a - b).max())
if np.abs(a - b).max() > 1e-4: bug("stabilize 0 not deterministic")
print("BUGS", len(BUGS))
