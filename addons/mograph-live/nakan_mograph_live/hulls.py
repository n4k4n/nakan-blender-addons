"""Convex hull de cada pedaço (para o Push Apart preciso), com cache."""
import bmesh
import numpy as np
from mathutils import Vector

from .engine import Hulls

_cache = {}

MAX_HULL_VERTS = 32      # hulls maiores (uma UV Sphere tem ~480) são simplificados para o Push Apart


def _fib_dirs(k):
    i = np.arange(k) + 0.5
    phi = np.arccos(1.0 - 2.0 * i / k)
    th = np.pi * (1.0 + 5 ** 0.5) * i
    return np.stack([np.cos(th) * np.sin(phi), np.sin(th) * np.sin(phi), np.cos(phi)], 1)


def simplify_points(pts, max_verts=MAX_HULL_VERTS):
    """Os pontos mais extremos em direções espalhadas (até max_verts): um hull inscrito no original,
    quase igual para colisão e muito mais leve (o custo do SAT cresce com vértices × faces)."""
    pts = np.asarray(pts, dtype=np.float64)
    if len(pts) <= max_verts:
        return pts
    c = pts.mean(0)
    for k in range(max_verts, 6, -2):
        idx = np.unique(np.argmax((pts - c) @ _fib_dirs(k).T, axis=0))
        if len(idx) <= max_verts:
            return pts[idx]
    return pts[np.unique(np.argmax((pts - c) @ _fib_dirs(8).T, axis=0))]


def hull_of_points(co, simplify=True):
    """co (V,3) → (vértices do hull (H,3), normais das faces (F,3) para fora)."""
    co = np.asarray(co, dtype=np.float64)
    if len(co) < 4:
        lo, hi = co.min(0), co.max(0)
        h = np.maximum((hi - lo) * 0.5, 1e-6)
        b = Hulls.box(h[None])
        return b.pts + (lo + hi) * 0.5, b.nrm
    bm = bmesh.new()
    for p in co:
        bm.verts.new(Vector(p))
    try:
        res = bmesh.ops.convex_hull(bm, input=bm.verts[:], use_existing_faces=False)
        bmesh.ops.delete(bm, geom=list(set(res["geom_interior"]) | set(res["geom_unused"])), context="VERTS")
        # junta faces coplanares → menos eixos para o SAT
        bmesh.ops.dissolve_limit(bm, angle_limit=0.0175, verts=bm.verts[:], edges=bm.edges[:])
        bm.normal_update()
        if not bm.faces:
            raise ValueError
        c = np.array([v.co for v in bm.verts]).mean(0)
        pts = np.array([v.co for v in bm.verts])
        nrm = []
        for f in bm.faces:
            n = np.array(f.normal)
            if np.dot(n, np.array(f.calc_center_median()) - c) < 0:
                n = -n
            nrm.append(n)
        nrm = np.array(nrm)
        # normais repetidas (coplanares que sobraram) não ajudam
        nrm = np.unique(np.round(nrm, 5), axis=0)
        L = np.linalg.norm(nrm, axis=1)
        nrm = nrm[L > 1e-9] / L[L > 1e-9][:, None]
        if len(nrm) < 3:
            raise ValueError("flat hull")
        if simplify and len(pts) > MAX_HULL_VERTS:
            red = simplify_points(pts)
            if len(red) >= 4:
                rp, rn = hull_of_points(red, simplify=False)
                if len(rn) >= 3:
                    return rp, rn
        return pts, nrm
    except Exception:
        lo, hi = co.min(0), co.max(0)
        b = Hulls.box(np.maximum((hi - lo) * 0.5, 1e-6)[None])
        return b.pts + (lo + hi) * 0.5, b.nrm
    finally:
        bm.free()


def piece_hull(key, co):
    """Hull com cache (chave = identidade + checksum da geometria)."""
    ck = (key, len(co), round(float(np.asarray(co).sum()), 6))
    h = _cache.get(ck)
    if h is None:
        h = hull_of_points(co)
        if len(_cache) > 20000:
            _cache.clear()
        _cache[ck] = h
    return h


def build(hull_list):
    """[(pts, nrm)] por pedaço → Hulls."""
    pts = [h[0] for h in hull_list]
    nrm = [h[1] for h in hull_list]
    off = np.concatenate([[0], np.cumsum([len(p) for p in pts])])
    noff = np.concatenate([[0], np.cumsum([len(n) for n in nrm])])
    return Hulls(np.concatenate(pts) if pts else np.zeros((0, 3)), off,
                 np.concatenate(nrm) if nrm else np.zeros((0, 3)), noff)
