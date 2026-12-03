import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
def settle():
    bpy.context.view_layer.update()
    for _ in range(5):
        if runtime._process() is None: break
def P(o): return runtime.rt(o).last_pos.copy()
src = grid_source(5, 5); out = generate(src)
e = eff(out, "PLAIN"); e.position = (0, 0, 1); f = fall(out, "SPHERE"); em = f.empty
em.location = (-2.5, -2.5, 0); em.empty_display_size = 1.0; settle(); check(out, "init")
p0 = P(out)
# 1) mover o Empty → atualiza sozinho
em.location = (2.5, 2.5, 0); settle(); p1 = P(out)
if np.allclose(p0, p1): bug("moving falloff Empty didn't update")
# 2) mover o próprio MoGraph (Empty fica): o resultado relativo deve mudar
p1 = P(out); out.location = (3, 3, 0); settle(); p2 = P(out)
if np.allclose(p1, p2): bug("moving the MoGraph object didn't update falloff result")
out.location = (0, 0, 0); settle()
# 3) editar a fonte (GN)
src.modifiers["GN"].node_group.nodes["Grid"].inputs["Size X"].default_value = 8; settle()
if np.allclose(runtime.rt(out).pipeline.clones.rest_pos[:, 0].max(), 2.5): bug("editing source GN didn't update")
# 4) keyframe no Empty → depende do tempo
em.location = (-5, 0, 0); em.keyframe_insert("location", frame=1); em.location = (5, 0, 0); em.keyframe_insert("location", frame=20)
settle()
sc.frame_set(1); runtime.on_frame_change(sc); a = P(out)
sc.frame_set(10); runtime.on_frame_change(sc); b = P(out)
if np.allclose(a, b): bug("animated Empty: frame change didn't update")
# 5) Strength animado
e.strength = 0; e.keyframe_insert("strength", frame=1); e.strength = 1; e.keyframe_insert("strength", frame=20)
em.animation_data_clear(); em.location = (0, 0, 0); em.empty_display_size = 20; settle()
sc.frame_set(1); runtime.on_frame_change(sc); a = P(out)
sc.frame_set(15); runtime.on_frame_change(sc); b = P(out)
if np.allclose(a, b): bug("animated Strength: frame change didn't update")
# 6) Inheritance de outro MoGraph animado: sem atraso de 1 frame
srcB = grid_source(5, 5, "B"); outB = generate(srcB)
pb = eff(outB, "PLAIN"); pb.position = (0, 0, 0)
pb.keyframe_insert("position", frame=1); pb.position = (0, 0, 10); pb.keyframe_insert("position", frame=11)
fcs = outB.animation_data.action.fcurves if hasattr(outB.animation_data.action, "fcurves") else []
ih = eff(out, "INHERIT"); ih.target = outB; ih.strength = 1
e.strength = 0; out.animation_data_clear(); e.strength = 0
settle()
for fr in (1, 2, 3, 6):
    sc.frame_set(fr); runtime.on_frame_change(sc)
    za = float(P(out)[:, 2].mean()); zb = float(P(outB)[:, 2].mean())
    if abs(za - zb) > 1e-3: bug(f"inherit lag at frame {fr}: A {za:.3f} vs B {zb:.3f} (order {[o.name for o in runtime._outputs()]})")
print("bugs", len(BUGS))
