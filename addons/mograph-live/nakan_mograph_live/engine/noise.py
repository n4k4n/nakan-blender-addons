"""Ruído de Perlin 3D vetorizado (determinístico por seed)."""
import numpy as np

_GRAD = np.array([[1, 1, 0], [-1, 1, 0], [1, -1, 0], [-1, -1, 0], [1, 0, 1], [-1, 0, 1], [1, 0, -1], [-1, 0, -1],
                  [0, 1, 1], [0, -1, 1], [0, 1, -1], [0, -1, -1], [1, 1, 0], [-1, 1, 0], [0, -1, 1], [0, -1, -1]],
                 dtype=np.float64)
_perm_cache = {}


def _perm(seed):
    p = _perm_cache.get(seed)
    if p is None:
        p = np.random.default_rng([int(seed) & 0xFFFFFFFF, 11]).permutation(256)
        p = np.concatenate([p, p]).astype(np.int64)
        _perm_cache[seed] = p
    return p


def perlin3(x, y, z, seed=0):
    """Valores em ~[-1, 1]."""
    p = _perm(seed)
    xi = np.floor(x).astype(np.int64); yi = np.floor(y).astype(np.int64); zi = np.floor(z).astype(np.int64)
    xf = x - xi; yf = y - yi; zf = z - zi
    xi &= 255; yi &= 255; zi &= 255
    fade = lambda t: t * t * t * (t * (t * 6 - 15) + 10)
    u, v, w = fade(xf), fade(yf), fade(zf)

    def g(ix, iy, iz, dx, dy, dz):
        h = p[p[p[ix] + iy] + iz] & 15
        gr = _GRAD[h]
        return gr[..., 0] * dx + gr[..., 1] * dy + gr[..., 2] * dz
    x1 = (xi + 1) & 255; y1 = (yi + 1) & 255; z1 = (zi + 1) & 255
    n000 = g(xi, yi, zi, xf, yf, zf); n100 = g(x1, yi, zi, xf - 1, yf, zf)
    n010 = g(xi, y1, zi, xf, yf - 1, zf); n110 = g(x1, y1, zi, xf - 1, yf - 1, zf)
    n001 = g(xi, yi, z1, xf, yf, zf - 1); n101 = g(x1, yi, z1, xf - 1, yf, zf - 1)
    n011 = g(xi, y1, z1, xf, yf - 1, zf - 1); n111 = g(x1, y1, z1, xf - 1, yf - 1, zf - 1)
    lerp = lambda a, b, t: a + (b - a) * t
    nx00 = lerp(n000, n100, u); nx10 = lerp(n010, n110, u); nx01 = lerp(n001, n101, u); nx11 = lerp(n011, n111, u)
    return lerp(lerp(nx00, nx10, v), lerp(nx01, nx11, v), w)


try:  # pragma: no cover - depende do ambiente
    import numba as _nb
    HAVE_NUMBA = True
except Exception:  # pragma: no cover
    HAVE_NUMBA = False

if HAVE_NUMBA:
    @_nb.njit(parallel=True, fastmath=True, cache=True)
    def _perlin_numba(q, p, G, ox, oy, oz, out):  # pragma: no cover - testado via paridade
        n = q.shape[0]
        for k in _nb.prange(n):
            x = q[k, 0] + ox; y = q[k, 1] + oy; z = q[k, 2] + oz
            fx = np.floor(x); fy = np.floor(y); fz = np.floor(z)
            xi = int(fx) & 255; yi = int(fy) & 255; zi = int(fz) & 255
            xf = x - fx; yf = y - fy; zf = z - fz
            u = xf * xf * xf * (xf * (xf * 6 - 15) + 10)
            v = yf * yf * yf * (yf * (yf * 6 - 15) + 10)
            w = zf * zf * zf * (zf * (zf * 6 - 15) + 10)
            x1 = (xi + 1) & 255; y1 = (yi + 1) & 255; z1 = (zi + 1) & 255
            acc = np.empty(8)
            c = 0
            for cz in range(2):
                iz = zi if cz == 0 else z1
                dz = zf - cz
                for cy in range(2):
                    iy = yi if cy == 0 else y1
                    dy = yf - cy
                    for cx in range(2):
                        ix = xi if cx == 0 else x1
                        dx = xf - cx
                        h = p[p[p[ix] + iy] + iz] & 15
                        acc[c] = G[h, 0] * dx + G[h, 1] * dy + G[h, 2] * dz
                        c += 1
            a0 = acc[0] + (acc[1] - acc[0]) * u; a1 = acc[2] + (acc[3] - acc[2]) * u
            a2 = acc[4] + (acc[5] - acc[4]) * u; a3 = acc[6] + (acc[7] - acc[6]) * u
            b0 = a0 + (a1 - a0) * v; b1 = a2 + (a3 - a2) * v
            out[k] = b0 + (b1 - b0) * w


