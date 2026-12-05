"""Estado em memória (não salvo): pipeline com cache por objeto, agendador ao vivo, handlers."""
import time
import bpy
import numpy as np
from bpy.app.handlers import persistent

from .engine import PushParams, Pipeline, segments_projector, FalloffSpec, EffectorSpec, DynParams
from . import output, source

PREROLL_DEFER = 0.3            # s sem mexer antes de refazer o histórico (Delay/Spring/Freeze/dinâmica)
PREROLL_DEFER_FRAMES = 8       # pré-roll curto não precisa adiar
LIVE_TIME_BUDGET = 0.1   # s, teto do Push Apart por atualização no Live Edit
FRACTURE_DEBOUNCE = 0.12  # s parado no slider antes de refazer a fratura


class _RT:
    __slots__ = ("pipeline", "names", "dirty", "source_dirty", "stats",
                 "fracture_dirty", "fracture_t", "last_frame", "proj", "proj_key", "last_pos", "last_weights",
                 "hist_invalid", "spec_map", "piece_ov", "edit_t", "preroll_pending", "last_rot", "last_scl", "weight_names", "weight_raw",
                 "channels", "time_dep", "src_dynamic", "pos_hist", "last_vel", "spec_kinds", "static_extra", "trail_buf", "mw", "time_dep_own")

    def __init__(self):
        self.pipeline = None
        self.names = []
        self.dirty = True
        self.source_dirty = True
        self.stats = {}
        self.fracture_dirty = False
        self.fracture_t = 0.0
        self.last_frame = None
        self.proj = None
        self.proj_key = None
        self.last_pos = None
        self.last_weights = []
        self.hist_invalid = True
        self.spec_map = []
        self.piece_ov = None
        self.last_rot = None
        self.last_scl = None
        self.weight_names = []
        self.weight_raw = []          # w_<nome exato do effector> (para o Read Clones > Effector)
        self.edit_t = 0.0             # última edição do usuário (arrastar slider)
        self.preroll_pending = False  # pré-roll adiado até o slider parar
        self.channels = {}            # alvos dos canais da fonte (Inheritance → Canal da fonte)
        self.time_dep = None          # o resultado depende do frame? (None = recalcular)
        self.src_dynamic = False      # a fonte pode mudar com o tempo (GN, animação)
        self.pos_hist = {}            # frame → (ids, posições) para a velocidade
        self.last_vel = None
        self.spec_kinds = []
        self.trail_buf = []               # rastro ao vivo: [(frame, ids, pos, rot, scl, cor)]
        self.static_extra = (None, {})   # (clones, atributos que não mudam por frame)
        self.mw = None                    # matriz do objeto MoGraph no último cálculo (moveu → refaz)
        self.time_dep_own = None          # depende do frame por conta própria (sem contar a fonte)?


_state = {}
baking = False


def rt(ob):
    key = ob.session_uid
    r = _state.get(key)
    if r is None:
        r = _state[key] = _RT()
    return r


def peek(ob):
    return _state.get(ob.session_uid)


def mark_dirty(ob, user_edit=True):
    """Mudança feita pelo usuário: refaz e invalida o histórico do Delay/Spring.
    Num objeto bakeado, o bake fica desatualizado e o viewport volta a mostrar o resultado ao vivo."""
    s = getattr(ob, "nakan_mograph", None)
    if s is None or not s.is_output:
        return
    r = rt(ob)
    r.dirty = True
    r.hist_invalid = True
    r.time_dep = None
    r.edit_t = time.perf_counter()
    if user_edit and s.is_baked and not s.bake_stale and not baking:
        s.bake_stale = True
    schedule()


def mark_fracture_dirty(ob):
    r = rt(ob)
    r.fracture_dirty = True
    r.fracture_t = time.perf_counter()
    mark_dirty(ob)


def showing_bake(ob):
    """O viewport toca o bake (e nada precisa ser calculado)."""
    s = ob.nakan_mograph
    return bool(s.is_baked and not s.bake_stale and s.bake_mesh is not None)


def is_live(ob):
    """Este MoGraph recalcula sozinho agora (Live ligado e sem bake em uso)."""
    s = getattr(ob, "nakan_mograph", None)
    return bool(s is not None and s.is_output and s.live and not showing_bake(ob))


def any_live():
    return any(is_live(ob) for ob in _outputs())


# ------------------------------------------------------------------ agendador (sempre ao vivo)
_scheduled = False


def schedule():
    """Pede um recálculo no próximo ciclo da interface (várias mudanças viram um só cálculo)."""
    global _scheduled
    if _scheduled or bpy.app.background:
        return
    _scheduled = True
    bpy.app.timers.register(_process, first_interval=0.0)


def _render_running():
    try:
        return bpy.app.is_job_running("RENDER")
    except Exception:
        return False


def _process():
    """Recalcula os MoGraph com Live ligado que têm algo pendente. Volta a rodar enquanto
    houver espera (fratura lenta parada no slider, histórico adiado)."""
    global _scheduled
    _scheduled = False
    if baking or _render_running():
        return 0.2 if (baking or _render_running()) and _pending() else None
    again = None
    changed = False
    for ob in list(_outputs()):
        if not is_live(ob):
            continue
        r = rt(ob)
        wait = FRACTURE_DEBOUNCE if r.stats.get("fracture_seconds", 0.0) > 0.05 else 0.0
        if r.fracture_dirty and time.perf_counter() - r.fracture_t < wait:
            again = 0.03
            continue
        if r.preroll_pending:
            if time.perf_counter() - r.edit_t >= PREROLL_DEFER:
                r.dirty = True                 # slider parou: refaz o histórico inteiro
            else:
                again = 0.05
        if r.dirty or r.fracture_dirty or r.pipeline is None:
            try:
                write_live(ob)
                changed = True
            except Exception as e:             # nunca travar a interface
                r.dirty = False
                print("Nakan MoGraph Live:", ob.name, e)
            if r.preroll_pending:
                again = 0.05
    if changed:
        from . import overlay
        overlay.redraw_all()
    if again is not None:
        _scheduled = True
    return again


def _pending():
    return any(is_live(ob) and (rt(ob).dirty or rt(ob).fracture_dirty) for ob in _outputs())


def time_dependent(ob):
    """O resultado muda com o frame? (parâmetros animados, Empties animados, Delay/Spring,
    ruído animado, cascata, fonte animada…). Guardado até a próxima edição."""
    r = rt(ob)
    if r.time_dep is None:
        from .ops import needs_per_frame, has_stateful
        s = ob.nakan_mograph
        src = s.source_object if s.source_type in {"OBJECT", "POINTS", "TEXT"} else None
        def _dyn(o):
            return bool(o is not None and (o.animation_data or o.parent is not None or any(
                m.type == "NODES" for m in o.modifiers) or o.constraints or
                (o.data is not None and getattr(o.data, "shape_keys", None) is not None)))
        fill = s.fill_object if (s.source_type == "POINTS" and s.clone_layout == "VOLUME") else None
        r.src_dynamic = _dyn(src) or _dyn(fill)
        if s.source_type == "COLLECTION" and s.pieces_collection is not None:
            # objetos da collection animados (ex.: nulls para o Tracer): relê as posições a cada frame
            r.src_dynamic = r.src_dynamic or any(_dyn(o) for o in s.pieces_collection.objects if o.users_scene)
        try:
            r.time_dep_own = bool(needs_per_frame(ob) or has_stateful(ob))
        except Exception:
            r.time_dep_own = True
        r.time_dep = bool(r.time_dep_own or r.src_dynamic)
    return r.time_dep


