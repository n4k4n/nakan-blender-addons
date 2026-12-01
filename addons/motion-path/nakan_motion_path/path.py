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
    s.bake_tolerance = default_tolerance(P @ np.array(cob.matrix_world)[:3, :3].T)
    return notes


def default_tolerance(P):
    """Bake tolerance that suits the size of the path (0.3% of it)."""
    P = np.asarray(P, float)
    ext = float(np.linalg.norm(P.max(0) - P.min(0))) if len(P) else 1.0
    return float(max(1e-4, round(ext * 0.003, 4)))


FRAMES_KEY = "nkpath_frames"


def stored_frames(cob, n=None):
    """Frame of each vertex (without time shifts), kept on the path so editing the easing
    or moving a point never moves the other points in time. None if not set yet."""
    v = cob.get(FRAMES_KEY)
    if v is None:
        return None
    v = np.array(list(v), float)
    if n is not None and len(v) != n:
        return None
    return v


def set_frames(cob, frames):
    cob[FRAMES_KEY] = [float(x) for x in frames]


def clear_frames(cob):
    if FRAMES_KEY in cob:
        del cob[FRAMES_KEY]


def ensure_frames(cob):
    """Freeze the current vertex frames (first time, or after a full retime)."""
    d = read_curve(cob)
    if d is None:
        return None
    P, HL, HR, r = d
    cur = stored_frames(cob, len(P))
    if cur is not None:
        return cur
    s = cob.nkpath
    base, _ = core.vertex_times(P, HL, HR, r, s.frame_start, s.frame_end, None)
    base = np.asarray(base, float)
    base[0], base[-1] = s.frame_start, s.frame_end
    set_frames(cob, base)
    return base


def evaluate(cob):
    """(frames, world positions per frame, frame at each vertex, tangents) or None."""
    s = cob.nkpath
    data = read_curve(cob, with_tilt=True)
    if data is None:
        return None
    P, HL, HR, r, t = data
    return core.timing(P, HL, HR, r, s.frame_start, s.frame_end, time_offsets(cob, t), s.retime_mode == "RIPPLE",
                       base=stored_frames(cob, len(P)))


def parent_matches(cob, ob, bone):
    """The curve hangs from the same parent the target moves with."""
    par, pbone = anim.parent_of(ob, bone)
    if par is None or cob.parent != par:
        return False
    if pbone:
        return cob.parent_type == "BONE" and cob.parent_bone == pbone
    return cob.parent_type == "OBJECT"


def attach_to_parent(cob, ob, bone):
    """Parent the curve to the target's parent, keeping where it is now."""
    par, pbone = anim.parent_of(ob, bone)
    if par is None:
        return False
    mw = cob.matrix_world.copy()
    cob.parent = par
    if pbone:
        cob.parent_type = "BONE"
        cob.parent_bone = pbone
    else:
        cob.parent_type = "OBJECT"
    cob.matrix_parent_inverse.identity()
    cob.matrix_world = mw
    cob.nkpath.space = "PARENT"
    return True


def detach_from_parent(cob):
    mw = cob.matrix_world.copy()
    cob.parent = None
    cob.matrix_world = mw
    cob.nkpath.space = "WORLD"


def can_drive(cob):
    s = cob.nkpath
    ob = s.target
    if ob is None or not s.linked:
        return False
    if s.bone and (ob.type != "ARMATURE" or s.bone not in ob.pose.bones):
        return False
    if not anim.has_parent(ob, s.bone):
        return s.space == "WORLD"
    return s.space == "PARENT" and parent_matches(cob, ob, s.bone)


_sig = {}


def signature(cob):
    """What the animation depends on, besides the parent's own motion."""
    sp = next((x for x in cob.data.splines if x.type == "BEZIER"), None)
    parts = [np.array(cob.matrix_basis).tobytes(), np.array(cob.matrix_parent_inverse).tobytes(),
             str((cob.parent.name if cob.parent else "", cob.parent_bone)).encode()]
    if sp is not None:
        n = len(sp.bezier_points)
        for key, k in (("co", 3), ("handle_left", 3), ("handle_right", 3), ("radius", 1), ("tilt", 1)):
            a = np.empty(n * k); sp.bezier_points.foreach_get(key, a); parts.append(a.tobytes())
    return hash(b"|".join(parts))


