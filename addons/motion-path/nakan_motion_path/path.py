"""The curve object: creating it, reading it, and syncing the animation from it."""
import bpy
import numpy as np

from . import core, anim

_busy = False


def read_curve(cob, with_tilt=False):
    """(P, HL, HR, radii[, tilt]) in world space from the curve's first Bezier spline."""
    cu = cob.data
    sp = next((s for s in cu.splines if s.type == "BEZIER"), None)
    if sp is None or len(sp.bezier_points) < 2:
        return None
    n = len(sp.bezier_points)
    out = []
    for key in ("co", "handle_left", "handle_right"):
        a = np.empty(n * 3); sp.bezier_points.foreach_get(key, a); out.append(a.reshape(-1, 3))
    r = np.empty(n); sp.bezier_points.foreach_get("radius", r)
    M = np.array(cob.matrix_world)
    P, HL, HR = (x @ M[:3, :3].T + M[:3, 3] for x in out)
    if with_tilt:
        t = np.empty(n); sp.bezier_points.foreach_get("tilt", t)
        return P, HL, HR, r, t
    return P, HL, HR, r


def time_offsets(cob, tilt):
    """Ctrl+T (tilt) → deslocamento em frames (1° = Frames per Degree)."""
    return np.degrees(np.asarray(tilt, float)) * float(cob.nkpath.frames_per_degree)


def write_curve(cu, P, HL, HR, radii):
    cu.splines.clear()
    sp = cu.splines.new("BEZIER")
    sp.bezier_points.add(len(P) - 1)
    bp = sp.bezier_points
    n = len(P)
    bp.foreach_set("handle_left_type", np.full(n, 0, np.int32))   # FREE while placing
    bp.foreach_set("handle_right_type", np.full(n, 0, np.int32))
    bp.foreach_set("co", np.asarray(P, float).ravel())
    bp.foreach_set("handle_left", np.asarray(HL, float).ravel())
    bp.foreach_set("handle_right", np.asarray(HR, float).ravel())
    bp.foreach_set("radius", np.asarray(radii, float).ravel())
    aligned = bp[0].bl_rna.properties["handle_left_type"].enum_items["ALIGNED"].value
    bp.foreach_set("handle_left_type", np.full(n, aligned, np.int32))
    bp.foreach_set("handle_right_type", np.full(n, aligned, np.int32))
    return sp


def adopt_curve(cob):
    """Prepare a user-made curve to be a motion path. Returns notes (list) or None."""
    cu = cob.data
    notes = []
    sp = next((x for x in cu.splines if x.type == "BEZIER"), None)
    if sp is not None and len(sp.bezier_points) >= 2:
        n = len(sp.bezier_points)
        co = np.empty(n * 3); sp.bezier_points.foreach_get("co", co)
        hl = np.empty(n * 3); sp.bezier_points.foreach_get("handle_left", hl)
        hr = np.empty(n * 3); sp.bezier_points.foreach_get("handle_right", hr)
        r = np.empty(n); sp.bezier_points.foreach_get("radius", r)
        P, HL, HR = co.reshape(-1, 3), hl.reshape(-1, 3), hr.reshape(-1, 3)
        cyc = sp.use_cyclic_u
    else:
        sp = next((x for x in cu.splines if len(x.points) >= 2), None)
        if sp is None:
            return None
        n = len(sp.points)
        co = np.empty(n * 4); sp.points.foreach_get("co", co)
        P = co.reshape(-1, 4)[:, :3].copy()
        r = np.empty(n); sp.points.foreach_get("radius", r)
        HL, HR = core.smooth_handles(P)
        cyc = sp.use_cyclic_u
        notes.append("Converted to Bezier.")
    if cyc:
        P = np.vstack([P, P[:1]]); HL = np.vstack([HL, HL[:1]]); HR = np.vstack([HR, HR[:1]]); r = np.r_[r, r[:1]]
        notes.append("Closed curve opened (the last point repeats the first).")
    if len(cu.splines) > 1:
        notes.append("Only the first spline is used.")
    r = np.clip(r, 0.05, None)
    if np.allclose(r, r[0]):
        r = np.ones_like(r)
    cu.dimensions = "3D"
    write_curve(cu, P, HL, HR, r)     # tilt starts at 0 (tilt = time shift)
    s = cob.nkpath
    s.is_path = True
    s.linked = False
    return notes


