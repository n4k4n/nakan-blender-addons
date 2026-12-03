"""Dinâmica simples (Fase 6): gravidade, chão, quique, atrito, colisão entre pedaços, dormir.

Integração tipo PBD por substep h:
  v += g·h;  v *= (1 − drag·h);  x += v·h;  q gira por ω·h
  chão: menor ponto do convex hull de cada pedaço não fica abaixo do plano
        (corrige a posição; reflete a velocidade normal com Bounce; Friction no resto)
  colisão entre pedaços: Push Apart (forma real) com folga 0; pedaços não ativados
        são obstáculos fixos; a correção vira velocidade.
Pedaços só entram na simulação quando ativados (peso do falloff ≥ 0.5, ou todos no
primeiro frame). Antes disso seguem a pose dada pela pilha.
"""
from dataclasses import dataclass, astuple
import numpy as np

from .quat import quat_to_matrix, quat_mul
from .push_hull import push_apart, PushParams


@dataclass(frozen=True)
class DynParams:
    gravity: tuple = (0.0, 0.0, -9.81)      # no espaço da saída
    follow: bool = False                     # falloffs medem onde os effectors deixaram o clone
    dt: float = 1.0 / 24.0
    substeps: int = 2
    floor: bool = True
    floor_point: tuple = (0.0, 0.0, 0.0)    # no espaço da saída
    floor_normal: tuple = (0.0, 0.0, 1.0)
    bounce: float = 0.3
    friction: float = 0.4
    drag: float = 0.1
    inherit: float = 1.0
    explode_speed: float = 0.0
    random_speed: float = 0.0
    spin: float = 0.0
    seed: int = 0
    collide: bool = True
    collide_iterations: int = 6
    sleep_speed: float = 0.05

    def key(self):
        return astuple(self)


def _quat_from_omega(w, h):
    ang = np.linalg.norm(w, axis=1) * h
    axis = w / np.maximum(np.linalg.norm(w, axis=1, keepdims=True), 1e-12)
    half = ang * 0.5
    return np.concatenate([np.cos(half)[:, None], axis * np.sin(half)[:, None]], axis=1)


def _lowest(q, scl, piece_index, hulls, n):
    """Menor projeção dos vértices do hull de cada clone na normal do chão (relativa ao pivot)."""
    mats = quat_to_matrix(q) * scl[:, None, :]
    W, _ = hulls.padded(piece_index, mats)
    return (W @ n).min(axis=1)


def step(state, driven_pos, driven_rot, scl, act_w, clones, p: DynParams):
    """Avança um frame. state=None no primeiro frame. Retorna (pos, rot, novo estado)."""
    n = len(driven_pos)
    rng = np.random.default_rng([int(p.seed) & 0xFFFFFFFF, 41])
    rdir = rng.normal(size=(n, 3)); rdir /= np.maximum(np.linalg.norm(rdir, axis=1, keepdims=True), 1e-12)
    rspin = rng.normal(size=(n, 3))
    first = state is None or state["x"].shape != driven_pos.shape
    if first:
        state = {"x": driven_pos.copy(), "q": driven_rot.copy(), "v": np.zeros((n, 3)), "w": np.zeros((n, 3)),
                 "active": np.zeros(n, bool), "sleep": np.zeros(n, np.int64), "prev_driven": driven_pos.copy()}
    x = state["x"].copy(); q = state["q"].copy(); v = state["v"].copy(); w = state["w"].copy()
    active = state["active"].copy(); sleep = state["sleep"].copy()
    dt = float(p.dt)
    # quem ainda não foi ativado segue a pilha
    x[~active] = driven_pos[~active]; q[~active] = driven_rot[~active]
    newly = (~active) & (act_w >= 0.5)
    if newly.any():
        c = (clones.bbox_min + clones.bbox_max) * 0.5
        out = driven_pos[newly] - c
        out /= np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-12)
        inh = (driven_pos[newly] - state["prev_driven"][newly]) / dt * (0.0 if first else p.inherit)
        v[newly] = inh + out * p.explode_speed + rdir[newly] * p.random_speed
        w[newly] = rspin[newly] * p.spin
        active |= newly
    g = np.asarray(p.gravity, float); nrm = np.asarray(p.floor_normal, float); nrm = nrm / np.linalg.norm(nrm)
    fp = np.asarray(p.floor_point, float)
    S = max(int(p.substeps), 1); h = dt / S
    awake = active & (sleep < 8)
    bounce_min = 2.0 * float(np.linalg.norm(g)) * h      # abaixo disso não quica (contato em repouso)
    for _ in range(S):
        if not awake.any():
            break
        a = awake
        x_before = x.copy()
        v_pre = v.copy()
        v[a] += g * h
        v[a] *= max(0.0, 1.0 - p.drag * h)
        x[a] += v[a] * h
        if np.any(w[a]):
            q[a] = quat_mul(_quat_from_omega(w[a], h), q[a])
            q[a] /= np.linalg.norm(q[a], axis=1, keepdims=True)
        # colisão entre pedaços (forma real), inativos/dormindo = fixos
        if p.collide and clones.hulls is not None and n > 1:
            x, _st = push_apart(x, q, scl, clones.radius, clones.piece_index, clones.hulls,
                                PushParams(distance=0.0, max_iterations=int(p.collide_iterations)),
                                dist_weight=None, mobility=a.astype(float), sweeps=0)
        # chão
        hit = np.zeros(n, bool)
        if p.floor and clones.hulls is not None:
            low = _lowest(q, scl, clones.piece_index, clones.hulls, nrm)
            pen = (x - fp) @ nrm + low
            hit = a & (pen < 0)
            if hit.any():
                x[hit] -= np.outer(pen[hit], nrm)
        # velocidade = deslocamento conseguido (PBD): contato em repouso → velocidade ~0
        v[a] = (x[a] - x_before[a]) / h
        if hit.any():
            vn_pre = (v_pre[hit] + g * h) @ nrm
            vn_new = np.where(vn_pre < -bounce_min, -vn_pre * p.bounce, 0.0)
            vt = v[hit] - np.outer(v[hit] @ nrm, nrm)
            v[hit] = vt * (1.0 - p.friction) + np.outer(vn_new, nrm)
            w[hit] *= (1.0 - p.friction)
    # dormir: parado (e com algo segurando) por alguns frames
    speed = np.linalg.norm(v, axis=1) + np.linalg.norm(w, axis=1) * 0.1
    calm = active & (speed < p.sleep_speed)
    sleep = np.where(calm, sleep + 1, 0)
    asleep = sleep >= 8
    v[asleep] = 0.0; w[asleep] = 0.0
    new = {"x": x, "q": q, "v": v, "w": w, "active": active, "sleep": sleep, "prev_driven": driven_pos.copy()}
    return x.copy(), q.copy(), new


def energy(state):
    if state is None:
        return 0.0
    return float(0.5 * np.sum(state["v"] ** 2) + 0.05 * np.sum(state["w"] ** 2))