def sync(cob):
    """Rewrite the target's location keys from the curve."""
    global _busy
    if not can_drive(cob):
        return False
    if stored_frames(cob) is None:
        _busy = True
        try:
            ensure_frames(cob)
        finally:
            _busy = False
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
        _sig[cob.name] = signature(cob)
        _snapshot(cob)
    finally:
        _busy = False
    return True


_snap = {}


def _local_points(cob):
    sp = next((x for x in cob.data.splines if x.type == "BEZIER"), None)
    if sp is None:
        return None
    bp = sp.bezier_points
    n = len(bp)
    out = []
    for key in ("co", "handle_left", "handle_right"):
        a = np.empty(n * 3); bp.foreach_get(key, a); out.append(a.reshape(-1, 3))
    r = np.empty(n); bp.foreach_get("radius", r)
    return sp, out[0], out[1], out[2], r


def _snapshot(cob):
    """Remember where each point is and its frame (without time shifts)."""
    d = _local_points(cob)
    if d is None or len(d[1]) < 2:
        _snap.pop(cob.name, None)
        return
    _sp, P, HL, HR, r = d
    s = cob.nkpath
    base = stored_frames(cob, len(P))
    if base is None:
        base, _ = core.vertex_times(P, HL, HR, r, s.frame_start, s.frame_end, None)
    _snap[cob.name] = (P.copy(), np.asarray(base, float).copy())


def keep_frames_after_delete(cob):
    """Adding or deleting points must not move the others in time: the points that were
    already there keep their frames, a new point between two others lands where it falls
    on that stretch. Deleting an end point moves the start or end of the animation to the
    frame of the new end point; extruding past an end makes it longer at the same speed.
    The radii (your easing) are not touched."""
    old = _snap.get(cob.name)
    d = _local_points(cob)
    if old is None or d is None:
        return False
    sp, P, HL, HR, r = d
    oP, obase = old
    n = len(P)
    if n == len(oP) or n < 2:
        return False
    target = np.full(n, np.nan)
    j, matched = 0, 0
    kept = np.zeros(n, bool)
    for i in range(n):
        k = j
        while k < len(oP) and np.linalg.norm(oP[k] - P[i]) > 1e-5:
            k += 1
        if k < len(oP):
            target[i] = obase[k]; j = k + 1; matched += 1; kept[i] = True
    if matched < min(n, len(oP)) - 1 or matched < 2:
        return False              # the points moved too: not an add/delete, leave it alone
    ki = np.nonzero(kept)[0]
    Wv = core.vertex_w(P, HL, HR, np.ones(n))     # where each point sits along the path
    # new points between two kept ones: where they fall on that stretch
    for a, b in zip(ki[:-1], ki[1:]):
        for i in range(a + 1, b):
            f = (Wv[i] - Wv[a]) / max(Wv[b] - Wv[a], 1e-12)
            target[i] = target[a] + f * (target[b] - target[a])
    # past the ends (extrude): the animation grows at the speed of the end stretch
    L = core.segment_lengths(P, HL, HR)
    a, b = ki[-2], ki[-1]
    v_end = L[a:b].sum() / max(target[b] - target[a], 1e-6)
    for i in range(b + 1, n):
        target[i] = target[i - 1] + max(L[i - 1] / max(v_end, 1e-9), 1.0)
    a, b = ki[0], ki[1]
    v_start = L[a:b].sum() / max(target[b] - target[a], 1e-6)
    for i in range(a - 1, -1, -1):
        target[i] = target[i + 1] - max(L[i] / max(v_start, 1e-9), 1.0)
    if np.isnan(target).any() or (np.diff(target) <= 0).any():
        return False
    s = cob.nkpath
    global _busy
    _busy = True
    try:
        start, end = int(round(target[0])), int(round(target[-1]))
        if end > start and (start, end) != (s.frame_start, s.frame_end):
            s.frame_start, s.frame_end = start, end
        target[0], target[-1] = s.frame_start, s.frame_end
        set_frames(cob, target)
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


_edit = {"on": False, "prev": False, "name": ""}