def clear_all():
    _state.clear()
    source.clear_cache()


# ------------------------------------------------------------------ parâmetros
def push_params_from_effector(e):
    return PushParams(
        mode=e.collision, distance=float(e.distance),
        axis=(e.x_axis, e.y_axis, e.z_axis),
        influence=(float(e.x_influence), float(e.y_influence), float(e.z_influence)),
        random_rotation=0.0, random_seed=0, stabilize=float(e.stabilize), max_iterations=int(e.iterations))


def push_params(s):
    p = s.push_apart
    if not p.enabled:
        return None
    return PushParams(
        mode=p.mode, distance=float(p.distance),
        axis=(p.x_axis, p.y_axis, p.z_axis),
        influence=(float(p.x_influence), float(p.y_influence), float(p.z_influence)),
        random_rotation=float(p.random_rotation), random_seed=int(p.random_seed),
        stabilize=float(p.stabilize), max_iterations=int(p.iterations))


def _time():
    sc = bpy.context.scene
    return float(sc.frame_current) + float(getattr(sc, "frame_subframe", 0.0))


def _fps():
    sc = bpy.context.scene
    return sc.render.fps / max(sc.render.fps_base, 1e-6)


def texture_key(img, empty=None):
    """Registra a imagem para o motor (pixels em cache) e devolve a chave.
    Sequência de imagens: o arquivo do frame atual (frames do Empty de imagem, se houver)."""
    if img is None:
        return None
    from .engine import falloff as _fo
    if img.source == "SEQUENCE":
        from . import extras
        path = extras.sequence_frame_path(img, bpy.context.scene.frame_current, empty)
        if path is None:
            return None
        key = ("seq", path)
        if key not in _fo.TEXTURES:
            px = extras.load_pixels(path)
            if px is None:
                return None
            for k in [k for k in _fo.TEXTURES if k[0] == "seq"][:-4]:
                del _fo.TEXTURES[k]
            _fo.TEXTURES[key] = px
        return key
    try:
        w, h = img.size
    except Exception:
        return None
    if w == 0 or h == 0:
        return None
    key = (img.name, int(w), int(h), img.filepath, bool(img.is_dirty), int(getattr(img, "generated_type", "") != ""))
    if key not in _fo.TEXTURES:
        px = np.empty(w * h * 4, np.float32)
        img.pixels.foreach_get(px)
        for k in [k for k in _fo.TEXTURES if k[0] == img.name]:
            del _fo.TEXTURES[k]
        _fo.TEXTURES[key] = px.reshape(h, w, 4).astype(np.float64)
    return key


def _plane_inv(ob, empty):
    """Matriz mundo(saída) → espaço do Empty (tamanho de exibição = 1)."""
    to_out = np.array(ob.matrix_world.inverted())
    size = float(getattr(empty, "empty_display_size", 1.0)) if empty.type == "EMPTY" else 1.0
    S = np.diag([size, size, size, 1.0])
    if empty.type == "EMPTY" and empty.empty_display_type == "IMAGE" and empty.data is not None:
        # Empty de imagem: a imagem desenhada no viewport é exatamente a área usada
        w, h = empty.data.size if empty.data.size[0] else (1, 1)
        a = h / max(w, 1)
        sx, sy = size * 0.5, size * 0.5 * a
        if a > 1:
            sx, sy = size * 0.5 / a, size * 0.5
        S = np.diag([sx, sy, size * 0.5, 1.0])
        off = np.eye(4); off[0, 3] = (empty.empty_image_offset[0] + 0.5) * size * (1 if a <= 1 else 1 / a)
        off[1, 3] = (empty.empty_image_offset[1] + 0.5) * size * (a if a <= 1 else 1)
        S = off @ S
    M = to_out @ np.array(empty.matrix_world) @ S
    try:
        return np.linalg.inv(M)
    except np.linalg.LinAlgError:
        return np.eye(4)


def gn_key(ob, ei, tree):
    from .engine import effectors as _ef
    from . import gnfx
    key = ("gn", ob.name, ei)

    def cb(pos, rot, scl, col, w, rest, attrs, ids, _ob=ob, _ei=ei, _tree=tree):
        gnfx.running = True
        try:
            return gnfx.run(_ob, _ei, _tree, pos, rot, scl, col, w, rest, attrs, ids)
        finally:
            gnfx.running = False
    _ef.CALLBACKS[key] = cb
    return key


_inherit_guard = set()


def inherit_key(ob, src):
    """Dados de destino do Inheritance (no espaço desta saída), registrados no motor."""
    from .engine import effectors as _ef
    to_out = np.array(ob.matrix_world.inverted())
    frame = bpy.context.scene.frame_current
    if src.nakan_mograph.is_output:
        if src.name in _inherit_guard or src == ob:
            return None
        r2 = peek(src)
        if r2 is None or r2.last_pos is None or r2.last_frame != frame or getattr(r2, "last_rot", None) is None:
            _inherit_guard.add(ob.name)
            try:
                p2, q2, s2 = evaluate(src)
                r2 = rt(src); r2.last_rot = q2; r2.last_scl = s2
            finally:
                _inherit_guard.discard(ob.name)
        P = np.asarray(r2.last_pos); Q = np.asarray(r2.last_rot); S = np.asarray(r2.last_scl)
        M = to_out @ np.array(src.matrix_world)
        from .engine.quat import matrix_to_quat, quat_mul
        P = P @ M[:3, :3].T + M[:3, 3]
        U, sv, Vt = np.linalg.svd(M[:3, :3]); Rm = U @ Vt
        qM = matrix_to_quat(Rm[None])[0]
        Q = quat_mul(np.broadcast_to(qM, Q.shape), Q)
        S = S * float(np.cbrt(abs(np.linalg.det(M[:3, :3]))))
        key = ("out", src.name, frame, round(float(P.sum()), 6), len(P))
        _ef.INHERIT_DATA[key] = (P, Q, S)
    elif src.type == "CURVE":
        # curva: os clones se espalham por igual ao longo dela, na ordem (clone 0 no início).
        # Numa curva fechada o último cai em cima do primeiro, para a linha do Tracer fechar.
        from . import extras
        from .source import curve_samples
        res = extras.curve_polyline(ob, src)
        r0 = peek(ob)
        if res is None or r0 is None or r0.pipeline is None:
            return None
        pkey, pl = res
        n = len(r0.pipeline.clones)
        key = ("curve", pkey, n)
        if key not in _ef.INHERIT_DATA:
            _ef.INHERIT_DATA[key] = (curve_samples(pl, n, closed_ends=True), None, None)
    elif src.type == "MESH":
        dg = bpy.context.evaluated_depsgraph_get()
        ev = src.evaluated_get(dg)
        me = ev.data
        co = np.empty(len(me.vertices) * 3); me.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
        M = to_out @ np.array(src.matrix_world)
        P = co @ M[:3, :3].T + M[:3, 3]
        key = ("mesh", src.name, round(float(P.sum()), 6), len(P))
        _ef.INHERIT_DATA[key] = (P, None, None)
    else:
        P = (to_out @ np.r_[np.array(src.matrix_world.translation), 1.0])[:3][None]
        key = ("obj", src.name, tuple(np.round(P[0], 6)))
        _ef.INHERIT_DATA[key] = (P, None, None)
    if len(_ef.INHERIT_DATA) > 64:
        for k in list(_ef.INHERIT_DATA)[:-32]:
            del _ef.INHERIT_DATA[k]
    return key


