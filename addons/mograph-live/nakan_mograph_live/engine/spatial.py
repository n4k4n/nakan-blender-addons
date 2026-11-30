"""Hash espacial em grid, vetorizado (broad-phase)."""
import numpy as np

# célula própria + 13 vizinhas (metade das 26, para cada par sair uma vez só)
_OFFSETS = [(0, 0, 0)] + [
    (dx, dy, dz)
    for dx in (-1, 0, 1) for dy in (-1, 0, 1) for dz in (-1, 0, 1)
    if (dx, dy, dz) > (0, 0, 0)
]


def candidate_pairs(pos, cell):
    """Pares (i, j), i != j, que caem em células vizinhas de tamanho `cell`.

    Todo par com distância < cell está garantido no resultado.
    """
    n = len(pos)
    if n < 2 or cell <= 0:
        e = np.empty(0, dtype=np.int64)
        return e, e
    c = np.floor(pos / cell).astype(np.int64)
    c -= c.min(axis=0)
    c += 1
    dims = c.max(axis=0) + 2
    s1 = dims[2]
    s0 = dims[1] * dims[2]
    key = c[:, 0] * s0 + c[:, 1] * s1 + c[:, 2]
    order = np.argsort(key, kind="stable")
    sk = key[order]
    idx = np.arange(n)
    out_i, out_j = [], []
    for dx, dy, dz in _OFFSETS:
        okey = key + (dx * s0 + dy * s1 + dz)
        start = np.searchsorted(sk, okey, side="left")
        end = np.searchsorted(sk, okey, side="right")
        cnt = end - start
        tot = int(cnt.sum())
        if tot == 0:
            continue
        ii = np.repeat(idx, cnt)
        csum = np.cumsum(cnt)
        ramp = np.arange(tot) - np.repeat(csum - cnt, cnt)
        jj = order[np.repeat(start, cnt) + ramp]
        if (dx, dy, dz) == (0, 0, 0):
            m = ii < jj
            ii, jj = ii[m], jj[m]
        out_i.append(ii)
        out_j.append(jj)
    if not out_i:
        e = np.empty(0, dtype=np.int64)
        return e, e
    return np.concatenate(out_i), np.concatenate(out_j)


def overlapping_pairs(pos, radius, gap=0.0):
    """Pares de esferas com folga menor que `gap`. Retorna i, j, dist, need."""
    if len(pos) < 2:
        e = np.empty(0, dtype=np.int64)
        return e, e, np.empty(0), np.empty(0)
    cell = 2.0 * float(radius.max()) + max(gap, 0.0)
    i, j = candidate_pairs(pos, cell)
    d = pos[j] - pos[i]
    dist = np.sqrt(np.einsum("ij,ij->i", d, d))
    need = radius[i] + radius[j] + gap
    m = dist < need
    return i[m], j[m], dist[m], need[m]
