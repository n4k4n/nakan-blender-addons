import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
# falloff mede onde o clone está agora (depois dos effectors de cima): Plain 1 sobe, caixa do Plain 2 lá em cima
src = grid_source(6, 6); out = generate(src); s = out.nakan_mograph
e1 = eff(out, "PLAIN"); e1.position = (0, 0, 10)
e2 = eff(out, "PLAIN"); e2.position = (0, 0, 0); e2.scale = (0, 0, 0)
f = fall(out, "BOX"); f.empty.location = (0, 0, 10); f.empty.scale = (20, 20, 2)
bpy.context.view_layer.update()
print("new effectors follow:", e1.falloff_follow, e2.falloff_follow)
if not e2.falloff_follow: bug("new effector should follow")
runtime.mark_dirty(out); check(out, "follow"); S = runtime.rt(out).last_scl
print("follow on: max scale", float(np.abs(S).max()))
if np.abs(S).max() > 1e-6: bug("box on moved clones did not scale them to 0")
e2.falloff_follow = False; runtime.mark_dirty(out); check(out, "rest"); S = runtime.rt(out).last_scl
print("follow off: min scale", float(np.abs(S).min()))
if np.abs(S).min() < 0.99: bug("rest mode changed")
# effectors com memória e temporais também seguem
e2.falloff_follow = True
for k in ("DELAY", "SPRING"):
    e3 = eff(out, k); f3 = fall(out, "SPHERE"); f3.empty.location = (0, 0, 10); f3.empty.empty_display_size = 50
    runtime.mark_dirty(out); check(out, k)
    s.effectors.remove(len(s.effectors) - 1)
s.effector_index = 1; f4 = fall(out, "FREEZE"); runtime.mark_dirty(out); check(out, "freeze follow")
print("BUGS", len(BUGS))