def channel_inherit_key(ob, channel):
    """Inheritance → Canal da fonte: o alvo de cada clone é a instância do canal com o mesmo ID.
    Sem par pelo ID, usa a mesma posição na ordem (k-ésimo clone → k-ésimo alvo, repetindo)."""
    from .engine import effectors as _ef
    r = peek(ob)
    if r is None or r.pipeline is None:
        return None
    data = (r.channels or {}).get(int(channel))
    if data is None or not len(data[0]):
        return None
    tids, P, Q, S = data
    cids = np.asarray(getattr(r.pipeline.clones, "ids", np.arange(len(r.pipeline.clones))))
    n, m = len(cids), len(tids)
    k = np.arange(n) % m                      # fallback pela ordem
    pos_in = np.searchsorted(tids, cids)      # tids já vem ordenado
    pos_in = np.clip(pos_in, 0, m - 1)
    hit = tids[pos_in] == cids
    k[hit] = pos_in[hit]
    key = ("chan", ob.name, int(channel), n, round(float(P.sum()), 6), round(float(Q.sum()), 6),
           round(float(S.sum()), 6), int(hit.sum()))
    _ef.INHERIT_DATA[key] = (P[k], Q[k], S[k])
    if len(_ef.INHERIT_DATA) > 64:
        for kk in list(_ef.INHERIT_DATA)[:-32]:
            del _ef.INHERIT_DATA[kk]
    return key


class GeoField:
    """Peso pela distância até um objeto (falloff Object / effector Volume), calculado para os pontos
    que o falloff receber: onde os clones começaram ou onde estão agora (Follow Clones). Malha no
    espaço do MoGraph; dentro/fora pelo winding number; distância compilada (numba)."""
    __slots__ = ("prep", "mode", "distance", "_memo")

    def __init__(self, prep, mode, distance):
        self.prep = prep; self.mode = mode; self.distance = float(distance); self._memo = None

    def __call__(self, points):
        import zlib
        from .engine import fill as _fill
        pts = np.ascontiguousarray(points, dtype=np.float64)
        sig = (id(points), pts.shape, zlib.crc32(pts.view(np.uint8)))
        if self._memo is not None and self._memo[0] == sig:
            return self._memo[1]
        n = len(pts)
        if self.prep is None:                    # objeto sem faces
            return np.zeros(n)
        dist = max(self.distance, 1e-9)
        d = _fill.distance_prepared(pts, self.prep, dist)
        t = np.clip(d / dist, 0.0, 1.0)
        w = 1.0 - t * t * (3.0 - 2.0 * t)
        w[~np.isfinite(d)] = 0.0
        if self.mode == "VOLUME" and n:
            # dentro/fora pelo winding number: aberta, non-manifold, em partes ou com normais invertidas
            w[np.abs(_fill.winding_prepared(pts, self.prep)) > 0.5] = 1.0
        self._memo = (sig, w)
        return w


def geometry_field_key(ob, f):
    """Campo de distância até o objeto do falloff (ver GeoField). Refeito só quando a malha, o
    objeto ou os parâmetros mudam; os pontos entram na hora de avaliar."""
    from .engine import falloff as _fo
    from .engine import fill as _fill
    g = f.empty
    r = peek(ob)
    if g is None or r is None or r.pipeline is None:
        return None
    dg = bpy.context.evaluated_depsgraph_get()
    ev = g.evaluated_get(dg)
    stamp = None
    if ev.type == "MESH":
        me = ev.data
        co = np.empty(len(me.vertices) * 3); me.vertices.foreach_get("co", co)
        stamp = (len(me.vertices), len(me.polygons), round(float(co.sum()), 5), round(float((co * co).sum()), 5))
    Mb = np.array(ob.matrix_world.inverted() @ g.matrix_world)       # objeto do falloff → espaço do MoGraph
    key = ("geo", g.name, ev.type, stamp, tuple(np.round(Mb.ravel(), 6)), f.geo_mode, round(float(f.distance), 6))
    if key in _fo.FIELD_DATA:
        return key
    try:
        gm = ev.to_mesh()
    except RuntimeError:
        gm = None
    V = np.zeros((0, 3)); T = np.zeros((0, 3), np.int64)
    if gm is not None:
        try:
            gm.calc_loop_triangles()
            V = np.empty(len(gm.vertices) * 3); gm.vertices.foreach_get("co", V)
            T = np.empty(len(gm.loop_triangles) * 3, np.int64); gm.loop_triangles.foreach_get("vertices", T)
            V = V.reshape(-1, 3); T = T.reshape(-1, 3)
        finally:
            ev.to_mesh_clear()
    V = V @ Mb[:3, :3].T + Mb[:3, 3]
    field = GeoField(_fill.prepare(V, T) if len(T) else None, f.geo_mode, f.distance)
    if len(_fo.FIELD_DATA) > 32:
        for k in list(_fo.FIELD_DATA)[:-16]:
            del _fo.FIELD_DATA[k]
    _fo.FIELD_DATA[key] = field
    return key


def _field_key(ob, f):
    if f.shape == "TEXTURE":
        return texture_key(f.image, f.empty)
    if f.shape == "GEOMETRY":
        return geometry_field_key(ob, f)
    if f.shape == "PAINT":
        from . import paint
        return paint.field_key(ob, f)
    if f.shape in {"VERTEX_MAP", "CURVE"}:
        from . import extras
        return extras.vertex_map_key(ob, f) if f.shape == "VERTEX_MAP" else extras.curve_field_key(ob, f)
    return None


def falloff_specs(ob, falloffs):
    from .engine.falloff import NO_EMPTY
    to_out = np.array(ob.matrix_world.inverted())
    out = []
    for f in falloffs:
        if not f.enabled:
            continue
        Mi = np.eye(4)
        if f.empty is not None and f.shape == "TEXTURE":
            Mi = _plane_inv(ob, f.empty)
        elif f.empty is not None and f.shape not in NO_EMPTY:
            size = float(getattr(f.empty, "empty_display_size", 1.0)) if f.empty.type == "EMPTY" else 1.0
            M = to_out @ np.array(f.empty.matrix_world)
            M = M @ np.diag([size, size, size, 1.0])
            try:
                Mi = np.linalg.inv(M)
            except np.linalg.LinAlgError:
                Mi = np.eye(4)
        elif f.shape not in NO_EMPTY:
            continue                                   # forma sem Empty: ignora
        t = 0.0                                      # nada anda sozinho com o tempo (use W/keyframes)
        out.append(FalloffSpec(shape=f.shape, matrix_inv=tuple(np.round(Mi.ravel(), 9)), softness=float(f.softness),
                               invert=bool(f.invert), blend=f.blend, weight=float(f.weight),
                               noise_scale=float(f.noise_scale), noise_seed=int(f.noise_seed),
                               time=round(t, 6) if f.shape == "NOISE" else 0.0,
                               contour=f.contour, steps=int(f.steps), out_min=float(f.out_min),
                               out_max=float(f.out_max), formula=f.formula if f.shape == "FORMULA" else "",
                               tex_key=_field_key(ob, f),
                               angle=float(f.angle), ring=float(f.ring), length=float(f.length),
                               rate=float(f.rate), attr=f.attr_name if f.shape == "ATTRIBUTE" else "",
                               cascade_start=float(f.cascade_start), cascade_spacing=float(f.cascade_spacing),
                               cascade_duration=float(f.cascade_duration),
                               cascade_reverse=bool(f.cascade_reverse), cascade_mode=f.cascade_mode,
                               cascade_offset=float(f.cascade_offset), cascade_width=float(f.cascade_width),
                               cascade_ease=float(f.cascade_ease), cascade_shift=int(f.cascade_shift),
                               cascade_order=getattr(f, "cascade_order", "ID"),
                               curve_lut=_curve_lut(f), noise_w=float(f.noise_w)))
    return tuple(out)


