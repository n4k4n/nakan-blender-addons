"""Recorte de malha triangulada por plano, compilado com numba.

Malha indexada: V (n,3) posições, T (m,3) triângulos, UV (m,3,2) por canto,
M (m,) material, S (m,) smooth. Mantém o lado d = (x−co)·no ≤ 0.

Os pontos de interseção são criados uma vez por ARESTA (chave = par de
vértices), então triângulos vizinhos compartilham o mesmo vértice novo e os
laços de corte fecham de forma exata. A borda da tampa é encontrada como as
arestas de borda que ficam no plano (contagem de uso == 1), o que também
cobre o caso de o plano passar exatamente por vértices.
"""
import numpy as np

try:
    import numba as _nb
    from numba import types as _types
    from numba.typed import Dict as _Dict
    HAVE_NUMBA = True
except Exception:  # pragma: no cover
    HAVE_NUMBA = False


if HAVE_NUMBA:
    @_nb.njit(cache=True)
    def clip_plane(V, T, UV, M, S, co, no, eps):
        """Retorna (V2, T2, UV2, M2, S2, segs, any_cut). segs (k,2): arestas de
        borda no plano, na orientação dos triângulos mantidos."""
        nV = V.shape[0]; nT = T.shape[0]
        d = np.empty(nV)
        for i in range(nV):
            x = (V[i, 0] - co[0]) * no[0] + (V[i, 1] - co[1]) * no[1] + (V[i, 2] - co[2]) * no[2]
            if abs(x) < eps:
                x = 0.0
            d[i] = x
        anyout = False
        for i in range(nV):
            if d[i] > 0.0:
                anyout = True
                break
        if not anyout:
            return V, T, UV, M, S, np.empty((0, 2), np.int64), False
        capV = nV + 3 * nT + 4
        Vn = np.empty((capV, 3)); Vn[:nV] = V
        dn = np.empty(capV); dn[:nV] = d
        nv = nV
        Tn = np.empty((2 * nT + 2, 3), np.int64)
        UVn = np.empty((2 * nT + 2, 3, 2))
        Mn = np.empty(2 * nT + 2, np.int64)
        Sn = np.empty(2 * nT + 2, np.bool_)
        nt = 0
        edge_new = _Dict.empty(key_type=_types.int64, value_type=_types.int64)
        big = np.int64(capV)
        poly = np.empty(4, np.int64)
        puv = np.empty((4, 2))
        for t in range(nT):
            a0 = T[t, 0]; a1 = T[t, 1]; a2 = T[t, 2]
            d0 = d[a0]; d1 = d[a1]; d2 = d[a2]
            if d0 <= 0.0 and d1 <= 0.0 and d2 <= 0.0:
                Tn[nt] = T[t]; UVn[nt] = UV[t]; Mn[nt] = M[t]; Sn[nt] = S[t]; nt += 1
                continue
            if d0 >= 0.0 and d1 >= 0.0 and d2 >= 0.0:
                continue
            k = 0
            for e in range(3):
                ia = T[t, e]; ib = T[t, (e + 1) % 3]
                da = d[ia]; db = d[ib]
                if da <= 0.0:
                    poly[k] = ia; puv[k, 0] = UV[t, e, 0]; puv[k, 1] = UV[t, e, 1]; k += 1
                if (da < 0.0 and db > 0.0) or (da > 0.0 and db < 0.0):
                    lo = ia if ia < ib else ib
                    hi = ib if ia < ib else ia
                    key = lo * big + hi
                    if key in edge_new:
                        nvid = edge_new[key]
                    else:
                        dl = d[lo]; dh = d[hi]
                        s = dl / (dl - dh)
                        for c in range(3):
                            Vn[nv, c] = V[lo, c] + (V[hi, c] - V[lo, c]) * s
                        dn[nv] = 0.0
                        nvid = nv
                        edge_new[key] = nv
                        nv += 1
                    s2 = da / (da - db)
                    poly[k] = nvid
                    puv[k, 0] = UV[t, e, 0] + (UV[t, (e + 1) % 3, 0] - UV[t, e, 0]) * s2
                    puv[k, 1] = UV[t, e, 1] + (UV[t, (e + 1) % 3, 1] - UV[t, e, 1]) * s2
                    k += 1
            for f in range(1, k - 1):
                Tn[nt, 0] = poly[0]; Tn[nt, 1] = poly[f]; Tn[nt, 2] = poly[f + 1]
                UVn[nt, 0] = puv[0]; UVn[nt, 1] = puv[f]; UVn[nt, 2] = puv[f + 1]
                Mn[nt] = M[t]; Sn[nt] = S[t]
                nt += 1
        # compactar vértices usados
        used = np.zeros(nv, np.bool_)
        for t in range(nt):
            for c in range(3):
                used[Tn[t, c]] = True
        remap = np.full(nv, -1, np.int64)
        m = 0
        for i in range(nv):
            if used[i]:
                remap[i] = m; m += 1
        V2 = np.empty((m, 3)); d2a = np.empty(m)
        for i in range(nv):
            if used[i]:
                V2[remap[i]] = Vn[i]; d2a[remap[i]] = dn[i]
        T2 = np.empty((nt, 3), np.int64)
        for t in range(nt):
            for c in range(3):
                T2[t, c] = remap[Tn[t, c]]
        # arestas de borda que ficam no plano
        cnt = _Dict.empty(key_type=_types.int64, value_type=_types.int64)
        bigm = np.int64(m + 1)
        for t in range(nt):
            for e in range(3):
                ia = T2[t, e]; ib = T2[t, (e + 1) % 3]
                if d2a[ia] == 0.0 and d2a[ib] == 0.0:
                    lo = ia if ia < ib else ib
                    hi = ib if ia < ib else ia
                    key = lo * bigm + hi
                    cnt[key] = cnt.get(key, 0) + 1
        segs = np.empty((3 * nt + 1, 2), np.int64)
        ns = 0
        for t in range(nt):
            for e in range(3):
                ia = T2[t, e]; ib = T2[t, (e + 1) % 3]
                if d2a[ia] == 0.0 and d2a[ib] == 0.0:
                    lo = ia if ia < ib else ib
                    hi = ib if ia < ib else ia
                    if cnt[lo * bigm + hi] == 1:
                        segs[ns, 0] = ia; segs[ns, 1] = ib; ns += 1
        return V2, T2, UVn[:nt].copy(), Mn[:nt].copy(), Sn[:nt].copy(), segs[:ns].copy(), True

    @_nb.njit(cache=True)
    def max_dist(V, P):
        r = 0.0
        for i in range(V.shape[0]):
            x = (V[i, 0] - P[0]) ** 2 + (V[i, 1] - P[1]) ** 2 + (V[i, 2] - P[2]) ** 2
            if x > r:
                r = x
        return r ** 0.5


