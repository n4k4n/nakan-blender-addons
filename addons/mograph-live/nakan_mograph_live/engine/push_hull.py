"""Push Apart unificado (substitui o Explosion).

Um slider só: Distance = folga entre as formas reais dos clones (convex hull).
Distance 0 deixa pedaços encostados como estão; aumentar abre folgas iguais
entre eles, o que funciona como explosão. Os eixos (Both/Positive/Negative/
Off + Influence) restringem para onde os clones podem andar.

Colisão: teste de eixo separador (SAT) entre os hulls, com as normais das
faces dos dois hulls + a direção centro→centro + os eixos do mundo. Sem os
eixos de aresta×aresta o teste é conservador (pode achar folga menor que a
real, nunca maior), então nunca deixa penetração passar. Para cada par mais perto que
Distance, os dois andam ao longo do eixo de menor penetração. Itera sozinho
até todos os pares chegarem à folga (ou até o teto de tempo do Live Edit).

O kernel do SAT roda compilado com numba quando disponível (empacotado na
extensão) e cai para numpy vetorizado quando não.
"""
from dataclasses import dataclass, astuple
import time
import numpy as np

from .spatial import candidate_pairs
from .quat import quat_to_matrix, euler_xyz_to_quat, quat_mul

try:  # motor compilado (opcional)
    import numba as _nb
    HAVE_NUMBA = True
except Exception:  # pragma: no cover
    _nb = None
    HAVE_NUMBA = False

AXIS_MODES = ("BOTH", "POSITIVE", "NEGATIVE", "OFF")


@dataclass(frozen=True)
class PushParams:
    mode: str = "HULL"                  # HULL | SPHERE
    distance: float = 0.0
    axis: tuple = ("BOTH", "BOTH", "BOTH")
    influence: tuple = (1.0, 1.0, 1.0)
    random_rotation: float = 0.0
    random_seed: int = 0
    stabilize: float = 0.5
    max_iterations: int = 300

    def key(self):
        return astuple(self)


@dataclass
class PushStats:
    iterations_done: int = 0
    remaining_pairs: int = 0
    converged: bool = True
    budget_hit: bool = False
    seconds: float = 0.0
    compiled: bool = False
    too_dense: bool = False   # Distance grande demais para os clones: vizinhos demais, não calculou


# ------------------------------------------------------------------ hulls
class Hulls:
    """Convex hull de cada PEDAÇO (clones compartilham pelo piece_index).

    pts  (M,3) vértices locais (relativos ao pivot do pedaço), off (P+1)
    nrm  (K,3) normais das faces (para fora), noff (P+1)
    """

    def __init__(self, pts, off, nrm, noff):
        self.pts = np.ascontiguousarray(pts, dtype=np.float64)
        self.off = np.asarray(off, dtype=np.int64)
        self.nrm = np.ascontiguousarray(nrm, dtype=np.float64)
        self.noff = np.asarray(noff, dtype=np.int64)

    @staticmethod
    def box(half_sizes):
        """Hull em forma de caixa para cada pedaço (fallback)."""
        h = np.asarray(half_sizes, dtype=np.float64).reshape(-1, 3)
        corners = np.array([[x, y, z] for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)], float)
        pts = (corners[None] * h[:, None]).reshape(-1, 3)
        nrm = np.tile(np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]], float),
                      (len(h), 1))
        return Hulls(pts, np.arange(len(h) + 1) * 8, nrm, np.arange(len(h) + 1) * 6)

    def padded(self, piece_index, mats):
        """Vértices e normais por CLONE, já rotacionados/escalados, com padding.

        Retorna W (N,V,3) e Nw (N,F,3). O padding repete o 1º elemento
        (não muda min/max nem o melhor eixo).
        """
        n = len(piece_index)
        cnt_v = np.diff(self.off)[piece_index]
        cnt_f = np.diff(self.noff)[piece_index]
        V = int(cnt_v.max()) if n else 1
        F = int(cnt_f.max()) if n else 1
        iv = np.minimum(np.arange(V)[None, :], cnt_v[:, None] - 1) + self.off[piece_index][:, None]
        jf = np.minimum(np.arange(F)[None, :], cnt_f[:, None] - 1) + self.noff[piece_index][:, None]
        W = np.einsum("nij,nvj->nvi", mats, self.pts[iv])
        # normais: cofator (= inversa transposta × det), que existe mesmo com escala 0
        # (clone com Scale 0 num effector antes do Push Apart); o sinal do det mantém a orientação
        c0, c1, c2 = mats[:, :, 0], mats[:, :, 1], mats[:, :, 2]
        cof = np.stack([np.cross(c1, c2), np.cross(c2, c0), np.cross(c0, c1)], axis=2)
        det = np.einsum("ni,ni->n", c0, cof[:, :, 0])
        inv_t = cof * np.where(det < 0, -1.0, 1.0)[:, None, None]
        Nw = np.einsum("nij,nfj->nfi", inv_t, self.nrm[jf])
        Nw /= np.maximum(np.linalg.norm(Nw, axis=2, keepdims=True), 1e-12)
        self.last_counts = (cnt_v.astype(np.int64), cnt_f.astype(np.int64))
        return np.ascontiguousarray(W), np.ascontiguousarray(Nw)


