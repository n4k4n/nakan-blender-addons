"""Effectors (pilha em ordem, cada um com Strength e falloffs).

PLAIN   desloca (global), gira (local) e escala por um valor fixo
RANDOM  idem, com valor aleatório por clone (Seed)
NOISE   idem, com ruído 3D na posição de repouso (Scale, Speed → animado)
STEP    idem, crescendo com o índice do clone (0 → 1)
TARGET  aponta o eixo escolhido para um alvo e/ou puxa para ele
DELAY   (com estado) persegue o resultado acima dele com atraso
SPRING  (com estado) persegue com mola amortecida (overshoot e balanço)
SHADER  idem, com o brilho de uma imagem projetada pelo Empty (plano XY)
FORMULA idem, com o valor de uma fórmula por clone (id, count, t, x, y, z…)
TIME    idem, multiplicado pelo tempo em segundos (rotação por segundo etc.)
INHERIT herda posição/rotação/escala de outra fonte por índice (outro objeto MoGraph
        ou vértices de uma malha → os clones formam a forma), misturado pelo peso
SPLINE  leva os clones para uma curva (pela ordem ou para o ponto mais perto); Offset desliza
SOUND   o volume de um áudio (ou uma faixa de frequência por clone) multiplica Position/Rotation/Scale
GROUP   (no Pipeline) Strength e falloff que multiplicam os N effectors logo abaixo
REEFFECTOR (no Pipeline) onde o falloff dele está, desfaz os effectors acima (todos ou os N últimos)
PUSH_APART  separa os clones pela forma real (resolvido no Pipeline, não aqui)
Escala: multiplicador (1 = nada). Rotação: Euler XYZ em radianos.
"""
from dataclasses import dataclass, field
import numpy as np

from .quat import euler_xyz_to_quat, quat_mul, quat_to_matrix, matrix_to_quat
from .noise import noise3
from .falloff import FalloffSpec, combine, sample_texture, sample_texture_rgb, TEXTURES
from . import formula as _formula

INHERIT_DATA = {}    # chave → (pos (M,3), rot (M,4) ou None, scale (M,3) ou None), lado do Blender preenche
SPLINE_DATA = {}     # chave → curves.Polyline (espaço da saída)
SOUND_DATA = {}      # chave → valores 0–1 do frame (1 = volume; >1 = faixas de frequência)
CALLBACKS = {}       # GN: chave → função(pos, rot, scl, col, w, rest, attrs, ids) → (pos, rot, scl, col|None) ou None


@dataclass(frozen=True)
class EffectorSpec:
    noise_w: float = 0.0            # NOISE: 4ª dimensão (W): o desenho do ruído muda sem deslizar
    follow: bool = False            # falloff medido onde o clone está agora (depois dos de cima), como no C4D
    inherit_match: str = "INDEX"    # INHERIT: INDEX (i ↔ i) | NEAREST (mesmo lugar relativo, um por lugar)
    kind: str = "PLAIN"
    strength: float = 1.0
    position: tuple = (0.0, 0.0, 0.0)
    rotation: tuple = (0.0, 0.0, 0.0)
    scale: tuple = (1.0, 1.0, 1.0)
    uniform_scale: bool = True
    seed: int = 0
    noise_scale: float = 1.0
    time: float = 0.0
    target: tuple = None            # posição do alvo (espaço da saída)
    target_axis: str = "Z"
    attract: float = 0.0
    delay: float = 0.5              # DELAY: 0 = sem atraso · 1 = parado
    stiffness: float = 0.2          # SPRING: rigidez
    damping: float = 0.2            # SPRING: amortecimento (1 = sem balanço)
    affect_pos: bool = True
    affect_rot: bool = True
    affect_scale: bool = True
    push: object = None             # PUSH_APART: PushParams
    affect_color: bool = False      # Cor: mistura a cor do clone pelo peso do effector
    color: tuple = (1.0, 0.3, 0.1)
    formula: str = ""               # FORMULA
    tex_key: object = None          # SHADER: chave em TEXTURES
    matrix_inv: tuple = tuple(np.eye(4).ravel())   # SHADER: mundo(saída) → plano do Empty
    spline_mode: str = "STEP"       # SPLINE: STEP (pela ordem) | NEAREST (ponto mais perto)
    spline_start: float = 0.0
    spline_end: float = 1.0
    spline_offset: float = 0.0
    spline_align: bool = True       # SPLINE: o eixo escolhido segue a tangente
    group_size: int = 2             # GROUP: quantos effectors abaixo ele controla
    falloffs: tuple = ()