def noise3(pts, scale=1.0, seed=0, time=0.0, use_numba=True):
    """Ruído 3D nos pontos (N,3), animado por `time`."""
    q = np.ascontiguousarray(np.asarray(pts, dtype=np.float64) / max(float(scale), 1e-6))
    if use_numba and HAVE_NUMBA and len(q) >= 256:
        out = np.empty(len(q))
        _perlin_numba(q, _perm(seed), _GRAD, time * 0.37, time * 0.21, time * 0.53, out)
        return out
    return perlin3(q[:, 0] + time * 0.37, q[:, 1] + time * 0.21, q[:, 2] + time * 0.53, seed)


# ------------------------------------------------------------------ 4D (W)
_G4 = np.array([[a, b, c, 0] for a in (1, -1) for b in (1, -1) for c in (1, -1)]
               + [[a, b, 0, c] for a in (1, -1) for b in (1, -1) for c in (1, -1)]
               + [[a, 0, b, c] for a in (1, -1) for b in (1, -1) for c in (1, -1)]
               + [[0, a, b, c] for a in (1, -1) for b in (1, -1) for c in (1, -1)], dtype=np.float64)


def _fade(t):
    return t * t * t * (t * (t * 6 - 15) + 10)


def perlin4(x, y, z, w, p):
    """Perlin 4D (numpy). Valores em ~[-1, 1]."""
    cs = [np.floor(c) for c in (x, y, z, w)]
    fi = [(c.astype(np.int64)) & 255 for c in cs]
    fr = [c - f for c, f in zip((x, y, z, w), cs)]
    fd = [_fade(f) for f in fr]
    vals = {}
    for cw in (0, 1):
        for cz in (0, 1):
            for cy in (0, 1):
                for cx in (0, 1):
                    ix = (fi[0] + cx) & 255; iy = (fi[1] + cy) & 255; iz = (fi[2] + cz) & 255; iw = (fi[3] + cw) & 255
                    h = p[p[p[p[ix] + iy] + iz] + iw] & 31
                    g = _G4[h]
                    vals[(cx, cy, cz, cw)] = (g[..., 0] * (fr[0] - cx) + g[..., 1] * (fr[1] - cy)
                                              + g[..., 2] * (fr[2] - cz) + g[..., 3] * (fr[3] - cw))
    lerp = lambda a, b, t: a + (b - a) * t
    out = None
    lw = []
    for cw in (0, 1):
        lz = []
        for cz in (0, 1):
            ly = [lerp(vals[(0, cy, cz, cw)], vals[(1, cy, cz, cw)], fd[0]) for cy in (0, 1)]
            lz.append(lerp(ly[0], ly[1], fd[1]))
        lw.append(lerp(lz[0], lz[1], fd[2]))
    out = lerp(lw[0], lw[1], fd[3])
    return out


