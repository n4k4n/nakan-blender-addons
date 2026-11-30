"""Fratura por célula com tampas mínimas (sem cascata de triângulos).

1. A célula Voronoi é calculada como POLIEDRO CONVEXO (caixa cortada pelos
   bissetores, com a regra de parada).
2. Só a SUPERFÍCIE da malha é cortada pelos planos da célula (compilado).
3. Cada tampa é montada uma vez, no fim: face da célula ∩ interior da malha.
   As curvas de corte (arestas de borda da superfície em cada plano) começam
   e terminam na borda da face; entre o fim de uma curva e o começo da
   próxima, a tampa segue a borda da face, passando pelos cantos da célula.
   Os cantos são vértices compartilhados entre faces vizinhas, e os pontos
   onde a superfície cruza uma aresta da célula são o mesmo vértice nas duas
   tampas: o pedaço sai fechado (watertight).

Cortar tampas trianguladas a cada plano (abordagem anterior) multiplicava os
pontos colineares a cada corte: 233 mil triângulos de tampa em vez de ~3 mil.
"""
import numpy as np

from . import clip as _clip


def _poly_clip(pts, co, no, eps):
    """Sutherland–Hodgman num polígono convexo (lista de pontos 3D). Mantém d ≤ 0.
    Retorna (polígono, pontos de interseção)."""
    n = len(pts)
    if n == 0:
        return [], []
    d = [float(np.dot(p - co, no)) for p in pts]
    d = [0.0 if abs(x) < eps else x for x in d]
    out = []
    cuts = []
    for k in range(n):
        a, b = pts[k], pts[(k + 1) % n]
        da, db = d[k], d[(k + 1) % n]
        if da <= 0:
            out.append(a)
            if da == 0:
                cuts.append(a)
        if (da < 0 < db) or (db < 0 < da):
            x = a + (b - a) * (da / (da - db))
            out.append(x)
            cuts.append(x)
    return out, cuts


def convex_cell(P, nbr, nd, lo, hi, gap, eps):
    """Poliedro da célula: lista de (plane_id, co, no, [pontos CCW vistos de fora]).
    plane_id < 0 = faces da caixa; plane_id = índice do vizinho."""
    x0, y0, z0 = lo; x1, y1, z1 = hi
    C = np.array([[x, y, z] for x in (x0, x1) for y in (y0, y1) for z in (z0, z1)], float)
    # faces da caixa CCW vistas de fora
    box = [(-1, [0, 1, 3, 2], (-1, 0, 0)), (-2, [4, 6, 7, 5], (1, 0, 0)),
           (-3, [0, 4, 5, 1], (0, -1, 0)), (-4, [2, 3, 7, 6], (0, 1, 0)),
           (-5, [0, 2, 6, 4], (0, 0, -1)), (-6, [1, 5, 7, 3], (0, 0, 1))]
    faces = [(pid, C[ix[0]].copy(), np.array(n, float), [C[i].copy() for i in ix]) for pid, ix, n in box]
    R = float(np.linalg.norm(C - P, axis=1).max())
    for j in range(len(nbr)):
        if nd[j] * 0.5 - gap * 0.5 >= R:
            break
        Q = nbr[j]
        no = Q - P; no = no / np.linalg.norm(no)
        co = (P + Q) * 0.5 - no * gap * 0.5
        if max(float(np.dot(p - co, no)) for f in faces for p in f[3]) <= eps:
            continue                                      # plano não corta a célula
        new_faces = []
        cut_pts = []
        for pid, fco, fno, pts in faces:
            poly, cuts = _poly_clip(pts, co, no, eps)
            cut_pts.extend(cuts)
            if len(poly) >= 3:
                new_faces.append((pid, fco, fno, poly))
        if len(cut_pts) >= 3:
            # ordenar os pontos da face nova em volta da normal (CCW visto de fora)
            cp = np.array(cut_pts)
            # tirar duplicados
            keep = []
            for p in cp:
                if not any(np.linalg.norm(p - q) < eps * 10 for q in keep):
                    keep.append(p)
            if len(keep) >= 3:
                cp = np.array(keep)
                c = cp.mean(0)
                u = cp[0] - c; u /= max(np.linalg.norm(u), 1e-30)
                v = np.cross(no, u)
                ang = np.arctan2((cp - c) @ v, (cp - c) @ u)
                new_faces.append((int(j), co, no, [cp[k] for k in np.argsort(ang)]))
        faces = new_faces
        R = float(max(np.linalg.norm(p - P) for f in faces for p in f[3]))
    return faces


