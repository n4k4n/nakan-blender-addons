"""Lado do Blender dos effectors Spline/Sound e dos fields Vertex Map/Curve: lê curvas,
áudio e vertex groups e registra os dados no motor (por chave, com cache)."""
import bpy
import numpy as np

from .engine import curves as _cv


# ------------------------------------------------------------------ curvas
_poly_cache = {}


def curve_polyline(ob, curve, depsgraph=None):
    """A primeira spline da curva (avaliada) como Polyline no espaço do objeto MoGraph."""
    if curve is None:
        return None
    dg = depsgraph or bpy.context.evaluated_depsgraph_get()
    ev = curve.evaluated_get(dg)
    try:
        me = ev.to_mesh()
    except RuntimeError:
        return None
    try:
        if me is None or not len(me.vertices):
            return None
        co = np.empty(len(me.vertices) * 3); me.vertices.foreach_get("co", co)
        ed = np.empty(len(me.edges) * 2, np.int64); me.edges.foreach_get("vertices", ed)
    finally:
        ev.to_mesh_clear()
    M = np.array(ob.matrix_world.inverted() @ curve.matrix_world)
    co = co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
    closed_hint = False
    if curve.type == "CURVE" and len(curve.data.splines):
        closed_hint = bool(curve.data.splines[0].use_cyclic_u)
    key = (curve.name, len(co), round(float(co.sum()), 6), round(float(np.abs(co).sum()), 6), len(ed), closed_hint)
    hit = _poly_cache.get(key)
    if hit is not None:
        return key, hit
    parts = _cv.chain(co, ed)
    if not parts:
        return None
    pts, closed = parts[0]
    pl = _cv.Polyline(pts, closed or closed_hint)
    if len(_poly_cache) > 16:
        _poly_cache.clear()
    _poly_cache[key] = pl
    return key, pl


def spline_key(ob, curve):
    from .engine import effectors as _ef
    res = curve_polyline(ob, curve)
    if res is None:
        return None
    key, pl = res
    _ef.SPLINE_DATA[key] = pl
    if len(_ef.SPLINE_DATA) > 32:
        for k in list(_ef.SPLINE_DATA)[:-16]:
            del _ef.SPLINE_DATA[k]
    return key


def curve_field_key(ob, f):
    """Field Curve: perto da curva (Distance) ou posição ao longo dela (Along)."""
    from .engine import falloff as _fo
    from . import runtime
    r = runtime.peek(ob)
    if f.empty is None or r is None or r.pipeline is None:
        return None
    res = curve_polyline(ob, f.empty)
    if res is None:
        return None
    pkey, pl = res
    P = r.pipeline.clones.rest_pos
    key = ("curve", pkey, hash(P.tobytes()), f.curve_mode, round(float(f.distance), 6))
    if key in _fo.FIELD_DATA:
        return key
    t, d = pl.nearest(P)
    if f.curve_mode == "ALONG":
        w = t
    else:
        x = np.clip(d / max(float(f.distance), 1e-9), 0.0, 1.0)
        w = 1.0 - x * x * (3.0 - 2.0 * x)
    _store_field(key, w)
    return key


def _store_field(key, w):
    from .engine import falloff as _fo
    if len(_fo.FIELD_DATA) > 32:
        for k in list(_fo.FIELD_DATA)[:-16]:
            del _fo.FIELD_DATA[k]
    _fo.FIELD_DATA[key] = np.asarray(w, dtype=np.float64)


