"""Falloff: peso 0–1 por clone, a partir de formas no espaço de um Empty.

Formas (espaço local do Empty; tamanho 1 = tamanho de exibição do Empty):
  INFINITE  peso 1 em tudo
  SPHERE    raio 1
  BOX       cubo de meia-aresta 1
  CYLINDER  raio 1 em XY, altura ±1 em Z
  CONE      ponta na origem, abre para +Z até altura 1 e raio 1
  LINEAR    plano XY: lado −Z = 1, lado +Z = 0 (varrer movendo o Empty em Z)
  NOISE     ruído 3D (Scale, Speed, Seed)
  RANDOM    valor aleatório fixo por clone (Seed)
  FORMULA   expressão por clone (ver formula.py; `w` = peso das camadas acima)
  TEXTURE   imagem projetada no plano XY do Empty (−1…1 → imagem inteira)
  FREEZE    (memória) o peso das camadas acima só cresce: o que foi atingido fica
  GEOMETRY  distância até a superfície/volume de um objeto (malha, inclusive gerada no GN)
  ATTRIBUTE peso por clone vindo do GN (entrada Peso do node "NMG Marcar MoGraph")
  DECAY     (memória) como Freeze, mas o que ficou some aos poucos (Taxa por frame)
  CASCADE   um clone depois do outro, na ordem do ID: cada um vai de 0 a 1 em Duração
            frames, começando Início + posição × Espaçamento (espaçamento menor que a
            duração = movimentos se sobrepõem)
  RADIAL    "relógio" em volta do Z do Empty: peso 1 do eixo X até Angle (anime 0→360°)
  VERTEX_MAP peso de um vertex group de uma malha (vértice mais perto)
  CURVE     perto de uma curva (Distance) ou a posição ao longo dela (Along, 0→1)
  TORUS     anel de raio 1 no plano XY do Empty; Ring = espessura (raio do tubo)
  PAINT     peso pintado com o pincel (paint.py), guardado por ID de clone
  CAPSULE   cilindro de raio 1 com pontas redondas, parte reta ±Length em Z
Softness: largura da borda suave (fração do tamanho). Invert. Combinação com os
falloffs anteriores: ADD, SUBTRACT, MULTIPLY, MIN, MAX.
Remapeamento por camada (antes de Invert/Peso): Contorno (Smooth, Ease In/Out,
Degraus, Onda) e faixa de saída (Mín/Máx).
"""
from dataclasses import dataclass
import numpy as np

from .noise import noise3
from . import formula as _formula

TEMPORAL = ("FREEZE", "DECAY")
NO_EMPTY = ("INFINITE", "NOISE", "RANDOM", "FORMULA", "FREEZE", "DECAY", "ATTRIBUTE", "CASCADE", "PAINT")
FIELD_DATA = {}      # GEOMETRY: chave → peso por clone (calculado do lado do Blender)
TEXTURES = {}        # chave → imagem (H, W, 4) float, preenchido pelo lado do Blender


@dataclass(frozen=True)
class FalloffSpec:
    shape: str = "INFINITE"
    matrix_inv: tuple = tuple(np.eye(4).ravel())     # mundo(saída) → local do falloff
    softness: float = 0.2
    invert: bool = False
    blend: str = "MAX"
    weight: float = 1.0
    noise_scale: float = 1.0
    noise_seed: int = 0
    time: float = 0.0
    contour: str = "NONE"           # NONE | SMOOTH | EASE_IN | EASE_OUT | STEPS | WAVE
    steps: int = 4
    out_min: float = 0.0
    out_max: float = 1.0
    formula: str = ""
    tex_key: object = None
    rate: float = 0.1               # DECAY: quanto some por frame
    attr: str = "nmg_weight"        # ATTRIBUTE: nome do atributo do GN
    cascade_start: float = 1.0      # CASCADE: frame em que o primeiro clone começa
    cascade_spacing: float = 2.0    # CASCADE: frames entre o início de um clone e o do próximo
    cascade_duration: float = 12.0  # CASCADE: frames que cada clone leva de 0 a 1
    cascade_reverse: bool = False   # CASCADE: do último para o primeiro
    cascade_mode: str = "FRAMES"    # CASCADE: FRAMES (pela timeline) | OFFSET (slider 0–1)
    cascade_offset: float = 0.0     # CASCADE/OFFSET: 0 = ninguém começou, 1 = todos chegaram
    cascade_width: float = 0.2      # CASCADE/OFFSET: Overlap: 0 = um por vez, 1 = todos juntos
    cascade_shift: int = 0          # CASCADE: a fila começa em outro clone (dá a volta)
    cascade_ease: float = 0.5       # CASCADE/OFFSET: suavidade na saída e na chegada de cada clone
    cascade_order: str = "ID"       # CASCADE: ID | FALLOFF (peso das camadas acima, maior primeiro) | RANDOM (Seed)
    curve_lut: tuple = ()
    noise_w: float = 0.0            # NOISE: 4ª dimensão (o desenho muda no lugar)           # contorno CURVE: a curva desenhada (amostras 0→1)
    angle: float = 3.14159265       # RADIAL: abertura (radianos)
    ring: float = 0.25              # TORUS: raio do tubo (fração do tamanho)
    length: float = 1.0             # CAPSULE: meia-altura da parte reta


