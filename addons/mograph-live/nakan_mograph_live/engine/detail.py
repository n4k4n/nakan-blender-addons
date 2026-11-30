"""Detalhe do corte (ruído nas faces internas), compilado.

As tampas de cada plano de corte são subdivididas (1→4, nível por plano até as
arestas ficarem menores que `edge`) e deslocadas ao longo da normal canônica do
plano por um ruído 3D de posição. A normal canônica é a mesma dos dois lados da
rachadura, então o calombo de um pedaço encaixa na cavidade do vizinho.

O deslocamento some (fade) perto da borda da tampa, para a tampa continuar
grudada na superfície externa e nas tampas vizinhas: sem buracos.
"""
import numpy as np

try:
    import numba as _nb
    from numba import types as _types
    from numba.typed import Dict as _Dict
    HAVE_NUMBA = True
except Exception:  # pragma: no cover
    _nb = None
    HAVE_NUMBA = False

_GRAD = np.array([[1, 1, 0], [-1, 1, 0], [1, -1, 0], [-1, -1, 0], [1, 0, 1], [-1, 0, 1], [1, 0, -1], [-1, 0, -1],
                  [0, 1, 1], [0, -1, 1], [0, 1, -1], [0, -1, -1], [1, 1, 0], [-1, 1, 0], [0, -1, 1], [0, -1, -1]],
                 dtype=np.float64)


def perm_table(seed):
    p = np.random.default_rng([int(seed) & 0xFFFFFFFF, 23]).permutation(256)
    return np.concatenate([p, p]).astype(np.int64)


