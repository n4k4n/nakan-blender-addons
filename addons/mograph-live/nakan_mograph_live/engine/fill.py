"""Preenchimento de volume (Cloner > Volume): quais pontos de uma grade ficam DENTRO de uma malha.

Usa o winding number generalizado (Jacobson et al. 2013): soma o ângulo sólido de cada triângulo
visto do ponto. Numa malha fechada dá 1 dentro e 0 fora; numa malha aberta, non-manifold, com
partes soltas ou se cruzando, dá um valor "quase" isso, então |w| > 0,5 lê qualquer malha como
sólida (com normais invertidas também: o sinal é ignorado).

Para não custar pontos × triângulos, os triângulos são agrupados em folhas (corte pela mediana);
folhas longe do ponto entram como um dipolo (soma das normais × área no centro), as perto, exatas.
"""
import numpy as np

try:  # pragma: no cover - depende do ambiente
    import numba as _nb
    HAVE_NUMBA = True
except Exception:  # pragma: no cover
    HAVE_NUMBA = False

LEAF = 48          # triângulos por folha
BETA = 2.0         # folha "longe" quando distância > BETA × raio dela
INV4PI = 1.0 / (4.0 * np.pi)


def _leaves(cent):
    """Ordem dos triângulos e intervalos [a, b) das folhas, cortando pela mediana do eixo mais longo."""
    order = np.arange(len(cent))
    out = []
    stack = [(0, len(cent))]
    while stack:
        a, b = stack.pop()
        if b - a <= LEAF:
            out.append((a, b))
            continue
        idx = order[a:b]
        c = cent[idx]
        ax = int(np.argmax(c.max(0) - c.min(0)))
        m = (b - a) // 2
        part = np.argpartition(c[:, ax], m)
        order[a:b] = idx[part]
        stack.append((a, a + m)); stack.append((a + m, b))
    return order, np.array(sorted(out), dtype=np.int64).reshape(-1, 2)


def _prepare(V, T):
    v0 = V[T[:, 0]]; v1 = V[T[:, 1]]; v2 = V[T[:, 2]]
    cent = (v0 + v1 + v2) / 3.0
    order, lv = _leaves(cent)
    v0 = np.ascontiguousarray(v0[order]); v1 = np.ascontiguousarray(v1[order]); v2 = np.ascontiguousarray(v2[order])
    av = 0.5 * np.cross(v1 - v0, v2 - v0)                     # vetor área (normal × área)
    area = np.linalg.norm(av, axis=1)
    cent = cent[order]
    nl = len(lv)
    lc = np.zeros((nl, 3)); ln = np.zeros((nl, 3)); lr = np.zeros(nl)
    for k, (a, b) in enumerate(lv):
        wa = area[a:b]
        s = wa.sum()
        c = (cent[a:b] * wa[:, None]).sum(0) / s if s > 0 else cent[a:b].mean(0)
        lc[k] = c
        ln[k] = av[a:b].sum(0)
        r = 0.0
        for vv in (v0, v1, v2):
            r = max(r, float(np.linalg.norm(vv[a:b] - c, axis=1).max()))
        lr[k] = r
    return v0, v1, v2, lv, lc, ln, lr


if HAVE_NUMBA:
    @_nb.njit(parallel=True, fastmath=True, cache=True)
    def _wind_nb(P, v0, v1, v2, lv, lc, ln, lr, beta):  # pragma: no cover
        n = P.shape[0]
        out = np.zeros(n)
        nl = lv.shape[0]
        for i in _nb.prange(n):
            px = P[i, 0]; py = P[i, 1]; pz = P[i, 2]
            w = 0.0
            for k in range(nl):
                dx = lc[k, 0] - px; dy = lc[k, 1] - py; dz = lc[k, 2] - pz
                d2 = dx * dx + dy * dy + dz * dz
                rr = beta * lr[k]
                if d2 > rr * rr:
                    d = np.sqrt(d2)
                    w += (dx * ln[k, 0] + dy * ln[k, 1] + dz * ln[k, 2]) / (d2 * d)
                    continue
                for t in range(lv[k, 0], lv[k, 1]):
                    ax = v0[t, 0] - px; ay = v0[t, 1] - py; az = v0[t, 2] - pz
                    bx = v1[t, 0] - px; by = v1[t, 1] - py; bz = v1[t, 2] - pz
                    cx = v2[t, 0] - px; cy = v2[t, 1] - py; cz = v2[t, 2] - pz
                    la = np.sqrt(ax * ax + ay * ay + az * az)
                    lb = np.sqrt(bx * bx + by * by + bz * bz)
                    lc_ = np.sqrt(cx * cx + cy * cy + cz * cz)
                    det = ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx) + az * (bx * cy - by * cx)
                    div = (la * lb * lc_ + (ax * bx + ay * by + az * bz) * lc_
                           + (bx * cx + by * cy + bz * cz) * la + (cx * ax + cy * ay + cz * az) * lb)
                    w += 2.0 * np.arctan2(det, div)
            out[i] = w * (1.0 / (4.0 * np.pi))
        return out


