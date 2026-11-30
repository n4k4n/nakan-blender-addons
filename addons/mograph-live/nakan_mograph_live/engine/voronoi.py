"""Fratura Voronoi: sementes e planos de corte (numpy puro).

O recorte da malha em si fica no lado do Blender (bmesh), mas tudo que
decide ONDE cortar está aqui, testável sem Blender.
"""
from dataclasses import dataclass, astuple
import numpy as np


@dataclass(frozen=True)
class FractureParams:
    distribution: str = "RANDOM"     # RANDOM | GRID
    cell_size: float = 0.4
    jitter: float = 0.0
    seed: int = 0
    stretch: tuple = (1.0, 1.0, 1.0)
    gap: float = 0.0
    max_pieces: int = 150
    # detalhes (Fase 10)
    detail: float = 0.0              # força do ruído no corte (0 = desligado)
    detail_scale: float = 0.2        # tamanho das ondulações
    detail_res: int = 2              # níveis máximos de subdivisão das tampas
    clusters: int = 1                # células por pedaço, em média (1 = desligado)
    density_center: tuple = ()       # (x, y, z) no espaço da fonte: pedaços menores perto
    density_radius: float = 1.0
    density_min: float = 1.0         # densidade longe do centro (1 = uniforme)

    def key(self):
        return astuple(self)