if HAVE_NUMBA:
    @_nb.njit(cache=True, nogil=True, fastmath=True)
    def _fade(t):
        return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)

    @_nb.njit(cache=True, nogil=True, fastmath=True)
    def _grad(p, G, ix, iy, iz, dx, dy, dz):
        h = p[p[p[ix] + iy] + iz] & 15
        return G[h, 0] * dx + G[h, 1] * dy + G[h, 2] * dz

    @_nb.njit(cache=True, nogil=True, fastmath=True)
    def perlin_nb(x, y, z, p, G):
        fx = np.floor(x); fy = np.floor(y); fz = np.floor(z)
        xi = int(fx) & 255; yi = int(fy) & 255; zi = int(fz) & 255
        xf = x - fx; yf = y - fy; zf = z - fz
        u = _fade(xf); v = _fade(yf); w = _fade(zf)
        x1 = (xi + 1) & 255; y1 = (yi + 1) & 255; z1 = (zi + 1) & 255
        n000 = _grad(p, G, xi, yi, zi, xf, yf, zf); n100 = _grad(p, G, x1, yi, zi, xf - 1, yf, zf)
        n010 = _grad(p, G, xi, y1, zi, xf, yf - 1, zf); n110 = _grad(p, G, x1, y1, zi, xf - 1, yf - 1, zf)
        n001 = _grad(p, G, xi, yi, z1, xf, yf, zf - 1); n101 = _grad(p, G, x1, yi, z1, xf - 1, yf, zf - 1)
        n011 = _grad(p, G, xi, y1, z1, xf, yf - 1, zf - 1); n111 = _grad(p, G, x1, y1, z1, xf - 1, yf - 1, zf - 1)
        a = n000 + (n100 - n000) * u; b = n010 + (n110 - n010) * u
        c = n001 + (n101 - n001) * u; d = n011 + (n111 - n011) * u
        e = a + (b - a) * v; f = c + (d - c) * v
        return e + (f - e) * w

    @_nb.njit(cache=True, nogil=True, fastmath=True)
    def fbm_nb(x, y, z, p, G, octaves):
        s = 0.0; amp = 1.0; fr = 1.0; tot = 0.0
        for _ in range(octaves):
            s += perlin_nb(x * fr + 17.3, y * fr + 3.1, z * fr + 9.7, p, G) * amp
            tot += amp; amp *= 0.5; fr *= 2.0
        return s / tot * 1.6

    @_nb.njit(cache=True, nogil=True)
    def _seg_dist(px, py, pz, ax, ay, az, bx, by, bz):
        abx = bx - ax; aby = by - ay; abz = bz - az
        L2 = abx * abx + aby * aby + abz * abz
        t = 0.0
        if L2 > 0:
            t = ((px - ax) * abx + (py - ay) * aby + (pz - az) * abz) / L2
            t = min(max(t, 0.0), 1.0)
        qx = ax + abx * t - px; qy = ay + aby * t - py; qz = az + abz * t - pz
        return (qx * qx + qy * qy + qz * qz) ** 0.5

    @_nb.njit(cache=True, nogil=True)
    def detail_piece_nb(V, T, UV, M, S, CG, CN, amp, nscale, perm, G, octaves, edge, maxlev, fadew, smooth_caps):
        """Retorna (V, T, UV, M, S, FG): FG = grupo da face (−1 superfície, k = plano k)."""
        nt = T.shape[0]
        ng = CN.shape[0]
        # nível por plano
        lev = np.zeros(ng, np.int64)
        for t in range(nt):
            g = CG[t]
            if g < 0:
                continue
            for e in range(3):
                a = T[t, e]; b = T[t, (e + 1) % 3]
                L = ((V[a, 0] - V[b, 0]) ** 2 + (V[a, 1] - V[b, 1]) ** 2 + (V[a, 2] - V[b, 2]) ** 2) ** 0.5
                if L > edge:
                    k = int(np.ceil(np.log2(L / edge)))
                    if k > lev[g]:
                        lev[g] = k
        for g in range(ng):
            if lev[g] > maxlev:
                lev[g] = maxlev
        # bordas de cada plano (arestas usadas uma vez dentro do grupo), antes de subdividir
        big = np.int64(V.shape[0] + 1)
        ecount = _Dict.empty(key_type=_types.int64, value_type=_types.int64)
        for t in range(nt):
            g = CG[t]
            if g < 0:
                continue
            for e in range(3):
                a = T[t, e]; b = T[t, (e + 1) % 3]
                lo = min(a, b); hi = max(a, b)
                key = (np.int64(g) * big + lo) * big + hi
                ecount[key] = ecount.get(key, 0) + 1
        nb = 0
        for key in ecount:
            if ecount[key] == 1:
                nb += 1
        BS = np.empty((nb, 2), np.int64); BG = np.empty(nb, np.int64); q = 0
        for key in ecount:
            if ecount[key] == 1:
                hi = key % big; rest = key // big; lo = rest % big; g = rest // big
                BS[q, 0] = lo; BS[q, 1] = hi; BG[q] = g; q += 1
        # subdivisão: cresce as listas
        cap = V.shape[0] + 16
        for t in range(nt):
            if CG[t] >= 0:
                cap += 3 * (4 ** lev[CG[t]])
        V2 = np.empty((cap, 3)); V2[:V.shape[0]] = V; nv = V.shape[0]
        vg = np.full(cap, -1, np.int64)
        mid = _Dict.empty(key_type=_types.int64, value_type=_types.int64)
        tri_cap = nt
        for t in range(nt):
            if CG[t] >= 0:
                tri_cap += 4 ** lev[CG[t]]
        T2 = np.empty((tri_cap, 3), np.int64); UV2 = np.empty((tri_cap, 3, 2)); M2 = np.empty(tri_cap, np.int64)
        S2 = np.empty(tri_cap, np.bool_); FG = np.empty(tri_cap, np.int64)
        no = 0
        for t in range(nt):
            if CG[t] < 0:
                T2[no] = T[t]; UV2[no] = UV[t]; M2[no] = M[t]; S2[no] = S[t]; FG[no] = -1; no += 1
        work = np.empty((tri_cap, 3), np.int64); wuv = np.empty((tri_cap, 3, 2))
        nxt = np.empty((tri_cap, 3), np.int64); nuv = np.empty((tri_cap, 3, 2))
        for t in range(nt):
            g = CG[t]
            if g < 0:
                continue
            nw = 1
            work[0] = T[t]; wuv[0] = UV[t]
            for _l in range(lev[g]):
                nn = 0
                for w in range(nw):
                    a = work[w, 0]; b = work[w, 1]; c = work[w, 2]
                    ids = np.empty(3, np.int64)
                    for e in range(3):
                        x0 = work[w, e]; x1 = work[w, (e + 1) % 3]
                        lo = min(x0, x1); hi = max(x0, x1)
                        key = lo * np.int64(4294967296) + hi
                        if key in mid:
                            ids[e] = mid[key]
                        else:
                            V2[nv] = (V2[x0] + V2[x1]) * 0.5
                            mid[key] = nv; ids[e] = nv; nv += 1
                    mab = ids[0]; mbc = ids[1]; mca = ids[2]
                    ua = wuv[w, 0]; ub = wuv[w, 1]; uc = wuv[w, 2]
                    uab = (ua + ub) * 0.5; ubc = (ub + uc) * 0.5; uca = (uc + ua) * 0.5
                    nxt[nn, 0] = a; nxt[nn, 1] = mab; nxt[nn, 2] = mca
                    nuv[nn, 0] = ua; nuv[nn, 1] = uab; nuv[nn, 2] = uca; nn += 1
                    nxt[nn, 0] = mab; nxt[nn, 1] = b; nxt[nn, 2] = mbc
                    nuv[nn, 0] = uab; nuv[nn, 1] = ub; nuv[nn, 2] = ubc; nn += 1
                    nxt[nn, 0] = mca; nxt[nn, 1] = mbc; nxt[nn, 2] = c
                    nuv[nn, 0] = uca; nuv[nn, 1] = ubc; nuv[nn, 2] = uc; nn += 1
                    nxt[nn, 0] = mab; nxt[nn, 1] = mbc; nxt[nn, 2] = mca
                    nuv[nn, 0] = uab; nuv[nn, 1] = ubc; nuv[nn, 2] = uca; nn += 1
                work, nxt = nxt, work
                wuv, nuv = nuv, wuv
                nw = nn
            for w in range(nw):
                T2[no] = work[w]; UV2[no] = wuv[w]; M2[no] = M[t]; S2[no] = smooth_caps; FG[no] = g; no += 1
                for e in range(3):
                    vi = work[w, e]
                    if vg[vi] == -1:
                        vg[vi] = g
                    elif vg[vi] != g:
                        vg[vi] = -2           # em dois planos: borda
        # vértices também usados pela superfície ficam fixos
        for t in range(no):
            if FG[t] < 0:
                for e in range(3):
                    vg[T2[t, e]] = -2
        # deslocar
        inv = 1.0 / max(nscale, 1e-9)
        for v in range(nv):
            g = vg[v]
            if g < 0:
                continue
            px = V2[v, 0]; py = V2[v, 1]; pz = V2[v, 2]
            dmin = 1e30
            for k in range(nb):
                if BG[k] != g:
                    continue
                a = BS[k, 0]; b = BS[k, 1]
                d = _seg_dist(px, py, pz, V[a, 0], V[a, 1], V[a, 2], V[b, 0], V[b, 1], V[b, 2])
                if d < dmin:
                    dmin = d
            f = min(dmin / max(fadew, 1e-12), 1.0)
            f = f * f * (3.0 - 2.0 * f)
            if f <= 0.0:
                continue
            h = amp * fbm_nb(px * inv, py * inv, pz * inv, perm, G, octaves) * f
            V2[v, 0] = px + CN[g, 0] * h; V2[v, 1] = py + CN[g, 1] * h; V2[v, 2] = pz + CN[g, 2] * h
        return V2[:nv].copy(), T2[:no].copy(), UV2[:no].copy(), M2[:no].copy(), S2[:no].copy(), FG[:no].copy()


def detail_piece(V, T, UV, M, S, CG, CN, amp, nscale, seed=0, octaves=3, edge=None, maxlev=3, fadew=None,
                 smooth_caps=True, perm=None):
    if edge is None:
        edge = nscale * 0.25
    if fadew is None:
        fadew = max(nscale * 0.35, abs(amp) * 2.0)
    if perm is None:
        perm = perm_table(seed)
    return detail_piece_nb(V, T, UV, M, S, CG, np.ascontiguousarray(CN, dtype=np.float64), float(amp),
                           float(nscale), perm, _GRAD, int(octaves), float(edge), int(maxlev), float(fadew),
                           bool(smooth_caps))