if HAVE_NUMBA:
    @_nb.njit(parallel=True, fastmath=True, cache=True)
    def _perlin4_multi_nb(q, perms, G, wv, out):  # pragma: no cover - testado via paridade
        n = q.shape[0]
        m = perms.shape[0]
        for k in _nb.prange(n):
            x = q[k, 0]; y = q[k, 1]; z = q[k, 2]; ww = wv
            fx = np.floor(x); fy = np.floor(y); fz = np.floor(z); fw = np.floor(ww)
            xi = int(fx) & 255; yi = int(fy) & 255; zi = int(fz) & 255; wi = int(fw) & 255
            xf = x - fx; yf = y - fy; zf = z - fz; wf = ww - fw
            u = xf * xf * xf * (xf * (xf * 6 - 15) + 10)
            v = yf * yf * yf * (yf * (yf * 6 - 15) + 10)
            t = zf * zf * zf * (zf * (zf * 6 - 15) + 10)
            s = wf * wf * wf * (wf * (wf * 6 - 15) + 10)
            acc = np.empty(16)
            for j in range(m):
                p = perms[j]
                c = 0
                for cw in range(2):
                    iw = (wi + cw) & 255
                    dw = wf - cw
                    for cz in range(2):
                        iz = (zi + cz) & 255
                        dz = zf - cz
                        for cy in range(2):
                            iy = (yi + cy) & 255
                            dy = yf - cy
                            for cx in range(2):
                                ix = (xi + cx) & 255
                                dx = xf - cx
                                h = p[p[p[p[ix] + iy] + iz] + iw] & 31
                                acc[c] = G[h, 0] * dx + G[h, 1] * dy + G[h, 2] * dz + G[h, 3] * dw
                                c += 1
                r = 0.0
                b0 = 0.0
                for cw in range(2):
                    o = cw * 8
                    a0 = acc[o] + (acc[o + 1] - acc[o]) * u; a1 = acc[o + 2] + (acc[o + 3] - acc[o + 2]) * u
                    a2 = acc[o + 4] + (acc[o + 5] - acc[o + 4]) * u; a3 = acc[o + 6] + (acc[o + 7] - acc[o + 6]) * u
                    c0 = a0 + (a1 - a0) * v; c1 = a2 + (a3 - a2) * v
                    d = c0 + (c1 - c0) * t
                    if cw == 0:
                        b0 = d
                    else:
                        r = b0 + (d - b0) * s
                out[k, j] = r


if HAVE_NUMBA:
    @_nb.njit(parallel=True, cache=True)
    def _xyz_prep_nb(q, perms, h3, fr):  # pragma: no cover - testado via paridade
        """Parte do ruído que não depende de W: hash dos 8 cantos XYZ e frações (por clone)."""
        n = q.shape[0]
        m = perms.shape[0]
        for k in _nb.prange(n):
            fx = np.floor(q[k, 0]); fy = np.floor(q[k, 1]); fz = np.floor(q[k, 2])
            xi = int(fx) & 255; yi = int(fy) & 255; zi = int(fz) & 255
            fr[k, 0] = q[k, 0] - fx; fr[k, 1] = q[k, 1] - fy; fr[k, 2] = q[k, 2] - fz
            for j in range(m):
                p = perms[j]
                c = 0
                for cz in range(2):
                    for cy in range(2):
                        for cx in range(2):
                            h3[k, j, c] = p[p[p[(xi + cx) & 255] + ((yi + cy) & 255)] + ((zi + cz) & 255)]
                            c += 1

    @_nb.njit(inline="always", fastmath=True)
    def _g4(G, h, dx, dy, dz, dw):  # pragma: no cover
        return G[h, 0] * dx + G[h, 1] * dy + G[h, 2] * dz + G[h, 3] * dw

    @_nb.njit(inline="always", fastmath=True)
    def _cube(G, p, h3, k, j, iw, xf, yf, zf, dw, u, v, t):  # pragma: no cover
        a0 = _g4(G, p[h3[k, j, 0] + iw] & 31, xf, yf, zf, dw)
        a1 = _g4(G, p[h3[k, j, 1] + iw] & 31, xf - 1.0, yf, zf, dw)
        a2 = _g4(G, p[h3[k, j, 2] + iw] & 31, xf, yf - 1.0, zf, dw)
        a3 = _g4(G, p[h3[k, j, 3] + iw] & 31, xf - 1.0, yf - 1.0, zf, dw)
        a4 = _g4(G, p[h3[k, j, 4] + iw] & 31, xf, yf, zf - 1.0, dw)
        a5 = _g4(G, p[h3[k, j, 5] + iw] & 31, xf - 1.0, yf, zf - 1.0, dw)
        a6 = _g4(G, p[h3[k, j, 6] + iw] & 31, xf, yf - 1.0, zf - 1.0, dw)
        a7 = _g4(G, p[h3[k, j, 7] + iw] & 31, xf - 1.0, yf - 1.0, zf - 1.0, dw)
        b0 = a0 + (a1 - a0) * u; b1 = a2 + (a3 - a2) * u
        b2 = a4 + (a5 - a4) * u; b3 = a6 + (a7 - a6) * u
        c0 = b0 + (b1 - b0) * v; c1 = b2 + (b3 - b2) * v
        return c0 + (c1 - c0) * t

    @_nb.njit(parallel=True, fastmath=True, cache=True)
    def _w_pass_nb(perms, G, h3, fr, wv, out):  # pragma: no cover - testado via paridade
        n = h3.shape[0]
        m = h3.shape[1]
        fw = np.floor(wv)
        wi = int(fw) & 255
        wf = wv - fw
        s = wf * wf * wf * (wf * (wf * 6 - 15) + 10)
        iw0 = wi; iw1 = (wi + 1) & 255
        for k in _nb.prange(n):
            xf = fr[k, 0]; yf = fr[k, 1]; zf = fr[k, 2]
            u = xf * xf * xf * (xf * (xf * 6 - 15) + 10)
            v = yf * yf * yf * (yf * (yf * 6 - 15) + 10)
            t = zf * zf * zf * (zf * (zf * 6 - 15) + 10)
            for j in range(m):
                p = perms[j]
                d0 = _cube(G, p, h3, k, j, iw0, xf, yf, zf, wf, u, v, t)
                d1 = _cube(G, p, h3, k, j, iw1, xf, yf, zf, wf - 1.0, u, v, t)
                out[k, j] = d0 + (d1 - d0) * s