def _slerp(q0, q1, t):
    d = np.einsum("ij,ij->i", q0, q1)
    q1 = np.where(d[:, None] < 0, -q1, q1)
    d = np.abs(d)
    t = t[:, None]
    lin = d > 0.9995
    th = np.arccos(np.clip(d, -1, 1))[:, None]
    s = np.sin(th)
    a = np.where(lin[:, None], 1 - t, np.sin((1 - t) * th) / np.where(s == 0, 1, s))
    b = np.where(lin[:, None], t, np.sin(t * th) / np.where(s == 0, 1, s))
    q = a * q0 + b * q1
    return q / np.linalg.norm(q, axis=1, keepdims=True)


def _look_quat(d, axis):
    """Quaternions que levam o eixo local (X/Y/Z, ±) até a direção d."""
    a = {"X": [1, 0, 0], "Y": [0, 1, 0], "Z": [0, 0, 1], "-X": [-1, 0, 0], "-Y": [0, -1, 0], "-Z": [0, 0, -1]}[axis]
    a = np.array(a, float)
    d = d / np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-12)
    c = np.cross(np.broadcast_to(a, d.shape), d)
    w = 1.0 + d @ a
    q = np.concatenate([w[:, None], c], axis=1)
    bad = w < 1e-8
    if bad.any():
        perp = np.cross(a, [1.0, 0, 0] if abs(a[0]) < 0.9 else [0, 1.0, 0])
        q[bad] = np.concatenate([[0.0], perp / np.linalg.norm(perp)])
    return q / np.linalg.norm(q, axis=1, keepdims=True)


_rand_cache = {}


_rand_vals = {}


def _random9(seed, n, salt=31):
    """Valores aleatórios por clone (fixos por seed): guardados, não sorteados a cada frame."""
    key = (int(seed), n, salt)
    r = _rand_cache.get(key)
    if r is None:
        if len(_rand_cache) > 16:
            _rand_cache.clear()
        r = _rand_cache[key] = np.random.default_rng([int(seed) & 0xFFFFFFFF, salt]).random((n, 9)) * 2 - 1
    return r


def _apply_values(pos, rot, scl, w, vals_p, vals_r, vals_s, uniform):
    from . import fast
    res = fast.apply_values(pos, rot, scl, w, vals_p, vals_r, vals_s, uniform)
    if res is not None:
        return res
    pos = pos + vals_p * w[:, None]
    e = vals_r * w[:, None]
    if np.any(e):
        rot = quat_mul(rot, euler_xyz_to_quat(e))
    if uniform:
        f = 1.0 + (vals_s[:, :1] - 1.0) * w[:, None]
        scl = scl * f
    else:
        scl = scl * (1.0 + (vals_s - 1.0) * w[:, None])
    return pos, rot, scl


def _scalar_apply(pos, rot, scl, w, t, P, R, S, uniform):
    """Valor escalar por clone (t) vezes Position/Rotation/Scale."""
    vs = 1.0 + t[:, None] * (S - 1.0)
    return _apply_values(pos, rot, scl, w, t[:, None] * P, t[:, None] * R, vs, uniform)


