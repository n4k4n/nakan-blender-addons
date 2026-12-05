"""Avaliação da pilha: gerador (Clones) → effectors em ordem (o Push Apart é um
deles) → dinâmica.

Cache: os resultados de cada Push Apart são guardados pela chave (entrada,
parâmetros), então mexer num effector DEPOIS dele não refaz a colisão.

Estado temporal:
  * Push Apart com warm start: parte da solução anterior (rápido e sem tremor);
    quando Distance diminui, o deslocamento anterior é reduzido na mesma
    proporção (o Push Apart só afasta).
  * Delay/Spring e Dinâmica guardam histórico por frame (hist / dyn_hist).
"""
import time
import numpy as np

from .quat import quat_mul
from .push_hull import PushParams, PushStats, push_apart, random_rotations
from .effectors import EffectorSpec, apply, _stateful, STATEFUL, color_step, CALLBACKS, _slerp
from .falloff import combine as falloff_weights, combine_state, has_temporal, combine
from .dynamics import step as dyn_step


def _akey(*arrs):
    return hash(tuple(a.tobytes() for a in arrs))


def base_color(c):
    """Cor inicial dos clones: atributo 'color' do GN (se houver) ou branco."""
    a = getattr(c, "attrs", {}).get("color")
    n = len(c)
    if a is not None and len(a) == n:
        a = np.asarray(a, dtype=np.float64)
        if a.ndim == 2 and a.shape[1] >= 3:
            return a[:, :3].copy()
        if a.ndim == 1:
            return np.repeat(a[:, None], 3, 1)
    return np.ones((n, 3))



WARM_KEEP = 0.6    # Push Apart: parte do empurrão do frame anterior que entra como ponto de partida