def chain_loops(segs):
    """Arestas de borda (a→b) → laços fechados de índices (orientação da tampa: b→a)."""
    nxt = {}
    for a, b in segs:
        nxt.setdefault(int(b), []).append(int(a))   # invertido: tampa olha para fora
    loops = []
    seen = set()
    for start in list(nxt.keys()):
        if start in seen:
            continue
        loop = [start]
        seen.add(start)
        cur = start
        ok = False
        for _ in range(len(segs) + 1):
            cand = nxt.get(cur)
            if not cand:
                break
            n = cand.pop()
            if n == start:
                ok = True
                break
            if n in seen:
                break
            loop.append(n)
            seen.add(n)
            cur = n
        if ok and len(loop) >= 3:
            loops.append(loop)
    return loops


# ------------------------------------------------------------------ triangulação das tampas
if HAVE_NUMBA:
    @_nb.njit(cache=True)
    def earclip(P, idx):
        """Ear clipping de um polígono simples CCW (P (n,2)), mantendo vértices
        colineares (viram triângulos degenerados, sem rachaduras/T-junctions).
        idx (n,) = índice de cada ponto na malha. Retorna triângulos (n-2,3)."""
        n = P.shape[0]
        out = np.empty((max(n - 2, 0), 3), np.int64)
        if n < 3:
            return out[:0]
        prv = np.empty(n, np.int64); nxt = np.empty(n, np.int64)
        for i in range(n):
            prv[i] = (i - 1) % n; nxt[i] = (i + 1) % n
        alive = n
        cur = 0
        k = 0
        guard = 0
        sx = 0.0
        for i in range(n):
            sx = max(sx, abs(P[i, 0]), abs(P[i, 1]))
        eps = 1e-12 * max(sx * sx, 1e-30)
        while alive > 3 and guard < 4 * n * n:
            guard += 1
            a = prv[cur]; b = cur; c = nxt[cur]
            ax = P[a, 0]; ay = P[a, 1]; bx = P[b, 0]; by = P[b, 1]; cx = P[c, 0]; cy = P[c, 1]
            cr = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
            ear = cr >= -eps
            if ear and cr > eps:
                # nenhum outro vértice estritamente dentro
                j = nxt[c]
                while j != a:
                    px = P[j, 0]; py = P[j, 1]
                    same = (px == ax and py == ay) or (px == bx and py == by) or (px == cx and py == cy)
                    if not same:
                        c1 = (bx - ax) * (py - ay) - (by - ay) * (px - ax)
                        c2 = (cx - bx) * (py - by) - (cy - by) * (px - bx)
                        c3 = (ax - cx) * (py - cy) - (ay - cy) * (px - cx)
                        if c1 > eps and c2 > eps and c3 > eps:
                            ear = False
                            break
                    j = nxt[j]
            if ear or guard > 2 * n * n:
                out[k, 0] = idx[a]; out[k, 1] = idx[b]; out[k, 2] = idx[c]; k += 1
                nxt[a] = c; prv[c] = a
                alive -= 1
                cur = c
            else:
                cur = nxt[cur]
        if alive == 3:
            a = prv[cur]; b = cur; c = nxt[cur]
            out[k, 0] = idx[a]; out[k, 1] = idx[b]; out[k, 2] = idx[c]; k += 1
        return out[:k]


def _area2(P):
    return float(np.sum(P[:, 0] * np.roll(P[:, 1], -1) - np.roll(P[:, 0], -1) * P[:, 1]))


def _inside(pt, P):
    x, y = pt
    inside = False
    n = len(P)
    for i in range(n):
        x1, y1 = P[i]; x2, y2 = P[(i + 1) % n]
        if (y1 > y) != (y2 > y):
            if x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                inside = not inside
    return inside