# ------------------------------------------------------------------ SAT
def _sat_numpy(i, j, x, W, Nw):
    """Para cada par: (eixo n de A→B, separação ao longo de n). Vetorizado."""
    A = W[i] + x[i][:, None, :]
    B = W[j] + x[j][:, None, :]
    cd = x[j] - x[i]
    cd /= np.maximum(np.linalg.norm(cd, axis=1, keepdims=True), 1e-12)
    world = np.broadcast_to(np.vstack([np.eye(3), -np.eye(3)]), (len(i), 6, 3))
    axes = np.concatenate([Nw[i], -Nw[j], cd[:, None, :], world], axis=1)   # (P, 2F+7, 3)
    pa = np.einsum("pak,pvk->pav", axes, A).max(axis=2)
    pb = np.einsum("pak,pvk->pav", axes, B).min(axis=2)
    sep = pb - pa
    k = sep.argmax(axis=1)
    r = np.arange(len(i))
    return axes[r, k], sep[r, k]


if HAVE_NUMBA:
    @_nb.njit(parallel=True, fastmath=True, cache=True)
    def _sat_numba(i, j, x, W, Nw, cv, cf, thr_arr, out_n, out_s):  # pragma: no cover - testado via paridade
        """Igual ao numpy, mas usa a contagem real de vértices/faces de cada
        hull e para no primeiro eixo que já separa o par por ≥ thr."""
        P = i.shape[0]
        for p in _nb.prange(P):
            a = i[p]; b = j[p]
            thr = thr_arr[p]
            Va = cv[a]; Vb = cv[b]; Fa = cf[a]; Fb = cf[b]
            cx = x[b, 0] - x[a, 0]; cy = x[b, 1] - x[a, 1]; cz = x[b, 2] - x[a, 2]
            L = (cx * cx + cy * cy + cz * cz) ** 0.5
            if L < 1e-12:
                L = 1e-12
            cx /= L; cy /= L; cz /= L
            best = -1e30
            bx = 0.0; by = 0.0; bz = 1.0
            nax = Fa + Fb + 7
            for t in range(nax):
                # ordem: centro→centro, eixos do mundo, normais de A, normais de B
                if t == 0:
                    nx = cx; ny = cy; nz = cz
                elif t < 7:
                    q = t - 1
                    sg = 1.0 if q < 3 else -1.0
                    q = q % 3
                    nx = sg if q == 0 else 0.0
                    ny = sg if q == 1 else 0.0
                    nz = sg if q == 2 else 0.0
                elif t < 7 + Fa:
                    f = t - 7
                    nx = Nw[a, f, 0]; ny = Nw[a, f, 1]; nz = Nw[a, f, 2]
                else:
                    f = t - 7 - Fa
                    nx = -Nw[b, f, 0]; ny = -Nw[b, f, 1]; nz = -Nw[b, f, 2]
                oa = nx * x[a, 0] + ny * x[a, 1] + nz * x[a, 2]
                ob = nx * x[b, 0] + ny * x[b, 1] + nz * x[b, 2]
                ma = -1e30
                for v in range(Va):
                    dd = nx * W[a, v, 0] + ny * W[a, v, 1] + nz * W[a, v, 2]
                    if dd > ma:
                        ma = dd
                mb = 1e30
                for v in range(Vb):
                    dd = nx * W[b, v, 0] + ny * W[b, v, 1] + nz * W[b, v, 2]
                    if dd < mb:
                        mb = dd
                sv = (ob + mb) - (oa + ma)
                if sv > best:
                    best = sv; bx = nx; by = ny; bz = nz
                    if best >= thr:
                        break
            out_n[p, 0] = bx; out_n[p, 1] = by; out_n[p, 2] = bz
            out_s[p] = best