# ------------------------------------------------------------------ vertex map
def vertex_map_key(ob, f):
    """Field Vertex Map: peso do vertex group no vértice mais perto de cada clone."""
    from . import runtime
    from .engine import falloff as _fo
    g = f.empty
    r = runtime.peek(ob)
    if g is None or g.type != "MESH" or r is None or r.pipeline is None:
        return None
    vg = g.vertex_groups.get(f.vertex_group) if f.vertex_group else g.vertex_groups.active
    if vg is None:
        return None
    dg = bpy.context.evaluated_depsgraph_get()
    ev = g.evaluated_get(dg)
    me = ev.data
    nv = len(me.vertices)
    if not nv:
        return None
    co = np.empty(nv * 3); me.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
    # peso por vértice (malha avaliada: o vertex group sobrevive como atributo com o mesmo nome)
    wv = np.zeros(nv)
    at = me.attributes.get(vg.name)
    if at is not None and at.domain == "POINT" and at.data_type == "FLOAT":
        at.data.foreach_get("value", wv)
    else:
        gi = vg.index
        for v in me.vertices:
            for ge in v.groups:
                if ge.group == gi:
                    wv[v.index] = ge.weight
                    break
    M = np.array(ob.matrix_world.inverted() @ g.matrix_world)
    cw = co @ M[:3, :3].T + M[:3, 3]
    P = r.pipeline.clones.rest_pos
    key = ("vmap", g.name, vg.name, nv, round(float(cw.sum()), 5), round(float(wv.sum()), 5), hash(P.tobytes()))
    if key in _fo.FIELD_DATA:
        return key
    from mathutils.kdtree import KDTree
    kd = KDTree(nv)
    for i in range(nv):
        kd.insert(cw[i], i)
    kd.balance()
    idx = np.fromiter((kd.find(p)[1] for p in P), dtype=np.int64, count=len(P))
    _store_field(key, np.clip(wv[idx], 0.0, 1.0))
    return key


# ------------------------------------------------------------------ áudio
_audio = {}         # chave do som → (amostras mono float32, taxa)
_smooth_state = {}  # (objeto, effector) → (frame, valores)


def _samples(snd):
    key = (snd.name, snd.filepath, getattr(snd, "packed_file", None) is not None)
    hit = _audio.get(key)
    if hit is not None:
        return hit
    data = rate = None
    try:
        fac = snd.factory
        rate = float(fac.specs[0])
        data = np.asarray(fac.data(), dtype=np.float32)
    except Exception:
        try:
            import aud
            fac = aud.Sound(bpy.path.abspath(snd.filepath))
            rate = float(fac.specs[0])
            data = np.asarray(fac.data(), dtype=np.float32)
        except Exception as e:
            print("Nakan MoGraph Live: could not read the sound", snd.name, e)
            return None
    if data.ndim == 2:
        data = data.mean(axis=1)
    if len(_audio) > 4:
        _audio.clear()
    _audio[key] = (data, rate)
    return _audio[key]


