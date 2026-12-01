"""Matemática do Motion Path (sem bpy).

Curva = Bezier cúbica por segmentos (pontos P, handles HL/HR).
Timing: o objeto anda pelo comprimento de arco s. O tempo gasto num trecho ds é
proporcional ao radius ρ(s) ali: dt ∝ ρ ds. Com a duração total fixa, um radius
maior num vértice deixa o objeto mais lento perto dele e os outros trechos ficam
mais rápidos. Entre dois vértices o radius varia com smoothstep (velocidade com
derivada zero no vértice: um easing natural).
"""
import numpy as np

SAMPLES = 48          # amostras por segmento (curva → polilinha densa)
MIN_RADIUS = 0.02


def smooth_handles(P, smooth=1.0):
    """Handles alinhados estilo Catmull-Rom: curva suave passando por todos os pontos."""
    P = np.asarray(P, dtype=np.float64)
    K = len(P)
    HL = P.copy(); HR = P.copy()
    if K < 2:
        return HL, HR
    for k in range(K):
        if k == 0:
            tan = P[1] - P[0]
        elif k == K - 1:
            tan = P[-1] - P[-2]
        else:
            tan = P[k + 1] - P[k - 1]
        n = np.linalg.norm(tan)
        if n < 1e-12:
            continue
        tan = tan / n
        if k > 0:
            HL[k] = P[k] - tan * np.linalg.norm(P[k] - P[k - 1]) / 3.0 * smooth
        else:
            HL[k] = P[k] - tan * np.linalg.norm(P[1] - P[0]) / 3.0 * smooth
        if k < K - 1:
            HR[k] = P[k] + tan * np.linalg.norm(P[k + 1] - P[k]) / 3.0 * smooth
        else:
            HR[k] = P[k] + tan * np.linalg.norm(P[k] - P[k - 1]) / 3.0 * smooth
    return HL, HR


def dense(P, HL, HR, n=SAMPLES):
    """Polilinha densa. Retorna pos (M,3), seg (M,), frac (M,) = fração de arco no segmento, s (M,)."""
    P = np.asarray(P, float); HL = np.asarray(HL, float); HR = np.asarray(HR, float)
    K = len(P)
    if K < 2:
        return P.copy(), np.zeros(len(P), int), np.zeros(len(P)), np.zeros(len(P))
    t = np.linspace(0.0, 1.0, n + 1)
    b0 = (1 - t) ** 3; b1 = 3 * (1 - t) ** 2 * t; b2 = 3 * (1 - t) * t ** 2; b3 = t ** 3
    pos, seg, frac = [], [], []
    for k in range(K - 1):
        q = (b0[:, None] * P[k] + b1[:, None] * HR[k] + b2[:, None] * HL[k + 1] + b3[:, None] * P[k + 1])
        d = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(q, axis=0), axis=1))]
        L = d[-1]
        fr = d / L if L > 1e-12 else np.linspace(0, 1, len(q))
        if k > 0:                      # a junção já é o último ponto do segmento anterior
            q = q[1:]; fr = fr[1:]
        pos.append(q); seg.append(np.full(len(q), k)); frac.append(fr)
    pos = np.concatenate(pos); seg = np.concatenate(seg); frac = np.concatenate(frac)
    # no começo de cada segmento (exceto o primeiro) a fração é 0 do próximo
    s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(pos, axis=0), axis=1))]
    return pos, seg, frac, s


def segment_lengths(P, HL, HR):
    pos, seg, frac, s = dense(P, HL, HR)
    K = len(P)
    out = np.zeros(max(K - 1, 0))
    for k in range(K - 1):
        m = seg == k
        idx = np.nonzero(m)[0]
        a = idx[0] - (1 if k > 0 else 0)
        out[k] = s[idx[-1]] - s[a]
    return out


def _rho(radii, seg, frac):
    r = np.maximum(np.asarray(radii, float), MIN_RADIUS)
    a = np.clip(frac, 0.0, 1.0)
    w = a * a * (3.0 - 2.0 * a)
    k1 = np.minimum(seg + 1, len(r) - 1)
    return r[seg] * (1 - w) + r[k1] * w


def resolve_times(T, drive, gap=1.0):
    """Tempos dos vértices em ordem, com pelo menos `gap` frames entre vizinhos.

    Quando dois encostam, quem tem mais deslocamento (|drive| maior: quem você está
    arrastando) fica, e o outro é empurrado para longe; o empurrão passa adiante."""
    D = np.asarray(T, float).copy()
    d = np.abs(np.asarray(drive, float))
    K = len(D)
    for _ in range(4 * K + 4):
        moved = False
        for k in range(K - 1):
            if D[k + 1] - D[k] < gap - 1e-9:
                if d[k] >= d[k + 1]:
                    D[k + 1] = D[k] + gap
                else:
                    D[k] = D[k + 1] - gap
                moved = True
        if not moved:
            break
    return D