def _chains(edges):
    """Arestas dirigidas (na direção da tampa) → cadeias abertas e laços fechados."""
    nxt = {}
    indeg = {}
    for a, b in edges:
        nxt[a] = b
        indeg[b] = indeg.get(b, 0) + 1
        indeg.setdefault(a, indeg.get(a, 0))
    used = set()
    open_c, closed_c = [], []
    for s in list(nxt.keys()):
        if indeg.get(s, 0) == 0 and s not in used:
            ch = [s]; used.add(s); cur = s
            while cur in nxt and nxt[cur] not in used:
                cur = nxt[cur]; ch.append(cur); used.add(cur)
            open_c.append(ch)
    for s in list(nxt.keys()):
        if s in used:
            continue
        ch = [s]; used.add(s); cur = s
        ok = False
        while cur in nxt:
            n = nxt[cur]
            if n == s:
                ok = True
                break
            if n in used:
                break
            ch.append(n); used.add(n); cur = n
        if ok and len(ch) >= 3:
            closed_c.append(ch)
        elif len(ch) >= 2:
            open_c.append(ch)
    return open_c, closed_c


def _perimeter_param(p2, F2):
    """Posição de um ponto na borda do polígono F2 (n,2): k + t (aresta k, fração t)."""
    n = len(F2)
    A = F2; AB = np.roll(F2, -1, axis=0) - F2
    L2 = np.einsum("ij,ij->i", AB, AB)
    t = np.clip(np.einsum("ij,ij->i", p2 - A, AB) / np.where(L2 == 0, 1, L2), 0.0, 1.0)
    dd = np.sum((A + AB * t[:, None] - p2) ** 2, axis=1)
    k = int(np.argmin(dd))
    return (k + float(t[k])) % n