_xyz_cache = {}     # o mesmo array de pontos/escala/seeds de um frame para o outro: só W muda


def _xyz_prepared(points, scale, seeds):
    import zlib
    pts = np.ascontiguousarray(points, dtype=np.float64)
    key = (id(points), pts.shape, float(scale), tuple(seeds))
    crc = zlib.crc32(pts.view(np.uint8))
    hit = _xyz_cache.get(key)
    if hit is not None and hit[0] == crc:
        return hit[1]
    q = np.ascontiguousarray(pts / max(float(scale), 1e-6))
    perms = np.stack([_perm(sd) for sd in seeds])
    h3 = np.empty((len(q), len(seeds), 8), np.int32)
    fr = np.empty((len(q), 3))
    _xyz_prep_nb(q, perms, h3, fr)
    if len(_xyz_cache) > 16:
        _xyz_cache.clear()
    _xyz_cache[key] = (crc, (perms, h3, fr))
    return perms, h3, fr


def noise4_multi(points, scale, seeds, w, use_numba=True):
    """Ruído 4D nos pontos (N,3) com W, um canal por seed → (N, len(seeds))."""
    if use_numba and HAVE_NUMBA and len(points) >= 64:
        perms, h3, fr = _xyz_prepared(points, scale, seeds)
        out = np.empty((len(fr), len(seeds)))
        _w_pass_nb(perms, _G4, h3, fr, float(w), out)
        return out
    q = np.ascontiguousarray(np.asarray(points, dtype=np.float64) / max(float(scale), 1e-6))
    perms = np.stack([_perm(sd) for sd in seeds])
    wa = np.full(len(q), float(w))
    return np.stack([perlin4(q[:, 0], q[:, 1], q[:, 2], wa, pm) for pm in perms], 1) if len(q) else \
        np.zeros((0, len(seeds)))


def noise3w(points, scale, seed, w):
    """Ruído com uma 4ª dimensão W (Perlin 4D de verdade): o desenho muda no lugar, sem deslizar e
    sem pausas nos inteiros."""
    return noise4_multi(points, scale, [seed], w)[:, 0]