def vertex_times(P, HL, HR, radii, start, end, offsets=None, ripple=True, gap=1.0, base=None):
    """Frame de cada vértice: base + deslocamento absoluto (Ctrl+T). A base é a guardada
    no path (cada vértice tem o seu frame, o radius só faz o easing dentro dos trechos)
    ou, sem ela, a distribuída pelo radius ao longo de start→end."""
    pos, seg, frac, s = dense(P, HL, HR)
    rho = _rho(radii, seg, frac)
    ds = np.diff(s)
    W = np.r_[0.0, np.cumsum(ds * (rho[1:] + rho[:-1]) * 0.5)]
    Wt = W[-1] if W[-1] > 0 else 1.0
    K = len(P)
    vidx = np.r_[0, [np.nonzero(seg == k - 1)[0][-1] for k in range(1, K - 1)], len(pos) - 1] if K > 2 else np.array([0, len(pos) - 1])
    if base is not None and len(base) == K and (np.diff(np.asarray(base, float)) > 0).all():
        T0 = np.asarray(base, float)
    else:
        T0 = start + (end - start) * W[vidx] / Wt
    off = np.zeros(K) if offsets is None else np.asarray(offsets, float)
    # deslocamentos absolutos por vértice (o ripple é feito pela ferramenta de tempo ao editar)
    D = resolve_times(T0 + off, off, gap)
    return D, (pos, W, vidx)


def timing(P, HL, HR, radii, start, end, offsets=None, ripple=True, base=None):
    """Posição por frame e o frame em que passa por cada vértice.

    Os vértices ficam nos seus frames (base pelo radius + deslocamento do Ctrl+T); dentro
    de cada trecho, o tempo se distribui pelo radius (easing). Os frames vão do primeiro
    ao último vértice. Retorna (frames (F,), pos (F,3), vertex_frames (K,), tangentes (F,3))."""
    P = np.asarray(P, float)
    frames = np.arange(int(start), int(end) + 1)
    if len(P) < 2 or end <= start:
        p = P[0] if len(P) else np.zeros(3)
        return frames, np.repeat(p[None], len(frames), 0), np.full(len(P), float(start)), np.zeros((len(frames), 3))
    D, (pos, W, vidx) = vertex_times(P, HL, HR, radii, start, end, offsets, ripple, base=base)
    frames = np.arange(int(np.floor(D[0] + 1e-6)), int(np.ceil(D[-1] - 1e-6)) + 1)
    out, tan = _ease_positions(pos, vidx, D, radii, frames)
    return frames, out, D, tan


MIN_EASE = 0.25      # below this a point already passes as fast as it can (no visible change)


def vertex_speeds(S, D, radii):
    """Speed the object has when it passes each point. Radius 1 = the natural flowing speed
    (blend of the two stretches around the point, like an auto keyframe); bigger radius =
    slower (ease, frames bunch up at the point); smaller = faster."""
    L = np.diff(S)
    dt = np.maximum(np.diff(D), 1e-6)
    K = len(S)
    u = np.empty(K)
    u[0] = L[0] / dt[0]
    u[-1] = L[-1] / dt[-1]
    if K > 2:
        u[1:-1] = (L[:-1] + L[1:]) / (dt[:-1] + dt[1:])
    r = np.asarray(radii, float)
    r = np.where(r <= 0.0, 1.0, np.maximum(r, MIN_EASE))        # 0 or negative = not set = natural
    return u / r


def ease_exponent(radius):
    """Radius → how hard the frames stick to that point. 1 = no ease."""
    r = np.asarray(radius, float)
    r = np.where(r <= 0.0, 1.0, r)
    return np.clip(r, MIN_EASE, 100.0)


_BETA_T = np.linspace(0.0, 1.0, 257)


def beta_warp(t, a, b):
    """Time warp inside a stretch: a > 1 holds the start (frames bunch at the first point),
    b > 1 holds the end; a = b = 1 leaves time as it is. (Regularised incomplete beta.)"""
    if abs(a - 1.0) < 1e-6 and abs(b - 1.0) < 1e-6:
        return np.asarray(t, float)
    g = _BETA_T
    mid = 0.5 * (g[1:] + g[:-1])
    lp = (a - 1.0) * np.log(mid) + (b - 1.0) * np.log1p(-mid)
    pdf = np.exp(lp - lp.max())
    cdf = np.r_[0.0, np.cumsum(pdf)]
    cdf /= cdf[-1]
    return np.interp(t, g, cdf)