def apply(pos, rot, scl, rest_pos, e: EffectorSpec, weight_points=None, ctx=None, w=None):
    """Aplica um effector. Retorna (pos, rot, scl, peso por clone).

    w: peso do field já calculado (camadas com memória); senão calcula aqui."""
    n = len(pos)
    wp = pos if weight_points is None else weight_points
    w = (combine(wp, list(e.falloffs), ctx) if w is None else w) * e.strength
    P = np.asarray(e.position, float); R = np.asarray(e.rotation, float); S = np.asarray(e.scale, float)
    if e.kind == "PLAIN":
        pos, rot, scl = _apply_values(pos, rot, scl, w, P[None], R[None], S[None], e.uniform_scale)
    elif e.kind == "RANDOM":
        # os valores por clone só mudam com seed/Position/Rotation/Scale: guardados entre frames
        key = (int(e.seed), n, tuple(P), tuple(R), tuple(S), bool(e.uniform_scale))
        vals = _rand_vals.get(key)
        if vals is None:
            r = _random9(e.seed, n)
            vs = 1.0 + r[:, 6:9] * (S - 1.0)
            if e.uniform_scale:
                vs = np.repeat(vs[:, :1], 3, 1)
            vals = (np.ascontiguousarray(r[:, 0:3] * P), np.ascontiguousarray(r[:, 3:6] * R),
                    np.ascontiguousarray(vs))
            if len(_rand_vals) > 8:
                _rand_vals.clear()
            _rand_vals[key] = vals
        pos, rot, scl = _apply_values(pos, rot, scl, w, vals[0], vals[1], vals[2], e.uniform_scale)
    elif e.kind == "NOISE":
        from .noise import noise4_multi
        ch = noise4_multi(rest_pos, e.noise_scale, [e.seed + k for k in range(7)], float(e.noise_w))
        ch *= 1.6
        np.clip(ch, -1.0, 1.0, out=ch)
        vs = 1.0 + ch[:, 6:7] * (S - 1.0)
        pos, rot, scl = _apply_values(pos, rot, scl, w, ch[:, 0:3] * P, ch[:, 3:6] * R, vs, True)
    elif e.kind == "STEP":
        t = np.linspace(0.0, 1.0, n) if n > 1 else np.zeros(n)
        vs = 1.0 + t[:, None] * (S - 1.0)
        pos, rot, scl = _apply_values(pos, rot, scl, w, t[:, None] * P, t[:, None] * R, vs, e.uniform_scale)
    elif e.kind == "FORMULA":
        c = dict(ctx or {}); c["seed"] = e.seed
        t = _formula.evaluate(e.formula, n, c, rest_pos)
        pos, rot, scl = _scalar_apply(pos, rot, scl, w, t, P, R, S, e.uniform_scale)
    elif e.kind == "TIME":
        t = np.full(n, float((ctx or {}).get("time", 0.0)))
        pos, rot, scl = _scalar_apply(pos, rot, scl, w, t, P, R, S, e.uniform_scale)
    elif e.kind == "SHADER":
        img = TEXTURES.get(e.tex_key)
        if img is not None:
            Mi = np.asarray(e.matrix_inv, dtype=np.float64).reshape(4, 4)
            src = wp if getattr(e, "follow", False) else rest_pos    # Follow Clones: a imagem onde o clone está
            q = src @ Mi[:3, :3].T + Mi[:3, 3]
            t = sample_texture(img, q[:, 0] * 0.5 + 0.5, q[:, 1] * 0.5 + 0.5)
            pos, rot, scl = _scalar_apply(pos, rot, scl, w, t, P, R, S, e.uniform_scale)
    elif e.kind == "INHERIT":
        data = INHERIT_DATA.get(e.tex_key)
        if data is not None and len(data[0]):
            tp, tr, ts = data
            m = len(tp)
            if getattr(e, "inherit_match", "INDEX") == "NEAREST":
                from .match import match_relative
                k = match_relative(rest_pos, tp)
            else:
                k = np.arange(n) % m
            ww = np.clip(w, 0.0, 1.0)
            if e.affect_pos:
                pos = pos + (tp[k] - pos) * ww[:, None]
            if e.affect_rot and tr is not None:
                rot = _slerp(rot, tr[k], ww)
            if e.affect_scale and ts is not None:
                scl = scl + (ts[k] - scl) * ww[:, None]
    elif e.kind == "SPLINE":
        pl = SPLINE_DATA.get(e.tex_key)
        if pl is not None and len(pl) > 1:
            if e.spline_mode == "NEAREST":
                u, _d = pl.nearest(rest_pos)
                t = u + e.spline_offset
            else:
                if pl.closed:
                    u = np.arange(n) / max(n, 1)
                else:
                    u = np.linspace(0.0, 1.0, n) if n > 1 else np.zeros(n)
                t = e.spline_start + u * (e.spline_end - e.spline_start) + e.spline_offset
            so = (ctx or {}).get("attrs", {}).get("spline_offset")
            if so is not None and len(so) == n and np.asarray(so).ndim == 1:
                t = t + np.asarray(so, dtype=np.float64)          # deslocamento por clone vindo do GN
            ww = np.clip(w, 0.0, 1.0)
            if e.affect_pos:
                pos = pos + (pl.point(t) - pos) * ww[:, None]
            if e.spline_align and e.affect_rot:
                rot = _slerp(rot, _look_quat(pl.tangent(t), e.target_axis), ww)
    elif e.kind == "SOUND":
        v = SOUND_DATA.get(e.tex_key)
        if v is None or not len(v):
            w = np.zeros(n)
        else:
            v = np.asarray(v, dtype=np.float64)
            if len(v) == 1:
                lvl = np.full(n, float(v[0]))
            else:
                u = np.linspace(0.0, 1.0, n) if n > 1 else np.zeros(n)
                lvl = np.interp(u, np.linspace(0.0, 1.0, len(v)), v)
            w = w * lvl
            pos, rot, scl = _apply_values(pos, rot, scl, w, P[None], R[None], S[None], e.uniform_scale)
    elif e.kind == "TARGET" and e.target is not None:
        d = np.asarray(e.target, float)[None, :] - pos
        q = _look_quat(d, e.target_axis)
        rot = _slerp(rot, q, np.clip(w, 0, 1))
        if e.attract:
            pos = pos + d * (w * e.attract)[:, None]
    return pos, rot, scl, w