def _curve_lut(f):
    if f.contour != "CURVE":
        return ()
    from . import curves_store
    return curves_store.lut(f)


def effector_specs(ob, with_map=False):
    s = ob.nakan_mograph
    to_out = ob.matrix_world.inverted()
    out = []
    smap = []
    for ei, e in enumerate(s.effectors):
        if not e.enabled:
            continue
        if e.kind == "PUSH_APART":
            out.append(EffectorSpec(kind="PUSH_APART", strength=1.0, push=push_params_from_effector(e),
                                    falloffs=falloff_specs(ob, e.falloffs),
                                    follow=bool(getattr(e, "falloff_follow", False))))
            smap.append(ei)
            continue
        tgt = None
        if e.kind == "TARGET":
            if e.target is None:
                continue
            tgt = tuple(round(v, 7) for v in (to_out @ e.target.matrix_world.translation))
        tex = None; pinv = tuple(np.eye(4).ravel())
        if e.kind == "INHERIT":
            if e.inherit_mode == "CHANNEL":
                tex = channel_inherit_key(ob, e.inherit_channel)
            elif e.target is None:
                continue
            else:
                tex = inherit_key(ob, e.target)
            if tex is None:
                continue
        if e.kind == "GN":
            if e.node_group is None:
                continue
            tex = gn_key(ob, ei, e.node_group)
        falloffs = falloff_specs(ob, e.falloffs)
        kind = e.kind
        if e.kind == "SPLINE":
            from . import extras
            if e.target is None:
                continue
            tex = extras.spline_key(ob, e.target)
            if tex is None:
                continue
        if e.kind == "SOUND":
            from . import extras
            tex = extras.sound_key(ob, ei, e)
            if tex is None:
                continue
        if e.kind == "VOLUME":
            # Plain que só age dentro da malha: o volume entra como mais uma camada (Multiply)
            if e.target is None or e.target.type != "MESH":
                continue
            from types import SimpleNamespace
            vk = geometry_field_key(ob, SimpleNamespace(empty=e.target, geo_mode="VOLUME",
                                                        distance=float(e.volume_edge)))
            if vk is None:
                continue
            vol = FalloffSpec(shape="GEOMETRY", tex_key=vk, blend="MULTIPLY")
            falloffs = (falloffs + (vol,)) if falloffs else (FalloffSpec(shape="GEOMETRY", tex_key=vk),)
            kind = "PLAIN"
        if e.strength_attr.strip():
            sa = FalloffSpec(shape="ATTRIBUTE", attr=e.strength_attr.strip(), blend="MULTIPLY")
            falloffs = (falloffs + (sa,)) if falloffs else (FalloffSpec(shape="ATTRIBUTE", attr=e.strength_attr.strip()),)
        if e.kind == "SHADER":
            tex = texture_key(e.image, e.target)
            if e.target is not None:
                pinv = tuple(np.round(_plane_inv(ob, e.target).ravel(), 9))
            else:
                # sem Empty: a imagem cobre a caixa dos clones (vista de cima)
                r_ = peek(ob)
                if r_ is not None and r_.pipeline is not None:
                    c_ = r_.pipeline.clones
                    lo, hi = c_.bbox_min, c_.bbox_max
                    ctr = (lo + hi) * 0.5; half = np.maximum((hi - lo) * 0.5, 1e-6)
                    hs = float(max(half[0], half[1]))
                    M = np.eye(4); M[:3, :3] *= hs; M[:3, 3] = ctr
                    pinv = tuple(np.round(np.linalg.inv(M).ravel(), 9))
        out.append(EffectorSpec(
            follow=bool(getattr(e, "falloff_follow", False)),
            inherit_match=getattr(e, "inherit_match", "INDEX"),
            kind=kind, strength=float(e.strength), position=tuple(e.position), rotation=tuple(e.rotation),
            scale=tuple(e.scale), uniform_scale=bool(e.uniform_scale), seed=int(e.seed),
            noise_scale=float(e.noise_scale), time=0.0,
            noise_w=float(e.noise_w) if e.kind == "NOISE" else 0.0,
            target=tgt, target_axis=e.target_axis, attract=float(e.attract),
            delay=float(e.delay), stiffness=float(e.stiffness), damping=float(e.damping),
            affect_pos=bool(e.affect_pos), affect_rot=bool(e.affect_rot), affect_scale=bool(e.affect_scale),
            affect_color=bool(e.affect_color), color=tuple(round(float(x), 6) for x in e.color),
            formula=e.formula if e.kind == "FORMULA" else "", tex_key=tex, matrix_inv=pinv,
            spline_mode=e.spline_mode, spline_start=float(e.spline_start), spline_end=float(e.spline_end),
            spline_offset=float(e.spline_offset), spline_align=bool(e.spline_align), group_size=int(e.re_range if e.kind == "REEFFECTOR" else e.group_size),
            falloffs=falloffs))
        smap.append(ei)
    return (tuple(out), smap) if with_map else tuple(out)


def dyn_params(ob):
    d = ob.nakan_mograph.dynamics
    if not d.enabled:
        return None
    sc = bpy.context.scene
    fps = sc.render.fps / max(sc.render.fps_base, 1e-6)
    Mi = np.array(ob.matrix_world.inverted())
    M = np.array(ob.matrix_world)
    g = Mi[:3, :3] @ np.array([0.0, 0.0, -float(d.gravity)])
    if d.floor_object is not None:
        F = np.array(d.floor_object.matrix_world)
        pw = F[:3, 3]; nw = F[:3, 2]
    else:
        pw = np.array([0.0, 0.0, float(d.floor_height)]); nw = np.array([0.0, 0.0, 1.0])
    pl = Mi[:3, :3] @ pw + Mi[:3, 3]
    nl = M[:3, :3].T @ nw
    nl = nl / max(np.linalg.norm(nl), 1e-12)
    return DynParams(gravity=tuple(np.round(g, 9)), dt=1.0 / fps, substeps=int(d.substeps), floor=bool(d.floor),
                     floor_point=tuple(np.round(pl, 9)), floor_normal=tuple(np.round(nl, 9)),
                     bounce=float(d.bounce), friction=float(d.friction), drag=float(d.drag),
                     inherit=float(d.inherit), explode_speed=float(d.explode_speed),
                     random_speed=float(d.random_speed), spin=float(d.spin), seed=int(d.seed),
                     collide=bool(d.collide), collide_iterations=int(d.collide_iterations),
                     sleep_speed=float(d.sleep_speed), follow=bool(getattr(d, "falloff_follow", False)))


def fracture_watched(ob):
    """Objetos que guiam a fratura (sementes, centro de densidade)."""
    s = ob.nakan_mograph
    f = s.fracture
    if s.source_type != "OBJECT" or f.engine != "NATIVE":
        return set()
    return {o.name for o in (f.seeds_object, getattr(f, "density_object", None)) if o is not None}


def watched_names(ob):
    """Objetos que, ao se mover, mudam o resultado (Empties de falloff, alvos)."""
    s = ob.nakan_mograph
    names = set()
    for e in s.effectors:
        if e.target is not None:
            names.add(e.target.name)
        if e.kind == "PUSH_APART" and e.constraint == "OBJECT" and e.constraint_object is not None:
            names.add(e.constraint_object.name)
        for f in e.falloffs:
            if f.empty is not None:
                names.add(f.empty.name)
    for f in list(s.push_apart.falloffs) + list(s.dynamics.falloffs):
        if f.empty is not None:
            names.add(f.empty.name)
    if s.dynamics.floor_object is not None:
        names.add(s.dynamics.floor_object.name)
    for ei, e in enumerate(s.effectors):
        if e.kind == "GN" and e.node_group is not None:
            names.add(f"NMG_GNFX_{ob.name}_{ei}")
    if s.push_apart.constraint_object is not None:
        names.add(s.push_apart.constraint_object.name)
    return names