def _ease_positions(pos, vidx, D, radii, frames):
    """Position at each frame. The speed flows through the points like auto keyframes
    (Hermite on the natural speeds); each point's radius then holds time near it: radius 1
    nothing, bigger = the frames stick to the point (up to almost on it), smaller = it
    passes faster."""
    s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(pos, axis=0), axis=1))]
    S = s[vidx]
    K = len(S)
    c = vertex_speeds(S, D, np.ones(K))
    L = np.diff(S)
    dt = np.maximum(np.diff(D), 1e-6)
    v = L / dt
    with np.errstate(divide="ignore", invalid="ignore"):
        m0 = np.where(v > 1e-12, c[:-1] / v, 1.0)
        m1 = np.where(v > 1e-12, c[1:] / v, 1.0)
    m0 = np.clip(m0, 0.0, 3.0); m1 = np.clip(m1, 0.0, 3.0)        # ≤ 3 keeps it moving forward
    ex = ease_exponent(radii)
    k = np.clip(np.searchsorted(D, frames, side="right") - 1, 0, K - 2)
    t = np.clip((frames - D[k]) / dt[k], 0.0, 1.0)
    for j in np.unique(k):
        sel = k == j
        t[sel] = beta_warp(t[sel], ex[j], ex[j + 1])
    t2, t3 = t * t, t * t * t
    frac = (t3 - 2 * t2 + t) * m0[k] + (-2 * t3 + 3 * t2) + (t3 - t2) * m1[k]
    arc = S[k] + np.clip(frac, 0.0, 1.0) * L[k]
    out = np.stack([np.interp(arc, s, pos[:, i]) for i in range(3)], axis=1)
    j = np.clip(np.searchsorted(s, arc), 1, len(pos) - 1)
    tan = pos[j] - pos[j - 1]
    tan /= np.maximum(np.linalg.norm(tan, axis=1, keepdims=True), 1e-12)
    return out, tan


# ------------------------------------------------------------------ sliding points along the shape
class Shape:
    """The path's drawing, frozen, to slide points along it and rebuild the curve so it
    keeps the same look."""

    def __init__(self, P, HL, HR, n=96):
        self.pos, seg, frac, self.s = dense(P, HL, HR, n)
        K = len(P)
        self.S = np.r_[0.0, [self.s[np.nonzero(seg == k - 1)[0][-1]] for k in range(1, K)]]
        self.total = self.s[-1]

    def at(self, arc):
        arc = np.clip(arc, 0.0, self.total)
        return np.stack([np.interp(arc, self.s, self.pos[:, i]) for i in range(3)], axis=-1)

    def tangent(self, arc, h=None):
        h = h or self.total * 1e-3
        d = self.at(np.minimum(arc + h, self.total)) - self.at(np.maximum(arc - h, 0.0))
        return d / max(np.linalg.norm(d), 1e-12)

    def fit(self, a0, a1, t0=None, t1=None, m=32, iterations=6):
        """Cubic Bezier from arc a0 to a1 that follows the drawing (end tangents fixed,
        handle lengths by least squares, with the sample parameters refined by Newton)."""
        p0, p3 = self.at(a0), self.at(a1)
        t0 = self.tangent(a0) if t0 is None else t0
        t1 = -self.tangent(a1) if t1 is None else t1
        Q = self.at(np.linspace(a0, a1, m))
        chord = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(Q, axis=0), axis=1))]
        u = chord / max(chord[-1], 1e-12)
        seg = np.linalg.norm(p3 - p0)
        best = None
        for _ in range(iterations):
            b0 = (1 - u) ** 3; b1 = 3 * (1 - u) ** 2 * u; b2 = 3 * (1 - u) * u ** 2; b3 = u ** 3
            A1 = b1[:, None] * t0; A2 = b2[:, None] * t1
            R = Q - (b0 + b1)[:, None] * p0 - (b2 + b3)[:, None] * p3
            C = np.array([[np.sum(A1 * A1), np.sum(A1 * A2)], [np.sum(A1 * A2), np.sum(A2 * A2)]])
            X = np.array([np.sum(A1 * R), np.sum(A2 * R)])
            try:
                al1, al2 = np.linalg.solve(C, X)
            except np.linalg.LinAlgError:
                al1 = al2 = seg / 3
            if not (al1 > seg * 1e-3 and al2 > seg * 1e-3) or max(al1, al2) > 3 * max(seg, 1e-9) + (a1 - a0):
                al1 = al2 = seg / 3
            h0, h1 = p0 + t0 * al1, p3 + t1 * al2
            B = b0[:, None] * p0 + b1[:, None] * h0 + b2[:, None] * h1 + b3[:, None] * p3
            err = float(np.max(np.linalg.norm(B - Q, axis=1)))
            if best is None or err < best[0]:
                best = (err, h0, h1)
            # Newton step on each sample's parameter
            d1 = 3 * ((1 - u) ** 2)[:, None] * (h0 - p0) + 6 * ((1 - u) * u)[:, None] * (h1 - h0) + 3 * (u ** 2)[:, None] * (p3 - h1)
            d2 = 6 * (1 - u)[:, None] * (h1 - 2 * h0 + p0) + 6 * u[:, None] * (p3 - 2 * h1 + h0)
            diff = B - Q
            num = np.sum(diff * d1, axis=1)
            den = np.sum(d1 * d1, axis=1) + np.sum(diff * d2, axis=1)
            u = np.clip(u - np.where(np.abs(den) > 1e-12, num / den, 0.0), 0.0, 1.0)
            u[0], u[-1] = 0.0, 1.0
        return p0, best[1], best[2], p3