def _hsv(h, s, v):
    i = np.floor(h * 6.0).astype(int) % 6
    f = h * 6.0 - np.floor(h * 6.0)
    p = v * (1 - s); q = v * (1 - s * f); t = v * (1 - s * (1 - f))
    r = np.choose(i, [v, q, p, p, t, v]); g = np.choose(i, [t, v, v, q, p, p]); b = np.choose(i, [p, p, t, v, v, q])
    return np.stack([r, g, b], 1)


def color_step(col, rest_pos, e: EffectorSpec, w):
    """Cor do clone depois deste effector (col (N,3), w = peso já com Strength)."""
    if not e.affect_color or e.kind == "PUSH_APART":
        return col
    n = len(col)
    f = np.clip(np.asarray(w, dtype=np.float64), 0.0, 1.0)[:, None]
    if e.kind == "SHADER":
        img = TEXTURES.get(e.tex_key)
        if img is None:
            return col
        Mi = np.asarray(e.matrix_inv, dtype=np.float64).reshape(4, 4)
        q = rest_pos @ Mi[:3, :3].T + Mi[:3, 3]
        tgt = sample_texture_rgb(img, q[:, 0] * 0.5 + 0.5, q[:, 1] * 0.5 + 0.5)
    elif e.kind == "RANDOM":
        rng = np.random.default_rng([int(e.seed) & 0xFFFFFFFF, 53])
        tgt = _hsv(rng.random(n), np.full(n, 0.75), np.full(n, 0.95))
    elif e.kind == "STEP":
        u = np.linspace(0.0, 1.0, n) if n > 1 else np.zeros(n)
        f = f * u[:, None]
        tgt = np.broadcast_to(np.asarray(e.color, dtype=np.float64), (n, 3))
    else:
        tgt = np.broadcast_to(np.asarray(e.color, dtype=np.float64), (n, 3))
    return col + (tgt - col) * f