def _seg_cross(p1, p2, q1, q2):
    def o(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    d1 = o(q1, q2, p1); d2 = o(q1, q2, p2); d3 = o(p1, p2, q1); d4 = o(p1, p2, q2)
    return (d1 > 0) != (d2 > 0) and (d3 > 0) != (d4 > 0)


def _bridge(outer_pts, outer_idx, hole_pts, hole_idx):
    """Junta um furo ao contorno externo por uma ponte visível."""
    h = int(np.argmax(hole_pts[:, 0]))
    hp = hole_pts[h]
    order = np.argsort(np.linalg.norm(outer_pts - hp, axis=1))
    edges_o = [(outer_pts[i], outer_pts[(i + 1) % len(outer_pts)]) for i in range(len(outer_pts))]
    edges_h = [(hole_pts[i], hole_pts[(i + 1) % len(hole_pts)]) for i in range(len(hole_pts))]
    pick = int(order[0])
    for o in order:
        op = outer_pts[o]
        ok = True
        for a, b in edges_o + edges_h:
            if (np.array_equal(a, op) or np.array_equal(b, op) or np.array_equal(a, hp) or np.array_equal(b, hp)):
                continue
            if _seg_cross(hp, op, a, b):
                ok = False
                break
        if ok:
            pick = int(o)
            break
    hr = np.roll(np.arange(len(hole_pts)), -h)
    pts = np.concatenate([outer_pts[:pick + 1], hole_pts[hr], hole_pts[hr[:1]], outer_pts[pick:]])
    idx = np.concatenate([outer_idx[:pick + 1], hole_idx[hr], hole_idx[hr[:1]], outer_idx[pick:]])
    return pts, idx


def triangulate_loops(V, loops, no):
    """Laços (índices em V) num plano de normal `no` → triângulos com normal +no."""
    no = np.asarray(no, dtype=np.float64)
    u = np.cross(no, [0.0, 0.0, 1.0] if abs(no[2]) < 0.9 else [1.0, 0.0, 0.0]); u /= np.linalg.norm(u)
    v = np.cross(no, u)
    polys = []
    for lp in loops:
        idx = np.asarray(lp, dtype=np.int64)
        pts = np.stack([V[idx] @ u, V[idx] @ v], axis=1)
        polys.append((pts, idx, _area2(pts)))
    outers = [p for p in polys if p[2] > 0]
    holes = [p for p in polys if p[2] <= 0]
    if not outers:      # orientação invertida: tudo ao contrário
        outers = [(p[0][::-1].copy(), p[1][::-1].copy(), -p[2]) for p in holes]
        holes = []
    groups = [[o[0], o[1]] for o in outers]
    for hp, hi, _ in holes:
        hp = hp[::-1].copy(); hi = hi[::-1].copy()        # furo vira CCW→ ponte espera CW original
        tgt = None
        for g, (op, oi, a) in enumerate(outers):
            if _inside(hp[0], op):
                if tgt is None or a < outers[tgt][2]:
                    tgt = g
        if tgt is None:
            continue
        op, oi = groups[tgt]
        groups[tgt] = list(_bridge(op, oi, hp[::-1].copy(), hi[::-1].copy()))
    tris = [earclip(np.ascontiguousarray(p), np.ascontiguousarray(i)) for p, i in groups]
    tris = [t for t in tris if len(t)]
    if not tris:
        return np.empty((0, 3), np.int64), u, v
    return np.concatenate(tris), u, v


# ------------------------------------------------------------------ célula inteira compilada
if HAVE_NUMBA:
    @_nb.njit(cache=True, nogil=True)
    def chain_loops_nb(segs):
        """Arestas de borda (a→b) → laços fechados (orientação da tampa: b→a).
        Retorna (índices concatenados, offsets)."""
        k = segs.shape[0]
        nxt = _Dict.empty(key_type=_types.int64, value_type=_types.int64)
        for s in range(k):
            nxt[segs[s, 1]] = segs[s, 0]
        used = _Dict.empty(key_type=_types.int64, value_type=_types.int64)
        flat = np.empty(k + 1, np.int64)
        offs = np.zeros(k + 2, np.int64)
        buf = np.empty(k + 1, np.int64)
        m = 0; nl = 0
        for s in range(k):
            start = segs[s, 1]
            if start in used:
                continue
            cur = start; L = 0; ok = False
            while True:
                if cur in used:
                    break
                used[cur] = 1
                buf[L] = cur; L += 1
                if cur not in nxt:
                    break
                n = nxt[cur]
                if n == start:
                    ok = True
                    break
                cur = n
            if ok and L >= 3:
                flat[m:m + L] = buf[:L]
                m += L; nl += 1
                offs[nl] = m
        return flat[:m], offs[:nl + 1]

    @_nb.njit(cache=True, nogil=True)
    def _area2_nb(P):
        a = 0.0
        n = P.shape[0]
        for i in range(n):
            j = (i + 1) % n
            a += P[i, 0] * P[j, 1] - P[j, 0] * P[i, 1]
        return a

    @_nb.njit(cache=True, nogil=True)
    def _inside_nb(x, y, P):
        inside = False
        n = P.shape[0]
        for i in range(n):
            x1 = P[i, 0]; y1 = P[i, 1]; x2 = P[(i + 1) % n, 0]; y2 = P[(i + 1) % n, 1]
            if (y1 > y) != (y2 > y):
                if x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                    inside = not inside
        return inside

    @_nb.njit(cache=True, nogil=True)
    def _orient(ax, ay, bx, by, cx, cy):
        return (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)

    @_nb.njit(cache=True, nogil=True)
    def _crosses(p1x, p1y, p2x, p2y, q1x, q1y, q2x, q2y):
        d1 = _orient(q1x, q1y, q2x, q2y, p1x, p1y); d2 = _orient(q1x, q1y, q2x, q2y, p2x, p2y)
        d3 = _orient(p1x, p1y, p2x, p2y, q1x, q1y); d4 = _orient(p1x, p1y, p2x, p2y, q2x, q2y)
        return ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0))

    @_nb.njit(cache=True, nogil=True)
    def _bridge_nb(op, oi, hp, hi):
        nh = hp.shape[0]; no_ = op.shape[0]
        h = 0
        for t in range(nh):
            if hp[t, 0] > hp[h, 0]:
                h = t
        hx = hp[h, 0]; hy = hp[h, 1]
        dist = np.empty(no_)
        for t in range(no_):
            dist[t] = (op[t, 0] - hx) ** 2 + (op[t, 1] - hy) ** 2
        order = np.argsort(dist)
        pick = order[0]
        for oo in range(no_):
            o = order[oo]
            ox = op[o, 0]; oy = op[o, 1]
            ok = True
            for t in range(no_):
                ax = op[t, 0]; ay = op[t, 1]; bx = op[(t + 1) % no_, 0]; by = op[(t + 1) % no_, 1]
                if (ax == ox and ay == oy) or (bx == ox and by == oy):
                    continue
                if _crosses(hx, hy, ox, oy, ax, ay, bx, by):
                    ok = False; break
            if ok:
                for t in range(nh):
                    ax = hp[t, 0]; ay = hp[t, 1]; bx = hp[(t + 1) % nh, 0]; by = hp[(t + 1) % nh, 1]
                    if (ax == hx and ay == hy) or (bx == hx and by == hy):
                        continue
                    if _crosses(hx, hy, ox, oy, ax, ay, bx, by):
                        ok = False; break
            if ok:
                pick = o
                break
        n = no_ + nh + 2
        P = np.empty((n, 2)); I = np.empty(n, np.int64)
        k = 0
        for t in range(pick + 1):
            P[k] = op[t]; I[k] = oi[t]; k += 1
        for t in range(nh + 1):
            q = (h + t) % nh
            P[k] = hp[q]; I[k] = hi[q]; k += 1
        for t in range(pick, no_):
            P[k] = op[t]; I[k] = oi[t]; k += 1
        return P[:k], I[:k]

    @_nb.njit(cache=True, nogil=True)
    def triangulate_nb(V, flat, offs, no):
        if abs(no[2]) < 0.9:
            ux = no[1]; uy = -no[0]; uz = 0.0          # no × (0,0,1)
        else:
            ux = 0.0; uy = no[2]; uz = -no[1]          # no × (1,0,0)
        L = (ux * ux + uy * uy + uz * uz) ** 0.5
        ux /= L; uy /= L; uz /= L
        vx = no[1] * uz - no[2] * uy; vy = no[2] * ux - no[0] * uz; vz = no[0] * uy - no[1] * ux
        nl = offs.shape[0] - 1
        pts = []
        ids = []
        areas = np.empty(nl)
        for l in range(nl):
            a = offs[l]; b = offs[l + 1]
            P = np.empty((b - a, 2))
            for t in range(b - a):
                i = flat[a + t]
                P[t, 0] = V[i, 0] * ux + V[i, 1] * uy + V[i, 2] * uz
                P[t, 1] = V[i, 0] * vx + V[i, 1] * vy + V[i, 2] * vz
            pts.append(P); ids.append(flat[a:b].copy())
            areas[l] = _area2_nb(P)
        npos = 0
        for l in range(nl):
            if areas[l] > 0:
                npos += 1
        if npos == 0:     # tudo invertido
            for l in range(nl):
                pts[l] = pts[l][::-1].copy(); ids[l] = ids[l][::-1].copy(); areas[l] = -areas[l]
        gp = []; gi = []; ga = []
        for l in range(nl):
            if areas[l] > 0:
                gp.append(pts[l]); gi.append(ids[l]); ga.append(areas[l])
        for l in range(nl):
            if areas[l] <= 0:
                hp = pts[l]; hi = ids[l]
                tgt = -1
                for g in range(len(gp)):
                    if _inside_nb(hp[0, 0], hp[0, 1], gp[g]):
                        if tgt < 0 or ga[g] < ga[tgt]:
                            tgt = g
                if tgt < 0:
                    continue
                P2, I2 = _bridge_nb(gp[tgt], gi[tgt], hp, hi)
                gp[tgt] = P2; gi[tgt] = I2
        total = 0
        for g in range(len(gp)):
            total += max(gp[g].shape[0] - 2, 0)
        out = np.empty((total, 3), np.int64)
        k = 0
        for g in range(len(gp)):
            tr = earclip(gp[g], gi[g])
            out[k:k + tr.shape[0]] = tr
            k += tr.shape[0]
        return out[:k], np.array([ux, uy, uz]), np.array([vx, vy, vz])

    @_nb.njit(cache=True, nogil=True)
    def fracture_cell(V, T, UV, M, S, P, nbr, nd, gap, eps, inner, closed):
        """Uma célula Voronoi inteira: cortes pelos bissetores (regra de parada) + tampas."""
        R = max_dist(V, P)
        for j in range(nbr.shape[0]):
            if nd[j] * 0.5 - gap * 0.5 >= R:
                break
            Q = nbr[j]
            nx = Q[0] - P[0]; ny = Q[1] - P[1]; nz = Q[2] - P[2]
            Ln = (nx * nx + ny * ny + nz * nz) ** 0.5
            no = np.array([nx / Ln, ny / Ln, nz / Ln])
            co = np.array([(P[0] + Q[0]) * 0.5 - no[0] * gap * 0.5,
                           (P[1] + Q[1]) * 0.5 - no[1] * gap * 0.5,
                           (P[2] + Q[2]) * 0.5 - no[2] * gap * 0.5])
            V, T, UV, M, S, segs, cut = clip_plane(V, T, UV, M, S, co, no, eps)
            if not cut:
                continue
            if T.shape[0] == 0:
                break
            if closed and segs.shape[0] > 0:
                flat, offs = chain_loops_nb(segs)
                if offs.shape[0] > 1:
                    tr, u, v = triangulate_nb(V, flat, offs, no)
                    if tr.shape[0] > 0:
                        sx = 0.0; sy = 0.0; sz = 0.0
                        for t in range(tr.shape[0]):
                            a = tr[t, 0]; b = tr[t, 1]; c = tr[t, 2]
                            e1x = V[b, 0] - V[a, 0]; e1y = V[b, 1] - V[a, 1]; e1z = V[b, 2] - V[a, 2]
                            e2x = V[c, 0] - V[a, 0]; e2y = V[c, 1] - V[a, 1]; e2z = V[c, 2] - V[a, 2]
                            sx += e1y * e2z - e1z * e2y; sy += e1z * e2x - e1x * e2z; sz += e1x * e2y - e1y * e2x
                        if sx * no[0] + sy * no[1] + sz * no[2] < 0:
                            for t in range(tr.shape[0]):
                                tmp = tr[t, 1]; tr[t, 1] = tr[t, 2]; tr[t, 2] = tmp
                        nuv = np.empty((tr.shape[0], 3, 2))
                        for t in range(tr.shape[0]):
                            for c in range(3):
                                i = tr[t, c]
                                nuv[t, c, 0] = V[i, 0] * u[0] + V[i, 1] * u[1] + V[i, 2] * u[2]
                                nuv[t, c, 1] = V[i, 0] * v[0] + V[i, 1] * v[1] + V[i, 2] * v[2]
                        T = np.concatenate((T, tr))
                        UV = np.concatenate((UV, nuv))
                        M = np.concatenate((M, np.full(tr.shape[0], inner, np.int64)))
                        S = np.concatenate((S, np.zeros(tr.shape[0], np.bool_)))
            R = max_dist(V, P)
        return V, T, UV, M, S

    @_nb.njit(parallel=True, fastmath=True, cache=True)
    def winding_nb(pts, V, T):
        n = pts.shape[0]
        out = np.empty(n)
        for i in _nb.prange(n):
            px = pts[i, 0]; py = pts[i, 1]; pz = pts[i, 2]
            s = 0.0
            for t in range(T.shape[0]):
                ax = V[T[t, 0], 0] - px; ay = V[T[t, 0], 1] - py; az = V[T[t, 0], 2] - pz
                bx = V[T[t, 1], 0] - px; by = V[T[t, 1], 1] - py; bz = V[T[t, 1], 2] - pz
                cx = V[T[t, 2], 0] - px; cy = V[T[t, 2], 1] - py; cz = V[T[t, 2], 2] - pz
                la = (ax * ax + ay * ay + az * az) ** 0.5
                lb = (bx * bx + by * by + bz * bz) ** 0.5
                lc = (cx * cx + cy * cy + cz * cz) ** 0.5
                det = ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx) + az * (bx * cy - by * cx)
                den = la * lb * lc + (ax * bx + ay * by + az * bz) * lc + (bx * cx + by * cy + bz * cz) * la \
                    + (cx * ax + cy * ay + cz * az) * lb
                s += np.arctan2(det, den)
            out[i] = s / (2.0 * np.pi)
        return out