def slide_points(shape, S_new, HL, HR, moved):
    """Rebuild the curve with its points at new arc positions on the frozen drawing.
    Stretches whose ends did not move keep their handles."""
    K = len(S_new)
    P = shape.at(np.asarray(S_new, float))
    HL = np.array(HL, float); HR = np.array(HR, float)
    for k in range(K - 1):
        if not (moved[k] or moved[k + 1]):
            continue
        t0 = None if moved[k] else (HR[k] - P[k]) / max(np.linalg.norm(HR[k] - P[k]), 1e-12)
        t1 = None if moved[k + 1] else (HL[k + 1] - P[k + 1]) / max(np.linalg.norm(HL[k + 1] - P[k + 1]), 1e-12)
        _p0, h0, h1, _p3 = shape.fit(S_new[k], S_new[k + 1], t0, t1)
        HR[k] = h0; HL[k + 1] = h1
    # a moved point keeps its two handles in line
    for k in range(K):
        if moved[k]:
            if k == 0:
                HL[k] = 2 * P[k] - HR[k]
            elif k == K - 1:
                HR[k] = 2 * P[k] - HL[k]
    return P, HL, HR


def fit_radii(P, HL, HR, key_times):
    """Radius por vértice para o objeto passar em cada vértice exatamente no frame da pose.

    Cada segmento k leva (ρk + ρk+1)/2 · Lk de 'tempo' (o smoothstep integra a 1/2), então
    as K−1 equações  Lk(ρk+ρk+1)/2 = c·Δtk  fixam os tempos. Sobra um grau de liberdade:
    escolhe o ρ mais perto de 1 (mínimos quadrados com restrição). Radius negativo é
    preso no mínimo e o resto refeito."""
    K = len(P)
    if K < 2:
        return np.ones(K)
    L = segment_lengths(P, HL, HR)
    dt = np.diff(np.asarray(key_times, float))
    if (dt <= 0).any() or L.sum() <= 0:
        return np.ones(K)
    c = L.sum() / dt.sum()
    A = np.zeros((K - 1, K))
    for k in range(K - 1):
        A[k, k] = A[k, k + 1] = L[k] * 0.5
    b = c * dt
    lo = 0.05
    fixed = np.zeros(K, bool)
    r = np.ones(K)
    for _ in range(K):
        free = ~fixed
        Af = A[:, free]; bf = b - A[:, fixed] @ r[fixed]
        r0 = np.ones(free.sum())
        # min |x − 1|²  s.t.  Af x = bf   →  x = 1 + Af⁺ (bf − Af·1)
        x = r0 + np.linalg.pinv(Af) @ (bf - Af @ r0)
        r[free] = x
        bad = free & (r < lo)
        if not bad.any():
            break
        r[bad] = lo
        fixed |= bad
    return np.clip(r, lo, 50.0)


def rdp(points, eps):
    """Ramer-Douglas-Peucker: índices que mantêm a forma dentro de eps."""
    pts = np.asarray(points, float)
    n = len(pts)
    if n < 3:
        return list(range(n))
    keep = np.zeros(n, bool); keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        a, b = stack.pop()
        if b <= a + 1:
            continue
        ab = pts[b] - pts[a]
        L = np.linalg.norm(ab)
        seg = pts[a + 1:b] - pts[a]
        if L < 1e-12:
            d = np.linalg.norm(seg, axis=1)
        else:
            d = np.linalg.norm(np.cross(seg, ab / L), axis=1)
        i = int(np.argmax(d))
        if d[i] > eps:
            m = a + 1 + i
            keep[m] = True
            stack.append((a, m)); stack.append((m, b))
    return list(np.nonzero(keep)[0])


FALLOFFS = ("SMOOTH", "SPHERE", "ROOT", "INVERSE_SQUARE", "SHARP", "LINEAR", "CONSTANT", "RANDOM")


def falloff_weight(d, size, kind):
    """Peso da edição proporcional (as mesmas curvas do Blender), d = distância, size = raio."""
    t = np.clip(1.0 - np.asarray(d, float) / max(size, 1e-9), 0.0, 1.0)
    if kind == "SMOOTH":
        return 3 * t * t - 2 * t * t * t
    if kind == "SPHERE":
        return np.sqrt(np.clip(2 * t - t * t, 0, 1))
    if kind == "ROOT":
        return np.sqrt(t)
    if kind == "INVERSE_SQUARE":
        return t * (2.0 - t)
    if kind == "SHARP":
        return t * t
    if kind == "CONSTANT":
        return (t > 0).astype(float)
    if kind == "RANDOM":
        return t * np.random.default_rng(0).random(len(t))
    return t