def cell_piece(V0, T0, UV0, M0, S0, P, nbr, nd, lo, hi, gap, eps, inner, closed, inside_fn):
    """Uma célula: retorna (V, T, UV, M, S) do pedaço, ou None."""
    if _clip.HAVE_NUMBA:
        pts, offs, fid, fco, fno = _clip.convex_cell_nb(
            np.ascontiguousarray(P, dtype=np.float64), np.ascontiguousarray(nbr, dtype=np.float64),
            np.ascontiguousarray(nd, dtype=np.float64), np.asarray(lo, dtype=np.float64),
            np.asarray(hi, dtype=np.float64), float(gap), float(eps))
        faces = [(int(fid[f]), fco[f], fno[f], pts[offs[f]:offs[f + 1]]) for f in range(len(fid))]
    else:
        faces = convex_cell(P, nbr, nd, lo, hi, gap, eps)
    planes = [(pid, co, no) for pid, co, no, _ in faces if pid >= 0]
    if not planes:
        return None
    pco = np.array([c for _, c, _ in planes]); pno = np.array([n for _, _, n in planes])
    V, T, UV, M, S, E, EP = _clip.clip_surface(V0, T0, UV0, M0, S0, pco, pno, eps)
    if len(T) == 0 and not closed:
        return None
    # agrupar arestas de borda por plano (direção da tampa: b→a)
    by_plane = {}
    for (a, b), k in zip(E, EP):
        if k >= 0:
            by_plane.setdefault(int(k), []).append((int(b), int(a)))
    extra_V = []
    corner_id = {}

    def corner(p):
        key = tuple(np.round(p / (eps * 100), 0).astype(np.int64))
        i = corner_id.get(key)
        if i is None:
            i = len(V) + len(extra_V)
            extra_V.append(p)
            corner_id[key] = i
        return i

    allV = lambda: np.vstack([V, np.array(extra_V)]) if extra_V else V
    cap_T, cap_UV = [], []
    pid2k = {pid: k for k, (pid, _, _) in enumerate(planes)}
    for pid, co, no, F in faces:
        if pid < 0 or not closed:
            continue
        k = pid2k[pid]
        u = np.cross(no, [0.0, 0.0, 1.0] if abs(no[2]) < 0.9 else [1.0, 0.0, 0.0]); u /= np.linalg.norm(u)
        v = np.cross(no, u)
        F = np.array(F)
        F2 = np.stack([F @ u, F @ v], 1)
        edges = by_plane.get(k, [])
        open_c, closed_c = _chains(edges)
        loops = [list(c) for c in closed_c]
        if open_c:
            Vall = allV()
            starts = [(_perimeter_param(np.array([Vall[c[0]] @ u, Vall[c[0]] @ v]), F2), ci) for ci, c in enumerate(open_c)]
            ends = [_perimeter_param(np.array([Vall[c[-1]] @ u, Vall[c[-1]] @ v]), F2) for c in open_c]
            nF = len(F2)
            left = set(range(len(open_c)))
            while left:
                c0 = min(left)
                loop = []
                ci = c0
                guard = 0
                while True:
                    guard += 1
                    left.discard(ci)
                    loop.extend(open_c[ci])
                    s_end = ends[ci]
                    # próxima cadeia: menor avanço (CCW) a partir do fim
                    best, bci = 1e30, None
                    for s_st, cj in starts:
                        fwd = (s_st - s_end) % nF
                        if fwd < 1e-12 and cj != ci:
                            fwd = 0.0
                        elif fwd < 1e-12:
                            fwd = nF
                        if fwd < best:
                            best, bci = fwd, cj
                    # cantos entre s_end e o próximo começo
                    kk = int(np.floor(s_end)) + 1
                    while (kk - s_end) < best - 1e-9:
                        loop.append(corner(F[kk % nF]))
                        kk += 1
                    if bci == c0 or bci is None or guard > len(open_c) + 2:
                        break
                    ci = bci
                if len(loop) >= 3:
                    loops.append(loop)
        if not loops:
            # nenhuma curva neste plano: a face inteira está dentro ou fora da malha
            if inside_fn(F.mean(0)):
                loops = [[corner(p) for p in F]]
            else:
                continue
        Vall = allV()
        flat = np.array([i for lp in loops for i in lp], np.int64)
        offs = np.concatenate([[0], np.cumsum([len(lp) for lp in loops])]).astype(np.int64)
        tr, uu, vv = _clip.triangulate_nb(np.ascontiguousarray(Vall), flat, offs, np.ascontiguousarray(no))
        if not len(tr):
            continue
        e1 = Vall[tr[:, 1]] - Vall[tr[:, 0]]; e2 = Vall[tr[:, 2]] - Vall[tr[:, 0]]
        if float(np.cross(e1, e2).sum(0) @ no) < 0:
            tr = tr[:, ::-1].copy()
        Pt = Vall[tr]
        cap_T.append(tr); cap_UV.append(np.stack([Pt @ u, Pt @ v], -1))
    if not cap_T and len(T) == 0:
        return None
    Vall = allV()
    if cap_T:
        CT = np.concatenate(cap_T)
        T = np.concatenate([T, CT]); UV = np.concatenate([UV, np.concatenate(cap_UV)])
        M = np.concatenate([M, np.full(len(CT), inner, np.int64)]); S = np.concatenate([S, np.zeros(len(CT), bool)])
    return Vall, T, UV, M, S