def _curve_segments(ob, depsgraph, to_out):
    ev = ob.evaluated_get(depsgraph)
    me = ev.to_mesh()
    try:
        co = np.empty(len(me.vertices) * 3); me.vertices.foreach_get("co", co)
        ed = np.empty(len(me.edges) * 2, np.int32); me.edges.foreach_get("vertices", ed)
    finally:
        ev.to_mesh_clear()
    co = co.reshape(-1, 3)
    M = np.array(to_out @ ob.matrix_world)
    co = co @ M[:3, :3].T + M[:3, 3]
    ed = ed.reshape(-1, 2)
    return co[ed[:, 0]], co[ed[:, 1]]


def _projector(ob, r, depsgraph, p=None, slot=0):
    """Função de restrição de um Push Apart (ou None). Cache por slot."""
    if p is None:
        p = ob.nakan_mograph.push_apart
    if not isinstance(r.proj, dict):
        r.proj, r.proj_key = {}, {}
    clones = r.pipeline.clones
    cache_p, cache_k = r.proj, r.proj_key
    res = _projector_impl(ob, p, clones, depsgraph, cache_p.get(slot), cache_k.get(slot))
    cache_p[slot], cache_k[slot] = res
    return res


def _projector_impl(ob, p, clones, depsgraph, old_proj, old_key):
    class _R:
        pass
    r = _R(); r.proj = old_proj; r.proj_key = old_key
    if p.constraint == "PATH":
        key = ("PATH", clones.version)
        if r.proj_key != key:
            pts = clones.rest_pos
            r.proj = segments_projector(pts[:-1], pts[1:], extend_ends=True) if len(pts) > 1 else None
            r.proj_key = key
        return r.proj, r.proj_key
    if p.constraint == "OBJECT" and p.constraint_object is not None:
        co = p.constraint_object
        key = ("OBJ", co.name, tuple(round(v, 6) for row in co.matrix_world for v in row), clones.version)
        if r.proj_key != key:
            to_out = ob.matrix_world.inverted()
            if co.type in {"CURVE", "CURVES"} or (co.type == "MESH" and not len(co.data.polygons)):
                depsgraph = depsgraph or bpy.context.evaluated_depsgraph_get()
                a, b = _curve_segments(co, depsgraph, to_out)
                r.proj = segments_projector(a, b) if len(a) else None
            elif co.type == "MESH":
                from mathutils.bvhtree import BVHTree
                from mathutils import Vector
                bvh = BVHTree.FromObject(co, depsgraph or bpy.context.evaluated_depsgraph_get())
                M = to_out @ co.matrix_world
                Mi = M.inverted()

                def proj(x, bvh=bvh, M=M, Mi=Mi):
                    outp = np.empty_like(x)
                    for k in range(len(x)):
                        hit = bvh.find_nearest(Mi @ Vector(x[k]))
                        outp[k] = (M @ hit[0]) if hit[0] is not None else x[k]
                    return outp
                r.proj = proj
            else:
                r.proj = None
            r.proj_key = key
        return r.proj, r.proj_key
    return None, None


# ------------------------------------------------------------------ avaliação
def ensure_pipeline(ob, depsgraph=None, force=False):
    r = rt(ob)
    if r.pipeline is None or r.source_dirty or force:
        if force:
            source.clear_cache(ob)
        dg = depsgraph or bpy.context.evaluated_depsgraph_get()
        clones, names = source.build_clones(ob, dg)
        if r.pipeline is not None and len(r.pipeline.clones) == len(clones) and not force \
                and np.array_equal(r.pipeline.clones.rest_pos, clones.rest_pos) \
                and np.array_equal(r.pipeline.clones.rest_rot, clones.rest_rot) \
                and np.array_equal(r.pipeline.clones.radius, clones.radius) \
                and np.array_equal(r.pipeline.clones.piece_index, clones.piece_index):
            pass  # nada mudou de fato: mantém o cache
        else:
            old = r.pipeline
            r.pipeline = Pipeline(clones)
            if old is not None and not force:
                r.pipeline.adopt(old)          # quem continua existindo mantém a memória
        r.names = names
        r.channels = getattr(clones, "channels", {}) or {}   # alvos podem mudar mesmo com os clones iguais
        r.source_dirty = False
    return r


def evaluate(ob, time_budget=None, depsgraph=None, warm=False, smooth=None):
    """Avalia a pilha com os valores atuais das propriedades (frame atual).

    warm:   começa da solução anterior (rápido e contínuo)
    smooth: amortece a mudança por frame (Estabilizar). Padrão = warm.
    """
    dg = depsgraph                      # só pede o depsgraph se precisar (avaliar custa ~10 ms)
    r = ensure_pipeline(ob, dg)
    s = ob.nakan_mograph
    proj, pkey = _projector(ob, r, dg) if s.push_apart.enabled else (None, None)
    pf = falloff_specs(ob, s.push_apart.falloffs) if s.push_apart.enabled else ()
    effs, smap = effector_specs(ob, with_map=True)
    projectors = {}
    for si_, ei in enumerate(smap):
        e = s.effectors[ei]
        if e.kind == "PUSH_APART" and e.constraint != "NONE":
            projectors[si_] = _projector(ob, r, dg, e, slot=ei + 1)
    r.spec_map = smap
    _wn = weight_attr_names(s.effectors)
    r.weight_names = [_wn[ei] for ei in smap]
    r.weight_raw = ["w_" + s.effectors[ei].name for ei in smap]
    r.spec_kinds = [s.effectors[ei].kind for ei in smap]
    frame = bpy.context.scene.frame_current
    start = frame_start_for(ob)
    if r.hist_invalid:
        r.pipeline.reset_history()
        r.hist_invalid = False
    from .engine.effectors import has_state
    dyn = dyn_params(ob)
    pre = 0
    editing = (not baking and not _in_preroll and time.perf_counter() - r.edit_t < PREROLL_DEFER)
    if not editing:
        r.preroll_pending = False         # fora da edição: ou faz o pré-roll agora, ou não precisa mais
    pseq = push_sequential(s, effs)
    need = (has_state(effs) and (frame - 1) not in r.pipeline.hist) or \
        (dyn is not None and (frame - 1) not in r.pipeline.dyn_hist) or \
        (warm and pseq and (frame - 1) not in r.pipeline.push_hist)
    if need and frame > start and not _in_preroll:
        if not baking and frame - start > PREROLL_DEFER_FRAMES and time.perf_counter() - r.edit_t < PREROLL_DEFER:
            # arrastando um slider: mostra já (memória começa aqui) e refaz o histórico quando parar
            r.preroll_pending = True
            need = False
    if need and frame > start and not _in_preroll:
        r.preroll_pending = False
        pre = preroll(ob, r, start, frame, full=dyn is not None or (warm and pseq),
                      state=has_state(effs), push=warm and pseq)
        effs, smap = effector_specs(ob, with_map=True)
        pf = falloff_specs(ob, s.push_apart.falloffs) if s.push_apart.enabled else ()
        dyn = dyn_params(ob)
    df = falloff_specs(ob, s.dynamics.falloffs) if dyn is not None else ()
    pos, rot, scl = r.pipeline.evaluate(push_params(s), time_budget, project=proj, project_key=pkey,
                                        warm=warm, smooth=warm if smooth is None else smooth,
                                        effectors=effs, push_falloffs=pf, frame=frame, start_frame=start,
                                        dyn=dyn, dyn_falloffs=df, projectors=projectors, fps=_fps(),
                                        editing=editing)
    if editing and (pseq or any(e.kind == "PUSH_APART" for e in effs) or s.push_apart.enabled):
        r.preroll_pending = True          # soltou o slider: refaz o Push Apart sem o atalho da edição
    r.stats = dict(r.pipeline.last_stats)
    if pre:
        r.stats["preroll"] = pre
    r.last_pos = pos
    r.last_rot = rot
    r.last_scl = scl
    r.last_weights = list(getattr(r.pipeline, "last_weights", []))
    try:
        from . import materials
        r.piece_ov = materials.piece_override(ob, r)
    except Exception as e:                    # nunca derrubar a avaliação por causa do material
        r.piece_ov = None
        print("Nakan MoGraph Live (material):", e)
    _velocity(r, frame, pos)
    return pos, rot, scl