if HAVE_NUMBA:
    @_nb.njit(inline="always", fastmath=True)
    def _tri_d2(px, py, pz, ax, ay, az, bx, by, bz, cx, cy, cz):  # pragma: no cover
        """Distância² do ponto ao triângulo (ponto mais perto, Ericson)."""
        abx = bx - ax; aby = by - ay; abz = bz - az
        acx = cx - ax; acy = cy - ay; acz = cz - az
        apx = px - ax; apy = py - ay; apz = pz - az
        d1 = abx * apx + aby * apy + abz * apz
        d2 = acx * apx + acy * apy + acz * apz
        if d1 <= 0.0 and d2 <= 0.0:
            return apx * apx + apy * apy + apz * apz
        bpx = px - bx; bpy = py - by; bpz = pz - bz
        d3 = abx * bpx + aby * bpy + abz * bpz
        d4 = acx * bpx + acy * bpy + acz * bpz
        if d3 >= 0.0 and d4 <= d3:
            return bpx * bpx + bpy * bpy + bpz * bpz
        vc = d1 * d4 - d3 * d2
        if vc <= 0.0 and d1 >= 0.0 and d3 <= 0.0:
            v = d1 / (d1 - d3)
            qx = apx - v * abx; qy = apy - v * aby; qz = apz - v * abz
            return qx * qx + qy * qy + qz * qz
        cpx = px - cx; cpy = py - cy; cpz = pz - cz
        d5 = abx * cpx + aby * cpy + abz * cpz
        d6 = acx * cpx + acy * cpy + acz * cpz
        if d6 >= 0.0 and d5 <= d6:
            return cpx * cpx + cpy * cpy + cpz * cpz
        vb = d5 * d2 - d1 * d6
        if vb <= 0.0 and d2 >= 0.0 and d6 <= 0.0:
            w = d2 / (d2 - d6)
            qx = apx - w * acx; qy = apy - w * acy; qz = apz - w * acz
            return qx * qx + qy * qy + qz * qz
        va = d3 * d6 - d5 * d4
        if va <= 0.0 and (d4 - d3) >= 0.0 and (d5 - d6) >= 0.0:
            w = (d4 - d3) / ((d4 - d3) + (d5 - d6))
            qx = bpx - w * (cx - bx); qy = bpy - w * (cy - by); qz = bpz - w * (cz - bz)
            return qx * qx + qy * qy + qz * qz
        den = 1.0 / (va + vb + vc)
        v = vb * den; w = vc * den
        qx = apx - abx * v - acx * w; qy = apy - aby * v - acy * w; qz = apz - abz * v - acz * w
        return qx * qx + qy * qy + qz * qz

    @_nb.njit(parallel=True, fastmath=True, cache=True)
    def _dist_nb(P, v0, v1, v2, lv, lc, lr, reach, out):  # pragma: no cover
        n = P.shape[0]
        nl = lv.shape[0]
        for i in _nb.prange(n):
            px = P[i, 0]; py = P[i, 1]; pz = P[i, 2]
            best2 = reach * reach
            found = False
            for k in range(nl):
                dx = lc[k, 0] - px; dy = lc[k, 1] - py; dz = lc[k, 2] - pz
                lb = np.sqrt(dx * dx + dy * dy + dz * dz) - lr[k]
                if lb > 0.0 and lb * lb >= best2:
                    continue
                for t in range(lv[k, 0], lv[k, 1]):
                    d2 = _tri_d2(px, py, pz, v0[t, 0], v0[t, 1], v0[t, 2], v1[t, 0], v1[t, 1], v1[t, 2],
                                 v2[t, 0], v2[t, 1], v2[t, 2])
                    if d2 < best2:
                        best2 = d2; found = True
            out[i] = np.sqrt(best2) if found else np.inf


def prepare(V, T):
    """Estrutura (folhas) da malha, para reusar em winding_prepared / distance_prepared."""
    return _prepare(np.asarray(V, np.float64), np.asarray(T, np.int64))


def winding_prepared(P, prep):
    P = np.ascontiguousarray(P, dtype=np.float64)
    if len(P) == 0 or len(prep[0]) == 0:
        return np.zeros(len(P))
    if HAVE_NUMBA:
        return _wind_nb(P, *prep, BETA)
    return _wind_np(P, *prep, BETA)


