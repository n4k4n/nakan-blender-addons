"""Núcleos compilados (numba) dos effectors: aplicar Position/Rotation/Scale e o ruído de 7 canais
numa passada só, sem arrays temporários. Sem numba, quem chama usa o caminho numpy."""
import numpy as np

try:  # pragma: no cover - depende do ambiente
    import numba as _nb
    HAVE_NUMBA = True
except Exception:  # pragma: no cover
    HAVE_NUMBA = False

MIN_N = 256      # abaixo disso o numpy já é instantâneo


if HAVE_NUMBA:
    @_nb.njit(parallel=True, fastmath=True, cache=True)
    def _apply_nb(pos, rot, scl, w, vp, vr, vs, uniform, op, orr, os_):  # pragma: no cover
        n = pos.shape[0]
        sp = 1 if vp.shape[0] > 1 else 0
        sr = 1 if vr.shape[0] > 1 else 0
        ss = 1 if vs.shape[0] > 1 else 0
        for i in _nb.prange(n):
            wi = w[i]
            kp = i * sp
            kr = i * sr
            ks = i * ss
            op[i, 0] = pos[i, 0] + vp[kp, 0] * wi
            op[i, 1] = pos[i, 1] + vp[kp, 1] * wi
            op[i, 2] = pos[i, 2] + vp[kp, 2] * wi
            ex = vr[kr, 0] * wi * 0.5; ey = vr[kr, 1] * wi * 0.5; ez = vr[kr, 2] * wi * 0.5
            aw = rot[i, 0]; ax = rot[i, 1]; ay = rot[i, 2]; az = rot[i, 3]
            if ex != 0.0 or ey != 0.0 or ez != 0.0:
                cx = np.cos(ex); sx = np.sin(ex); cy = np.cos(ey); sy = np.sin(ey); cz = np.cos(ez); sz = np.sin(ez)
                bw = cz * cy * cx + sz * sy * sx
                bx = cz * cy * sx - sz * sy * cx
                by = cz * sy * cx + sz * cy * sx
                bz = sz * cy * cx - cz * sy * sx
                orr[i, 0] = aw * bw - ax * bx - ay * by - az * bz
                orr[i, 1] = aw * bx + ax * bw + ay * bz - az * by
                orr[i, 2] = aw * by - ax * bz + ay * bw + az * bx
                orr[i, 3] = aw * bz + ax * by - ay * bx + az * bw
            else:
                orr[i, 0] = aw; orr[i, 1] = ax; orr[i, 2] = ay; orr[i, 3] = az
            if uniform:
                f = 1.0 + (vs[ks, 0] - 1.0) * wi
                os_[i, 0] = scl[i, 0] * f; os_[i, 1] = scl[i, 1] * f; os_[i, 2] = scl[i, 2] * f
            else:
                os_[i, 0] = scl[i, 0] * (1.0 + (vs[ks, 0] - 1.0) * wi)
                os_[i, 1] = scl[i, 1] * (1.0 + (vs[ks, 1] - 1.0) * wi)
                os_[i, 2] = scl[i, 2] * (1.0 + (vs[ks, 2] - 1.0) * wi)

    @_nb.njit(inline="always")
    def _perlin1(x, y, z, p, G):  # pragma: no cover
        fx = np.floor(x); fy = np.floor(y); fz = np.floor(z)
        xi = int(fx) & 255; yi = int(fy) & 255; zi = int(fz) & 255
        xf = x - fx; yf = y - fy; zf = z - fz
        u = xf * xf * xf * (xf * (xf * 6 - 15) + 10)
        v = yf * yf * yf * (yf * (yf * 6 - 15) + 10)
        w = zf * zf * zf * (zf * (zf * 6 - 15) + 10)
        x1 = (xi + 1) & 255; y1 = (yi + 1) & 255; z1 = (zi + 1) & 255
        h = p[p[p[xi] + yi] + zi] & 15; n000 = G[h, 0] * xf + G[h, 1] * yf + G[h, 2] * zf
        h = p[p[p[x1] + yi] + zi] & 15; n100 = G[h, 0] * (xf - 1) + G[h, 1] * yf + G[h, 2] * zf
        h = p[p[p[xi] + y1] + zi] & 15; n010 = G[h, 0] * xf + G[h, 1] * (yf - 1) + G[h, 2] * zf
        h = p[p[p[x1] + y1] + zi] & 15; n110 = G[h, 0] * (xf - 1) + G[h, 1] * (yf - 1) + G[h, 2] * zf
        h = p[p[p[xi] + yi] + z1] & 15; n001 = G[h, 0] * xf + G[h, 1] * yf + G[h, 2] * (zf - 1)
        h = p[p[p[x1] + yi] + z1] & 15; n101 = G[h, 0] * (xf - 1) + G[h, 1] * yf + G[h, 2] * (zf - 1)
        h = p[p[p[xi] + y1] + z1] & 15; n011 = G[h, 0] * xf + G[h, 1] * (yf - 1) + G[h, 2] * (zf - 1)
        h = p[p[p[x1] + y1] + z1] & 15; n111 = G[h, 0] * (xf - 1) + G[h, 1] * (yf - 1) + G[h, 2] * (zf - 1)
        a0 = n000 + (n100 - n000) * u; a1 = n010 + (n110 - n010) * u
        a2 = n001 + (n101 - n001) * u; a3 = n011 + (n111 - n011) * u
        b0 = a0 + (a1 - a0) * v; b1 = a2 + (a3 - a2) * v
        return b0 + (b1 - b0) * w

    @_nb.njit(parallel=True, fastmath=True, cache=True)
    def _noise_multi_nb(q, perms, G, ox, oy, oz, out):  # pragma: no cover
        n = q.shape[0]; k = perms.shape[0]
        for i in _nb.prange(n):
            x = q[i, 0] + ox; y = q[i, 1] + oy; z = q[i, 2] + oz
            for c in range(k):
                out[i, c] = _perlin1(x, y, z, perms[c], G)


def apply_values(pos, rot, scl, w, vp, vr, vs, uniform):
    """Mesmo resultado de effectors._apply_values (vp/vr/vs (N,3) ou (1,3)), compilado. None = use numpy."""
    n = len(pos)
    if not HAVE_NUMBA or n < MIN_N:
        return None
    f = np.ascontiguousarray
    vp = f(np.asarray(vp, np.float64).reshape(-1, 3)); vr = f(np.asarray(vr, np.float64).reshape(-1, 3))
    vs = f(np.asarray(vs, np.float64).reshape(-1, 3))
    op = np.empty((n, 3)); orr = np.empty((n, 4)); os_ = np.empty((n, 3))
    _apply_nb(f(pos, dtype=np.float64), f(rot, dtype=np.float64), f(scl, dtype=np.float64),
              f(w, dtype=np.float64), vp, vr, vs, bool(uniform), op, orr, os_)
    return op, orr, os_


def noise_multi(pts, scale, seeds, time):
    """Vários canais de ruído (um por seed) numa passada: (N, len(seeds)). None = use numpy."""
    if not HAVE_NUMBA or len(pts) < MIN_N:
        return None
    from .noise import _perm, _GRAD
    q = np.ascontiguousarray(np.asarray(pts, dtype=np.float64) / max(float(scale), 1e-6))
    perms = np.ascontiguousarray(np.stack([_perm(s) for s in seeds]))
    out = np.empty((len(q), len(seeds)))
    _noise_multi_nb(q, perms, _GRAD, time * 0.37, time * 0.21, time * 0.53, out)
    return out