STATEFUL = ("DELAY", "SPRING")


def has_state(specs):
    """Precisa de histórico por frame: Delay/Spring ou Field com Freeze/Decay."""
    from .falloff import has_temporal
    return any(e.kind in STATEFUL or (e.kind != "PUSH_APART" and has_temporal(e.falloffs)) for e in specs)


def _align(q, ref):
    """Mesmo hemisfério que ref (q e −q são a mesma rotação)."""
    return np.where((np.einsum("ij,ij->i", q, ref) < 0)[:, None], -q, q)


def _stateful(pos, rot, scl, rest_pos, e, st, ctx=None, w=None):
    """Um passo de Delay/Spring. st = estado do frame anterior (ou None)."""
    n = len(pos)
    w = np.clip((combine(rest_pos, list(e.falloffs), ctx) if w is None else w) * e.strength, 0.0, 1.0)
    if st is None or st["x"].shape != pos.shape:
        st = {"x": pos.copy(), "q": rot.copy(), "s": scl.copy(),
              "v": np.zeros_like(pos), "vq": np.zeros_like(rot), "vs": np.zeros_like(scl)}
        return pos, rot, scl, w, st
    x, q, s = st["x"], st["q"], st["s"]
    v, vq, vs = st["v"], st["vq"], st["vs"]
    newb = np.isnan(x).any(axis=1)
    if newb.any():                                 # clones que acabaram de nascer
        x = x.copy(); q = q.copy(); s = s.copy(); v = v.copy(); vq = vq.copy(); vs = vs.copy()
        x[newb] = pos[newb]; q[newb] = rot[newb]; s[newb] = scl[newb]
        v[newb] = 0.0; vq[newb] = 0.0; vs[newb] = 0.0
    q = _align(q, rot)
    if e.kind == "DELAY":
        k = 1.0 - np.clip(e.delay, 0.0, 0.995)
        nx = x + (pos - x) * k
        nq = q + (rot - q) * k
        ns = s + (scl - s) * k
    else:
        kk = max(float(e.stiffness), 1e-4); dd = np.clip(float(e.damping), 0.0, 1.0)
        v = v * (1.0 - dd) + (pos - x) * kk; nx = x + v
        vq = vq * (1.0 - dd) + (rot - q) * kk; nq = q + vq
        vs = vs * (1.0 - dd) + (scl - s) * kk; ns = s + vs
    nq = nq / np.maximum(np.linalg.norm(nq, axis=1, keepdims=True), 1e-12)
    new = {"x": nx, "q": nq, "s": ns, "v": v, "vq": vq, "vs": vs}
    ww = w[:, None]
    out_p = pos + (nx - pos) * ww if e.affect_pos else pos
    out_s = scl + (ns - scl) * ww if e.affect_scale else scl
    if e.affect_rot:
        oq = rot + (_align(nq, rot) - rot) * ww
        out_r = oq / np.maximum(np.linalg.norm(oq, axis=1, keepdims=True), 1e-12)
    else:
        out_r = rot
    return out_p, out_r, out_s, w, new


def apply_stack(pos, rot, scl, rest_pos, specs, state=None):
    """Pilha inteira. Retorna (pos, rot, scl, [peso de cada effector], novo estado).

    state: lista com o estado de cada effector com memória (Delay/Spring), na
    ordem da pilha, vinda do frame anterior. None = primeiro frame.
    """
    weights = []
    new_state = []
    si = 0
    for e in specs:
        if e.kind in STATEFUL:
            st = state[si] if state is not None and si < len(state) else None
            pos, rot, scl, w, ns = _stateful(pos, rot, scl, rest_pos, e, st)
            new_state.append(ns)
            si += 1
        else:
            pos, rot, scl, w = apply(pos, rot, scl, rest_pos, e, weight_points=rest_pos)
        weights.append(w)
    return pos, rot, scl, weights, new_state