if HAVE_NUMBA:
    @_nb.njit(parallel=True, fastmath=True, cache=True)
    def _sap_count_nb(xs, ext, emax, order, cnt):  # pragma: no cover
        """Sweep and prune no X (pontos já ordenados): conta, para cada i, os j seguintes cujas
        esferas (raio = ext) se tocam."""
        n = xs.shape[0]
        for k in _nb.prange(n):
            a = order[k]
            c = 0
            for m in range(k + 1, n):
                b = order[m]
                dx0 = xs[b, 0] - xs[a, 0]
                if dx0 > ext[a] + emax:
                    break                      # ordenado em X: nenhum seguinte alcança
                if dx0 > ext[a] + ext[b]:
                    continue
                e = ext[a] + ext[b]
                dy = xs[b, 1] - xs[a, 1]; dz = xs[b, 2] - xs[a, 2]
                if dy > e or -dy > e or dz > e or -dz > e:
                    continue
                dx = xs[b, 0] - xs[a, 0]
                if dx * dx + dy * dy + dz * dz < e * e:
                    c += 1
            cnt[k] = c

    @_nb.njit(parallel=True, cache=True)
    def _sap_fill_nb(xs, ext, emax, order, start, oi, oj):  # pragma: no cover
        n = xs.shape[0]
        for k in _nb.prange(n):
            a = order[k]
            c = start[k]
            for m in range(k + 1, n):
                b = order[m]
                dx0 = xs[b, 0] - xs[a, 0]
                if dx0 > ext[a] + emax:
                    break                      # ordenado em X: nenhum seguinte alcança
                if dx0 > ext[a] + ext[b]:
                    continue
                e = ext[a] + ext[b]
                dy = xs[b, 1] - xs[a, 1]; dz = xs[b, 2] - xs[a, 2]
                if dy > e or -dy > e or dz > e or -dz > e:
                    continue
                dx = xs[b, 0] - xs[a, 0]
                if dx * dx + dy * dy + dz * dz < e * e:
                    oi[c] = a; oj[c] = b
                    c += 1

    @_nb.njit(parallel=True, fastmath=True, cache=True)
    def _narrow_nb(ci, cj, x, r, dc, eps, W, Nw, cv, cf, lo, hi, use_hull,
                   out_n, out_s, out_need, out_act, warm):  # pragma: no cover
        """Fase fina por par candidato: esferas → AABB → SAT (paralelo)."""
        P = ci.shape[0]
        for p in _nb.prange(P):
            a = ci[p]; b = cj[p]
            need = 0.5 * (dc[a] + dc[b])
            out_need[p] = need
            dx = x[b, 0] - x[a, 0]; dy = x[b, 1] - x[a, 1]; dz = x[b, 2] - x[a, 2]
            L = (dx * dx + dy * dy + dz * dz) ** 0.5
            if L >= r[a] + r[b] + need - eps:
                out_act[p] = 0
                continue
            if not use_hull:
                Ls = L if L > 1e-12 else 1e-12
                out_n[p, 0] = dx / Ls; out_n[p, 1] = dy / Ls; out_n[p, 2] = dz / Ls
                out_s[p] = L - r[a] - r[b]
                out_act[p] = 1
                continue
            sepd = False
            for k in range(3):
                if x[a, k] + lo[a, k] - need >= x[b, k] + hi[b, k] or x[b, k] + lo[b, k] - need >= x[a, k] + hi[a, k]:
                    sepd = True
            if sepd:
                out_act[p] = 0
                continue
            Ls = L if L > 1e-12 else 1e-12
            cx = dx / Ls; cy = dy / Ls; cz = dz / Ls
            Va = cv[a]; Vb = cv[b]; Fa = cf[a]; Fb = cf[b]
            thr = need - eps
            best = -1e30; bx = 0.0; by = 0.0; bz = 1.0
            if warm[p]:
                # eixo que separou este par na iteração anterior: quase sempre ainda separa
                nx = out_n[p, 0]; ny = out_n[p, 1]; nz = out_n[p, 2]
                ma = -1e30
                for v in range(Va):
                    dd = nx * W[a, v, 0] + ny * W[a, v, 1] + nz * W[a, v, 2]
                    if dd > ma:
                        ma = dd
                mb = 1e30
                for v in range(Vb):
                    dd = nx * W[b, v, 0] + ny * W[b, v, 1] + nz * W[b, v, 2]
                    if dd < mb:
                        mb = dd
                sv = (nx * dx + ny * dy + nz * dz) + mb - ma
                if sv >= thr:
                    out_s[p] = sv
                    out_act[p] = 1 if sv < need + 2.0 * eps + 0.25 * need else 2
                    continue
                best = sv; bx = nx; by = ny; bz = nz
            for t in range(Fa + Fb + 7):
                if t == 0:
                    nx = cx; ny = cy; nz = cz
                elif t < 7:
                    q = t - 1
                    sg = 1.0 if q < 3 else -1.0
                    q = q % 3
                    nx = sg if q == 0 else 0.0
                    ny = sg if q == 1 else 0.0
                    nz = sg if q == 2 else 0.0
                elif t < 7 + Fa:
                    f = t - 7
                    nx = Nw[a, f, 0]; ny = Nw[a, f, 1]; nz = Nw[a, f, 2]
                else:
                    f = t - 7 - Fa
                    nx = -Nw[b, f, 0]; ny = -Nw[b, f, 1]; nz = -Nw[b, f, 2]
                ma = -1e30
                for v in range(Va):
                    dd = nx * W[a, v, 0] + ny * W[a, v, 1] + nz * W[a, v, 2]
                    if dd > ma:
                        ma = dd
                mb = 1e30
                for v in range(Vb):
                    dd = nx * W[b, v, 0] + ny * W[b, v, 1] + nz * W[b, v, 2]
                    if dd < mb:
                        mb = dd
                sv = (nx * dx + ny * dy + nz * dz) + mb - ma
                if sv > best:
                    best = sv; bx = nx; by = ny; bz = nz
                    if best >= thr:
                        break
            out_n[p, 0] = bx; out_n[p, 1] = by; out_n[p, 2] = bz
            out_s[p] = best
            warm[p] = 1
            out_act[p] = 1 if best < need + 2.0 * eps + 0.25 * need else 2   # 2 = longe: só obstáculo

    @_nb.njit(fastmath=True, cache=True)
    def _solve_nb(ci, cj, nrm, sep, need, act, w, mob, eps, sweeps, n, delta):  # pragma: no cover
        """Gauss-Seidel linearizado sobre os contatos (eixo do SAT fixo nesta
        iteração): cada correção já vale para os pares seguintes, então a
        pilha se espalha muito mais rápido que somando tudo de uma vez."""
        P = ci.shape[0]
        idx = np.empty(P, np.int64); m = 0
        violated = 0
        for p in range(P):
            if act[p] == 1:
                idx[m] = p; m += 1
                if sep[p] < need[p] - eps:
                    violated += 1
        for k in range(n):
            delta[k, 0] = 0.0; delta[k, 1] = 0.0; delta[k, 2] = 0.0
        if violated == 0:
            return 0
        if sweeps <= 0:
            # Jacobi (como antes): correções somadas a partir do estado inicial (dinâmica)
            for q in range(m):
                p = idx[q]
                if sep[p] >= need[p] - eps:
                    continue
                a = ci[p]; b = cj[p]
                nx = nrm[p, 0]; ny = nrm[p, 1]; nz = nrm[p, 2]
                ux = nx * w[0]; uy = ny * w[1]; uz = nz * w[2]
                eff = ux * nx + uy * ny + uz * nz
                if eff <= 0.05:
                    continue
                tot = mob[a] + mob[b]
                if tot <= 1e-9:
                    continue
                t = (need[p] - sep[p]) / eff
                fa = mob[a] / tot; fb = mob[b] / tot
                delta[a, 0] -= ux * t * fa; delta[a, 1] -= uy * t * fa; delta[a, 2] -= uz * t * fa
                delta[b, 0] += ux * t * fb; delta[b, 1] += uy * t * fb; delta[b, 2] += uz * t * fb
            return violated
        for _s in range(sweeps):
            moved = 0
            for q in range(m):
                p = idx[q]
                a = ci[p]; b = cj[p]
                nx = nrm[p, 0]; ny = nrm[p, 1]; nz = nrm[p, 2]
                ux = nx * w[0]; uy = ny * w[1]; uz = nz * w[2]
                eff = ux * nx + uy * ny + uz * nz
                if eff <= 0.05:
                    continue
                cur = sep[p] + nx * (delta[b, 0] - delta[a, 0]) + ny * (delta[b, 1] - delta[a, 1]) \
                    + nz * (delta[b, 2] - delta[a, 2])
                gap = need[p] - cur
                if gap <= eps * 0.5:
                    continue
                tot = mob[a] + mob[b]
                if tot <= 1e-9:
                    continue
                t = gap / eff
                fa = mob[a] / tot; fb = mob[b] / tot
                delta[a, 0] -= ux * t * fa; delta[a, 1] -= uy * t * fa; delta[a, 2] -= uz * t * fa
                delta[b, 0] += ux * t * fb; delta[b, 1] += uy * t * fb; delta[b, 2] += uz * t * fb
                moved += 1
            if moved == 0:
                break
        return violated