def _velocity(r, frame, pos):
    """Velocidade (unidades por segundo) comparando com o frame anterior, casando pelo ID."""
    ids = np.asarray(getattr(r.pipeline.clones, "ids", np.arange(len(pos))))
    prev = r.pos_hist.get(frame - 1)
    vel = np.zeros_like(pos)
    if prev is not None:
        pid, ppos = prev
        if len(pid) == len(ids) and np.array_equal(pid, ids):
            vel = (pos - ppos) * _fps()
        elif len(pid):
            o = np.argsort(pid)
            k = np.clip(np.searchsorted(pid[o], ids), 0, len(pid) - 1)
            hit = pid[o][k] == ids
            vel[hit] = (pos[hit] - ppos[o][k][hit]) * _fps()
    r.last_vel = vel
    r.pos_hist[frame] = (ids.copy(), np.array(pos, copy=True))
    for f in [f for f in r.pos_hist if f < frame - 1 or f > frame + 1]:
        del r.pos_hist[f]


def frame_start_for(ob):
    """Frame onde o Delay/Spring começa sem memória."""
    s = ob.nakan_mograph
    if baking:
        return s.bake_start
    return bpy.context.scene.frame_start


_in_preroll = False


def push_sequential(s, effs):
    """Algum Push Apart com Stabilize > 0 (o resultado de um frame parte do anterior)?"""
    if any(e.kind == "PUSH_APART" and e.push is not None and e.push.stabilize > 0 for e in effs):
        return True
    return bool(s.push_apart.enabled and push_params(s) is not None and push_params(s).stabilize > 0)


def preroll(ob, r, start, frame, full=False, state=True, push=False):
    """Simula de start até frame−1 para ter o histórico (Delay/Spring/Dinâmica/Push Apart).
    full=True avalia tudo (a dinâmica e o Push Apart precisam do frame anterior completo)."""
    global baking, _in_preroll
    sc = bpy.context.scene
    was = baking
    baking = True
    _in_preroll = True
    n = 0
    try:
        for f in range(start, frame):
            done = (not state or f in r.pipeline.hist) and \
                (not full or not dyn_params(ob) or f in r.pipeline.dyn_hist) and \
                (not push or f in r.pipeline.push_hist)
            if done and (state or push or full):
                continue
            sc.frame_set(f)
            if full:
                evaluate(ob, warm=True)
            else:
                r.pipeline.step_effectors(effector_specs(ob), f, start, _fps())
            n += 1
    finally:
        _in_preroll = False
        sc.frame_set(frame)
        baking = was
    return n


def weight_attr_name(name):
    import re as _re
    return "w_" + (_re.sub(r"\W+", "_", name.strip().lower()).strip("_") or "effector")


def weight_attr_names(effectors):
    """Nome do atributo de peso de cada effector, sem repetir (dois 'Plain' = w_plain e w_plain_2)."""
    out, seen = [], {}
    for e in effectors:
        b = weight_attr_name(e.name)
        k = seen.get(b, 0) + 1
        seen[b] = k
        out.append(b if k == 1 else f"{b}_{k}")
    return out


def piece_boxes(coll):
    """Centro e tamanho da caixa (espaço local) de cada pedaço, na ordem do Collection Info."""
    from .source import ordered_objects
    obs = ordered_objects(coll) if coll is not None else []
    ctr = np.zeros((max(len(obs), 1), 3), np.float32); size = np.ones((max(len(obs), 1), 3), np.float32)
    for i, o in enumerate(obs):
        try:
            bb = np.array([v[:] for v in o.bound_box], np.float64)
        except Exception:
            continue
        lo, hi = bb.min(0), bb.max(0)
        ctr[i] = (lo + hi) * 0.5; size[i] = np.maximum(hi - lo, 1e-4)
    return ctr, size


def passthrough(r, ob=None):
    """Atributos que seguem até as instâncias: os do GN (sem os internos do addon) e o
    peso de cada effector (w_<nome>), para outro GN ou o material usarem."""
    if r is None or r.pipeline is None:
        return {}
    out = {k: v for k, v in getattr(r.pipeline.clones, "attrs", {}).items()
           if not k.startswith("nmg_") and k != "color"}
    c = r.pipeline.clones
    n = len(c)
    progress = None
    raws = list(getattr(r, "weight_raw", []) or [])
    for k, (nm, w, kind) in enumerate(zip(getattr(r, "weight_names", []) or [], r.last_weights or [],
                                          getattr(r, "spec_kinds", []) or [])):
        w = np.asarray(w, dtype=np.float32)
        if w.shape == (n,) and nm not in out:
            out[nm] = w
            # também com o nome exato do effector ("w_Plain 2"): o Read Clones > Effector lê por ele
            raw = raws[k] if k < len(raws) else None
            if raw and raw != nm and raw not in out and len(raw) <= 63:
                out[raw] = w
        if kind == "INHERIT" and w.shape == (n,):
            progress = np.clip(w, 0.0, 1.0)          # o último Inheritance da pilha
    # dados por clone para o Geometry Nodes (node Clone Info): quem já veio do GN da fonte tem prioridade
    want_box = ob is not None and ob.nakan_mograph.display_mode in {"BOX", "POINTS"}
    if r.static_extra[0] is not c or ("nmg_bsize" in r.static_extra[1]) != want_box:
        # mesmos clones → mesmos arrays (a escrita pula o que não mudou)
        st = {"rest_position": c.rest_pos.astype(np.float32),
              "clone_id": np.asarray(getattr(c, "ids", np.arange(n))).astype(np.int32)}
        if want_box:                          # modos de exibição Box/Points: a caixa do pedaço de cada clone
            bc, bs = piece_boxes(ob.nakan_mograph.pieces_collection)
            pi = np.clip(np.asarray(c.piece_index, dtype=np.int64), 0, len(bc) - 1)
            st["nmg_bctr"] = bc[pi]; st["nmg_bsize"] = bs[pi]
        r.static_extra = (c, st)
    extra = dict(r.static_extra[1])
    if r.last_pos is not None and len(r.last_pos) == n:
        extra["offset"] = (np.asarray(r.last_pos) - c.rest_pos).astype(np.float32)
    if r.last_vel is not None and len(r.last_vel) == n:
        extra["velocity"] = np.asarray(r.last_vel, dtype=np.float32)
        extra["speed"] = np.linalg.norm(r.last_vel, axis=1).astype(np.float32)
    extra["progress"] = progress.astype(np.float32) if progress is not None else np.zeros(n, np.float32)
    for k, v in extra.items():
        out.setdefault(k, v)
    return out


