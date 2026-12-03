import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
# Follow Clones também no Push Apart, na Dinâmica e no Shader (imagem/cor)
from nakan_mograph_live.engine import effectors as E, falloff as F
# 1) Push Apart com falloff lá em cima, depois de um Plain que sobe e aumenta os clones (sobrepostos)
src = grid_source(5, 5); out = generate(src); s = out.nakan_mograph
pl = eff(out, "PLAIN"); pl.position = (0, 0, 10); pl.scale = (5, 5, 5)
pa = eff(out, "PUSH_APART"); pa.distance = 0.1
fs = fall(out, "SPHERE"); fs.empty.location = (0, 0, 10); fs.empty.empty_display_size = 5
bpy.context.view_layer.update()
res = {}
for follow in (True, False):
    pa.falloff_follow = follow; runtime.mark_dirty(out); runtime.write_live(out)
    r = runtime.rt(out); base = r.pipeline.clones.rest_pos + [0, 0, 10]
    res[follow] = float(np.abs(r.last_pos - base).max())
print("push moved with follow %.3f, without %.3f" % (res[True], res[False]))
if not (res[True] > 0.1 and res[False] < 1e-6): bug(f"push falloff follow {res}")
# 2) Dinâmica: falloff lá em cima solta (cai) só quem está lá
src2 = grid_source(4, 4, "Dyn"); out2 = generate(src2); s2 = out2.nakan_mograph
print("new object dynamics follow:", s2.dynamics.falloff_follow)
if not s2.dynamics.falloff_follow: bug("new object should have dynamics follow on")
pl2 = eff(out2, "PLAIN"); pl2.position = (0, 0, 10)
s2.dynamics.enabled = True; s2.dynamics.floor = False
with ov(out2): bpy.ops.nakan_mograph.falloff_add(shape="SPHERE", target="DYN")
fd = s2.dynamics.falloffs[-1]; fd.empty.location = (0, 0, 10); fd.empty.empty_display_size = 5
bpy.context.view_layer.update()
drop = {}
for follow in (True, False):
    s2.dynamics.falloff_follow = follow
    runtime.mark_dirty(out2, user_edit=False); r2 = runtime.rt(out2); r2.edit_t = 0.0
    for fr in range(1, 13): sc.frame_set(fr)
    drop[follow] = float((r2.pipeline.clones.rest_pos[:, 2] + 10 - r2.last_pos[:, 2]).max())
print("dynamics drop with follow %.3f, without %.3f" % (drop[True], drop[False]))
if not (drop[True] > 0.1): bug(f"dyn follow did not release {drop}")
# 3) Shader: a imagem é lida onde o clone está (Follow) ou onde começou
img = np.zeros((2, 2, 4), np.float32); img[:, 1, :] = 1.0          # metade direita branca
E.TEXTURES["t"] = img
n = 4; rest = np.array([[-0.5, 0, 0]] * n, float); moved = rest + [1.0, 0, 0]
for follow in (True, False):
    spec = E.EffectorSpec(kind="SHADER", tex_key="t", matrix_inv=tuple(np.eye(4).ravel()), position=(0, 0, 1),
                          follow=follow)
    p, q, sc_, w = E.apply(moved, np.tile([1., 0, 0, 0], (n, 1)), np.ones((n, 3)), rest, spec,
                           weight_points=moved if follow else rest)
    dz = float((p - moved)[:, 2].mean())
    print("shader follow", follow, "z push", round(dz, 3))
    if follow and dz < 0.5: bug("shader follow should read the white half")
    if not follow and dz > 0.5: bug("shader rest should read the black half")
    col = E.color_step(np.zeros((n, 3)), moved if follow else rest,
                       E.EffectorSpec(kind="SHADER", tex_key="t", matrix_inv=tuple(np.eye(4).ravel()), affect_color=True),
                       np.ones(n))
    print("  color", np.round(col[0], 2))
# 4) lista dos effectors: um antigo mostra o indicador
from nakan_mograph_live import effector_ops
class _L:
    def __getattr__(s_, n_):
        def f(*a, **k):
            if n_ == "prop" and len(a) > 1 and a[1] == "falloff_follow": SEEN.append(k.get("icon"))
            return _L()
        return f
SEEN = []
pa.falloff_follow = False
effector_ops.NMG_UL_effectors.draw_item(None, bpy.context, _L(), s, pa, 1, s, "effector_index", 0)
print("legacy indicator:", SEEN)
if SEEN != ["TRACKING_BACKWARDS"]: bug("legacy indicator missing")
print("BUGS", len(BUGS))