def _smooth(t):
    t = np.clip(t, 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _edge(dist, soft):
    """dist normalizada (≤1 dentro). Peso 1 até 1−soft, cai a 0 em 1."""
    soft = max(float(soft), 1e-6)
    return _smooth((1.0 - dist) / soft)


def sample_texture(img, u, v):
    """Luminância bilinear da imagem (H, W, 4) nas coordenadas 0–1 (fora: cor da borda)."""
    H, W = img.shape[:2]
    x = np.clip(u, 0.0, 1.0) * W - 0.5; y = np.clip(v, 0.0, 1.0) * H - 0.5
    x = np.clip(x, 0.0, W - 1.0); y = np.clip(y, 0.0, H - 1.0)
    x0 = np.floor(x).astype(np.int64); y0 = np.floor(y).astype(np.int64)
    fx = x - x0; fy = y - y0
    x1 = np.minimum(x0 + 1, W - 1); y1 = np.minimum(y0 + 1, H - 1)
    lum = img[..., 0] * 0.2126 + img[..., 1] * 0.7152 + img[..., 2] * 0.0722
    a = lum[y0, x0] * (1 - fx) + lum[y0, x1] * fx
    b = lum[y1, x0] * (1 - fx) + lum[y1, x1] * fx
    return a * (1 - fy) + b * fy


def sample_texture_rgb(img, u, v):
    """Cor (N,3) bilinear nas coordenadas 0–1 (fora: cor da borda)."""
    H, W = img.shape[:2]
    x = np.clip(np.clip(u, 0.0, 1.0) * W - 0.5, 0.0, W - 1.0); y = np.clip(np.clip(v, 0.0, 1.0) * H - 0.5, 0.0, H - 1.0)
    x0 = np.floor(x).astype(np.int64); y0 = np.floor(y).astype(np.int64)
    fx = (x - x0)[:, None]; fy = (y - y0)[:, None]
    x1 = np.minimum(x0 + 1, W - 1); y1 = np.minimum(y0 + 1, H - 1)
    a = img[y0, x0, :3] * (1 - fx) + img[y0, x1, :3] * fx
    b = img[y1, x0, :3] * (1 - fx) + img[y1, x1, :3] * fx
    return a * (1 - fy) + b * fy


def contour(w, f: FalloffSpec):
    c = f.contour
    if c == "SMOOTH":
        w = _smooth(w)
    elif c == "EASE_IN":
        w = np.clip(w, 0, 1) ** 2
    elif c == "EASE_OUT":
        w = 1.0 - (1.0 - np.clip(w, 0, 1)) ** 2
    elif c == "STEPS":
        n = max(int(f.steps), 1)
        w = np.floor(np.clip(w, 0, 1) * n + 1e-9) / n
    elif c == "WAVE":
        n = max(int(f.steps), 1)
        w = 0.5 - 0.5 * np.cos(np.clip(w, 0, 1) * n * 2.0 * np.pi)
    elif c == "CURVE" and len(f.curve_lut) > 1:
        lut = np.asarray(f.curve_lut, dtype=np.float64)
        w = np.interp(np.clip(w, 0, 1), np.linspace(0.0, 1.0, len(lut)), lut)
    if f.out_min != 0.0 or f.out_max != 1.0:
        w = f.out_min + (f.out_max - f.out_min) * w
    return w


def _local(points, f):
    Mi = np.asarray(f.matrix_inv, dtype=np.float64).reshape(4, 4)
    return points @ Mi[:3, :3].T + Mi[:3, 3]


def single(points, f: FalloffSpec, ctx=None, acc=None):
    n = len(points)
    if f.shape == "INFINITE":
        w = np.ones(n)
    elif f.shape == "NOISE":
        from .noise import noise3w
        w = np.clip(noise3w(points, f.noise_scale, f.noise_seed, f.noise_w) * 0.5 + 0.5, 0, 1)
        if f.softness > 0:
            w = _smooth((w - 0.5) / max(f.softness, 1e-3) + 0.5)
    elif f.shape == "ATTRIBUTE":
        a = (ctx or {}).get("attrs", {}).get(f.attr or "nmg_weight")
        if a is None or len(a) != n:
            w = np.ones(n) if (f.attr or "nmg_weight") == "nmg_weight" else np.zeros(n)
        else:
            a = np.asarray(a, dtype=np.float64)
            if a.ndim == 2:                       # cor → luminância; vetor → comprimento
                a = a[:, :3] @ np.array([0.2126, 0.7152, 0.0722]) if a.shape[1] == 4 else np.linalg.norm(a, axis=1)
            w = np.clip(a, 0.0, 1.0)
    elif f.shape in ("GEOMETRY", "VERTEX_MAP", "CURVE", "PAINT"):
        v = FIELD_DATA.get(f.tex_key)
        if callable(v):                          # campo calculado nos pontos pedidos (Object / Volume)
            v = v(points)
        w = np.asarray(v, dtype=np.float64) if v is not None and len(v) == n else np.zeros(n)
    elif f.shape == "RANDOM":
        w = np.random.default_rng([int(f.noise_seed) & 0xFFFFFFFF, 41]).random(n)
    elif f.shape == "CASCADE":
        c = ctx or {}
        rank = np.asarray(c.get("index", np.arange(n)), dtype=np.float64)
        if len(rank) != n:
            rank = np.arange(n, dtype=np.float64)
        if f.cascade_order == "RANDOM":
            # ordem aleatória fixa pelo Seed (a mesma em todos os frames)
            perm = np.random.default_rng([int(f.noise_seed) & 0xFFFFFFFF, 53]).permutation(n)
            rank = np.empty(n); rank[perm] = np.arange(n, dtype=np.float64)
        elif f.cascade_order == "FALLOFF" and acc is not None and len(acc) == n:
            # ponto a ponto pelo falloff: mais peso primeiro; empate pela ordem do ID
            order = np.lexsort((rank, -np.round(np.asarray(acc, dtype=np.float64), 9)))
            rank = np.empty(n); rank[order] = np.arange(n, dtype=np.float64)
        if f.cascade_reverse:
            rank = (n - 1) - rank
        if f.cascade_shift:
            rank = np.mod(rank - int(f.cascade_shift), n)
        if f.cascade_mode == "OFFSET":
            # slider: cada clone faz 0→1 numa janela de largura Width, em fila pela ordem
            u = rank / max(n - 1, 1)
            o = min(max(float(f.cascade_width), 0.0), 1.0)
            wd = max(1.0 / max(n, 1) + o * (1.0 - 1.0 / max(n, 1)), 1e-4)
            t = np.clip((float(f.cascade_offset) - u * (1.0 - wd)) / wd, 0.0, 1.0)
            a = 1.0 + 3.0 * min(max(float(f.cascade_ease), 0.0), 1.0)
            ta = t ** a
            w = ta / np.maximum(ta + (1.0 - t) ** a, 1e-12)
        else:
            frame = float(c.get("frame", 0.0))
            dur = max(float(f.cascade_duration), 1e-6)
            w = np.clip((frame - float(f.cascade_start) - rank * float(f.cascade_spacing)) / dur, 0.0, 1.0)
    elif f.shape == "FORMULA":
        c = dict(ctx or {}); c["seed"] = f.noise_seed
        w = np.clip(_formula.evaluate(f.formula, n, c, points, acc), 0.0, 1.0)
    elif f.shape == "TEXTURE":
        img = TEXTURES.get(f.tex_key)
        if img is None:
            w = np.zeros(n)
        else:
            q = _local(points, f)
            w = sample_texture(img, q[:, 0] * 0.5 + 0.5, q[:, 1] * 0.5 + 0.5)
    else:
        q = _local(points, f)
        x, y, z = q[:, 0], q[:, 1], q[:, 2]
        if f.shape == "SPHERE":
            w = _edge(np.sqrt(x * x + y * y + z * z), f.softness)
        elif f.shape == "BOX":
            w = _edge(np.maximum(np.maximum(np.abs(x), np.abs(y)), np.abs(z)), f.softness)
        elif f.shape == "CYLINDER":
            w = np.minimum(_edge(np.sqrt(x * x + y * y), f.softness), _edge(np.abs(z), f.softness))
        elif f.shape == "CONE":
            r = np.sqrt(x * x + y * y)
            inside_h = _edge(np.where(z > 0, z, 1e9), f.softness) * (z > 0)
            w = np.minimum(inside_h, _edge(r / np.maximum(z, 1e-9), f.softness)) * (z > 0)
        elif f.shape == "TORUS":
            d = np.sqrt((np.sqrt(x * x + y * y) - 1.0) ** 2 + z * z) / max(float(f.ring), 1e-6)
            w = _edge(d, f.softness)
        elif f.shape == "CAPSULE":
            h = max(float(f.length), 0.0)
            zc = z - np.clip(z, -h, h)
            w = _edge(np.sqrt(x * x + y * y + zc * zc), f.softness)
        elif f.shape == "RADIAL":
            a = np.mod(np.arctan2(y, x), 2.0 * np.pi) / (2.0 * np.pi)      # 0→1 a partir do +X, anti-horário
            sweep = float(f.angle) / (2.0 * np.pi)
            if sweep >= 1.0:
                w = np.ones(n)
            else:
                soft = max(float(f.softness) * 0.25, 1e-6)
                w = _smooth((sweep - a) / soft)
        elif f.shape == "LINEAR":
            # −Z cheio, +Z vazio; a borda tem largura = softness (em unidades do Empty)
            soft = max(f.softness, 1e-6)
            w = _smooth(0.5 - z / soft)
        else:
            w = np.ones(n)
    if not (f.shape == "CASCADE" and f.cascade_mode == "OFFSET"):     # a cascata tem o próprio Ease
        w = contour(w, f)
    if f.invert:
        w = 1.0 - w
    return w * f.weight


def has_temporal(specs):
    return any(f.shape in TEMPORAL for f in specs)


def combine_state(points, specs, ctx=None, prev=None):
    """Peso final e o estado das camadas com memória (Freeze/Decay).

    prev: lista com o peso guardado de cada camada com memória no frame anterior."""
    n = len(points)
    if not specs:
        return np.ones(n), []
    w = None
    new = []
    k = 0
    for f in specs:
        if f.shape in TEMPORAL:
            cur = np.ones(n) if w is None else np.clip(w, 0.0, 1.0)
            p = prev[k] if prev is not None and k < len(prev) and len(prev[k]) == n else None
            if p is not None and np.isnan(p).any():
                p = np.where(np.isnan(p), cur, p)
            if p is None:
                held = cur
            elif f.shape == "FREEZE":
                held = np.maximum(cur, p)
            else:
                held = np.maximum(cur, p * (1.0 - min(max(float(f.rate), 0.0), 1.0)))
            new.append(held.copy()); k += 1
            w = cur + (held - cur) * f.weight
            continue
        v = single(points, f, ctx, w)
        if f.shape == "CASCADE" and f.cascade_order == "FALLOFF" and w is not None:
            w = v                       # as camadas acima só deram a ordem
            continue
        if w is None:
            w = v if f.blend != "SUBTRACT" else 1.0 - v
            continue
        if f.blend == "ADD":
            w = w + v
        elif f.blend == "SUBTRACT":
            w = w - v
        elif f.blend == "MULTIPLY":
            w = w * v
        elif f.blend == "MIN":
            w = np.minimum(w, v)
        else:
            w = np.maximum(w, v)
    return np.clip(w, 0.0, 1.0), new


def combine(points, specs, ctx=None):
    """Peso final dos clones. Sem falloffs = 1. (Camadas com memória sem estado = passam direto.)"""
    return combine_state(points, specs, ctx, None)[0]