def track_edit_mode():
    """While a motion path is in Edit Mode, Blender's Connected Only follows the path's
    Along the Path option (so Alt+S reaches neighbours in order). Leaving Edit Mode puts
    the previous setting back, so other curves and meshes are not affected."""
    try:
        ctx = bpy.context
        ob = ctx.active_object
        ts = ctx.scene.tool_settings
        editing = (ob is not None and ob.type == "CURVE" and ob.nkpath.is_path and ctx.mode == "EDIT_CURVE")
    except (AttributeError, ReferenceError):
        return
    if editing and not _edit["on"]:
        _edit.update(on=True, prev=ts.use_proportional_connected, name=ob.name)
        if ob.name not in _snap:
            _snapshot(ob)
        if ts.use_proportional_connected != ob.nkpath.along_path:
            ts.use_proportional_connected = ob.nkpath.along_path
    elif not editing and _edit["on"]:
        _edit["on"] = False
        if ts.use_proportional_connected != _edit["prev"]:
            ts.use_proportional_connected = _edit["prev"]


def on_depsgraph_update(scene, depsgraph):
    """Live: editing the curve (or moving it) rewrites the animation."""
    if _busy:
        return
    track_edit_mode()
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
    try:
        mode = bpy.context.mode
        playing = bpy.context.screen is not None and bpy.context.screen.is_animation_playing
    except AttributeError:
        mode, playing = "", False
    for cob in path_objects():
        s = cob.nkpath
        if not s.live or not s.linked:
            continue
        # two-way: the object/bone was moved by hand (Object or Pose Mode)
        if (s.edit_from_target and not playing and mode in {"OBJECT", "POSE"} and s.target is not None
                and s.target.name in changed_objects and cob.data.name not in changed_curves
                and can_drive(cob)):
            try:
                if edit_from_target(cob, scene):
                    continue
            except Exception as e:          # never break the user's transform
                print("Motion Path: edit from target failed:", e)
        if cob.data.name in changed_curves or cob.name in changed_objects:
            # a curve that only moved with its parent (playback, posing the parent) is skipped
            if _sig.get(cob.name) == signature(cob):
                continue
            keep_frames_after_delete(cob)
            sync(cob)


def _make_curve_object(context, ob, bone, P, HL, HR, radii, start, end, linked, key_times, follow=False, frames=None):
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
    s.bake_tolerance = default_tolerance(P)
    if frames is not None:
        set_frames(cob, frames)
    s.linked = linked
    if follow:
        context.view_layer.update()
        attach_to_parent(cob, ob, bone)
    if linked:
        s.rough_action = anim.backup_action(ob)
        sync(cob)
    return cob