def winding_number(points, verts, tris, budget=2_000_000):
    """Winding number generalizado (Jacobson et al.): ~1 dentro, ~0 fora.

    Funciona com malhas abertas/sujas, ao contrário do teste de raio.
    """
    points = np.asarray(points, dtype=np.float64)
    try:
        from .clip import HAVE_NUMBA, winding_nb
        if HAVE_NUMBA:
            return winding_nb(np.ascontiguousarray(points), np.ascontiguousarray(verts, dtype=np.float64),
                              np.ascontiguousarray(tris, dtype=np.int64))
    except Exception:
        pass
    a = verts[tris[:, 0]]; b = verts[tris[:, 1]]; c = verts[tris[:, 2]]
    w = np.zeros(len(points))
    step = max(1, budget // max(len(tris), 1))
    for s in range(0, len(points), step):
        p = points[s:s + step][:, None, :]
        A = a[None] - p; B = b[None] - p; C = c[None] - p
        la = np.linalg.norm(A, axis=2); lb = np.linalg.norm(B, axis=2); lc = np.linalg.norm(C, axis=2)
        det = np.einsum("ntk,ntk->nt", A, np.cross(B, C))
        den = (la * lb * lc + np.einsum("ntk,ntk->nt", A, B) * lc
               + np.einsum("ntk,ntk->nt", B, C) * la + np.einsum("ntk,ntk->nt", C, A) * lb)
        w[s:s + p.shape[0]] = np.arctan2(det, den).sum(axis=1) / (2.0 * np.pi)
    return w


def _inside(points, verts, tris, closed):
    if closed:
        try:
            from .clip import HAVE_NUMBA, inside_parity_nb
            if HAVE_NUMBA:
                return inside_parity_nb(np.ascontiguousarray(points, dtype=np.float64),
                                        np.ascontiguousarray(verts, dtype=np.float64),
                                        np.ascontiguousarray(tris, dtype=np.int64))
        except Exception:
            pass
    return np.abs(winding_number(points, verts, tris)) > 0.5


def density_accept(cand, p: FractureParams, rng):
    """Máscara de rejeição: densidade máxima no centro, `density_min` além do raio."""
    if not p.density_center or p.density_min >= 1.0:
        return np.ones(len(cand), bool)
    c = np.asarray(p.density_center, dtype=np.float64)
    d = np.sqrt(((cand - c) ** 2).sum(1)) / max(float(p.density_radius), 1e-9)
    t = np.clip(d, 0.0, 1.0)
    w = 1.0 - t * t * (3.0 - 2.0 * t)
    prob = p.density_min + (1.0 - p.density_min) * w
    return rng.random(len(cand)) < prob


def make_seeds(verts, tris, p: FractureParams, extra_points=None, closed=False):
    """Sementes dentro da malha (espaço já esticado). Retorna (M,3)."""
    lo, hi = verts.min(0), verts.max(0)
    size = np.maximum(hi - lo, 1e-9)
    rng = np.random.default_rng(int(p.seed) & 0xFFFFFFFF)
    cs = max(float(p.cell_size), 1e-6)
    if extra_points is not None and len(extra_points):
        cand = np.asarray(extra_points, dtype=np.float64)
    elif p.distribution == "GRID":
        n = np.maximum(np.round(size / cs).astype(int), 1)
        axes = [lo[k] + (np.arange(n[k]) + 0.5) * size[k] / n[k] for k in range(3)]
        cand = np.stack(np.meshgrid(*axes, indexing="ij"), -1).reshape(-1, 3)
        if p.jitter > 0:
            cand = cand + rng.uniform(-0.5, 0.5, cand.shape) * (size / n) * p.jitter
    else:
        count = int(np.ceil(np.prod(size) / cs ** 3))
        count = min(max(count, 1), 200000)
        cand = lo + rng.random((count, 3)) * size
    if extra_points is None or not len(extra_points):
        cand = cand[density_accept(cand, p, rng)]
    # testar dentro/fora em lotes, na ordem embaralhada, só até ter Max Pieces
    # (mesma distribuição que testar todos e sortear; muito menos trabalho)
    perm = rng.permutation(len(cand))
    want = int(p.max_pieces)
    found = []
    nfound = 0
    pos = 0
    batch = max(64, want * 2)
    while pos < len(perm) and nfound < want:
        idx = perm[pos:pos + batch]
        ins = _inside(cand[idx], verts, tris, closed)
        sel = idx[ins][: want - nfound]
        found.append(sel); nfound += len(sel)
        pos += batch
        batch *= 2
    sel = np.sort(np.concatenate(found)) if found else np.empty(0, np.int64)
    seeds = cand[sel]
    if len(seeds) == 0:
        seeds = ((lo + hi) * 0.5)[None]
    return seeds


def neighbor_order(seeds, k=None):
    """Para cada semente, as K mais próximas em ordem de distância (K=None: todas).

    Calculado em blocos: memória O(bloco × N) em vez de O(N²)."""
    n = len(seeds)
    kk = n - 1 if k is None else max(1, min(int(k), n - 1))
    if n < 2:
        return np.zeros((n, 0), np.int64), np.zeros((n, 0))
    order = np.empty((n, kk), np.int64); dist = np.empty((n, kk))
    sq = np.einsum("ij,ij->i", seeds, seeds)
    blk = max(1, min(n, 4_000_000 // n))
    for s0 in range(0, n, blk):
        s1 = min(n, s0 + blk)
        d2 = sq[s0:s1, None] + sq[None] - 2.0 * seeds[s0:s1] @ seeds.T
        d2[np.arange(s1 - s0), np.arange(s0, s1)] = np.inf
        if kk < n - 1:
            part = np.argpartition(d2, kk, axis=1)[:, :kk]
        else:
            part = np.broadcast_to(np.arange(n), (s1 - s0, n)).copy()
            part = part[~np.eye(s1 - s0, n, k=s0, dtype=bool)].reshape(s1 - s0, n - 1)
        dp = np.take_along_axis(d2, part, axis=1)
        o = np.argsort(dp, axis=1, kind="stable")
        order[s0:s1] = np.take_along_axis(part, o, axis=1)
        dist[s0:s1] = np.sqrt(np.maximum(np.take_along_axis(dp, o, axis=1), 0.0))
    return order, dist


def bisector(p, q, gap=0.0):
    """Plano entre p e q: ponto e normal (apontando para q, lado descartado)."""
    n = q - p
    L = np.linalg.norm(n)
    n = n / L
    co = (p + q) * 0.5 - n * (gap * 0.5)
    return co, n


def cull_faces(verts, poly_start, poly_count, loop_vert, planes_co, planes_no):
    """Máscara das faces que podem sobrar: descarta faces inteiras fora de
    QUALQUER um dos planos (cada bissetor é uma restrição válida da célula,
    então isso nunca muda o resultado do recorte)."""
    side = np.einsum("vpk,pk->vp", verts[:, None, :] - planes_co[None], planes_no) > 0
    outside_loop = side[loop_vert]                         # (L, P)
    # face fora do plano j se todos os seus loops estão fora de j
    face_idx = np.repeat(np.arange(len(poly_start)), poly_count)
    inside_any = np.zeros((len(poly_start), side.shape[1]), dtype=bool)
    np.logical_or.at(inside_any, face_idx, ~outside_loop)
    return inside_any.all(axis=1)