def distance_prepared(P, prep, reach):
    """Distância de cada ponto até a superfície; inf se for maior que `reach`."""
    P = np.ascontiguousarray(P, dtype=np.float64)
    n = len(P)
    if n == 0 or len(prep[0]) == 0:
        return np.full(n, np.inf)
    v0, v1, v2, lv, lc, ln, lr = prep
    if HAVE_NUMBA:
        out = np.empty(n)
        _dist_nb(P, v0, v1, v2, lv, lc, lr, float(reach), out)
        return out
    out = np.full(n, np.inf)
    for i in range(n):                      # sem numba: força bruta (raro)
        p = P[i]
        best = float(reach)
        for t in range(len(v0)):
            a, b, c = v0[t], v1[t], v2[t]
            # aproxima pela distância aos vértices e ao centro (suficiente como fallback)
            d = min(np.linalg.norm(p - a), np.linalg.norm(p - b), np.linalg.norm(p - c),
                    np.linalg.norm(p - (a + b + c) / 3.0))
            if d < best:
                best = d
        if best < float(reach):
            out[i] = best
    return out


def _wind_np(P, v0, v1, v2, lv, lc, ln, lr, beta):
    out = np.zeros(len(P))
    for k, (a, b) in enumerate(lv):
        d = lc[k] - P
        d2 = (d * d).sum(1)
        far = d2 > (beta * lr[k]) ** 2
        if far.any():
            dd = d[far]; r3 = d2[far] ** 1.5
            out[far] += (dd @ ln[k]) / r3
        near = np.nonzero(~far)[0]
        if len(near):
            p = P[near][:, None, :]
            A = v0[a:b][None] - p; B = v1[a:b][None] - p; C = v2[a:b][None] - p
            la = np.linalg.norm(A, axis=2); lb = np.linalg.norm(B, axis=2); lc_ = np.linalg.norm(C, axis=2)
            det = np.einsum("ntk,ntk->nt", A, np.cross(B, C))
            div = (la * lb * lc_ + np.einsum("ntk,ntk->nt", A, B) * lc_
                   + np.einsum("ntk,ntk->nt", B, C) * la + np.einsum("ntk,ntk->nt", C, A) * lb)
            out[near] += (2.0 * np.arctan2(det, div)).sum(1)
    return out * INV4PI


def winding(P, V, T):
    """Winding number de cada ponto P (n,3) na malha de vértices V e triângulos T."""
    P = np.ascontiguousarray(P, dtype=np.float64)
    if len(P) == 0 or len(T) == 0:
        return np.zeros(len(P))
    prep = _prepare(np.asarray(V, np.float64), np.asarray(T, np.int64))
    if HAVE_NUMBA:
        return _wind_nb(P, *prep, BETA)
    return _wind_np(P, *prep, BETA)


MAX_CANDIDATES = 1_000_000    # acima disso o passo cresce (Scale perto de 0 não trava o Blender)


def lattice(lo, hi, spacing, stagger=False):
    """Pontos de uma grade (espaçamento por eixo) centrada na caixa [lo, hi]. Com stagger, as camadas
    ímpares em Z andam meio passo em X (como tijolos). Devolve (pontos, passo usado)."""
    sp = np.maximum(np.asarray(spacing, float), 1e-6)
    ext = np.maximum(np.asarray(hi, float) - np.asarray(lo, float), 0.0)
    cnt = np.floor(ext / sp).astype(np.int64) + 1
    tot = float(np.prod(cnt.astype(np.float64)))
    if tot > MAX_CANDIDATES:                    # espaçamento pequeno demais para o tamanho do objeto
        f = (tot / MAX_CANDIDATES) ** (1.0 / 3.0)
        sp = sp * f
        cnt = np.floor(ext / sp).astype(np.int64) + 1
    ctr = (np.asarray(lo, float) + np.asarray(hi, float)) * 0.5
    ax = [(np.arange(c) - (c - 1) * 0.5) * s + m for c, s, m in zip(cnt, sp, ctr)]
    gz, gy, gx = np.meshgrid(ax[2], ax[1], ax[0], indexing="ij")
    if stagger and cnt[2] > 1:
        layer = np.broadcast_to(np.arange(cnt[2])[:, None, None], gx.shape)
        gx = gx + (layer % 2) * sp[0] * 0.5
    return np.stack([gx.ravel(), gy.ravel(), gz.ravel()], 1), sp


def fill_points(V, T, spacing, stagger=False, threshold=0.5):
    """Pontos da grade (no mesmo espaço de V) que ficam dentro da malha."""
    V = np.asarray(V, np.float64)
    if len(V) == 0 or len(T) == 0:
        return np.zeros((0, 3)), np.asarray(spacing, float)
    P, sp = lattice(V.min(0), V.max(0), spacing, stagger)
    w = winding(P, V, T)
    return P[np.abs(w) > threshold], sp
