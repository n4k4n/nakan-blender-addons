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


def vertex_times(P, HL, HR, radii, start, end, offsets=None, ripple=True, gap=1.0):
    """Frame de cada vértice: base (radius, duração start→end) + deslocamento absoluto (Ctrl+T)."""
    pos, seg, frac, s = dense(P, HL, HR)
    rho = _rho(radii, seg, frac)
    ds = np.diff(s)
    W = np.r_[0.0, np.cumsum(ds * (rho[1:] + rho[:-1]) * 0.5)]
    Wt = W[-1] if W[-1] > 0 else 1.0
    K = len(P)
    vidx = np.r_[0, [np.nonzero(seg == k - 1)[0][-1] for k in range(1, K - 1)], len(pos) - 1] if K > 2 else np.array([0, len(pos) - 1])
    T0 = start + (end - start) * W[vidx] / Wt
    off = np.zeros(K) if offsets is None else np.asarray(offsets, float)
    # deslocamentos absolutos por vértice (o ripple é feito pela ferramenta de tempo ao editar)
    D = resolve_times(T0 + off, off, gap)
    return D, (pos, W, vidx)


def timing(P, HL, HR, radii, start, end, offsets=None, ripple=True):
    """Posição por frame e o frame em que passa por cada vértice.

    Os vértices ficam nos seus frames (base pelo radius + deslocamento do Ctrl+T); dentro
    de cada trecho, o tempo se distribui pelo radius (easing). Os frames vão do primeiro
    ao último vértice. Retorna (frames (F,), pos (F,3), vertex_frames (K,), tangentes (F,3))."""
    P = np.asarray(P, float)
    frames = np.arange(int(start), int(end) + 1)
    if len(P) < 2 or end <= start:
        p = P[0] if len(P) else np.zeros(3)
        return frames, np.repeat(p[None], len(frames), 0), np.full(len(P), float(start)), np.zeros((len(frames), 3))
    D, (pos, W, vidx) = vertex_times(P, HL, HR, radii, start, end, offsets, ripple)
    frames = np.arange(int(np.floor(D[0] + 1e-6)), int(np.ceil(D[-1] - 1e-6)) + 1)
    u = np.interp(frames, D, W[vidx])                # frame → "tempo de arco" (radius) no trecho
    j = np.interp(u, W, np.arange(len(W)))
    j0 = np.clip(np.floor(j).astype(int), 0, len(pos) - 2)
    f = (j - j0)[:, None]
    out = pos[j0] * (1 - f) + pos[j0 + 1] * f
    tan = pos[j0 + 1] - pos[j0]
    tan /= np.maximum(np.linalg.norm(tan, axis=1, keepdims=True), 1e-12)
    return frames, out, D, tan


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