def sat_pairs(i, j, x, W, Nw, use_numba=True, cv=None, cf=None, thr=np.inf):
    """Eixo e separação por par. Com numba, `thr` permite parar cedo: pares com
    separação ≥ thr voltam com algum valor ≥ thr (não necessariamente o máximo)."""
    if use_numba and HAVE_NUMBA and len(i):
        n = np.empty((len(i), 3)); s = np.empty(len(i))
        if cv is None:
            cv = np.full(len(W), W.shape[1], np.int64)
        if cf is None:
            cf = np.full(len(Nw), Nw.shape[1], np.int64)
        thr_arr = np.broadcast_to(np.asarray(thr, dtype=np.float64), (len(i),)).copy()
        _sat_numba(i.astype(np.int64), j.astype(np.int64), x, W, Nw, cv, cf, thr_arr, n, s)
        return n, s
    return _sat_numpy(i, j, x, W, Nw)


# ------------------------------------------------------------------ eixos
def axis_weights(p: PushParams):
    w = np.array([0.0 if a == "OFF" else float(f) for a, f in zip(p.axis, p.influence)])
    return w


def clamp_axes(delta, p: PushParams):
    for k, a in enumerate(p.axis):
        if a == "POSITIVE":
            np.maximum(delta[:, k], 0.0, out=delta[:, k])
        elif a == "NEGATIVE":
            np.minimum(delta[:, k], 0.0, out=delta[:, k])
    return delta