def create_default(context, ob, bone, start, end, p0, follow=False):
    """Alvo parado: uma curva padrão saindo da posição atual (para você moldar)."""
    if anim.has_parent(ob, bone) and not follow:
        return None, False, 0
    size = 4.0
    if not bone and ob.type == "MESH":
        size = max(4.0, 4.0 * max(ob.dimensions))
    P = np.array([p0, p0 + [size * 0.5, size * 0.25, 0.0], p0 + [size, 0.0, 0.0]], float)
    HL, HR = core.smooth_handles(P)
    if int(end) <= int(start):
        end = int(start) + 100
    cob = _make_curve_object(context, ob, bone, P, HL, HR, np.ones(3), start, end, True,
                             [start, (start + end) // 2, end], follow=follow)
    return cob, True, 3


def create(context, ob, bone, start, end, control="KEYS", detail=1.0, smooth=1.0, follow_parent=True):
    """Build the curve from the target's motion. Returns (curve object, linked, n points).
    With a parent and follow_parent, the curve is the motion relative to the parent and
    hangs from it; otherwise it is the world motion (a trace when there is a parent)."""
    scene = context.scene
    follow = follow_parent and anim.has_parent(ob, bone)
    if follow:
        samples = anim.sample_local(scene, ob, bone, start, end)
    else:
        samples = anim.sample(scene, ob, bone, start, end)
    frames = np.arange(start, end + 1)
    if np.linalg.norm(samples.max(0) - samples.min(0)) < 1e-6:
        p0 = anim.world_pos(ob, bone)
        return create_default(context, ob, bone, start, end, p0, follow)
    linked = follow or not anim.has_parent(ob, bone)
    # a world trace of a parented target moves mostly because of the parent: its own keys
    # don't describe that movement, so its points are placed where the movement bends
    exact = (not linked) or control == "AUTO"
    idx = None
    if control == "KEYS" and linked:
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
    ext = float(np.linalg.norm(samples.max(0) - samples.min(0))) or 1.0
    shape_tol = ext * 0.004 * max(detail, 1e-3)   # the curve passes through the movement
    time_tol = ext * 0.05 * max(detail, 1e-3)     # each frame lands close to where it was
    # radius per point so each point is reached on its frame. If a stretch doesn't close
    # (extreme fast-slow-fast), it gets an in-between point from the movement itself and the
    # fit is redone. For traces and automatic points, every frame must also sit on the
    # movement (shape and timing), not only the points.
    for _ in range(60):
        P = samples[idx]
        HL, HR = core.smooth_handles(P, smooth)
        key_times = frames[idx].astype(float)
        radii = np.ones(len(P))           # radius 1 = the speed flows through every point
        _f, pos, vf, _t = core.timing(P, HL, HR, radii, start, end, base=key_times)
        err = np.abs(vf - key_times)
        if exact and len(pos) == len(samples):
            dense_pos = core.dense(P, HL, HR, 32)[0]
            shape = np.min(np.linalg.norm(samples[:, None, :] - dense_pos[None, :, :], axis=2), axis=1)
            along = np.linalg.norm(pos - samples, axis=1)
            k = int(np.argmax(shape))
            if shape[k] <= shape_tol:
                k = int(np.argmax(along))
                if along[k] <= time_tol:
                    k = -1
            if k >= 0 and k not in idx:
                idx = sorted(set(idx + [k]))
                continue
        if err.max() <= (0.5 if exact else 0.15):
            break
        k = int(np.argmax(err))
        # o trecho vizinho mais longo em frames recebe o ponto do meio
        cands = [j for j in (k - 1, k) if 0 <= j < len(idx) - 1 and idx[j + 1] - idx[j] >= 2]
        if not cands:
            break
        j = max(cands, key=lambda j: idx[j + 1] - idx[j])
        idx = sorted(set(idx + [(idx[j] + idx[j + 1]) // 2]))
    cob = _make_curve_object(context, ob, bone, P, HL, HR, radii, start, end, linked, key_times, follow,
                             frames=key_times)
    return cob, linked, len(P)


def bake(cob, tol, merge):
    """Smart bake: the fewest Bezier keys that stay within `tol` of the path's animation.
    The curve stops driving (it stays as a reference). Returns key counts per channel."""
    s = cob.nkpath
    res = evaluate(cob)
    if res is None:
        return None
    frames, pos, vf, _t = res
    f0 = int(round(frames[0]))
    full = np.arange(f0, int(round(frames[-1])) + 1)
    # one value per whole frame (the path gives one per frame already)
    pos = np.array([np.interp(full, frames, pos[:, i]) for i in range(3)]).T
    vals = anim.world_to_local(s.target, s.bone, pos)
    # tolerance is a distance: split it over the three channels
    corners = core.path_corners(pos, np.asarray(vf, float) - f0)
    fits = core.smart_bake(vals, tol / np.sqrt(3.0), merge, forced_corners=corners)
    lo, hi = int(full[0]), int(full[-1])
    if s.written_end > s.written_start:
        lo, hi = min(lo, s.written_start), max(hi, s.written_end)
    global _busy
    _busy = True
    try:
        counts = anim.write_baked(s.target, s.bone, f0, fits, vals, (lo, hi))
        s.linked = False
    finally:
        _busy = False
    return counts


def smooth_path(cob, strength=0.5, iterations=4, only_selected=False, round_handles=True, keep_points=False):
    """Make the path flow: points move toward their neighbours and the handles get round.
    Every point keeps passing on its frame (radii are refit) and Ctrl+T shifts are kept."""
    sp = next((x for x in cob.data.splines if x.type == "BEZIER"), None)
    if sp is None or len(sp.bezier_points) < 3:
        return 0
    s = cob.nkpath
    bp = sp.bezier_points
    n = len(bp)
    get = lambda key, k=3: (lambda a: (bp.foreach_get(key, a), a.reshape(-1, k) if k > 1 else a)[1])(np.empty(n * k))
    P, HL, HR = get("co"), get("handle_left"), get("handle_right")
    r = get("radius", 1)
    sel = np.array([p.select_control_point for p in bp], bool)
    movable = sel if (only_selected and sel[1:-1].any()) else None
    # every point keeps its frame (stored on the path); the radii (easing) stay as they are
    ensure_frames(cob)
    if keep_points:
        P2 = P
        HLn, HRn = core.natural_handles(P)
        HL2, HR2 = core.blend_handles(P, HL, HR, HLn, HRn, min(max(strength, 0.0), 1.0))
        if movable is not None:
            HL2 = np.where(movable[:, None], HL2, HL)
            HR2 = np.where(movable[:, None], HR2, HR)
    else:
        P2 = core.fair_points(P, strength, iterations, movable)
    if keep_points:
        pass                                  # handles already set above
    elif round_handles:
        HL2, HR2 = core.smooth_handles(P2, 1.0)
        if movable is not None:
            touch = movable.copy()
            touch[1:] |= movable[:-1]; touch[:-1] |= movable[1:]
            HL2 = np.where(touch[:, None], HL2, HL + (P2 - P))
            HR2 = np.where(touch[:, None], HR2, HR + (P2 - P))
    else:
        HL2, HR2 = HL + (P2 - P), HR + (P2 - P)
    r2 = r
    global _busy
    _busy = True
    try:
        bp.foreach_set("handle_left_type", np.zeros(n, np.int32))
        bp.foreach_set("handle_right_type", np.zeros(n, np.int32))
        bp.foreach_set("co", P2.ravel())
        bp.foreach_set("handle_left", HL2.ravel())
        bp.foreach_set("handle_right", HR2.ravel())
        bp.foreach_set("radius", np.asarray(r2, float))
        aligned = bp[0].bl_rna.properties["handle_left_type"].enum_items["ALIGNED"].value
        bp.foreach_set("handle_left_type", np.full(n, aligned, np.int32))
        bp.foreach_set("handle_right_type", np.full(n, aligned, np.int32))
        cob.data.update_tag()
    finally:
        _busy = False
    if can_drive(cob):
        sync(cob)
    if keep_points:
        return int(n if movable is None else movable.sum())
    return int(n - 2 if movable is None else movable[1:-1].sum())


# ------------------------------------------------------------------ two-way: pose → path
def _hand_moved(ob, bone, frame):
    """The target's location was changed by hand at this frame: the property no longer
    matches what the keys give (scrubbing, playback or constraints never cause this).
    Returns the location values (+ delta for objects) or None."""
    fcs = anim.location_fcurves(ob, bone)
    if any(fc is None for fc in fcs):
        return None
    loc = np.array(ob.pose.bones[bone].location if bone else ob.location, float)
    keyed = np.array([fc.evaluate(frame) for fc in fcs])
    if np.abs(loc - keyed).max() < 1e-5:
        return None
    return loc


def _rebuild_spline(cob, P, HL, HR, R, T):
    """Rewrite the path's spline with these points (used to insert one)."""
    cu = cob.data
    old = cu.splines[0]
    res, smooth = old.resolution_u, old.use_smooth
    cu.splines.remove(old)
    sp = cu.splines.new("BEZIER")
    sp.resolution_u, sp.use_smooth = res, smooth
    n = len(P)
    sp.bezier_points.add(n - 1)
    bp = sp.bezier_points
    free = bp[0].bl_rna.properties["handle_left_type"].enum_items["FREE"].value
    aligned = bp[0].bl_rna.properties["handle_left_type"].enum_items["ALIGNED"].value
    bp.foreach_set("handle_left_type", np.full(n, free, np.int32))
    bp.foreach_set("handle_right_type", np.full(n, free, np.int32))
    bp.foreach_set("co", np.asarray(P, float).ravel())
    bp.foreach_set("handle_left", np.asarray(HL, float).ravel())
    bp.foreach_set("handle_right", np.asarray(HR, float).ravel())
    bp.foreach_set("radius", np.asarray(R, float))
    bp.foreach_set("tilt", np.asarray(T, float))
    bp.foreach_set("handle_left_type", np.full(n, aligned, np.int32))
    bp.foreach_set("handle_right_type", np.full(n, aligned, np.int32))
    cu.update_tag()


def edit_from_target(cob, scene):
    """You moved the object/bone at this frame: the path follows. A point already on this
    frame moves there; otherwise a new point is made on this frame (the curve is split
    exactly where the object is at that frame, so the rest keeps its shape) and moved to
    where you put it. Before the first / after the last point the path grows."""
    s = cob.nkpath
    ob, bone = s.target, s.bone
    f = int(scene.frame_current)
    loc = _hand_moved(ob, bone, f)
    if loc is None:
        return False
    d = _local_points(cob)
    if d is None:
        return False
    sp, P, HL, HR, R = d
    n = len(P)
    T = np.empty(n); sp.bezier_points.foreach_get("tilt", T)
    base = ensure_frames(cob)
    if base is None:
        return False
    # where the hand-set location is, in the curve's own space
    q = loc                        # the drive matrix takes the location values (+delta for objects)
    if not bone:
        q = loc + np.array(ob.delta_location)
    world = np.asarray(anim.drive_matrix(ob, bone), float)
    pw = world[:3, :3] @ q + world[:3, 3]
    Minv = np.linalg.inv(np.array(cob.matrix_world))
    pl = Minv[:3, :3] @ pw + Minv[:3, 3]
    res = evaluate(cob)
    if res is None:
        return False
    frames, _pos, D, _t = res
    global _busy
    _busy = True
    try:
        hit = np.nonzero(np.abs(np.asarray(D) - f) < 0.5)[0]
        if len(hit):
            k = int(hit[0])
            dv = pl - P[k]
            P[k] += dv; HL[k] += dv; HR[k] += dv
            sp.bezier_points.foreach_set("co", P.ravel())
            sp.bezier_points.foreach_set("handle_left", HL.ravel())
            sp.bezier_points.foreach_set("handle_right", HR.ravel())
            cob.data.update_tag()
        elif f > D[-1] or f < D[0]:
            end = f > D[-1]
            k = n - 1 if end else 0
            dirv = (pl - P[k]) / 3.0
            hl, hr = (pl - dirv, pl + dirv) if end else (pl + dirv, pl - dirv)
            if end:
                P = np.vstack([P, pl]); HL = np.vstack([HL, hl]); HR = np.vstack([HR, hr])
                R = np.r_[R, 1.0]; T = np.r_[T, 0.0]; base = np.r_[base, float(f)]
            else:
                P = np.vstack([pl, P]); HL = np.vstack([hl, HL]); HR = np.vstack([hr, HR])
                R = np.r_[1.0, R]; T = np.r_[0.0, T]; base = np.r_[float(f), base]
            _rebuild_spline(cob, P, HL, HR, R, T)
            if end:
                s.frame_end = f
            else:
                s.frame_start = f
            set_frames(cob, base)
        else:
            k = int(np.searchsorted(np.asarray(D), f) - 1)
            k = min(max(k, 0), n - 2)
            # split the stretch exactly where the object is at frame f (de Casteljau)
            qw = _pos[int(f - frames[0])]
            ql = Minv[:3, :3] @ qw + Minv[:3, 3]
            ts = np.linspace(0.0, 1.0, 241)
            b0 = (1 - ts) ** 3; b1 = 3 * (1 - ts) ** 2 * ts; b2 = 3 * (1 - ts) * ts ** 2; b3 = ts ** 3
            curve = b0[:, None] * P[k] + b1[:, None] * HR[k] + b2[:, None] * HL[k + 1] + b3[:, None] * P[k + 1]
            t = float(ts[int(np.argmin(np.linalg.norm(curve - ql, axis=1)))])
            t = min(max(t, 0.02), 0.98)
            lerp = lambda a, b: a + (b - a) * t
            ab, bc, cd = lerp(P[k], HR[k]), lerp(HR[k], HL[k + 1]), lerp(HL[k + 1], P[k + 1])
            abc, bcd = lerp(ab, bc), lerp(bc, cd)
            m = lerp(abc, bcd)
            dv = pl - m
            HR[k] = ab; HL[k + 1] = cd
            P = np.insert(P, k + 1, m + dv, axis=0)
            HL = np.insert(HL, k + 1, abc + dv, axis=0)
            HR = np.insert(HR, k + 1, bcd + dv, axis=0)
            R = np.insert(R, k + 1, 1.0)
            T = np.insert(T, k + 1, 0.0)
            nb = float(f)
            if not base[k] < nb < base[k + 1]:
                nb = 0.5 * (base[k] + base[k + 1])
            base = np.insert(base, k + 1, nb)
            _rebuild_spline(cob, P, HL, HR, R, T)
            set_frames(cob, base)
    finally:
        _busy = False
    sync(cob)
    _snapshot(cob)
    return True
