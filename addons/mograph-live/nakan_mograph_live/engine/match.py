"""Pareamento por posição relativa (Inheritance > Match: Nearest).

Cada conjunto é levado para a própria caixa ([-1, 1] em cada eixo), então formas de tamanhos e lugares
diferentes se comparam pelo "mesmo lugar relativo" (topo com topo). Depois, cada clone (em ordem
aleatória fixa) pega o lugar livre mais perto do alvo, com capacidade ceil(n/m) por lugar: com a mesma
quantidade é um para um; com menos lugares, empilha o mínimo possível.

A busca usa uma grade dos lugares e anéis em volta da célula do clone, até não haver como existir um
lugar livre mais perto (distância > anel × célula). Resultado em cache: só refaz se os pontos mudarem.
"""
import zlib

import numpy as np

try:  # pragma: no cover
    import numba as _nb
    HAVE_NUMBA = True
except Exception:  # pragma: no cover
    HAVE_NUMBA = False

_cache = {}


def _normalize(P):
    lo = P.min(0); hi = P.max(0)
    half = np.maximum((hi - lo) * 0.5, 1e-9)
    return (P - (lo + hi) * 0.5) / half


def _match_py(S, T, cap, order, cell, dims, c_t, skeys, torder):  # pragma: no cover - igual ao numba
    n = len(S); m = len(T)
    used = np.zeros(m, np.int64)
    out = np.zeros(n, np.int64)
    maxr = int(dims.max()) + 1
    for s in order:
        cs = np.floor((S[s] + 1.0) / cell).astype(np.int64)
        cs = np.minimum(np.maximum(cs, 0), dims - 1)
        best = -1; bd = np.inf
        for r in range(maxr):
            for d0 in range(-r, r + 1):
                for d1 in range(-r, r + 1):
                    for d2 in range(-r, r + 1):
                        if max(abs(d0), abs(d1), abs(d2)) != r:
                            continue
                        q = cs + np.array([d0, d1, d2])
                        if (q < 0).any() or (q >= dims).any():
                            continue
                        key = (q[0] * dims[1] + q[1]) * dims[2] + q[2]
                        a = np.searchsorted(skeys, key); b = np.searchsorted(skeys, key, side="right")
                        for t in torder[a:b]:
                            if used[t] >= cap:
                                continue
                            dd = float(((S[s] - T[t]) ** 2).sum())
                            if dd < bd:
                                bd = dd; best = t
            if best >= 0 and np.sqrt(bd) <= r * cell:
                break
        if best < 0:
            best = int(np.argmin(used))
        out[s] = best; used[best] += 1
    return out


if HAVE_NUMBA:
    @_nb.njit(cache=True)
    def _match_nb(S, T, cap, order, cell, dims, skeys, torder):  # pragma: no cover - testado
        n = S.shape[0]; m = T.shape[0]
        used = np.zeros(m, np.int64)
        out = np.zeros(n, np.int64)
        maxr = max(dims[0], max(dims[1], dims[2])) + 1
        for oi in range(n):
            s = order[oi]
            c0 = min(max(int(np.floor((S[s, 0] + 1.0) / cell)), 0), dims[0] - 1)
            c1 = min(max(int(np.floor((S[s, 1] + 1.0) / cell)), 0), dims[1] - 1)
            c2 = min(max(int(np.floor((S[s, 2] + 1.0) / cell)), 0), dims[2] - 1)
            best = -1; bd = 1e300
            for r in range(maxr):
                for d0 in range(-r, r + 1):
                    q0 = c0 + d0
                    if q0 < 0 or q0 >= dims[0]:
                        continue
                    for d1 in range(-r, r + 1):
                        q1 = c1 + d1
                        if q1 < 0 or q1 >= dims[1]:
                            continue
                        for d2 in range(-r, r + 1):
                            if max(abs(d0), max(abs(d1), abs(d2))) != r:
                                continue
                            q2 = c2 + d2
                            if q2 < 0 or q2 >= dims[2]:
                                continue
                            key = (q0 * dims[1] + q1) * dims[2] + q2
                            a = np.searchsorted(skeys, key)
                            while a < m and skeys[a] == key:
                                t = torder[a]
                                a += 1
                                if used[t] >= cap:
                                    continue
                                dx = S[s, 0] - T[t, 0]; dy = S[s, 1] - T[t, 1]; dz = S[s, 2] - T[t, 2]
                                dd = dx * dx + dy * dy + dz * dz
                                if dd < bd:
                                    bd = dd; best = t
                if best >= 0 and np.sqrt(bd) <= r * cell:
                    break
            if best < 0:                      # não deveria acontecer (capacidade total ≥ n)
                best = 0
                for t in range(m):
                    if used[t] < used[best]:
                        best = t
            out[s] = best
            used[best] += 1
        return out


def match_relative(src, tgt, seed=0):
    """Índice do alvo para cada ponto de src (n,) — ver o topo do arquivo."""
    S0 = np.ascontiguousarray(src, dtype=np.float64)
    T0 = np.ascontiguousarray(tgt, dtype=np.float64)
    n, m = len(S0), len(T0)
    if n == 0 or m == 0:
        return np.zeros(n, np.int64)
    key = (n, m, zlib.crc32(S0.view(np.uint8)), zlib.crc32(np.round(T0, 6).view(np.uint8)), int(seed))
    hit = _cache.get(key)
    if hit is not None:
        return hit
    S = _normalize(S0); T = _normalize(T0)
    cap = int(np.ceil(n / m))
    # grade dos lugares: ~2 por célula
    res = max(1, int(round((m / 2.0) ** (1.0 / 3.0))))
    cell = 2.0 / res
    c = np.minimum(np.floor((T + 1.0) / cell).astype(np.int64), res - 1)
    c = np.maximum(c, 0)
    dims = np.array([res, res, res], np.int64)
    keys = (c[:, 0] * dims[1] + c[:, 1]) * dims[2] + c[:, 2]
    torder = np.argsort(keys, kind="stable").astype(np.int64)
    skeys = np.ascontiguousarray(keys[torder])
    order = np.random.default_rng([int(seed) & 0xFFFFFFFF, 61]).permutation(n).astype(np.int64)
    if HAVE_NUMBA:
        k = _match_nb(S, T, cap, order, cell, dims, skeys, torder)
    else:
        k = _match_py(S, T, cap, order, cell, dims, c, skeys, torder)
    if len(_cache) > 8:
        _cache.clear()
    _cache[key] = k
    return k