def retime_shift(weights, delta, ripple):
    """Deslocamento por vértice para um arrasto de `delta` frames.

    Local: delta × peso. Ripple: cada vértice anda pelo maior peso dele ou de qualquer
    vértice antes (o arrastado anda delta, os de antes entram suave, os de depois andam
    delta e o espaçamento depois dele não muda)."""
    w = np.asarray(weights, float)
    if ripple:
        w = np.maximum.accumulate(w)
    return delta * w


# ------------------------------------------------------------------ smart bake
# One value per frame (index i = frame start + i) becomes a few Bezier keys per channel.
# Between two keys the F-Curve segment is a cubic Hermite (handles at 1/3 of the gap),
# so a key is (frame, value, left slope, right slope) in value per frame.

def corner_flags(v, rel=6.0):
    """Frames where the speed jumps (handles must be broken there)."""
    v = np.asarray(v, float)
    n = len(v)
    out = np.zeros(n, bool)
    if n < 4:
        return out
    d2 = np.abs(np.diff(v, 2))                 # d2[i-1] belongs to frame i
    scale = np.max(np.abs(np.diff(v))) + 1e-12
    for i in range(1, n - 1):
        here = d2[i - 1]
        lo, hi = max(0, i - 5), min(len(d2), i + 4)
        nb = [d2[j] for j in range(lo, hi) if abs(j - (i - 1)) > 1]
        if not nb:
            continue
        if here > 1e-3 * scale and here > rel * max(float(np.median(nb)), 1e-12) \
                and here >= max(d2[max(0, i - 2)], d2[min(len(d2) - 1, i)]):
            out[i] = True
    return out


def _hermite_basis(u):
    u2, u3 = u * u, u * u * u
    return 2 * u3 - 3 * u2 + 1, u3 - 2 * u2 + u, -2 * u3 + 3 * u2, u3 - u2


def fit_slopes(v, keys, corners, fix_first_right=None, fix_last_left=None):
    """Least-squares slopes for fixed keys. Smooth keys share one slope (aligned handles),
    corner keys get a left and a right slope. Returns (left, right) per key. The right slope
    of the first key and the left slope of the last can be held at given values."""
    v = np.asarray(v, float)
    keys = list(keys)
    m = len(keys)
    col_l, col_r, nc = [], [], 0
    for j, k in enumerate(keys):
        if corners[k] and 0 < j < m - 1:
            col_l.append(nc); col_r.append(nc + 1); nc += 2
        else:
            col_l.append(nc); col_r.append(nc); nc += 1
    # normal equations, built segment by segment (each in-between frame touches only the
    # right slope of the key before and the left slope of the key after it)
    M = np.zeros((nc, nc))
    g = np.zeros(nc)
    for j in range(m - 1):
        a, b = keys[j], keys[j + 1]
        h = b - a
        if h < 2:
            continue
        u = (np.arange(a + 1, b) - a) / h
        h00, h10, h01, h11 = _hermite_basis(u)
        p, q = h10 * h, h11 * h
        r = v[a + 1:b] - h00 * v[a] - h01 * v[b]
        cr, cl = col_r[j], col_l[j + 1]
        M[cr, cr] += p @ p
        M[cl, cl] += q @ q
        M[cr, cl] += p @ q
        M[cl, cr] += p @ q
        g[cr] += p @ r
        g[cl] += q @ r
    # weak pull toward the slope seen in the samples (keeps short gaps well behaved)
    lam2 = 1e-4
    for j, k in enumerate(keys):
        dl = v[k] - v[k - 1] if k > 0 else v[min(k + 1, len(v) - 1)] - v[k]
        dr = v[k + 1] - v[k] if k < len(v) - 1 else dl
        for c, d in ((col_l[j], dl), (col_r[j], dr)):
            M[c, c] += lam2
            g[c] += lam2 * d
    for c, val in ((col_r[0], fix_first_right), (col_l[m - 1], fix_last_left)):
        if val is not None:
            M[c, :] = 0.0
            M[c, c] = 1.0
            g[c] = val
    x = np.linalg.solve(M, g)
    return x[col_l], x[col_r]


def eval_keys(v, keys, sl, sr):
    """Values per frame from the keys (what the baked F-Curve gives)."""
    v = np.asarray(v, float)
    keys = np.asarray(list(keys), int)
    out = np.empty_like(v)
    out[:keys[0] + 1] = v[keys[0]]
    out[keys[-1]:] = v[keys[-1]]
    if len(keys) < 2:
        return out
    f = np.arange(keys[0], keys[-1] + 1)
    j = np.clip(np.searchsorted(keys, f, side="right") - 1, 0, len(keys) - 2)
    a, b = keys[j], keys[j + 1]
    h = (b - a).astype(float)
    h00, h10, h01, h11 = _hermite_basis((f - a) / h)
    out[keys[0]:keys[-1] + 1] = (h00 * v[a] + h10 * h * np.asarray(sr)[j] + h01 * v[b]
                                 + h11 * h * np.asarray(sl)[j + 1])
    return out


