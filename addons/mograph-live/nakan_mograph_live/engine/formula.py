"""Fórmulas por clone (Field e Effector Formula), avaliadas com numpy.

Só expressões matemáticas: a fórmula é validada pela árvore sintática antes de
rodar (nada de atributos, imports, chamadas fora da lista). Uma cena de outra
pessoa não consegue executar código por aqui.

Variáveis (arrays por clone):
  id      índice do clone (0, 1, 2…)       count  número de clones
  t       tempo em segundos (desde o início da cena)
  f       frame atual
  x, y, z posição de repouso do clone
  u       id / (count − 1): 0 → 1 ao longo dos clones
  rnd     aleatório 0–1 por clone (fixo)
  w       peso das camadas acima (só em Fields)
Funções: sin cos tan asin acos atan atan2 sqrt abs exp log pow min max clamp
         floor ceil frac mod fract smoothstep mix step noise(x,y,z)
Constantes: pi, tau, e
"""
import ast
import numpy as np

from .noise import perlin3

_FUNCS = {
    "sin": np.sin, "cos": np.cos, "tan": np.tan, "asin": np.arcsin, "acos": np.arccos, "atan": np.arctan,
    "atan2": np.arctan2, "sqrt": lambda a: np.sqrt(np.maximum(a, 0.0)), "abs": np.abs, "exp": np.exp,
    "log": lambda a: np.log(np.maximum(a, 1e-30)), "pow": np.power, "min": np.minimum, "max": np.maximum,
    "clamp": lambda a, lo=0.0, hi=1.0: np.clip(a, lo, hi), "floor": np.floor, "ceil": np.ceil,
    "frac": lambda a: a - np.floor(a), "fract": lambda a: a - np.floor(a), "mod": np.mod,
    "smoothstep": lambda e0, e1, a: (lambda t: t * t * (3 - 2 * t))(np.clip((a - e0) / np.where(e1 - e0 == 0, 1e-9, e1 - e0), 0, 1)),
    "mix": lambda a, b, t: a + (b - a) * t, "step": lambda e0, a: (a >= e0).astype(float),
    "noise": lambda a, b, c: perlin3(np.asarray(a, float), np.asarray(b, float), np.asarray(c, float), 0),
    "round": np.round, "sign": np.sign,
}
_CONST = {"pi": np.pi, "tau": 2 * np.pi, "e": np.e}
VARS = ("id", "count", "t", "f", "x", "y", "z", "u", "rnd", "w")

_ALLOWED = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Call, ast.Name, ast.Load, ast.Constant,
            ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow, ast.Mod, ast.FloorDiv, ast.USub, ast.UAdd,
            ast.Compare, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.IfExp, ast.BoolOp, ast.And, ast.Or)

_cache = {}


class FormulaError(ValueError):
    pass


def compile_formula(src):
    """Valida e compila. Levanta FormulaError com uma mensagem legível."""
    hit = _cache.get(src)
    if hit is not None:
        return hit
    s = (src or "").replace("^", "**").strip() or "0"
    try:
        tree = ast.parse(s, mode="eval")
    except SyntaxError as ex:
        raise FormulaError(f"Invalid formula: {ex.msg}") from None
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED):
            raise FormulaError(f"Not allowed in the formula: {type(node).__name__}")
        if isinstance(node, ast.Name) and node.id not in _FUNCS and node.id not in _CONST and node.id not in VARS:
            raise FormulaError(f"Unknown name: {node.id}")
        if isinstance(node, ast.Call) and not (isinstance(node.func, ast.Name) and node.func.id in _FUNCS):
            raise FormulaError("Only the listed functions can be called")
        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float)):
            raise FormulaError("Only numbers are allowed in the formula")
    # números inteiros viram float: 9**9**9 estoura em inf na hora, em vez de travar
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, int) and not isinstance(node.value, bool):
            node.value = float(node.value)
    code = compile(tree, "<formula>", "eval")
    _cache[src] = code
    return code


def _where(c, a, b):
    return np.where(c, a, b)


def evaluate(src, n, ctx=None, points=None, w=None):
    """Valor por clone (array (n,)). Erros viram zeros (e ficam em last_error)."""
    ctx = ctx or {}
    try:
        code = compile_formula(src)
    except FormulaError as ex:
        evaluate.last_error = str(ex)
        return np.zeros(n)
    idx = np.asarray(ctx.get("index", np.arange(n)), dtype=np.float64)
    count = float(ctx.get("count", n))
    P = np.zeros((n, 3)) if points is None else np.asarray(points, dtype=np.float64)
    rng = np.random.default_rng([int(ctx.get("seed", 0)) & 0xFFFFFFFF, 77])
    ns = dict(_FUNCS); ns.update(_CONST)
    ns.update(id=idx, count=count, t=float(ctx.get("time", 0.0)), f=float(ctx.get("frame", 0.0)),
              x=P[:, 0], y=P[:, 1], z=P[:, 2], u=idx / max(count - 1.0, 1.0), rnd=rng.random(n),
              w=np.ones(n) if w is None else np.asarray(w, dtype=np.float64))
    try:
        with np.errstate(all="ignore"):
            v = eval(code, {"__builtins__": {}}, ns)
        v = np.broadcast_to(np.asarray(v, dtype=np.float64), (n,)).copy()
        v[~np.isfinite(v)] = 0.0
        evaluate.last_error = ""
        return v
    except Exception as ex:  # noqa: BLE001 - fórmula do usuário
        evaluate.last_error = f"Formula error: {ex}"
        return np.zeros(n)


evaluate.last_error = ""


def uses_time(src):
    try:
        tree = ast.parse((src or "0").replace("^", "**"), mode="eval")
    except SyntaxError:
        return False
    return any(isinstance(nd, ast.Name) and nd.id in ("t", "f") for nd in ast.walk(tree))