def expansion_guess(x, d, w, p: PushParams, radius=None):
    """Chute inicial: afasta do centro na proporção Distance/espaçamento médio.

    Para pedaços encostados (fratura), isso já abre folgas ≈ Distance em todas
    as direções; o solver só corrige o resto. Respeita os eixos.
    """
    n = len(x)
    if n < 2:
        return np.zeros_like(x)
    spacing = 0.0
    if radius is not None and n > 512:
        # vizinho mais próximo: pares até 1,25 × o raio típico (encostados ficam a ~1,15 r)
        rr = float(np.median(radius))
        if HAVE_NUMBA:
            a, b = grid_pairs(x, np.full(n, 0.625 * rr))
            if a is None or len(a) < n // 2:
                a, b = grid_pairs(x, np.full(n, 1.5 * rr))
        else:
            a, b = candidate_pairs(x, 3.0 * rr)
        if len(a):
            dist = np.sqrt(np.einsum("ij,ij->i", x[b] - x[a], x[b] - x[a]))
            nn = np.full(n, np.inf)
            np.minimum.at(nn, a, dist); np.minimum.at(nn, b, dist)
            fin = nn[np.isfinite(nn)]
            if len(fin) > n * 0.5:
                spacing = float(np.median(fin))
    if spacing <= 0.0:
        k = min(n, 256)
        idx = np.linspace(0, n - 1, k).astype(int)
        dd = np.linalg.norm(x[idx][:, None] - x[None], axis=2)
        dd[np.arange(k), idx] = np.inf
        spacing = float(np.median(dd.min(axis=1)))
    if spacing <= 1e-9:
        return np.zeros_like(x)
    c = (x.min(0) + x.max(0)) * 0.5
    off = (x - c) * (d / spacing) * w[None, :] * 0.9
    return clamp_axes(off, p)


def random_rotations(n, p: PushParams):
    if p.random_rotation == 0.0:
        return None
    rng = np.random.default_rng([int(p.random_seed) & 0xFFFFFFFF, 2])
    e = (rng.random((n, 3)) * 2.0 - 1.0) * p.random_rotation
    return euler_xyz_to_quat(e)


USE_SAP = True


MAX_PAIRS = 3_000_000     # acima disso (Distance muito maior que os clones) o Push Apart não calcula