class Pipeline:
    def __init__(self, clones):
        self.clones = clones
        self._cache = {}
        self.last_stats = {}
        self.last_weights = []
        self.last_color = None    # (N,3) cor por clone (effectors com Cor ligada); None = branco
        self.last_color_a = None  # (N,) quanto os effectors de cor agem (0 = cor original do material)
        self._prev = {}           # índice do Push Apart → (offset, distance) da última avaliação
        self.push_hist = {}       # frame → {índice do Push Apart: estado} (tocar = pular para o frame)
        self._frame = None
        self._start = None
        self._editing = False
        self.hist = {}            # frame → estado dos effectors com memória
        self.dyn_hist = {}        # frame → estado da dinâmica
        self.needs_preroll = False
        self.last_dyn = None

    def adopt(self, old):
        """Herda o estado temporal de outro Pipeline casando os clones pelo ID.
        Quem é novo fica com NaN (começa do zero na próxima avaliação)."""
        oi = np.asarray(getattr(old.clones, "ids", np.arange(len(old.clones))))
        ni = np.asarray(getattr(self.clones, "ids", np.arange(len(self.clones))))
        if len(oi) != len(np.unique(oi)) or len(ni) != len(np.unique(ni)) or not len(oi) or not len(ni):
            return                                  # nada a herdar (ex.: antes eram 0 clones)
        order = np.argsort(oi)
        pos = np.searchsorted(oi[order], ni)
        pos = np.clip(pos, 0, max(len(oi) - 1, 0))
        found = (len(oi) > 0) & (oi[order][pos] == ni) if len(oi) else np.zeros(len(ni), bool)
        src = order[pos]
        n_old = len(oi)

        def remap(a):
            a = np.asarray(a)
            if a.ndim == 0 or a.shape[0] != n_old:
                return a
            out = np.full((len(ni),) + a.shape[1:], np.nan if a.dtype.kind == "f" else 0, dtype=a.dtype)
            out[found] = a[src[found]]
            return out

        def remap_state(st):
            if isinstance(st, dict):
                return {k: remap_state(v) for k, v in st.items()}
            if isinstance(st, list):
                return [remap_state(v) for v in st]
            if isinstance(st, np.ndarray):
                return remap(st)
            return st
        self.hist = {f: remap_state(v) for f, v in old.hist.items()}
        self.dyn_hist = {}
        self.push_hist = {}
        self._prev = {k: (np.nan_to_num(remap(v[0])), v[1],
                          None if len(v) < 3 or v[2] is None else np.nan_to_num(remap(v[2])))
                      for k, v in old._prev.items()
                      if isinstance(v[0], np.ndarray) and v[0].shape[0] == n_old}

    def reset_history(self):
        self.hist = {}
        self.dyn_hist = {}
        self.push_hist = {}

    def reset_temporal(self):
        self._prev = {}

    def invalidate(self):
        self._cache.clear()

    # -------------------------------------------------------------- Push Apart
    def _push(self, idx, pos, rot, scl, pp: PushParams, falloffs, time_budget, project, project_key,
              warm, smooth, use_numba, follow=False):
        c = self.clones
        if pp.random_rotation:
            rr = random_rotations(len(c), pp)
            rot = quat_mul(rot, rr)
        dist_w = falloff_weights(pos if follow else c.rest_pos, list(falloffs),
                                 {"attrs": getattr(c, "attrs", {})}) if falloffs else None
        key = ("push", idx, _akey(pos, rot, scl), pp.key(), tuple(falloffs), project_key, c.version)
        # De onde vem o ponto de partida:
        #  editando (slider/Empty no mesmo frame): a última avaliação, sem amortecer (resposta imediata);
        #  Stabilize > 0: o frame anterior guardado em push_hist, então o frame N dá o mesmo resultado
        #   tocando ou pulando para ele (sem o anterior, o runtime faz o pré-roll);
        #  Stabilize = 0: do zero em todo frame (sem memória).
        f = self._frame
        if f is None or self._editing:
            prev = self._prev.get(idx); src = "edit"
        elif pp.stabilize > 0:
            ph = self.push_hist.get(f - 1)
            prev = ph.get(idx) if ph else None; src = "seq"
            if prev is None and self._start is not None and f > self._start:
                self.needs_preroll = True
        else:
            prev = None; src = "fresh"
        use_warm = warm and prev is not None and prev[0].shape == pos.shape
        smooth = use_warm and src == "seq"
        hit = self._cache.get(("push", idx))
        if not use_warm and hit is not None and hit[0] == key:
            new_pos, stats = hit[1]
        else:
            init = None
            if use_warm:
                pd = prev[1] or 0.0
                s = min(1.0, pp.distance / pd) if pd > 1e-9 else 1.0
                # relaxa o empurrão herdado: o solver só afasta, então um empurrão que deixou de ser
                # necessário (um clone voando por dentro dos outros) ficava para sempre e espalhava a forma.
                # Encolhendo um pouco a cada frame, o que sobra volta ao lugar e o resto o solver refaz.
                # relaxa o empurrão herdado dos clones PARADOS enquanto outros se mexem: o solver só afasta,
                # então um clone já pousado empurrado por outro que passou por dentro dele ficava deslocado
                # para sempre e a forma se espalhava. Quem se mexe não relaxa (numa grade com Noise, nada
                # relaxa e o custo fica o de antes); com tudo parado nada relaxa (resultado estável).
                init = prev[0] * s
                pin = prev[3] if len(prev) > 3 else None
                if pin is not None and pin.shape == pos.shape:
                    tol = 1e-5 * (1.0 + float(np.abs(pos).max(initial=0.0)))
                    moved = np.abs(pin - pos).max(axis=1) > tol
                    if moved.any() and not moved.all():
                        init = init.copy()
                        init[~moved] *= WARM_KEEP
                # falloff: onde o peso caiu, o deslocamento anterior cai junto (o solver só afasta e os
                # clones de peso 0 ficam parados, então sem isso o empurrão ficava para sempre)
                if dist_w is not None:
                    wp = prev[2] if len(prev) > 2 and prev[2] is not None and len(prev[2]) == len(dist_w) else None
                    wn = np.clip(dist_w, 0.0, 1.0)
                    if wp is None:
                        ratio = wn
                    else:
                        wp = np.clip(wp, 0.0, 1.0)
                        ratio = np.where(wp > 1e-6, np.minimum(wn / np.maximum(wp, 1e-6), 1.0), wn)
                    init = init * ratio[:, None]
            r_eff = c.radius * (np.abs(scl).max(axis=1) / np.maximum(np.abs(c.rest_scale).max(axis=1), 1e-12))
            new_pos, stats = push_apart(pos, rot, scl, r_eff, c.piece_index, c.hulls, pp, time_budget,
                                        init_offset=init, project=project, use_numba=use_numba,
                                        dist_weight=dist_w)
            if use_warm and smooth:
                alpha = 1.0 - 0.9 * min(max(pp.stabilize, 0.0), 1.0)
                new_pos = pos + init + (new_pos - pos - init) * alpha
                if project is not None:
                    new_pos = project(new_pos)
            elif not use_warm and not stats.budget_hit:
                self._cache[("push", idx)] = (key, (new_pos, stats))
        tup = ((new_pos - pos).astype(np.float32), pp.distance,
               None if dist_w is None else np.asarray(dist_w, dtype=np.float32).copy(), pos.astype(np.float32))
        self._prev[idx] = tup
        if f is not None and src != "edit":
            self.push_hist.setdefault(f, {})[idx] = tup
            if len(self.push_hist) > 1000:              # memória: guarda os frames mais perto do atual
                for k in sorted(self.push_hist, key=lambda k: abs(k - f))[600:]:
                    del self.push_hist[k]
        w = dist_w if dist_w is not None else np.ones(len(c))
        return new_pos, rot, stats, w

    # -------------------------------------------------------------- tudo
    def evaluate(self, push_p: PushParams = None, time_budget=None, project=None, project_key=None,
                 warm=False, smooth=None, use_numba=True, effectors=(), push_falloffs=(), frame=None,
                 start_frame=None, dyn=None, dyn_falloffs=(), projectors=None, fps=24.0, editing=False):
        """Retorna (pos (N,3), rot (N,4), scale (N,3)) e preenche last_stats.

        effectors:  EffectorSpec em ordem; kind PUSH_APART leva .push (PushParams).
        push_p:     (compatibilidade) Push Apart extra no fim da pilha.
        projectors: {índice do effector: (função, chave)} para a Restrição de cada Push Apart.
        """
        c = self.clones
        t0 = time.perf_counter()
        pos, rot, scl = c.rest_pos, c.rest_rot, c.rest_scale
        stack = list(effectors)
        if push_p is not None:
            stack.append(EffectorSpec("PUSH_APART", push=push_p, falloffs=tuple(push_falloffs)))
        f = 0 if frame is None else int(frame)
        self._frame = None if frame is None else f
        self._start = start_frame
        self._editing = bool(editing)
        prev_state = self.hist.get(f - 1)
        if not isinstance(prev_state, dict):
            prev_state = None
        self.needs_preroll = False
        new_state = {}
        si = 0
        n = len(c)
        t_sec = (f - (start_frame if start_frame is not None else 0)) / max(float(fps), 1e-6)
        ctx = {"index": np.arange(n), "count": n, "frame": f, "time": t_sec, "attrs": getattr(c, "attrs", {})}
        weights = []
        stats = PushStats()
        col = None
        col_a = None                               # alfa da cor: quanto os effectors de cor agem
        gmult = None; gleft = 0                    # effector Group: multiplica os de baixo
        snaps = []                                 # estado antes de cada effector (ReEffector volta para ele)
        for idx, e in enumerate(stack):
            snaps.append((pos, rot, scl, col))
            # onde o falloff mede cada clone: onde ele está agora (depois dos effectors de cima) ou onde começou
            wp = pos if getattr(e, "follow", False) else c.rest_pos
            if e.kind == "REEFFECTOR":
                gm = None
                if gleft > 0:
                    gm = gmult; gleft -= 1
                wf = combine(wp, list(e.falloffs), ctx) * e.strength
                if gm is not None:
                    wf = wf * gm
                ww = np.clip(wf, 0.0, 1.0)
                k = idx - int(e.group_size) if int(e.group_size) > 0 else 0
                tp, tq, ts, tc = snaps[max(k, 0)]
                if e.affect_pos:
                    pos = pos + (tp - pos) * ww[:, None]
                if e.affect_rot:
                    rot = _slerp(rot, tq, ww)
                if e.affect_scale:
                    scl = scl + (ts - scl) * ww[:, None]
                if e.affect_color and col is not None:
                    tcol = tc if tc is not None else base_color(c)
                    col = col + (tcol - col) * ww[:, None]
                weights.append(wf)
                continue
            if e.kind == "GROUP":
                gw = combine(wp, list(e.falloffs), ctx) * e.strength
                gmult, gleft = np.clip(gw, 0.0, None), max(int(e.group_size), 0)
                weights.append(gw)
                continue
            gm = None
            if gleft > 0:
                gm = gmult; gleft -= 1
            if e.kind == "PUSH_APART":
                if e.push is None:
                    weights.append(np.zeros(len(c))); continue
                proj, pkey = (None, None)
                if projectors and idx in projectors:
                    proj, pkey = projectors[idx]
                elif push_p is not None and idx == len(stack) - 1:
                    proj, pkey = project, project_key
                pos, rot, stats, w = self._push(idx, pos, rot, scl, e.push, e.falloffs, time_budget, proj, pkey,
                                                warm, smooth, use_numba, follow=getattr(e, "follow", False))
            else:
                wf = None
                if has_temporal(e.falloffs):
                    pf = prev_state.get(("f", idx)) if prev_state is not None else None
                    if pf is None and start_frame is not None and f > start_frame:
                        self.needs_preroll = True
                    wf, fst = combine_state(wp, e.falloffs, ctx, pf)
                    new_state[("f", idx)] = fst; si += 1
                if gm is not None:
                    wf = (combine(wp, list(e.falloffs), ctx) if wf is None else wf) * gm
                if e.kind == "GN":
                    w = (combine(wp, list(e.falloffs), ctx) if wf is None else wf) * e.strength
                    cb = CALLBACKS.get(e.tex_key)
                    cur_col = col if col is not None else base_color(c)
                    res = cb(pos, rot, scl, cur_col, w, c.rest_pos, getattr(c, "attrs", {}),
                             getattr(c, "ids", np.arange(n))) if cb is not None else None
                    if res is not None:
                        ww = np.clip(w, 0.0, 1.0)
                        p2, q2, s2, c2 = res
                        if e.affect_pos:
                            pos = pos + (p2 - pos) * ww[:, None]
                        if e.affect_rot:
                            rot = _slerp(rot, q2, ww)
                        if e.affect_scale:
                            scl = scl + (s2 - scl) * ww[:, None]
                        if e.affect_color and c2 is not None:
                            col = cur_col + (c2 - cur_col) * ww[:, None]
                            col_a = np.maximum(np.zeros(n) if col_a is None else col_a, ww)
                    weights.append(w)
                    continue
                if e.kind in STATEFUL:
                    if prev_state is None and start_frame is not None and f > start_frame:
                        self.needs_preroll = True
                    st = prev_state.get(("e", idx)) if prev_state is not None else None
                    if wf is None and getattr(e, "follow", False):
                        wf = combine(wp, list(e.falloffs), ctx)
                    pos, rot, scl, w, ns = _stateful(pos, rot, scl, c.rest_pos, e, st, ctx, wf)
                    new_state[("e", idx)] = ns; si += 1
                else:
                    pos, rot, scl, w = apply(pos, rot, scl, c.rest_pos, e, weight_points=wp, ctx=ctx, w=wf)
                if e.affect_color:
                    if col is None:
                        col = base_color(c)
                        col_a = np.ones(len(c)) if "color" in getattr(c, "attrs", {}) else np.zeros(len(c))
                    col = color_step(col, wp, e, w)
                    if e.kind != "PUSH_APART" and w is not None:
                        if col_a is None:
                            col_a = np.ones(n) if "color" in getattr(c, "attrs", {}) else np.zeros(n)
                        col_a = np.maximum(col_a, np.clip(np.asarray(w, dtype=np.float64), 0.0, 1.0))
            weights.append(w)
        if si:
            self.hist[f] = new_state
        if dyn is not None:
            prev = self.dyn_hist.get(f - 1)
            if prev is None and start_frame is not None and f > start_frame:
                self.needs_preroll = True
            act = falloff_weights(pos if getattr(dyn, "follow", False) else c.rest_pos, list(dyn_falloffs), ctx) \
                if dyn_falloffs else np.ones(len(c))
            pos, rot, st = dyn_step(prev, pos, rot, scl, act, c, dyn)
            self.dyn_hist[f] = st
            self.last_dyn = st
        self.last_weights = weights
        if col is None and "color" in getattr(c, "attrs", {}):
            col = base_color(c)                   # cor que veio do GN passa direto
            col_a = np.ones(len(c))
        self.last_color = col
        self.last_color_a = (np.ones(len(col)) if col_a is None else col_a) if col is not None else None
        self.last_stats = {"seconds": time.perf_counter() - t0, "push": stats}
        return pos, rot, scl

    def step_effectors(self, effectors, frame, start_frame=None, fps=24.0):
        """Pré-roll só da pilha (sem Push Apart caro?) — avalia tudo exceto a dinâmica."""
        self.evaluate(None, effectors=effectors, frame=frame, start_frame=start_frame, fps=fps)