if HAVE_NUMBA:
    @_nb.njit(cache=True, nogil=True)
    def clip_surface(V, T, UV, M, S, pco, pno, eps):
        """Corta só a superfície por todos os planos da célula. Retorna a malha e as
        arestas de borda (a→b, orientação dos triângulos) com o plano de cada uma."""
        for k in range(pco.shape[0]):
            V, T, UV, M, S, segs, cut = clip_plane(V, T, UV, M, S, pco[k], pno[k], eps)
            if T.shape[0] == 0:
                break
        nt = T.shape[0]
        m = V.shape[0]
        cnt = _Dict.empty(key_type=_types.int64, value_type=_types.int64)
        big = np.int64(m + 1)
        for t in range(nt):
            for e in range(3):
                a = T[t, e]; b = T[t, (e + 1) % 3]
                lo = a if a < b else b
                hi = b if a < b else a
                key = lo * big + hi
                cnt[key] = cnt.get(key, 0) + 1
        E = np.empty((3 * nt + 1, 2), np.int64)
        EP = np.empty(3 * nt + 1, np.int64)
        ne = 0
        for t in range(nt):
            for e in range(3):
                a = T[t, e]; b = T[t, (e + 1) % 3]
                lo = a if a < b else b
                hi = b if a < b else a
                if cnt[lo * big + hi] == 1:
                    best = -1; bd = 1e30
                    for k in range(pco.shape[0]):
                        da = abs((V[a, 0] - pco[k, 0]) * pno[k, 0] + (V[a, 1] - pco[k, 1]) * pno[k, 1] + (V[a, 2] - pco[k, 2]) * pno[k, 2])
                        db = abs((V[b, 0] - pco[k, 0]) * pno[k, 0] + (V[b, 1] - pco[k, 1]) * pno[k, 1] + (V[b, 2] - pco[k, 2]) * pno[k, 2])
                        if da < eps * 10 and db < eps * 10 and da + db < bd:
                            bd = da + db; best = k
                    E[ne, 0] = a; E[ne, 1] = b; EP[ne] = best; ne += 1
        return V, T, UV, M, S, E[:ne].copy(), EP[:ne].copy()