def evaluate(cob):
    """(frames, world positions per frame, frame at each vertex, tangents) or None."""
    s = cob.nkpath
    data = read_curve(cob, with_tilt=True)
    if data is None:
        return None
    P, HL, HR, r, t = data
    return core.timing(P, HL, HR, r, s.frame_start, s.frame_end, time_offsets(cob, t), s.retime_mode == "RIPPLE")


def can_drive(cob):
    s = cob.nkpath
    ob = s.target
    if ob is None or not s.linked:
        return False
    if s.bone and (ob.type != "ARMATURE" or s.bone not in ob.pose.bones):
        return False
    return not anim.has_parent(ob, s.bone)


def sync(cob):
    """Rewrite the target's location keys from the curve."""
    global _busy
    if not can_drive(cob):
        return False
    res = evaluate(cob)
    if res is None:
        return False
    frames, pos, _vf, _tan = res
    s = cob.nkpath
    _busy = True
    try:
        # limpa também o que foi escrito antes (a faixa muda quando os vértices andam no tempo)
        lo = int(frames[0]); hi = int(frames[-1])
        if s.written_end > s.written_start:
            lo = min(lo, s.written_start); hi = max(hi, s.written_end)
        anim.write_location(s.target, s.bone, frames, pos, clear=(lo, hi))
        s.written_start, s.written_end = int(frames[0]), int(frames[-1])
    finally:
        _busy = False
    return True


_topo = {}


def fix_topology(cob):
    """Ripple: vértice novo (subdividir/extrudar) não traz deslocamento de tempo (senão
    somaria de novo); o deslocamento de um vértice apagado passa para o seguinte.
    Assim adicionar ou apagar pontos não muda o timing do resto."""
    global _busy
    sp = next((x for x in cob.data.splines if x.type == "BEZIER"), None)
    if sp is None:
        return
    n = len(sp.bezier_points)
    co = np.empty(n * 3); sp.bezier_points.foreach_get("co", co); co = co.reshape(-1, 3)
    tl = np.empty(n); sp.bezier_points.foreach_get("tilt", tl)
    old = _topo.get(cob.name)
    _topo[cob.name] = (co.copy(), tl.copy())
    if old is None or len(old[0]) == n or cob.nkpath.retime_mode != "RIPPLE":
        return
    oco, otl = old
    # casar por posição (pontos que não foram mexidos continuam no mesmo lugar)
    match_new = np.full(n, -1)
    used = np.zeros(len(oco), bool)
    for i in range(n):
        d = np.linalg.norm(oco - co[i], axis=1)
        d[used] = np.inf
        j = int(np.argmin(d)) if len(d) else -1
        if j >= 0 and d[j] < 1e-5:
            match_new[i] = j; used[j] = True
    new_tl = tl.copy()
    for i in range(n):
        if match_new[i] < 0:
            new_tl[i] = 0.0
    # apagados: o deslocamento deles vai para o próximo ponto que sobrou
    for j in np.nonzero(~used)[0]:
        nxt = [i for i in range(n) if match_new[i] > j]
        if nxt:
            new_tl[nxt[0]] += otl[j]
    if not np.allclose(new_tl, tl):
        _busy = True
        try:
            sp.bezier_points.foreach_set("tilt", new_tl)
        finally:
            _busy = False
        _topo[cob.name] = (co.copy(), new_tl.copy())


def path_objects():
    for ob in bpy.data.objects:
        s = getattr(ob, "nkpath", None)
        if s is not None and s.is_path and ob.type == "CURVE":
            yield ob


def on_depsgraph_update(scene, depsgraph):
    """Live: editing the curve (or moving it) rewrites the animation."""
    if _busy:
        return
    changed_curves = set()
    changed_objects = set()
    for u in depsgraph.updates:
        idd = u.id.original if getattr(u.id, "original", None) else u.id
        if isinstance(idd, bpy.types.Curve):
            changed_curves.add(idd.name)
        elif isinstance(idd, bpy.types.Object) and (u.is_updated_geometry or u.is_updated_transform):
            changed_objects.add(idd.name)
    if not changed_curves and not changed_objects:
        return
    for cob in path_objects():
        s = cob.nkpath
        if not s.live or not s.linked:
            continue
        if cob.data.name in changed_curves or cob.name in changed_objects:
            sync(cob)