def _cluster(frames_by_channel, merge, fixed):
    """Keys of different channels closer than `merge` frames share one frame."""
    items = sorted((f, c) for c, fs in enumerate(frames_by_channel) for f in fs)
    out = [set() for _ in frames_by_channel]
    i = 0
    while i < len(items):
        j = i
        while j + 1 < len(items) and items[j + 1][0] - items[i][0] <= merge:
            j += 1
        group = items[i:j + 1]
        fr = [f for f, _ in group]
        pinned = [f for f in fr if f in fixed]
        rep = pinned[0] if pinned else int(round(float(np.mean(fr))))
        for _f, c in group:
            out[c].add(rep)
        i = j + 1
    return [sorted(s) for s in out]


def path_corners(pos, vertex_index, speed_ratio=1.15, angle_deg=10.0):
    """Indices (from the path's vertices) where the movement turns sharply or the speed
    jumps, e.g. after a Ctrl+T time shift or at a broken handle."""
    pos = np.asarray(pos, float)
    out = set()
    n = len(pos)
    for k in vertex_index:
        k = int(round(k))
        if k < 2 or k > n - 3:
            continue
        a = pos[k] - pos[k - 1]; b = pos[k + 1] - pos[k]
        a2 = pos[k - 1] - pos[k - 2]; b2 = pos[k + 2] - pos[k + 1]
        la, lb = np.linalg.norm(a), np.linalg.norm(b)
        if la < 1e-9 or lb < 1e-9:
            continue
        # compare the jump at the vertex with the normal change one frame away
        r = max(la, lb) / min(la, lb)
        r_ref = max(np.linalg.norm(a2), la) / max(min(np.linalg.norm(a2), la), 1e-9)
        cosang = float(np.clip(a @ b / (la * lb), -1, 1))
        if r > speed_ratio * r_ref or np.degrees(np.arccos(cosang)) > angle_deg:
            out.add(k)
    return out


def smart_bake(V, tol, merge=0, max_iter=400, forced_corners=()):
    """V: (N, C) values per frame. Returns per channel (keys, left slopes, right slopes)
    with the fewest keys that keep every frame within `tol`. Keys of different channels
    closer than `merge` frames are put on the same frame."""
    V = np.asarray(V, float)
    N, C = V.shape
    if N < 2:
        return [([0], np.zeros(1), np.zeros(1)) for _ in range(C)]
    corners = [corner_flags(V[:, c]) for c in range(C)]
    for k in forced_corners:
        for c in range(C):
            corners[c][k] = True
    fixed = {0, N - 1}

    def refine(c, keys, snap_to=(), do_prune=True):
        v = V[:, c]
        keys = sorted(set(keys))
        for _ in range(max_iter):
            sl, sr = fit_slopes(v, keys, corners[c])
            err = np.abs(eval_keys(v, keys, sl, sr) - v)
            i = int(np.argmax(err))
            if err[i] <= tol:
                return prune(c, keys) if do_prune else (keys, sl, sr)
            pick = i
            near = [f for f in snap_to if abs(f - i) <= merge and f not in keys]
            if near:
                pick = min(near, key=lambda f: abs(f - i))
            if pick in keys:
                pick = i
            if pick in keys:      # can't improve any more
                return keys, sl, sr
            keys = sorted(set(keys) | {pick})
        sl, sr = fit_slopes(v, keys, corners[c])
        return keys, sl, sr

    def prune(c, keys):
        """Drop every key the curve can do without (greedy adds a few extra). Each removal is
        tried on its neighbourhood only (the slopes further away barely change), then the
        whole channel is refit; if the full fit misses somewhere, keys are added back."""
        v = V[:, c]
        keep_always = fixed | set(np.nonzero(corners[c])[0].tolist())
        changed = True
        while changed:
            changed = False
            sl, sr = fit_slopes(v, keys, corners[c])
            err_now = np.abs(eval_keys(v, keys, sl, sr) - v)
            order = sorted((k for k in keys if k not in keep_always),
                           key=lambda k: err_now[max(0, k - 3):k + 4].max())
            for k in order:
                j = keys.index(k)
                lo, hi = max(0, j - 2), min(len(keys) - 1, j + 2)
                sub = [x for x in keys[lo:hi + 1] if x != k]
                a0 = sub[0]
                rel = [x - a0 for x in sub]
                seg = v[a0:sub[-1] + 1]
                fr = sr[lo] if lo > 0 else None
                fl = sl[hi] if hi < len(keys) - 1 else None
                a, b = fit_slopes(seg, rel, corners[c][a0:sub[-1] + 1], fr, fl)
                if np.abs(eval_keys(seg, rel, a, b) - seg).max() <= tol:
                    keys = [x for x in keys if x != k]
                    changed = True
                    break
        sl, sr = fit_slopes(v, keys, corners[c])
        if np.abs(eval_keys(v, keys, sl, sr) - v).max() > tol:
            return refine(c, keys, do_prune=False)
        return keys, sl, sr

    # 1) each channel alone (corners always get a key)
    first = []
    for c in range(C):
        start = sorted(fixed | set(np.nonzero(corners[c])[0].tolist()))
        first.append(refine(c, start)[0])
    if merge <= 0:
        return [refine(c, first[c]) for c in range(C)]
    # 2) put close keys of different channels on one frame, 3) refit, snapping new keys
    #    to frames other channels already use
    corner_frames = set(f for c in range(C) for f in np.nonzero(corners[c])[0].tolist())
    merged = _cluster(first, merge, fixed | corner_frames)
    for it in range(6):
        last = it == 5
        result = []
        for c in range(C):
            others = sorted(set(f for d in range(C) if d != c for f in merged[d]))
            result.append(refine(c, merged[c], others, do_prune=not last))
        new = _cluster([r[0] for r in result], merge, fixed | corner_frames)
        if new == [r[0] for r in result]:
            return result
        merged = new
    return result