if HAVE_NUMBA:
    @_nb.njit(cache=True, nogil=True)
    def convex_cell_nb(P, nbr, nd, lo, hi, gap, eps):
        """Poliedro convexo da célula (caixa cortada pelos bissetores, com a regra de
        parada). Retorna (pts concatenados, offsets por face, plane_id, co, no)."""
        MAXF = 128
        MAXV = 64
        F = np.empty((MAXF, MAXV, 3)); FN = np.zeros(MAXF, np.int64)
        FID = np.empty(MAXF, np.int64); FCO = np.empty((MAXF, 3)); FNO = np.empty((MAXF, 3))
        C = np.empty((8, 3))
        k = 0
        for x in range(2):
            for y in range(2):
                for z in range(2):
                    C[k, 0] = lo[0] if x == 0 else hi[0]
                    C[k, 1] = lo[1] if y == 0 else hi[1]
                    C[k, 2] = lo[2] if z == 0 else hi[2]
                    k += 1
        box = np.array([[0, 1, 3, 2], [4, 6, 7, 5], [0, 4, 5, 1], [2, 3, 7, 6], [0, 2, 6, 4], [1, 5, 7, 3]])
        bno = np.array([[-1.0, 0, 0], [1.0, 0, 0], [0, -1.0, 0], [0, 1.0, 0], [0, 0, -1.0], [0, 0, 1.0]])
        nf = 6
        for f in range(6):
            for t in range(4):
                F[f, t] = C[box[f, t]]
            FN[f] = 4; FID[f] = -1 - f; FCO[f] = C[box[f, 0]]; FNO[f] = bno[f]
        R = 0.0
        for t in range(8):
            R = max(R, ((C[t, 0] - P[0]) ** 2 + (C[t, 1] - P[1]) ** 2 + (C[t, 2] - P[2]) ** 2) ** 0.5)
        NF = np.empty((MAXF, MAXV, 3)); NN = np.zeros(MAXF, np.int64)
        NID = np.empty(MAXF, np.int64); NCO = np.empty((MAXF, 3)); NNO = np.empty((MAXF, 3))
        cut = np.empty((MAXF * 4, 3))
        poly = np.empty((MAXV, 3))
        for j in range(nbr.shape[0]):
            if nd[j] * 0.5 - gap * 0.5 >= R:
                break
            Q = nbr[j]
            no = Q - P
            no = no / (no[0] ** 2 + no[1] ** 2 + no[2] ** 2) ** 0.5
            co = (P + Q) * 0.5 - no * (gap * 0.5)
            mx = -1e30
            for f in range(nf):
                for t in range(FN[f]):
                    dd = (F[f, t, 0] - co[0]) * no[0] + (F[f, t, 1] - co[1]) * no[1] + (F[f, t, 2] - co[2]) * no[2]
                    if dd > mx:
                        mx = dd
            if mx <= eps:
                continue
            nn = 0; nc = 0
            for f in range(nf):
                n = FN[f]
                m = 0
                for t in range(n):
                    a = F[f, t]; b = F[f, (t + 1) % n]
                    da = (a[0] - co[0]) * no[0] + (a[1] - co[1]) * no[1] + (a[2] - co[2]) * no[2]
                    db = (b[0] - co[0]) * no[0] + (b[1] - co[1]) * no[1] + (b[2] - co[2]) * no[2]
                    if abs(da) < eps:
                        da = 0.0
                    if abs(db) < eps:
                        db = 0.0
                    if da <= 0.0:
                        if m < MAXV:
                            poly[m] = a; m += 1
                        if da == 0.0 and nc < cut.shape[0]:
                            cut[nc] = a; nc += 1
                    if (da < 0.0 and db > 0.0) or (da > 0.0 and db < 0.0):
                        x = a + (b - a) * (da / (da - db))
                        if m < MAXV:
                            poly[m] = x; m += 1
                        if nc < cut.shape[0]:
                            cut[nc] = x; nc += 1
                if m >= 3 and nn < MAXF - 1:
                    NF[nn, :m] = poly[:m]; NN[nn] = m; NID[nn] = FID[f]; NCO[nn] = FCO[f]; NNO[nn] = FNO[f]
                    nn += 1
            # face nova: pontos de corte sem repetição, ordenados em volta da normal
            uniq = np.empty((nc, 3)); nu = 0
            for t in range(nc):
                dup = False
                for s in range(nu):
                    if abs(uniq[s, 0] - cut[t, 0]) + abs(uniq[s, 1] - cut[t, 1]) + abs(uniq[s, 2] - cut[t, 2]) < eps * 10:
                        dup = True
                        break
                if not dup:
                    uniq[nu] = cut[t]; nu += 1
            if nu >= 3 and nn < MAXF - 1 and nu <= MAXV:
                c = np.zeros(3)
                for t in range(nu):
                    c += uniq[t]
                c /= nu
                u = uniq[0] - c
                u = u / max((u[0] ** 2 + u[1] ** 2 + u[2] ** 2) ** 0.5, 1e-30)
                v = np.array([no[1] * u[2] - no[2] * u[1], no[2] * u[0] - no[0] * u[2], no[0] * u[1] - no[1] * u[0]])
                ang = np.empty(nu)
                for t in range(nu):
                    w = uniq[t] - c
                    ang[t] = np.arctan2(w[0] * v[0] + w[1] * v[1] + w[2] * v[2], w[0] * u[0] + w[1] * u[1] + w[2] * u[2])
                order = np.argsort(ang)
                for t in range(nu):
                    NF[nn, t] = uniq[order[t]]
                NN[nn] = nu; NID[nn] = j; NCO[nn] = co; NNO[nn] = no
                nn += 1
            # trocar
            F, NF = NF, F
            FN, NN = NN, FN
            FID, NID = NID, FID
            FCO, NCO = NCO, FCO
            FNO, NNO = NNO, FNO
            nf = nn
            R = 0.0
            for f in range(nf):
                for t in range(FN[f]):
                    R = max(R, ((F[f, t, 0] - P[0]) ** 2 + (F[f, t, 1] - P[1]) ** 2 + (F[f, t, 2] - P[2]) ** 2) ** 0.5)
        tot = 0
        for f in range(nf):
            tot += FN[f]
        pts = np.empty((tot, 3)); offs = np.zeros(nf + 1, np.int64)
        k = 0
        for f in range(nf):
            pts[k:k + FN[f]] = F[f, :FN[f]]
            k += FN[f]
            offs[f + 1] = k
        return pts, offs, FID[:nf].copy(), FCO[:nf].copy(), FNO[:nf].copy()