def sound_levels(snd, frame, fps, start, mode, gain, floor_db, lo, hi, bands):
    """Nível 0–1 no frame: um valor (volume) ou um por faixa de frequência (log de lo a hi)."""
    got = _samples(snd)
    if got is None:
        return None
    data, rate = got
    t0 = (frame - start) / fps
    if t0 < 0:
        return np.zeros(1 if mode == "AMPLITUDE" else bands)
    span = max(int(rate / fps), 1)
    i0 = int(t0 * rate)
    if mode == "AMPLITUDE":
        seg = data[i0:i0 + span]
        if not len(seg):
            return np.zeros(1)
        rms = float(np.sqrt(np.mean(seg.astype(np.float64) ** 2)))
        db = 20.0 * np.log10(max(rms, 1e-9))
        return np.array([np.clip((db - floor_db) / -floor_db * gain, 0.0, 1.0)])
    nfft = 1 << max(int(np.ceil(np.log2(max(span, 2048)))), 11)
    c = i0 + span // 2
    a = max(c - nfft // 2, 0)
    seg = data[a:a + nfft].astype(np.float64)
    if len(seg) < 16:
        return np.zeros(bands)
    win = np.hanning(len(seg))
    mag = np.abs(np.fft.rfft(seg * win)) * (2.0 / max(win.sum(), 1e-9))
    freqs = np.fft.rfftfreq(len(seg), 1.0 / rate)
    lo = max(float(lo), freqs[1] if len(freqs) > 1 else 1.0)
    hi = max(float(hi), lo * 1.01)
    edges = np.geomspace(lo, hi, bands + 1)
    k = np.clip(np.searchsorted(freqs, edges), 1, len(mag))
    out = np.empty(bands)
    for b in range(bands):
        part = mag[k[b]:max(k[b + 1], k[b] + 1)]
        out[b] = float(part.max()) if len(part) else 0.0
    db = 20.0 * np.log10(np.maximum(out, 1e-9))
    return np.clip((db - floor_db) / -floor_db * gain, 0.0, 1.0)


def sound_key(ob, ei, e):
    from .engine import effectors as _ef
    from . import runtime
    if e.sound is None:
        return None
    sc = bpy.context.scene
    frame = sc.frame_current
    fps = runtime._fps()
    bands = 1
    if e.sound_mode == "SPECTRUM":
        r = runtime.peek(ob)
        n = len(r.pipeline.clones) if r is not None and r.pipeline is not None else 32
        bands = int(np.clip(n, 2, 256))
    v = sound_levels(e.sound, frame, fps, e.sound_start, e.sound_mode, float(e.sound_gain), float(e.sound_floor),
                     e.freq_low, e.freq_high, bands)
    if v is None:
        return None
    # suavização: média com o frame anterior (tocando para a frente)
    hist = _smooth_state.setdefault((ob.name, ei), {})
    a = float(e.sound_smooth)
    p = hist.get(frame - 1)
    if a > 0 and p is not None and len(p) == len(v):
        v = p * a + v * (1.0 - a)
    hist[frame] = v
    for f in [f for f in hist if abs(f - frame) > 2]:
        del hist[f]
    key = ("snd", ob.name, ei, frame, round(float(np.sum(v)), 6), len(v))
    _ef.SOUND_DATA[key] = v
    if len(_ef.SOUND_DATA) > 64:
        for k in list(_ef.SOUND_DATA)[:-32]:
            del _ef.SOUND_DATA[k]
    return key


# ------------------------------------------------------------------ sequência de imagens
_seq_cache = {}


def sequence_frame_path(img, frame, empty=None):
    """Arquivo da sequência de imagens neste frame (None se não for sequência)."""
    import os
    import re
    if img is None or img.source != "SEQUENCE":
        return None
    start, offset, dur, cyclic = 1, 0, 0, False
    iu = getattr(empty, "image_user", None) if empty is not None else None
    if iu is not None:
        start, offset, dur, cyclic = iu.frame_start, iu.frame_offset, iu.frame_duration, iu.use_cyclic
        if dur <= 1:
            dur = 0                         # padrão do Empty: sem limite (segue o frame)
    n = frame - start + 1
    if dur > 0:
        n = ((n - 1) % dur) + 1 if cyclic else min(max(n, 1), dur)
    n = n + offset
    path = bpy.path.abspath(img.filepath)
    d, base = os.path.split(path)
    m = list(re.finditer(r"\d+", base))
    if not m:
        return path
    g = m[-1]
    width = len(g.group(0))
    cand = os.path.join(d, base[:g.start()] + str(max(n, 0)).zfill(width) + base[g.end():])
    return cand if os.path.exists(cand) else None


def load_pixels(path, max_size=512):
    """Pixels (H, W, 4) de um arquivo, reduzidos para no máximo max_size (cache pequeno)."""
    hit = _seq_cache.get(path)
    if hit is not None:
        return hit
    try:
        im = bpy.data.images.load(path, check_existing=False)
    except Exception:
        return None
    try:
        w, h = im.size
        px = np.empty(w * h * 4, np.float32)
        im.pixels.foreach_get(px)
    finally:
        bpy.data.images.remove(im)
    a = px.reshape(h, w, 4)
    step = max(1, int(np.ceil(max(w, h) / max_size)))
    a = a[::step, ::step].astype(np.float64)
    if len(_seq_cache) > 8:
        _seq_cache.pop(next(iter(_seq_cache)))
    _seq_cache[path] = a
    return a