# ------------------------------------------------------------------ smoothing the path
def fair_points(P, strength=0.5, iterations=4, movable=None):
    """Pull each point toward the middle of its neighbours (Taubin smoothing: a shrink step
    and an inflate step, so the path gets rounder without shrinking). Ends never move."""
    P = np.array(P, float)
    K = len(P)
    if K < 3 or strength <= 0 or iterations <= 0:
        return P
    mov = np.zeros(K, bool)
    mov[1:-1] = True
    if movable is not None:
        mov &= np.asarray(movable, bool)
    lam = 0.6 * min(strength, 1.0)
    mu = -(lam + 0.03)
    for _ in range(int(iterations)):
        for w in (lam, mu):
            L = np.zeros_like(P)
            L[1:-1] = 0.5 * (P[:-2] + P[2:]) - P[1:-1]
            P = P + w * L * mov[:, None]
    return P


def natural_handles(P):
    """Handles of the smoothest curve through the points without moving them: a natural
    cubic spline (no sudden change of curvature at any point), chord-length spaced,
    written as aligned Bezier handles."""
    P = np.asarray(P, float)
    K = len(P)
    if K < 3:
        return smooth_handles(P, 1.0)
    h = np.maximum(np.linalg.norm(np.diff(P, axis=0), axis=1), 1e-9)
    # tridiagonal system for the second derivatives M (natural ends: M0 = Mn = 0)
    A = np.zeros((K, K)); B = np.zeros((K, 3))
    A[0, 0] = A[-1, -1] = 1.0
    for i in range(1, K - 1):
        A[i, i - 1] = h[i - 1]; A[i, i] = 2 * (h[i - 1] + h[i]); A[i, i + 1] = h[i]
        B[i] = 6 * ((P[i + 1] - P[i]) / h[i] - (P[i] - P[i - 1]) / h[i - 1])
    M = np.linalg.solve(A, B)
    HL = P.copy(); HR = P.copy()
    for i in range(K - 1):
        d0 = (P[i + 1] - P[i]) / h[i] - h[i] * (2 * M[i] + M[i + 1]) / 6
        d1 = (P[i + 1] - P[i]) / h[i] + h[i] * (M[i] + 2 * M[i + 1]) / 6
        HR[i] = P[i] + d0 * h[i] / 3
        HL[i + 1] = P[i + 1] - d1 * h[i] / 3
    HL[0] = P[0] - (HR[0] - P[0])
    HR[-1] = P[-1] + (P[-1] - HL[-1])
    return HL, HR


def blend_handles(P, HL, HR, HL2, HR2, t):
    """Go `t` of the way from one set of handles to another, keeping each point's two
    handles aligned (direction and length blended, not the handle tips)."""
    P = np.asarray(P, float)
    outL, outR = HL.copy(), HR.copy()
    for k in range(len(P)):
        a = HR[k] - P[k] if np.linalg.norm(HR[k] - P[k]) > 1e-12 else P[k] - HL[k]
        b = HR2[k] - P[k] if np.linalg.norm(HR2[k] - P[k]) > 1e-12 else P[k] - HL2[k]
        na, nb = np.linalg.norm(a), np.linalg.norm(b)
        if na < 1e-12 or nb < 1e-12:
            outL[k] = HL[k] + t * (HL2[k] - HL[k]); outR[k] = HR[k] + t * (HR2[k] - HR[k])
            continue
        d = (1 - t) * a / na + t * b / nb
        nd = np.linalg.norm(d)
        d = d / nd if nd > 1e-9 else b / nb
        lr = (1 - t) * np.linalg.norm(HR[k] - P[k]) + t * np.linalg.norm(HR2[k] - P[k])
        ll = (1 - t) * np.linalg.norm(HL[k] - P[k]) + t * np.linalg.norm(HL2[k] - P[k])
        outR[k] = P[k] + d * lr
        outL[k] = P[k] - d * ll
    return outL, outR