if HAVE_NUMBA:
    @_nb.njit(parallel=True, cache=True)
    def _grid_pass_nb(x, ext, c, skeys, order, dims, start, oi, oj, count_only, cnt):  # pragma: no cover
        """Grade de células (tamanho = 2 × maior raio): para cada ponto, os 27 vizinhos de célula."""
        n = x.shape[0]
        for k in _nb.prange(n):
            a = order[k]
            ca0 = c[a, 0]; ca1 = c[a, 1]; ca2 = c[a, 2]
            w = 0 if count_only else start[k]
            m = 0
            for d0 in range(-1, 2):
                q0 = ca0 + d0
                if q0 < 0 or q0 >= dims[0]:
                    continue
                for d1 in range(-1, 2):
                    q1 = ca1 + d1
                    if q1 < 0 or q1 >= dims[1]:
                        continue
                    for d2 in range(-1, 2):
                        q2 = ca2 + d2
                        if q2 < 0 or q2 >= dims[2]:
                            continue
                        key = (q0 * dims[1] + q1) * dims[2] + q2
                        s = np.searchsorted(skeys, key)
                        while s < n and skeys[s] == key:
                            b = order[s]
                            s += 1
                            if b <= a:
                                continue
                            e = ext[a] + ext[b]
                            dx = x[b, 0] - x[a, 0]; dy = x[b, 1] - x[a, 1]; dz = x[b, 2] - x[a, 2]
                            if dx * dx + dy * dy + dz * dz < e * e:
                                if not count_only:
                                    oi[w + m] = a; oj[w + m] = b
                                m += 1
            if count_only:
                cnt[k] = m


def grid_pairs(x, ext, max_pairs=None):
    """Mesmo resultado do sap_pairs, por grade de células: linear no número de pares quando os clones
    têm tamanhos parecidos (num volume denso, o sweep num eixo varre fatias inteiras)."""
    n = len(x)
    e0 = np.empty(0, np.int64)
    if n < 2:
        return e0, e0
    xs = np.ascontiguousarray(x, dtype=np.float64)
    ext = np.ascontiguousarray(ext, dtype=np.float64)
    cell = max(2.0 * float(ext.max()), 1e-9)
    lo = xs.min(0)
    c = np.floor((xs - lo) / cell).astype(np.int64)
    dims = (c.max(0) + 1).astype(np.int64)
    keys = (c[:, 0] * dims[1] + c[:, 1]) * dims[2] + c[:, 2]
    order = np.argsort(keys, kind="stable").astype(np.int64)
    skeys = np.ascontiguousarray(keys[order])
    cnt = np.zeros(n, np.int64)
    _grid_pass_nb(xs, ext, c, skeys, order, dims, cnt, e0, e0, True, cnt)
    tot = int(cnt.sum())
    if max_pairs is not None and tot > max_pairs:
        return None, None
    start = np.zeros(n, np.int64)
    if n > 1:
        np.cumsum(cnt[:-1], out=start[1:])
    oi = np.empty(tot, np.int64); oj = np.empty(tot, np.int64)
    if tot:
        _grid_pass_nb(xs, ext, c, skeys, order, dims, start, oi, oj, False, cnt)
    return oi, oj


def neighbor_pairs(x, ext, max_pairs=None):
    """Escolhe a busca: grade se os tamanhos são parecidos, sweep and prune se variam muito (fratura)."""
    ext = np.asarray(ext, dtype=np.float64)
    if HAVE_NUMBA and len(ext) and float(ext.max()) <= 2.5 * float(np.median(ext)):
        return grid_pairs(x, ext, max_pairs)
    return sap_pairs(x, ext, max_pairs)


def sap_pairs(x, ext, max_pairs=None):
    """Pares (i, j) cujas esferas de raio ext[i] e ext[j] se tocam (sweep and prune compilado).
    Com tamanhos variados é bem mais justo que a grade (que usa o maior raio como célula).
    Com max_pairs: devolve (None, None) se passar disso (sem alocar)."""
    n = len(x)
    if n < 2:
        e = np.empty(0, np.int64)
        return e, e
    xs = np.ascontiguousarray(x, dtype=np.float64)
    ext = np.ascontiguousarray(ext, dtype=np.float64)
    order = np.argsort(xs[:, 0], kind="stable").astype(np.int64)
    emax = float(ext.max())
    cnt = np.empty(n, np.int64)
    _sap_count_nb(xs, ext, emax, order, cnt)
    start = np.zeros(n, np.int64)
    if n > 1:
        np.cumsum(cnt[:-1], out=start[1:])
    tot = int(cnt.sum())
    if max_pairs is not None and tot > max_pairs:
        return None, None
    oi = np.empty(tot, np.int64); oj = np.empty(tot, np.int64)
    if tot:
        _sap_fill_nb(xs, ext, emax, order, start, oi, oj)
    return oi, oj


