"""Curvas como polilinha (pontos em ordem): ponto/tangente por parâmetro 0–1 (comprimento de
arco) e o ponto mais perto de cada clone. Usado pelo effector Spline e pelo field Curve."""
import numpy as np


class Polyline:
    __slots__ = ("pts", "s", "tan", "closed", "length")

    def __init__(self, pts, closed=False):
        pts = np.asarray(pts, dtype=np.float64).reshape(-1, 3)
        if closed and len(pts) > 2 and np.allclose(pts[0], pts[-1]):
            pts = pts[:-1]
        if closed and len(pts) > 2:
            pts = np.vstack([pts, pts[:1]])           # fecha: último = primeiro
        self.pts = pts
        self.closed = bool(closed)
        seg = np.linalg.norm(np.diff(pts, axis=0), axis=1) if len(pts) > 1 else np.zeros(0)
        cum = np.concatenate([[0.0], np.cumsum(seg)])
        self.length = float(cum[-1])
        self.s = cum / self.length if self.length > 1e-12 else np.linspace(0.0, 1.0, len(pts))
        if len(pts) > 1:
            d = np.diff(pts, axis=0)
            t = np.vstack([d, d[-1:]])
            if self.closed:
                t[-1] = d[0]
            # tangente no vértice = média dos dois segmentos vizinhos (curva suave)
            tv = t.copy()
            tv[1:-1] = d[:-1] + d[1:]
            if self.closed:
                tv[0] = tv[-1] = d[-1] + d[0]
            n = np.linalg.norm(tv, axis=1, keepdims=True)
            self.tan = tv / np.maximum(n, 1e-12)
        else:
            self.tan = np.tile([1.0, 0.0, 0.0], (len(pts), 1))

    def __len__(self):
        return len(self.pts)

    def wrap(self, t):
        t = np.asarray(t, dtype=np.float64)
        return np.mod(t, 1.0) if self.closed else np.clip(t, 0.0, 1.0)

    def point(self, t):
        t = self.wrap(t)
        return np.stack([np.interp(t, self.s, self.pts[:, k]) for k in range(3)], axis=1)

    def tangent(self, t):
        t = self.wrap(t)
        v = np.stack([np.interp(t, self.s, self.tan[:, k]) for k in range(3)], axis=1)
        return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)

    def nearest(self, P, chunk=512):
        """(parâmetro 0–1, distância) do ponto da curva mais perto de cada ponto P (N,3)."""
        P = np.asarray(P, dtype=np.float64).reshape(-1, 3)
        n = len(P)
        if len(self.pts) < 2:
            d = np.linalg.norm(P - self.pts[:1], axis=1) if len(self.pts) else np.full(n, np.inf)
            return np.zeros(n), d
        a = self.pts[:-1]; b = self.pts[1:]
        ab = b - a
        L2 = np.maximum(np.einsum("ij,ij->i", ab, ab), 1e-24)
        t_out = np.empty(n); d_out = np.empty(n)
        for i0 in range(0, n, chunk):
            p = P[i0:i0 + chunk]
            ap = p[:, None, :] - a[None]
            u = np.clip(np.einsum("nmj,mj->nm", ap, ab) / L2[None], 0.0, 1.0)
            q = a[None] + u[..., None] * ab[None]
            d2 = np.einsum("nmj,nmj->nm", p[:, None, :] - q, p[:, None, :] - q)
            k = np.argmin(d2, axis=1)
            r = np.arange(len(p))
            t_out[i0:i0 + chunk] = self.s[k] + u[r, k] * (self.s[k + 1] - self.s[k])
            d_out[i0:i0 + chunk] = np.sqrt(d2[r, k])
        return t_out, d_out


def chain(co, edges):
    """Vértices e arestas (malha avaliada de uma curva) → lista de (pontos em ordem, fechada).
    Uma entrada por spline; ramificações seguem o primeiro caminho."""
    co = np.asarray(co, dtype=np.float64).reshape(-1, 3)
    edges = np.asarray(edges, dtype=np.int64).reshape(-1, 2)
    if not len(edges):
        return [(co, False)] if len(co) > 1 else []
    adj = {}
    for a, b in edges:
        adj.setdefault(int(a), []).append(int(b))
        adj.setdefault(int(b), []).append(int(a))
    seen = set()
    out = []
    starts = [v for v, nb in adj.items() if len(nb) == 1] + sorted(adj)
    for v0 in starts:
        if v0 in seen:
            continue
        path = [v0]; seen.add(v0)
        prev, cur = None, v0
        closed = False
        while True:
            nxt = [w for w in adj[cur] if w != prev]
            nxt_new = [w for w in nxt if w not in seen]
            if not nxt_new:
                closed = len(path) > 2 and v0 in adj[cur] and prev is not None
                break
            prev, cur = cur, nxt_new[0]
            path.append(cur); seen.add(cur)
        if len(path) > 1:
            out.append((co[path], closed))
    return out