def vertex_w(P, HL, HR, radii):
    """'Arc time' (radius-weighted length) at each vertex, to place new points in time."""
    pos, seg, frac, s = dense(P, HL, HR)
    rho = _rho(radii, seg, frac)
    W = np.r_[0.0, np.cumsum(np.diff(s) * (rho[1:] + rho[:-1]) * 0.5)]
    K = len(P)
    vidx = np.r_[0, [np.nonzero(seg == k - 1)[0][-1] for k in range(1, K - 1)], len(pos) - 1] if K > 2 else np.array([0, len(pos) - 1])
    return W[vidx]


def frame_speeds(P, HL, HR, frames, radii, offsets=None):
    """Distance travelled per frame with these radii and point frames."""
    fr = np.asarray(frames, float)
    res = timing(P, HL, HR, radii, fr[0], fr[-1], offsets, False, base=fr)
    return np.linalg.norm(np.diff(res[1], axis=0), axis=1)


def easing_roughness(P, HL, HR, frames, radii, offsets=None):
    """How jerky the movement is: mean squared change of speed from frame to frame,
    relative to the average speed (0 = perfectly smooth)."""
    v = frame_speeds(P, HL, HR, frames, radii, offsets)
    if len(v) < 3 or v.mean() <= 0:
        return 0.0
    return float(np.mean(np.diff(v) ** 2) / v.mean() ** 2)


def smooth_easing(P, HL, HR, frames, radii, strength=0.3, movable=None, offsets=None, iterations=25):
    """Radii that make the speed change as little as possible from frame to frame, with
    every point kept on its frame. strength: how much the radii are also kept even from
    point to point (0 = only the smoothest speed). movable: only these radii change.
    Never returns something rougher than the current radii or all radii at 1."""
    P = np.asarray(P, float)
    K = len(P)
    radii = np.asarray(radii, float)
    if K < 3:
        return radii.copy()
    mov = np.ones(K, bool) if movable is None else np.asarray(movable, bool)
    idx = np.nonzero(mov)[0]
    lam = 2.0 * float(np.clip(strength, 0.0, 1.0)) ** 2     # 0.3 → 0.18: radii stay ~0.1–3
    lo, hi = np.log(MIN_EASE), np.log(50.0)

    def residual(x):
        r = radii.copy(); r[idx] = np.exp(x)
        v = frame_speeds(P, HL, HR, frames, r, offsets)
        m = max(v.mean(), 1e-12)
        lr = np.log(r)
        return np.r_[np.diff(v) / m, np.sqrt(lam) * np.diff(lr)]

    def cost(r):
        x = np.log(np.clip(r[idx], MIN_EASE, 50.0))
        return float(np.sum(residual(x) ** 2))

    # start from the better of: what you have, and all radii at 1
    start = [radii.copy(), np.where(mov, 1.0, radii)]
    best = min(start, key=cost)
    x = np.log(np.clip(best[idx], MIN_EASE, 50.0))
    f = residual(x)
    mu = 1e-2
    eps = 1e-3
    for _ in range(iterations):
        J = np.empty((len(f), len(x)))
        for j in range(len(x)):
            xp = x.copy(); xp[j] += eps
            J[:, j] = (residual(xp) - f) / eps
        g = J.T @ f
        H = J.T @ J
        improved = False
        for _try in range(6):
            step = np.linalg.solve(H + mu * np.diag(np.diag(H) + 1e-9), -g)
            xn = np.clip(x + step, lo, hi)
            fn = residual(xn)
            if fn @ fn < f @ f:
                x, f = xn, fn
                mu = max(mu / 3, 1e-6)
                improved = True
                break
            mu *= 4
        if not improved or np.abs(step).max() < 1e-4:
            break
    out = radii.copy(); out[idx] = np.exp(x)
    return min([out] + start, key=cost)


def speed_jumps(P, HL, HR, frames, radii):
    """Speed change at each inner point (ratio, 1 = no jump), for checking."""
    L = segment_lengths(P, HL, HR)
    dt = np.diff(np.asarray(frames, float))
    r = np.asarray(radii, float)
    W = L * (r[:-1] + r[1:]) / 2
    v_out = W / dt                               # divided by r_k on both sides: cancels
    return np.maximum(v_out[1:], v_out[:-1]) / np.maximum(np.minimum(v_out[1:], v_out[:-1]), 1e-12)