if HAVE_NUMBA:
    from numba.typed import List as _List

    @_nb.njit(cache=True, nogil=True)
    def winding_point(px, py, pz, V, T):
        s = 0.0
        for t in range(T.shape[0]):
            ax = V[T[t, 0], 0] - px; ay = V[T[t, 0], 1] - py; az = V[T[t, 0], 2] - pz
            bx = V[T[t, 1], 0] - px; by = V[T[t, 1], 1] - py; bz = V[T[t, 1], 2] - pz
            cx = V[T[t, 2], 0] - px; cy = V[T[t, 2], 1] - py; cz = V[T[t, 2], 2] - pz
            la = (ax * ax + ay * ay + az * az) ** 0.5
            lb = (bx * bx + by * by + bz * bz) ** 0.5
            lc = (cx * cx + cy * cy + cz * cz) ** 0.5
            det = ax * (by * cz - bz * cy) - ay * (bx * cz - bz * cx) + az * (bx * cy - by * cx)
            den = la * lb * lc + (ax * bx + ay * by + az * bz) * lc + (bx * cx + by * cy + bz * cz) * la \
                + (cx * ax + cy * ay + cz * az) * lb
            s += np.arctan2(det, den)
        return s / (2.0 * np.pi)

    @_nb.njit(cache=True, nogil=True)
    def _perim_nb(px, py, F2):
        n = F2.shape[0]
        bd = 1e30; bk = 0.0
        for k in range(n):
            ax = F2[k, 0]; ay = F2[k, 1]
            bx = F2[(k + 1) % n, 0]; by = F2[(k + 1) % n, 1]
            abx = bx - ax; aby = by - ay
            L2 = abx * abx + aby * aby
            t = 0.0
            if L2 > 0:
                t = ((px - ax) * abx + (py - ay) * aby) / L2
                t = min(max(t, 0.0), 1.0)
            qx = ax + abx * t - px; qy = ay + aby * t - py
            dd = qx * qx + qy * qy
            if dd < bd:
                bd = dd; bk = k + t
        return bk % n

    @_nb.njit(cache=True, nogil=True)
    def cell_piece_nb(V0, T0, UV0, M0, S0, P, nbr, nd, lo, hi, gap, eps, inner, closed, nsign, skipcap):
        """Célula inteira compilada: poliedro + corte da superfície + tampas mínimas.

        nsign[j]  : +1/−1 por vizinho; a normal "canônica" do corte (igual dos dois lados
                    da rachadura) é a normal de saída × nsign — usada pelo ruído do corte.
        skipcap[j]: não tampar o corte com esse vizinho (clusters: pedaços que vão se juntar).
        Retorna também CG (plano de cada triângulo de tampa; −1 = superfície) e CN (normais
        canônicas por plano)."""
        pts, offs, fid, fco, fno = convex_cell_nb(P, nbr, nd, lo, hi, gap, eps)
        nfc = fid.shape[0]
        npl = 0
        for f in range(nfc):
            if fid[f] >= 0:
                npl += 1
        pco = np.empty((npl, 3)); pno = np.empty((npl, 3)); pf = np.empty(npl, np.int64)
        k = 0
        for f in range(nfc):
            if fid[f] >= 0:
                pco[k] = fco[f]; pno[k] = fno[f]; pf[k] = f; k += 1
        # só os triângulos que tocam a caixa da célula (a célula é convexa e cabe nela)
        blo0 = pts[:, 0].min() - eps * 10; bhi0 = pts[:, 0].max() + eps * 10
        blo1 = pts[:, 1].min() - eps * 10; bhi1 = pts[:, 1].max() + eps * 10
        blo2 = pts[:, 2].min() - eps * 10; bhi2 = pts[:, 2].max() + eps * 10
        keep = np.empty(T0.shape[0], np.int64); nk = 0
        for t in range(T0.shape[0]):
            a = T0[t, 0]; b = T0[t, 1]; c = T0[t, 2]
            if max(V0[a, 0], V0[b, 0], V0[c, 0]) < blo0 or min(V0[a, 0], V0[b, 0], V0[c, 0]) > bhi0:
                continue
            if max(V0[a, 1], V0[b, 1], V0[c, 1]) < blo1 or min(V0[a, 1], V0[b, 1], V0[c, 1]) > bhi1:
                continue
            if max(V0[a, 2], V0[b, 2], V0[c, 2]) < blo2 or min(V0[a, 2], V0[b, 2], V0[c, 2]) > bhi2:
                continue
            keep[nk] = t; nk += 1
        # célula sem superfície e com a semente dentro: inteira dentro do volume
        allin = nk == 0
        remap = np.full(V0.shape[0], -1, np.int64)
        Vs = np.empty((nk * 3, 3)); nvs = 0
        Ts = np.empty((nk, 3), np.int64); UVs = np.empty((nk, 3, 2)); Ms = np.empty(nk, np.int64)
        Ss = np.empty(nk, np.bool_)
        for q in range(nk):
            t = keep[q]
            for e in range(3):
                vi = T0[t, e]
                if remap[vi] < 0:
                    remap[vi] = nvs; Vs[nvs] = V0[vi]; nvs += 1
                Ts[q, e] = remap[vi]
            UVs[q] = UV0[t]; Ms[q] = M0[t]; Ss[q] = S0[t]
        V, T, UV, M, S, E, EP = clip_surface(Vs[:nvs].copy(), Ts, UVs, Ms, Ss, pco, pno, eps)
        nV = V.shape[0]
        XV = np.empty((nfc * 64 + 8, 3)); nx = 0
        cid = _Dict.empty(key_type=_types.int64, value_type=_types.int64)
        scale = 1.0 / (eps * 100.0)
        capT = _List(); capUV = _List(); capK = _List()
        CN = np.empty((npl, 3))
        for kp in range(npl):
            sg = nsign[fid[pf[kp]]]
            CN[kp, 0] = pno[kp, 0] * sg; CN[kp, 1] = pno[kp, 1] * sg; CN[kp, 2] = pno[kp, 2] * sg
        if closed:
            for kp in range(npl):
                f = pf[kp]
                no = pno[kp]
                if skipcap[fid[f]]:
                    continue
                F = pts[offs[f]:offs[f + 1]]
                nF = F.shape[0]
                if abs(no[2]) < 0.9:
                    u = np.array([no[1], -no[0], 0.0])
                else:
                    u = np.array([0.0, no[2], -no[1]])
                u = u / (u[0] ** 2 + u[1] ** 2 + u[2] ** 2) ** 0.5
                v = np.array([no[1] * u[2] - no[2] * u[1], no[2] * u[0] - no[0] * u[2], no[0] * u[1] - no[1] * u[0]])
                F2 = np.empty((nF, 2))
                for t in range(nF):
                    F2[t, 0] = F[t, 0] * u[0] + F[t, 1] * u[1] + F[t, 2] * u[2]
                    F2[t, 1] = F[t, 0] * v[0] + F[t, 1] * v[1] + F[t, 2] * v[2]
                # arestas deste plano, na direção da tampa (b→a)
                nxt = _Dict.empty(key_type=_types.int64, value_type=_types.int64)
                indeg = _Dict.empty(key_type=_types.int64, value_type=_types.int64)
                ne = 0
                for e in range(E.shape[0]):
                    if EP[e] == kp:
                        a = E[e, 1]; b = E[e, 0]
                        nxt[a] = b
                        indeg[b] = indeg.get(b, 0) + 1
                        if a not in indeg:
                            indeg[a] = 0
                        ne += 1
                used = _Dict.empty(key_type=_types.int64, value_type=_types.int64)
                chains = _List()
                is_open = _List()
                for a in nxt.keys():
                    if indeg[a] == 0 and a not in used:
                        buf = np.empty(ne + 2, np.int64); L = 0; cur = a
                        buf[L] = cur; L += 1; used[cur] = 1
                        while cur in nxt and nxt[cur] not in used:
                            cur = nxt[cur]; buf[L] = cur; L += 1; used[cur] = 1
                        chains.append(buf[:L].copy()); is_open.append(True)
                for a in nxt.keys():
                    if a in used:
                        continue
                    buf = np.empty(ne + 2, np.int64); L = 0; cur = a; ok = False
                    buf[L] = cur; L += 1; used[cur] = 1
                    while cur in nxt:
                        nn_ = nxt[cur]
                        if nn_ == a:
                            ok = True
                            break
                        if nn_ in used:
                            break
                        cur = nn_; buf[L] = cur; L += 1; used[cur] = 1
                    if ok and L >= 3:
                        chains.append(buf[:L].copy()); is_open.append(False)
                    elif L >= 2:
                        chains.append(buf[:L].copy()); is_open.append(True)
                loops = _List()
                nopen = 0
                for c in range(len(chains)):
                    if is_open[c]:
                        nopen += 1
                    else:
                        loops.append(chains[c])
                if nopen > 0:
                    oid = np.empty(nopen, np.int64); st = np.empty(nopen); en = np.empty(nopen)
                    q = 0
                    for c in range(len(chains)):
                        if is_open[c]:
                            ch = chains[c]
                            i0 = ch[0]; i1 = ch[ch.shape[0] - 1]
                            st[q] = _perim_nb(V[i0, 0] * u[0] + V[i0, 1] * u[1] + V[i0, 2] * u[2],
                                              V[i0, 0] * v[0] + V[i0, 1] * v[1] + V[i0, 2] * v[2], F2)
                            en[q] = _perim_nb(V[i1, 0] * u[0] + V[i1, 1] * u[1] + V[i1, 2] * u[2],
                                              V[i1, 0] * v[0] + V[i1, 1] * v[1] + V[i1, 2] * v[2], F2)
                            oid[q] = c; q += 1
                    left = np.ones(nopen, np.bool_)
                    for s0 in range(nopen):
                        if not left[s0]:
                            continue
                        buf = np.empty(ne * 2 + nF * 2 + 8, np.int64); L = 0
                        ci = s0; guard = 0
                        while True:
                            guard += 1
                            left[ci] = False
                            ch = chains[oid[ci]]
                            for t in range(ch.shape[0]):
                                if L < buf.shape[0]:
                                    buf[L] = ch[t]; L += 1
                            se = en[ci]
                            best = 1e30; bci = -1
                            for cj in range(nopen):
                                fwd = (st[cj] - se) % nF
                                if fwd < 1e-12:
                                    fwd = 0.0 if cj != ci else float(nF)
                                if fwd < best:
                                    best = fwd; bci = cj
                            kk = int(np.floor(se)) + 1
                            while (kk - se) < best - 1e-9:
                                p3 = F[kk % nF]
                                key = (np.int64(np.round(p3[0] * scale)) * 73856093) ^ \
                                      (np.int64(np.round(p3[1] * scale)) * 19349663) ^ \
                                      (np.int64(np.round(p3[2] * scale)) * 83492791)
                                if key in cid:
                                    vid = cid[key]
                                else:
                                    XV[nx] = p3; vid = nV + nx; cid[key] = vid; nx += 1
                                if L < buf.shape[0]:
                                    buf[L] = vid; L += 1
                                kk += 1
                            if bci == s0 or bci < 0 or guard > nopen + 2:
                                break
                            ci = bci
                        if L >= 3:
                            loops.append(buf[:L].copy())
                if len(loops) == 0:
                    cx = 0.0; cy = 0.0; cz = 0.0
                    for t in range(nF):
                        cx += F[t, 0]; cy += F[t, 1]; cz += F[t, 2]
                    cx /= nF; cy /= nF; cz /= nF
                    if allin or abs(winding_point(cx, cy, cz, V0, T0)) > 0.5:
                        buf = np.empty(nF, np.int64)
                        for t in range(nF):
                            p3 = F[t]
                            key = (np.int64(np.round(p3[0] * scale)) * 73856093) ^ \
                                  (np.int64(np.round(p3[1] * scale)) * 19349663) ^ \
                                  (np.int64(np.round(p3[2] * scale)) * 83492791)
                            if key in cid:
                                vid = cid[key]
                            else:
                                XV[nx] = p3; vid = nV + nx; cid[key] = vid; nx += 1
                            buf[t] = vid
                        loops.append(buf)
                    else:
                        continue
                Vall = np.concatenate((V, XV[:nx]))
                tot = 0
                for lp in loops:
                    tot += lp.shape[0]
                flat = np.empty(tot, np.int64); off2 = np.zeros(len(loops) + 1, np.int64)
                q = 0
                for l in range(len(loops)):
                    lp = loops[l]
                    flat[q:q + lp.shape[0]] = lp; q += lp.shape[0]; off2[l + 1] = q
                tr, uu, vv = triangulate_nb(Vall, flat, off2, no)
                if tr.shape[0] == 0:
                    continue
                sx = 0.0; sy = 0.0; sz = 0.0
                for t in range(tr.shape[0]):
                    a = tr[t, 0]; b = tr[t, 1]; c = tr[t, 2]
                    e1 = Vall[b] - Vall[a]; e2 = Vall[c] - Vall[a]
                    sx += e1[1] * e2[2] - e1[2] * e2[1]; sy += e1[2] * e2[0] - e1[0] * e2[2]; sz += e1[0] * e2[1] - e1[1] * e2[0]
                if sx * no[0] + sy * no[1] + sz * no[2] < 0:
                    for t in range(tr.shape[0]):
                        tmp = tr[t, 1]; tr[t, 1] = tr[t, 2]; tr[t, 2] = tmp
                nuv = np.empty((tr.shape[0], 3, 2))
                for t in range(tr.shape[0]):
                    for c in range(3):
                        i = tr[t, c]
                        nuv[t, c, 0] = Vall[i, 0] * u[0] + Vall[i, 1] * u[1] + Vall[i, 2] * u[2]
                        nuv[t, c, 1] = Vall[i, 0] * v[0] + Vall[i, 1] * v[1] + Vall[i, 2] * v[2]
                capT.append(tr); capUV.append(nuv); capK.append(kp)
        Vall = np.concatenate((V, XV[:nx]))
        nc = 0
        for t in capT:
            nc += t.shape[0]
        T2 = np.empty((T.shape[0] + nc, 3), np.int64); UV2 = np.empty((T.shape[0] + nc, 3, 2))
        M2 = np.empty(T.shape[0] + nc, np.int64); S2 = np.empty(T.shape[0] + nc, np.bool_)
        CG = np.full(T.shape[0] + nc, -1, np.int64)
        T2[:T.shape[0]] = T; UV2[:T.shape[0]] = UV; M2[:T.shape[0]] = M; S2[:T.shape[0]] = S
        q = T.shape[0]
        for l in range(len(capT)):
            tr = capT[l]
            T2[q:q + tr.shape[0]] = tr; UV2[q:q + tr.shape[0]] = capUV[l]
            M2[q:q + tr.shape[0]] = inner; S2[q:q + tr.shape[0]] = False
            CG[q:q + tr.shape[0]] = capK[l]
            q += tr.shape[0]
        return Vall, T2, UV2, M2, S2, CG, CN