def piece_index(ob):
    """Pedaço de cada clone; com effector de Material, aponta para a variante com o outro material."""
    r = rt(ob)
    ov = getattr(r, "piece_ov", None)
    if ov is not None and len(ov) == len(r.pipeline.clones):
        return ov
    return r.pipeline.clones.piece_index


def color_rgba(r, n):
    """Cor por clone (N,4): RGB + alfa (quanto os effectors de cor agem). None = sem cor do MoGraph."""
    col = r.pipeline.last_color if r.pipeline is not None else None
    if col is None or len(col) != n:
        return None
    a = getattr(r.pipeline, "last_color_a", None)
    a = np.ones(n) if a is None or len(a) != n else a
    return np.concatenate([np.asarray(col, dtype=np.float64)[:, :3], a[:, None]], 1)


def apply_fracture(ob):
    """Passa os parâmetros de fratura do painel para o modificador da fonte."""
    from . import fracture
    s = ob.nakan_mograph
    src = s.source_object
    if src is None:
        return False
    mod = fracture.get_mod(src)
    if mod is None:
        return False
    fracture.apply_params(mod, s.fracture)
    return True


def _copy_falloffs(src, dst):
    for f in src:
        g = dst.add()
        for k in ("enabled", "shape", "empty", "softness", "invert", "blend", "weight",
                  "noise_scale", "noise_speed", "noise_seed"):
            setattr(g, k, getattr(f, k))


def add_push_effector(s, name="Push Apart"):
    e = s.effectors.add()
    e.kind = "PUSH_APART"
    e.name = name
    s.effector_index = len(s.effectors) - 1
    return e


def migrate_push_to_effector(s):
    """< 0.10: o Push Apart era uma seção fixa. Vira um effector no fim da pilha."""
    p = s.push_apart
    if not p.enabled:
        return
    if p.random_rotation > 0:
        e = s.effectors.add()
        e.kind = "RANDOM"; e.name = "Random (rotation)"
        e.position = (0, 0, 0); e.scale = (1, 1, 1)
        e.rotation = (p.random_rotation,) * 3; e.seed = p.random_seed
    e = add_push_effector(s)
    for k in ("distance", "x_axis", "y_axis", "z_axis", "x_influence", "y_influence", "z_influence",
              "iterations", "stabilize", "constraint", "constraint_object"):
        setattr(e, k, getattr(p, k))
    e.collision = p.mode
    _copy_falloffs(p.falloffs, e.falloffs)
    p.enabled = False


def write_live(ob, time_budget=LIVE_TIME_BUDGET):
    """Avalia e escreve na malha live. Retorna o tempo total em segundos."""
    t0 = time.perf_counter()
    s = ob.nakan_mograph
    rt(ob).mw = tuple(round(v, 7) for row in ob.matrix_world for v in row)
    r = rt(ob)
    output.ensure_tree(ob)
    if s.get("nmg_v", 0) < 4:
        # < 0.4: Iterations era um número fixo (padrão 20); agora é só um teto
        if s.push_apart.iterations < 100:
            s.push_apart.iterations = 300
        s["nmg_v"] = 4
    if s.get("nmg_v", 0) < 10:
        migrate_push_to_effector(s)
        s["nmg_v"] = 10
    native_mode = s.source_type == "OBJECT" and s.fracture.engine == "NATIVE" \
        and s.pieces_collection is not None and "nmg_native_key" in s.pieces_collection
    text_mode = s.source_type == "TEXT"
    if r.fracture_dirty or ((native_mode or text_mode) and r.source_dirty):
        refracture = r.fracture_dirty
        r.fracture_dirty = False
        tf = time.perf_counter()
        if text_mode:
            from . import textgen
            if textgen.regenerate(ob) is not None:
                r.stats["fracture_seconds"] = time.perf_counter() - tf
        elif native_mode:
            from . import native
            if native.regenerate(ob) is not None:
                r.stats["fracture_seconds"] = time.perf_counter() - tf
        elif refracture and apply_fracture(ob):
            bpy.context.evaluated_depsgraph_get()    # avalia a fratura agora
            r.stats["fracture_seconds"] = time.perf_counter() - tf
        r.source_dirty = True
    frame = bpy.context.scene.frame_current
    playing = r.last_frame is not None and frame == r.last_frame + 1
    fs = r.stats.get("fracture_seconds")
    # editando: parte da solução anterior (rápido, sem atraso); tocando: também amortece
    pos, rot, scl = evaluate(ob, time_budget, warm=True, smooth=playing)
    if fs is not None:
        r.stats["fracture_seconds"] = fs
    r.last_frame = frame
    me = s.live_mesh
    if me is None:
        me = s.live_mesh = output.new_data_mesh(f"NMG_{ob.name}_live")
    n = len(pos)
    col = color_rgba(r, len(pos))
    from .props import trail_length
    H = trail_length(s, bpy.context.scene)
    if H > 0:
        # rastro ao vivo: os últimos H frames seguidos ficam na malha (frames antigos antes do atual)
        ids = np.asarray(getattr(r.pipeline.clones, "ids", np.arange(n)))
        c3 = np.tile([1.0, 1.0, 1.0, 0.0], (n, 1)) if col is None else col
        buf = [b for b in r.trail_buf if b[0] < frame and len(b[1]) == n and np.array_equal(b[1], ids)]
        if buf and buf[-1][0] != frame - 1:
            buf = []
        buf = buf[-H:] + [(frame, ids, pos, rot, scl, c3)]
        r.trail_buf = buf
        F = len(buf)
        output.write_frames(me, np.stack([b[2] for b in buf]), np.stack([b[3] for b in buf]),
                            np.stack([b[4] for b in buf]), piece_index(ob), np.stack([b[5] for b in buf]),
                            passthrough(r, ob))
        fstart, fcount = frame - (F - 1), F
    else:
        r.trail_buf = []
        output.write_frames(me, pos[None], rot[None], scl[None], piece_index(ob),
                            None if col is None else col[None], passthrough(r, ob))
        fstart, fcount = frame, 1
    if ob.data != me:
        ob.data = me
    src = s.source_object if s.source_type in {"OBJECT", "POINTS", "TEXT"} else None
    marked = bool(getattr(r.pipeline.clones, "marked", False)) if r.pipeline is not None else False
    output.set_inputs(ob, count=n, frame_start=fstart, frame_count=fcount, source=src, keep_rest=marked,
                      trail_frames=H, **_display_inputs(s))
    r.dirty = False
    r.stats["write_seconds"] = time.perf_counter() - t0
    return r.stats["write_seconds"]


def _display_inputs(s):
    from .props import DISPLAY_INDEX
    from .source import is_vertex_source
    return {"display": DISPLAY_INDEX.get(s.display_mode, 0), "display_percent": float(s.display_percent),
            "deform": is_vertex_source(s)}


def show_bake(ob):
    s = ob.nakan_mograph
    if s.is_baked and s.bake_mesh is not None:
        output.ensure_tree(ob)
        if ob.data != s.bake_mesh:
            ob.data = s.bake_mesh
        n = len(s.bake_mesh.vertices) // max(s.baked_count, 1)
        output.set_inputs(ob, count=n, frame_start=s.baked_start, frame_count=s.baked_count,
                          trail_frames=__import__(__package__ + ".props", fromlist=["x"]).trail_length(
                              s, bpy.context.scene), **_display_inputs(s))


# ------------------------------------------------------------------ handlers
def _outputs():
    # Blender 5.x: propriedades de add-on não aparecem em ob.get(); usar o RNA
    for ob in bpy.data.objects:
        s = getattr(ob, "nakan_mograph", None)
        if s is not None and s.is_output:
            yield ob


