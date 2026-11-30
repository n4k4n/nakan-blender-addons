"""Explosion, com a mesma semântica do node group `Nakan Instances Explosion`.

Por eixo k, com d = posição − (centro do bbox + Center Offset):
  Radial:  Both → d_k · Positive → max(d_k, 0) · Negative → min(d_k, 0)
  Linear:  Both → sign(d_k) · Positive → +1 · Negative → −1
  Off → 0. Cada eixo é multiplicado pela sua Influence.
Deslocamento = vetor · Explode · (1 − Randomness · rand), rand ∈ [0, 1).
Random Rotation: Euler XYZ aleatório em ±Random Rotation (radianos), local.
O deslocamento é sempre em espaço global (lição 5 do briefing).
"""
from dataclasses import dataclass, astuple
import numpy as np

from .quat import euler_xyz_to_quat, quat_mul

AXIS_MODES = ("BOTH", "POSITIVE", "NEGATIVE", "OFF")


@dataclass(frozen=True)
class ExplosionParams:
    mode: str = "RADIAL"            # RADIAL | LINEAR
    explode: float = 0.0
    axis: tuple = ("BOTH", "BOTH", "BOTH")
    influence: tuple = (1.0, 1.0, 1.0)
    center_offset: tuple = (0.0, 0.0, 0.0)
    randomness: float = 0.0
    random_seed: int = 0
    random_rotation: float = 0.0
    strength: float = 1.0           # peso global do effector (0–1)

    def key(self):
        return astuple(self)


def _random_streams(n, seed):
    """Números aleatórios determinísticos por clone (PCG64, igual em qualquer SO)."""
    rng_amt = np.random.default_rng([int(seed) & 0xFFFFFFFF, 1])
    rng_rot = np.random.default_rng([int(seed) & 0xFFFFFFFF, 2])
    return rng_amt.random(n), rng_rot.random((n, 3))


def explosion(pos, rot, center, p: ExplosionParams, weight=None):
    """Aplica a explosão. `weight` (N,) é o falloff (Fase 3); None = 1."""
    n = len(pos)
    d = pos - (np.asarray(center) + np.asarray(p.center_offset))
    vec = np.zeros_like(pos)
    radial = p.mode == "RADIAL"
    for k in range(3):
        a = p.axis[k]
        dk = d[:, k]
        if a == "OFF":
            continue
        if radial:
            v = dk if a == "BOTH" else (np.maximum(dk, 0.0) if a == "POSITIVE" else np.minimum(dk, 0.0))
        else:
            v = np.sign(dk) if a == "BOTH" else np.full(n, 1.0 if a == "POSITIVE" else -1.0)
        vec[:, k] = v * p.influence[k]
    amt, rrot = _random_streams(n, p.random_seed)
    factor = p.explode * (1.0 - p.randomness * amt) * p.strength
    if weight is not None:
        factor = factor * weight
    new_pos = pos + vec * factor[:, None]
    new_rot = rot
    if p.random_rotation != 0.0:
        eul = (rrot * 2.0 - 1.0) * p.random_rotation * p.strength
        if weight is not None:
            eul = eul * weight[:, None]
        # Rotate Instances em espaço local: rot_novo = rot · r
        new_rot = quat_mul(rot, euler_xyz_to_quat(eul))
    return new_pos, new_rot