if HAVE_NUMBA:
    @_nb.njit(cache=True)
    def inside_parity_nb(pts, V, T):
        """Dentro/fora para malha FECHADA: conta cruzamentos de um raio +Z, com os
        triângulos numa grade XY (custo ~ triângulos por célula, não total)."""
        nt = T.shape[0]
        n = pts.shape[0]
        out = np.zeros(n, np.bool_)
        if nt == 0:
            return out
        x0 = V[:, 0].min(); x1 = V[:, 0].max(); y0 = V[:, 1].min(); y1 = V[:, 1].max()
        g = max(1, min(256, int(np.sqrt(nt / 4.0))))
        sx = (x1 - x0) / g + 1e-12; sy = (y1 - y0) / g + 1e-12
        cnt = np.zeros(g * g + 1, np.int64)
        tb = np.empty((nt, 4), np.int64)
        for t in range(nt):
            a = T[t, 0]; b = T[t, 1]; c = T[t, 2]
            i0 = int((min(V[a, 0], V[b, 0], V[c, 0]) - x0) / sx); i1 = int((max(V[a, 0], V[b, 0], V[c, 0]) - x0) / sx)
            j0 = int((min(V[a, 1], V[b, 1], V[c, 1]) - y0) / sy); j1 = int((max(V[a, 1], V[b, 1], V[c, 1]) - y0) / sy)
            i0 = min(max(i0, 0), g - 1); i1 = min(max(i1, 0), g - 1); j0 = min(max(j0, 0), g - 1); j1 = min(max(j1, 0), g - 1)
            tb[t, 0] = i0; tb[t, 1] = i1; tb[t, 2] = j0; tb[t, 3] = j1
            for i in range(i0, i1 + 1):
                for j in range(j0, j1 + 1):
                    cnt[i * g + j + 1] += 1
        for k in range(g * g):
            cnt[k + 1] += cnt[k]
        fill = cnt[:-1].copy()
        lst = np.empty(cnt[-1], np.int64)
        for t in range(nt):
            for i in range(tb[t, 0], tb[t, 1] + 1):
                for j in range(tb[t, 2], tb[t, 3] + 1):
                    k = i * g + j
                    lst[fill[k]] = t; fill[k] += 1
        jx = 1.234567e-7 * (x1 - x0 + y1 - y0); jy = 7.654321e-8 * (x1 - x0 + y1 - y0)
        for q in range(n):
            px = pts[q, 0] + jx; py = pts[q, 1] + jy; pz = pts[q, 2]
            if px < x0 or px > x1 or py < y0 or py > y1:
                continue
            i = min(max(int((px - x0) / sx), 0), g - 1); j = min(max(int((py - y0) / sy), 0), g - 1)
            k = i * g + j
            hits = 0
            for e in range(cnt[k], cnt[k + 1]):
                t = lst[e]
                ax = V[T[t, 0], 0]; ay = V[T[t, 0], 1]; az = V[T[t, 0], 2]
                bx = V[T[t, 1], 0]; by = V[T[t, 1], 1]; bz = V[T[t, 1], 2]
                cx = V[T[t, 2], 0]; cy = V[T[t, 2], 1]; cz = V[T[t, 2], 2]
                d = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
                if abs(d) < 1e-30:
                    continue
                l1 = ((by - cy) * (px - cx) + (cx - bx) * (py - cy)) / d
                l2 = ((cy - ay) * (px - cx) + (ax - cx) * (py - cy)) / d
                l3 = 1.0 - l1 - l2
                if l1 < 0.0 or l2 < 0.0 or l3 < 0.0:
                    continue
                if l1 * az + l2 * bz + l3 * cz > pz:
                    hits += 1
            out[q] = (hits & 1) == 1
        return out
