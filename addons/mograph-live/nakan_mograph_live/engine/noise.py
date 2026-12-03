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


def noise3w(points, scale, seed, w):
    """Ruído com uma 4ª dimensão W: o desenho muda no lugar (sem deslizar). Mistura suave entre
    dois campos de seeds vizinhas; W inteiro = um campo só."""
    w = float(w)
    k0 = int(np.floor(w)); fr = w - k0
    a = noise3(points, scale, seed + 7919 * k0, 0.0)
    if fr <= 1e-6:
        return a
    t = fr * fr * (3.0 - 2.0 * fr)
    return a + (noise3(points, scale, seed + 7919 * (k0 + 1), 0.0) - a) * t
