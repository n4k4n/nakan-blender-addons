# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional compiled kernels (numba) for the surface filters.

numba is not shipped with this add-on. When it can be imported (for example because
another extension, such as Nakan MoGraph Live, installed it), the heavy loops of the
surface blur and distort run compiled and on all CPU cores. Without it, the numpy code
in __init__.py does the same work, only slower. Set NAKAN_NO_NUMBA=1 to test without it.
"""

import os

HAVE = False
nb = None
if not os.environ.get("NAKAN_NO_NUMBA"):
    try:
        import numba as nb  # noqa: F401
        HAVE = True
    except Exception:
        HAVE = False

if HAVE:
    import numpy as np

    _opts = dict(parallel=True, cache=True, fastmath=True, nogil=True)

    @nb.njit(**_opts)
    def gauss_axis(V, nxt, prv, w1, k):
        """One separable Gaussian pass along neighbor chains.
        V: (C, nD+1) planar values (last column = 0). nxt/prv: (nD+1,) neighbor index
        (nD = none). Returns the filtered values, same shape."""
        C, n1 = V.shape
        nD = n1 - 1
        out = np.zeros_like(V)
        for i in nb.prange(nD):
            for c in range(C):
                out[c, i] = w1[k] * V[c, i]
            ip = np.intp(i)
            im = np.intp(i)
            for o in range(1, k + 1):
                ip = nxt[ip]
                im = prv[im]
                wp = w1[k + o]
                wm = w1[k - o]
                for c in range(C):
                    out[c, i] += wp * V[c, ip] + wm * V[c, im]
        return out

    @nb.njit(**_opts)
    def readback(V, cidx, binv, f):
        """Trilinear read back. cidx: (U, 8) node of each corner of each lattice cell
        (order dx, dy, dz in 0/1 with dz fastest). Returns (N, C)."""
        C = V.shape[0]
        N = len(binv)
        out = np.empty((N, C), np.float32)
        for p in nb.prange(N):
            fx, fy, fz = f[p, 0], f[p, 1], f[p, 2]
            b = binv[p]
            a = np.zeros(C, np.float32)
            j = 0
            for dx in range(2):
                wx = fx if dx else 1.0 - fx
                for dy in range(2):
                    wy = fy if dy else 1.0 - fy
                    for dz in range(2):
                        wz = fz if dz else 1.0 - fz
                        w = wx * wy * wz
                        n = cidx[b, j]
                        for c in range(C):
                            a[c] += w * V[c, n]
                        j += 1
            for c in range(C):
                out[p, c] = a[c]
        return out

    @nb.njit(**_opts)
    def sample_level(keys, S, origin, c, dims, q, idx, out, done):
        """Trilinear read of the summed paint S (U, C+1) of one sampler level (sorted
        cell keys) at the points q[idx]. Writes out / done for the points with paint."""
        Cp = S.shape[1]
        C = Cp - 1
        DZ = dims[2]
        DYZ = dims[1] * dims[2]
        nk = len(keys)
        for t in nb.prange(len(idx)):
            i = idx[t]
            gx = (q[i, 0] - origin[0]) / c - 0.5
            gy = (q[i, 1] - origin[1]) / c - 0.5
            gz = (q[i, 2] - origin[2]) / c - 0.5
            bx = int(np.floor(gx)); by = int(np.floor(gy)); bz = int(np.floor(gz))
            fx = gx - bx; fy = gy - by; fz = gz - bz
            bx = min(max(bx, 0), dims[0] - 1)
            by = min(max(by, 0), dims[1] - 1)
            bz = min(max(bz, 0), dims[2] - 1)
            base = (bx * dims[1] + by) * dims[2] + bz
            a = np.zeros(Cp, np.float32)
            for dx in range(2):
                wx = fx if dx else 1.0 - fx
                for dy in range(2):
                    wy = fy if dy else 1.0 - fy
                    for dz in range(2):
                        wz = fz if dz else 1.0 - fz
                        key = base + dx * DYZ + dy * DZ + dz
                        lo = 0
                        hi = nk
                        while lo < hi:
                            m = (lo + hi) >> 1
                            if keys[m] < key:
                                lo = m + 1
                            else:
                                hi = m
                        if lo < nk and keys[lo] == key:
                            w = wx * wy * wz
                            for ch in range(Cp):
                                a[ch] += w * S[lo, ch]
            if a[C] > 1e-6:
                for ch in range(C):
                    out[i, ch] = a[ch] / a[C]
                done[i] = True

    @nb.njit(fastmath=True, cache=True, inline="always")
    def _grad(h, x, y, z):
        h &= 15
        if h == 0:
            return x + y
        if h == 1:
            return -x + y
        if h == 2:
            return x - y
        if h == 3:
            return -x - y
        if h == 4:
            return x + z
        if h == 5:
            return -x + z
        if h == 6:
            return x - z
        if h == 7:
            return -x - z
        if h == 8:
            return y + z
        if h == 9:
            return -y + z
        if h == 10:
            return y - z
        if h == 11:
            return -y - z
        if h == 12:
            return x + y
        if h == 13:
            return -x + y
        if h == 14:
            return -y + z
        return -y - z

    @nb.njit(fastmath=True, cache=True)
    def _perlin(px, py, pz, perm):
        fx = np.floor(px); fy = np.floor(py); fz = np.floor(pz)
        X = int(fx) & 255; Y = int(fy) & 255; Z = int(fz) & 255
        x = px - fx; y = py - fy; z = pz - fz
        u = x * x * x * (x * (x * 6 - 15) + 10)
        v = y * y * y * (y * (y * 6 - 15) + 10)
        w = z * z * z * (z * (z * 6 - 15) + 10)
        A = perm[X]; B = perm[X + 1]
        AA = perm[A + Y]; AB = perm[A + Y + 1]; BA = perm[B + Y]; BB = perm[B + Y + 1]
        g000 = _grad(perm[AA + Z], x, y, z)
        g100 = _grad(perm[BA + Z], x - 1, y, z)
        g010 = _grad(perm[AB + Z], x, y - 1, z)
        g110 = _grad(perm[BB + Z], x - 1, y - 1, z)
        g001 = _grad(perm[AA + Z + 1], x, y, z - 1)
        g101 = _grad(perm[BA + Z + 1], x - 1, y, z - 1)
        g011 = _grad(perm[AB + Z + 1], x, y - 1, z - 1)
        g111 = _grad(perm[BB + Z + 1], x - 1, y - 1, z - 1)
        x00 = g000 + u * (g100 - g000)
        x10 = g010 + u * (g110 - g010)
        x01 = g001 + u * (g101 - g001)
        x11 = g011 + u * (g111 - g011)
        y0 = x00 + v * (x10 - x00)
        y1 = x01 + v * (x11 - x01)
        return y0 + w * (y1 - y0)

    @nb.njit(**_opts)
    def fbm_vector(p, octaves, perm, offs):
        """Same noise as __init__._fbm_vector (3 Perlin channels, octaves)."""
        N = p.shape[0]
        out = np.zeros((N, 3), np.float32)
        total = 0.0
        amp = 1.0
        for _ in range(max(1, octaves)):
            total += amp
            amp *= 0.5
        for i in nb.prange(N):
            amp = 1.0
            freq = 1.0
            for _o in range(max(1, octaves)):
                for c in range(3):
                    out[i, c] += amp * _perlin(p[i, 0] * freq + offs[c, 0], p[i, 1] * freq + offs[c, 1],
                                               p[i, 2] * freq + offs[c, 2], perm)
                amp *= 0.5
                freq *= 2.0
            for c in range(3):
                out[i, c] = out[i, c] / total * 1.8
        return out

    @nb.njit(**_opts)
    def brick_split(q, DYZ, DZ, BY, BZ, B):
        """Cell key -> (8x8x8 block id, index inside the block)."""
        n = len(q)
        bl = np.empty(n, np.int64)
        loc = np.empty(n, np.int64)
        for i in nb.prange(n):
            v = q[i]
            x = v // DYZ
            r = v - x * DYZ
            y = r // DZ
            z = r - y * DZ
            bl[i] = ((x // B) * BY + (y // B)) * BZ + (z // B)
            loc[i] = ((x % B) * B + (y % B)) * B + (z % B)
        return bl, loc

    @nb.njit(**_opts)
    def brick_find(q, DYZ, DZ, BY, BZ, B, bmap, cmap):
        n = len(q)
        out = np.zeros(n, np.int64)
        ok = np.zeros(n, np.bool_)
        B3 = B * B * B
        nb_ = len(bmap)
        for i in nb.prange(n):
            v = q[i]
            x = v // DYZ
            r = v - x * DYZ
            y = r // DZ
            z = r - y * DZ
            b = ((x // B) * BY + (y // B)) * BZ + (z // B)
            if b < 0 or b >= nb_:
                continue
            s = bmap[b]
            if s < 0:
                continue
            c = cmap[s * B3 + ((x % B) * B + (y % B)) * B + (z % B)]
            if c >= 0:
                out[i] = c
                ok[i] = True
        return out, ok

    @nb.njit(cache=True, fastmath=False, nogil=True)
    def surface_sample(order, m, uvp, P, NV, sel_only, sel, w, h, covered, selcov, pos, nrm,
                       want_normals):
        """Same sampling as __init__._surface_sample: every triangle is sampled on a
        barycentric lattice of m subdivisions; each sample writes its pixel. order: the
        triangles in processing order. sel_only: second pass that only writes the
        selected triangles (they win on border pixels)."""
        for t in order:
            if sel_only and not sel[t]:
                continue
            mv = m[t]
            inv = 1.0 / mv
            for i in range(mv + 1):
                for j in range(mv + 1 - i):
                    b1 = np.float32(i * inv)
                    b2 = np.float32(j * inv)
                    b0 = np.float32(1.0) - b1 - b2
                    pu = b0 * uvp[t, 0, 0] + b1 * uvp[t, 1, 0] + b2 * uvp[t, 2, 0]
                    pv = b0 * uvp[t, 0, 1] + b1 * uvp[t, 1, 1] + b2 * uvp[t, 2, 1]
                    px = int(np.floor(pu)) % w
                    py = int(np.floor(pv)) % h
                    k = py * w + px
                    for c in range(3):
                        pos[k, c] = b0 * P[t, 0, c] + b1 * P[t, 1, c] + b2 * P[t, 2, c]
                    if want_normals:
                        for c in range(3):
                            nrm[k, c] = b0 * NV[t, 0, c] + b1 * NV[t, 1, c] + b2 * NV[t, 2, c]
                    covered[k] = True
                    if sel[t]:
                        selcov[k] = True
