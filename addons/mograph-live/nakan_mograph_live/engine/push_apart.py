"""Push Apart (modo Sphere) com hash espacial e relaxação de Jacobi.

Diferente do protótipo em GN (só o vizinho mais próximo), aqui cada clone
recebe a correção de TODOS os vizinhos sobrepostos na mesma iteração.
"""
from dataclasses import dataclass, astuple
import time
import numpy as np

from .spatial import candidate_pairs


@dataclass(frozen=True)
class PushApartParams:
    mode: str = "SPHERE"     # SPHERE (HULL na Fase 5)
    distance: float = 0.02
    strength: float = 0.5
    iterations: int = 20
    stabilize: float = 0.0   # 0 = cada frame do zero · 1 = máximo amortecimento

    def key(self):
        return astuple(self)


@dataclass
class PushApartStats:
    iterations_done: int = 0
    remaining_pairs: int = 0
    converged: bool = True
    budget_hit: bool = False
    seconds: float = 0.0


def _fallback_dirs(i, j):
    """Direção determinística para pares exatamente no mesmo ponto."""
    h = (i * 73856093) ^ (j * 19349663)
    a = (h % 6283) / 1000.0
    b = ((h // 6283) % 3141) / 1000.0
    return np.stack([np.sin(b) * np.cos(a), np.sin(b) * np.sin(a), np.cos(b)], axis=1)


def push_apart_sphere(pos, radius, p: PushApartParams, time_budget=None, eps=1e-6,
                      init_offset=None, project=None):
    """Retorna (novas posições, stats). Não altera `pos`.

    init_offset: deslocamento inicial (solução do frame anterior → warm start).
    project:     função x → x restrito (curva/superfície), aplicada a cada iteração.
    """
    t0 = time.perf_counter()
    stats = PushApartStats()
    x = np.array(pos, dtype=np.float64, copy=True)
    if init_offset is not None and init_offset.shape == x.shape:
        x += init_offset
        if project is not None:
            x = project(x)
    n = len(x)
    if n < 2 or p.iterations <= 0 or p.strength <= 0:
        stats.seconds = time.perf_counter() - t0
        return x, stats
    gap = max(float(p.distance), 0.0)
    r = np.asarray(radius, dtype=np.float64)
    # tolerância: 0,01% do tamanho típico (abaixo disso é invisível)
    eps = max(eps, 1e-4 * float(np.mean(r)) * 2.0)
    cutoff = 2.0 * float(r.max()) + gap
    # Lista de Verlet: pares candidatos com margem extra, refeita só quando
    # algum clone andou mais que metade da margem desde a última montagem.
    margin = 0.5 * cutoff
    strength = min(max(float(p.strength), 0.0), 1.0)
    remaining = 0
    ci = cj = None
    ref = None

    def build():
        a, b = candidate_pairs(x, cutoff + margin)
        if len(a):
            d = x[b] - x[a]
            keep = np.einsum("ij,ij->i", d, d) < (r[a] + r[b] + gap + margin) ** 2
            a, b = a[keep], b[keep]
        return a, b, x.copy()

    def contacts():
        d = x[cj] - x[ci]
        dist = np.sqrt(np.einsum("ij,ij->i", d, d))
        need = r[ci] + r[cj] + gap
        m = dist < need - eps
        return m, d, dist, need

    for it in range(int(p.iterations)):
        if ref is None or np.max(np.einsum("ij,ij->i", x - ref, x - ref)) > (0.5 * margin) ** 2:
            ci, cj, ref = build()
        if len(ci) == 0:
            remaining = 0
            break
        m, d, dist, need = contacts()
        remaining = int(m.sum())
        if remaining == 0:
            break
        i, j, d, dist, need = ci[m], cj[m], d[m], dist[m], need[m]
        nrm = np.empty_like(d)
        ok = dist > 1e-12
        nrm[ok] = d[ok] / dist[ok, None]
        if not ok.all():
            nrm[~ok] = _fallback_dirs(i[~ok], j[~ok])
        # cada lado anda metade da penetração (vezes Strength)
        corr = nrm * (0.5 * (need - dist))[:, None]
        delta = np.empty((n, 3))
        for k in range(3):
            delta[:, k] = (np.bincount(j, corr[:, k], minlength=n)
                           - np.bincount(i, corr[:, k], minlength=n))
        # Jacobi com a soma das correções (≈3× mais rápido que a média),
        # mas limitando o passo de cada clone a meio raio por iteração:
        # evita que aglomerados densos oscilem (fonte de tremor).
        delta *= strength
        step = np.sqrt(np.einsum("ij,ij->i", delta, delta))
        lim = 0.5 * r
        big = step > lim
        if big.any():
            delta[big] *= (lim[big] / step[big])[:, None]
        x += delta
        if project is not None:
            x = project(x)
        stats.iterations_done = it + 1
        if time_budget is not None and time.perf_counter() - t0 > time_budget:
            stats.budget_hit = it + 1 < p.iterations
            break
    else:
        # conferir o estado final depois da última iteração
        if np.max(np.einsum("ij,ij->i", x - ref, x - ref)) > (0.5 * margin) ** 2:
            ci, cj, ref = build()
        remaining = int(contacts()[0].sum()) if len(ci) else 0
    stats.remaining_pairs = remaining
    stats.converged = remaining == 0
    stats.seconds = time.perf_counter() - t0
    return x, stats


def segments_projector(a, b, extend_ends=False, chunk=256):
    """Projeta pontos no segmento mais próximo de uma polilinha (a[i] → b[i]).

    extend_ends: o primeiro e o último segmento viram semirretas, para os
    clones das pontas poderem sair além do caminho original.
    """
    a = np.asarray(a, dtype=np.float64); b = np.asarray(b, dtype=np.float64)
    ab = b - a
    l2 = np.einsum("ij,ij->i", ab, ab) + 1e-18
    lo = np.zeros(len(a)); hi = np.ones(len(a))
    if extend_ends and len(a):
        lo[0] = -np.inf; hi[-1] = np.inf

    def project(x):
        out = np.empty_like(x)
        for s in range(0, len(x), chunk):
            xs = x[s:s + chunk]
            t = np.einsum("nsk,sk->ns", xs[:, None, :] - a[None], ab) / l2[None]
            t = np.clip(t, lo[None], hi[None])
            p = a[None] + t[..., None] * ab[None]
            d = np.einsum("nsk,nsk->ns", p - xs[:, None, :], p - xs[:, None, :])
            k = d.argmin(1)
            out[s:s + chunk] = p[np.arange(len(xs)), k]
        return out
    return project
