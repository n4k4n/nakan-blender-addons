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


def noise3(pts, scale=1.0, seed=0, time=0.0):
    """Ruído 3D nos pontos (N,3), animado por `time`."""
    q = np.asarray(pts, dtype=np.float64) / max(float(scale), 1e-6)
    return perlin3(q[:, 0] + time * 0.37, q[:, 1] + time * 0.21, q[:, 2] + time * 0.53, seed)