def _source_changed_this_frame(ob, depsgraph):
    """A fonte foi reavaliada na troca de frame? O depsgraph do frame_change_post só lista o que
    depende do tempo (GN com Scene Time/Simulation, animação, pais animados…): um GN parado não
    aparece, e reler as instâncias dele a cada frame custava ~1 ms com 10 mil clones."""
    s = ob.nakan_mograph
    src = s.source_object
    if depsgraph is None or src is None or getattr(depsgraph, "mode", "VIEWPORT") != "VIEWPORT":
        return True
    names = {src.name} | source.fill_watched(s)
    try:
        for u in depsgraph.updates:
            idd = u.id
            if isinstance(idd, bpy.types.Object) and (idd.original or idd).name in names:
                return True
    except Exception:
        return True
    return False


@persistent
def on_frame_change(scene, depsgraph=None):
    """Trocou de frame (play, scrub, render): recalcula na hora os MoGraph ao vivo que dependem do tempo."""
    if baking or _in_preroll:
        return
    for ob in list(_outputs()):
        if not is_live(ob):
            continue
        r = rt(ob)
        if r.pipeline is not None and not r.dirty and not time_dependent(ob):
            continue
        if r.src_dynamic:
            if _source_changed_this_frame(ob, depsgraph):
                r.source_dirty = True          # instâncias do GN mudaram neste frame
            elif r.pipeline is not None and not r.dirty and not r.time_dep_own and not r.source_dirty:
                continue                       # fonte parada e nada mais anda com o tempo: nada a fazer
        try:
            write_live(ob)
        except Exception as e:
            r.dirty = False
            print("Nakan MoGraph Live:", ob.name, e)
        if r.preroll_pending:
            schedule()                         # histórico longo: completa quando o usuário parar


@persistent
def on_depsgraph_update(scene, depsgraph):
    """Mover/editar a fonte, os pedaços, os Empties de falloff ou os alvos atualiza os clones."""
    from . import gnfx
    if baking or gnfx.running or _in_preroll:
        return
    outs = [ob for ob in _outputs() if is_live(ob)]
    if not outs:
        return
    changed = set()
    moved = set()
    curves_edited = False
    coll_touched = False
    for u in depsgraph.updates:
        idd = u.id
        if isinstance(idd, (bpy.types.Collection, bpy.types.Scene)):
            coll_touched = True                # objeto entrou/saiu de uma collection (ou foi apagado)
        if isinstance(idd, bpy.types.NodeTree):
            nm = idd.original.name if idd.original else idd.name
            if nm == ".NMG Falloff Curves":
                curves_edited = True
            gnfx.bump(nm)
        elif isinstance(idd, bpy.types.Object) and (u.is_updated_transform or u.is_updated_geometry):
            changed.add(idd.original.name)
            if u.is_updated_transform:
                moved.add(idd.original.name)
    if curves_edited:                           # mexeu numa curva de falloff: recalcula quem usa curva
        for ob in outs:
            s = ob.nakan_mograph
            if any(f.contour == "CURVE" for e in s.effectors for f in e.falloffs) or \
                    any(f.contour == "CURVE" for f in s.push_apart.falloffs):
                r = rt(ob)
                r.dirty = True
                r.time_dep = None
        schedule()
    if coll_touched:                            # fonte collection ao vivo: entrou ou saiu objeto
        from . import source as _src
        for ob in outs:
            try:
                s_ = ob.nakan_mograph
                gone = False
                if s_.source_type == "COLLECTION" and s_.pieces_collection is not None:
                    r_ = rt(ob)          # objeto apagado some da collection sem aparecer nas atualizações
                    now = {o.name for o in s_.pieces_collection.objects if not o.name.startswith("~NMG ")}
                    gone = r_.pipeline is not None and now != {n for n in r_.names if not n.startswith("~NMG ")}
                if _src.sync_collection(s_) or gone:
                    r = rt(ob)
                    r.source_dirty = True; r.dirty = True; r.time_dep = None
                    schedule()
            except Exception as e:
                print("Nakan MoGraph Live (collection):", e)
    if not changed:
        return
    any_dirty = False
    for ob in outs:
        r = rt(ob)
        # o próprio MoGraph aparece quando é recalculado (ou quando a fonte muda, por depender dela):
        # isso não conta; mas se ele foi MOVIDO, os falloffs/alvos (no mundo) ficam em outro lugar
        self_moved = False
        if ob.name in moved:
            mw = tuple(round(v, 7) for row in ob.matrix_world for v in row)
            if r.mw is not None and mw != r.mw:
                self_moved = True
            r.mw = mw
        s = ob.nakan_mograph
        src = s.source_object.name if s.source_type in {"OBJECT", "POINTS", "TEXT"} and s.source_object else None
        hit = self_moved
        from . import source as _source
        if (src and src in changed) or changed.intersection(r.names) or changed.intersection(_source.fill_watched(s)) \
                or (self_moved and _source.fill_watched(s)):
            r.source_dirty = True
            hit = True
        elif changed.intersection(fracture_watched(ob)):
            r.fracture_dirty = True
            hit = True
        elif changed.intersection(watched_names(ob)):
            hit = True
        if hit:
            r.dirty = True
            r.time_dep = None
            any_dirty = True
            if r.last_frame == scene.frame_current:
                r.hist_invalid = True          # edição do usuário (não é a animação tocando)
                r.edit_t = time.perf_counter()
                if s.is_baked and not s.bake_stale:
                    s.bake_stale = True
    if any_dirty:
        schedule()


def _refresh_all():
    for ob in _outputs():
        r = rt(ob)
        r.dirty = True
        r.source_dirty = True
        r.time_dep = None
        if showing_bake(ob):
            show_bake(ob)
    schedule()


@persistent
def on_load(_):
    clear_all()


@persistent
def on_load_post(_):
    _refresh_all()


@persistent
def on_undo(*_):
    clear_all()
    _refresh_all()


# o arquivo é salvo mostrando o bake: o farm renderiza sem o addon
_swapped = {}


@persistent
def on_save_pre(*_):
    for ob in _outputs():
        s = ob.nakan_mograph
        if s.is_baked and s.bake_mesh is not None and ob.data != s.bake_mesh:
            _swapped[ob.name] = ob.data
            show_bake(ob)


@persistent
def on_save_post(*_):
    for name, me in list(_swapped.items()):
        ob = bpy.data.objects.get(name)
        if ob is not None and me is not None:
            ob.data = me
            rt(ob).dirty = True
    _swapped.clear()
    schedule()


_HANDLERS = (("frame_change_post", on_frame_change), ("depsgraph_update_post", on_depsgraph_update),
             ("load_pre", on_load), ("load_post", on_load_post), ("undo_post", on_undo), ("redo_post", on_undo),
             ("save_pre", on_save_pre), ("save_post", on_save_post))


def _first_refresh():
    _refresh_all()
    return None


def register():
    for name, fn in _HANDLERS:
        lst = getattr(bpy.app.handlers, name)
        if fn not in lst:
            lst.append(fn)
    if not bpy.app.background:
        bpy.app.timers.register(_first_refresh, first_interval=0.1)


def unregister():
    global _scheduled
    clear_all()
    for name, fn in _HANDLERS:
        lst = getattr(bpy.app.handlers, name)
        while fn in lst:
            lst.remove(fn)
    for fn in (_process, _first_refresh):
        if bpy.app.timers.is_registered(fn):
            bpy.app.timers.unregister(fn)
    _scheduled = False