def _make_curve_object(context, ob, bone, P, HL, HR, radii, start, end, linked, key_times):
    scene = context.scene
    name = f"Path {anim.label(ob, bone)}"
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions = "3D"
    cu.resolution_u = 24
    write_curve(cu, P, HL, HR, radii)
    cob = bpy.data.objects.new(name, cu)
    coll = ob.users_collection[0] if ob.users_collection else scene.collection
    coll.objects.link(cob)
    s = cob.nkpath
    s.is_path = True
    s.target = ob
    s.bone = bone
    s.frame_start, s.frame_end = int(start), int(end)
    s.key_times = ",".join(str(int(t)) for t in key_times)
    s.linked = linked
    if linked:
        s.rough_action = anim.backup_action(ob)
        sync(cob)
    return cob


def create_default(context, ob, bone, start, end, p0):
    """Alvo parado: uma curva padrão saindo da posição atual (para você moldar)."""
    if anim.has_parent(ob, bone):
        return None, False, 0
    size = 4.0
    if not bone and ob.type == "MESH":
        size = max(4.0, 4.0 * max(ob.dimensions))
    P = np.array([p0, p0 + [size * 0.5, size * 0.25, 0.0], p0 + [size, 0.0, 0.0]], float)
    HL, HR = core.smooth_handles(P)
    if int(end) <= int(start):
        end = int(start) + 100
    cob = _make_curve_object(context, ob, bone, P, HL, HR, np.ones(3), start, end, True,
                             [start, (start + end) // 2, end])
    return cob, True, 3


def create(context, ob, bone, start, end, control="KEYS", detail=1.0, smooth=1.0):
    """Build the curve from the target's world motion. Returns (curve object, linked, n points)."""
    scene = context.scene
    samples = anim.sample(scene, ob, bone, start, end)
    frames = np.arange(start, end + 1)
    if np.linalg.norm(samples.max(0) - samples.min(0)) < 1e-6:
        return create_default(context, ob, bone, start, end, samples[0])
    idx = None
    if control == "KEYS":
        ks = anim.key_frames(ob, bone, start, end)
        if len(ks) >= 2:
            idx = sorted(set([0, len(frames) - 1] + [k - start for k in ks]))
    if idx is None:
        ext = float(np.linalg.norm(samples.max(0) - samples.min(0))) or 1.0
        eps = ext * 0.01 * max(detail, 1e-3)
        idx = core.rdp(samples, eps)
    # drop points that do not move (holds) except the ends
    keep = [idx[0]]
    for i in idx[1:]:
        if np.linalg.norm(samples[i] - samples[keep[-1]]) > 1e-6 or i == idx[-1]:
            keep.append(i)
    if len(keep) >= 2 and np.linalg.norm(samples[keep[-1]] - samples[keep[-2]]) < 1e-6:
        keep.pop(-2)
    idx = keep
    if len(idx) < 2:
        return None, False, 0
    linked = not anim.has_parent(ob, bone)
    # timing: radius por vértice; se um trecho não fecha (rápido-lento-rápido extremo),
    # ganha um ponto intermediário da própria animação rough e o ajuste é refeito
    for _ in range(12):
        P = samples[idx]
        HL, HR = core.smooth_handles(P, smooth)
        key_times = frames[idx].astype(float)
        if not linked:
            radii = np.ones(len(P))
            break
        radii = core.fit_radii(P, HL, HR, key_times)
        _f, _p, vf, _t = core.timing(P, HL, HR, radii, start, end)
        err = np.abs(vf - key_times)
        if err.max() <= 0.15:
            break
        k = int(np.argmax(err))
        # o trecho vizinho mais longo em frames recebe o ponto do meio
        cands = [j for j in (k - 1, k) if 0 <= j < len(idx) - 1 and idx[j + 1] - idx[j] >= 2]
        if not cands:
            break
        j = max(cands, key=lambda j: idx[j + 1] - idx[j])
        idx = sorted(set(idx + [(idx[j] + idx[j + 1]) // 2]))
    cob = _make_curve_object(context, ob, bone, P, HL, HR, radii, start, end, linked, key_times)
    return cob, linked, len(P)