# ------------------------------------------------------------------ solver
def push_apart(pos, rot, scale, radius, piece_index, hulls, p: PushParams,
               time_budget=None, init_offset=None, project=None, use_numba=True, dist_weight=None,
               mobility=None, sweeps=6):
    """Retorna (novas posições, stats). Não altera `pos`."""
    t0 = time.perf_counter()
    st = PushStats(compiled=use_numba and HAVE_NUMBA)
    x = np.array(pos, dtype=np.float64, copy=True)
    n = len(x)
    if n < 2:
        st.seconds = time.perf_counter() - t0
        return x, st
    d = max(float(p.distance), 0.0)
    r = np.asarray(radius, dtype=np.float64)
    # distância por clone (falloff do Push Apart): folga do par = média das duas
    dw = np.ones(n) if dist_weight is None else np.clip(np.asarray(dist_weight, dtype=np.float64), 0, 1)
    dc = d * dw
    mob = np.ones(n) if dist_weight is None else dw
    if mobility is not None:
        mob = mob * np.clip(np.asarray(mobility, dtype=np.float64), 0, 1)
    # tolerância: 0,01% do tamanho ou 0,5% da distância (o que for maior)
    eps = max(1e-6, 1e-4 * float(np.mean(r)) * 2.0, 0.005 * d)
    w = axis_weights(p)
    if not w.any():
        st.seconds = time.perf_counter() - t0
        return x, st
    if init_offset is not None and init_offset.shape == x.shape:
        x += init_offset
    elif d > 0:
        x += expansion_guess(x, d, w, p, r) * dw[:, None]
    if project is not None:
        x = project(x)
    use_hull = p.mode == "HULL" and hulls is not None
    if use_hull:
        mats = quat_to_matrix(rot) * np.asarray(scale)[:, None, :]
        W, Nw = hulls.padded(piece_index, mats)
        cv, cf = hulls.last_counts
    cutoff = 2.0 * float(r.max()) + d
    # folga da lista de vizinhos: no máximo o tamanho de um clone (com Distance grande, metade do
    # alcance gerava milhões de pares candidatos)
    margin = min(0.5 * cutoff, float(r.max()))
    ci = cj = ref = None
    remaining = 0
    fast = use_numba and HAVE_NUMBA
    if fast:
        if use_hull:
            lo = np.ascontiguousarray(W.min(axis=1)); hi = np.ascontiguousarray(W.max(axis=1))
        else:
            W = np.zeros((n, 1, 3)); Nw = np.zeros((n, 1, 3)); cv = np.ones(n, np.int64); cf = np.ones(n, np.int64)
            lo = np.zeros((n, 3)); hi = np.zeros((n, 3))
        delta = np.zeros((n, 3))
        lim = 0.5 * np.maximum(r, 1e-9)
        for it in range(int(max(p.max_iterations, 1))):
            if ref is None or np.max(np.einsum("ij,ij->i", x - ref, x - ref)) > (0.5 * margin) ** 2:
                # mesmo critério de antes (r[a] + r[b] + d + margin), direto no sweep and prune
                if USE_SAP:
                    a, b = neighbor_pairs(x, r + 0.5 * (d + margin), max_pairs=MAX_PAIRS)
                    if a is None:
                        st.too_dense = True; st.converged = False
                        x = np.array(pos, dtype=np.float64, copy=True)     # devolve como entrou
                        st.seconds = time.perf_counter() - t0
                        return x, st
                else:
                    a, b = candidate_pairs(x, cutoff + margin)
                    if len(a):
                        dd = x[b] - x[a]
                        keep = np.einsum("ij,ij->i", dd, dd) < (r[a] + r[b] + d + margin) ** 2
                        a, b = a[keep], b[keep]
                    a = a.astype(np.int64); b = b.astype(np.int64)
                ci, cj, ref = a, b, x.copy()
                P = len(ci)
                bn = np.empty((P, 3)); bs = np.empty(P); bneed = np.empty(P); bact = np.empty(P, np.int8)
                bwarm = np.zeros(P, np.int8)
            if len(ci) == 0:
                remaining = 0
                break
            _narrow_nb(ci, cj, x, r, dc, eps, W, Nw, cv, cf, lo, hi, use_hull, bn, bs, bneed, bact, bwarm)
            remaining = _solve_nb(ci, cj, bn, bs, bneed, bact, w, mob, eps, int(sweeps), n, delta)
            if remaining == 0:
                break
            clamp_axes(delta, p)
            step = np.sqrt(np.einsum("ij,ij->i", delta, delta))
            big = step > lim
            if big.any():
                delta[big] *= (lim[big] / step[big])[:, None]
            x += delta
            if project is not None:
                x = project(x)
            st.iterations_done = it + 1
            if time_budget is not None and time.perf_counter() - t0 > time_budget:
                st.budget_hit = True
                break
        st.remaining_pairs = remaining
        st.converged = remaining == 0
        st.seconds = time.perf_counter() - t0
        return x, st
    for it in range(int(max(p.max_iterations, 1))):
        if ref is None or np.max(np.einsum("ij,ij->i", x - ref, x - ref)) > (0.5 * margin) ** 2:
            a, b = candidate_pairs(x, cutoff + margin)
            if len(a):
                dd = x[b] - x[a]
                keep = np.einsum("ij,ij->i", dd, dd) < (r[a] + r[b] + d + margin) ** 2
                a, b = a[keep], b[keep]
            ci, cj, ref = a, b, x.copy()
        if len(ci) == 0:
            remaining = 0
            break
        # pares que podem estar perto (esferas) → teste fino
        dd = x[cj] - x[ci]
        dist = np.sqrt(np.einsum("ij,ij->i", dd, dd))
        need_all = 0.5 * (dc[ci] + dc[cj])
        near = dist < r[ci] + r[cj] + need_all - eps
        i, j = ci[near], cj[near]
        need = need_all[near]
        if len(i) == 0:
            remaining = 0
            break
        if use_hull:
            # caixas alinhadas (AABB) antes do SAT: corta pares só "perto pelas esferas"
            lo = W.min(axis=1); hi = W.max(axis=1)
            nd_ = need[:, None]
            ov = np.all((x[i] + lo[i] - nd_ < x[j] + hi[j]) & (x[j] + lo[j] - nd_ < x[i] + hi[i]), axis=1)
            i, j, need = i[ov], j[ov], need[ov]
            if len(i) == 0:
                remaining = 0
                break
            nrm, sep = sat_pairs(i, j, x, W, Nw, use_numba, cv, cf, thr=need - eps)
        else:
            dd = dd[near]; dist = dist[near]
            nrm = dd / np.maximum(dist, 1e-12)[:, None]
            sep = dist - r[i] - r[j]
        m = sep < need - eps
        remaining = int(m.sum())
        if remaining == 0:
            break
        i, j, nrm, sep, need = i[m], j[m], nrm[m], sep[m], need[m]
        u = nrm * w[None, :]                                  # direção permitida pelos eixos
        eff = np.einsum("ij,ij->i", u, nrm)
        ok = eff > 0.05
        if not ok.any():
            break
        i, j, u, eff, sep, need = i[ok], j[ok], u[ok], eff[ok], sep[ok], need[ok]
        t = (need - sep) / eff
        # mobilidade = peso do falloff: peso 0 vira obstáculo fixo (não se move)
        mi_, mj_ = mob[i], mob[j]
        tot = mi_ + mj_
        movable = tot > 1e-9
        fa = np.where(movable, mi_ / np.where(movable, tot, 1.0), 0.0)
        fb = np.where(movable, mj_ / np.where(movable, tot, 1.0), 0.0)
        ca = u * (t * fa)[:, None]
        cb = u * (t * fb)[:, None]
        delta = np.empty((n, 3))
        for k in range(3):
            delta[:, k] = (np.bincount(j, cb[:, k], minlength=n) - np.bincount(i, ca[:, k], minlength=n))
        clamp_axes(delta, p)
        step = np.sqrt(np.einsum("ij,ij->i", delta, delta))
        lim = 0.5 * np.maximum(r, 1e-9)
        big = step > lim
        if big.any():
            delta[big] *= (lim[big] / step[big])[:, None]
        x += delta
        if project is not None:
            x = project(x)
        st.iterations_done = it + 1
        if time_budget is not None and time.perf_counter() - t0 > time_budget:
            st.budget_hit = True
            break
    st.remaining_pairs = remaining
    st.converged = remaining == 0
    st.seconds = time.perf_counter() - t0
    return x, st


def min_hull_gaps(pos, rot, scale, piece_index, hulls, pairs_cutoff):
    """Menor folga SAT entre pares próximos (para testes)."""
    mats = quat_to_matrix(rot) * np.asarray(scale)[:, None, :]
    W, Nw = hulls.padded(piece_index, mats)
    i, j = candidate_pairs(pos, pairs_cutoff)
    if not len(i):
        return np.inf
    _, s = _sat_numpy(i, j, pos, W, Nw)
    return float(s.min())
