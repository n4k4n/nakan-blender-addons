"""The curve object: creating it, reading it, and syncing the animation from it."""
import bpy
import numpy as np

from . import core, anim, progress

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
    fpd = cob.nkpath.get("frames_per_degree", 1.0)      # setting of versions before 2.0
    return np.degrees(np.asarray(tilt, float)) * float(fpd)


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
    r = np.ones_like(r)          # radius is not used for timing (Progress is)
    cu.dimensions = "3D"
    write_curve(cu, P, HL, HR, r)     # tilt starts at 0 (tilt = time shift)
    s = cob.nkpath
    s.is_path = True
    assign_color(cob)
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


def legacy_evaluate(cob):
    """Timing of versions before 2.0 (point frames, radius easing, tilt time shifts). Only
    used to turn an old path into Progress keys."""
    s = cob.nkpath
    data = read_curve(cob, with_tilt=True)
    if data is None:
        return None
    P, HL, HR, r, t = data
    return core.timing(P, HL, HR, r, s.frame_start, s.frame_end, time_offsets(cob, t), False,
                       base=stored_frames(cob, len(P)))


def evaluate(cob):
    """(frames, world positions per frame, frame at each point (nan = never reached),
    tangents) from the target's Progress curve, or None."""
    s = cob.nkpath
    fc = progress.fcurve(s.target, s.bone) if s.target is not None else None
    rng = progress.key_range(fc)
    pts = progress.local_points(cob)
    if rng is None or pts is None:
        return None
    A = progress.Arc(*pts)
    f0, f1 = int(np.floor(rng[0] + 1e-6)), int(np.ceil(rng[1] - 1e-6))
    frames = np.arange(f0, max(f1, f0) + 1)
    pct = progress.values(fc, frames)
    M = np.array(cob.matrix_world)
    pos = A.at_pct(pct) @ M[:3, :3].T + M[:3, 3]
    # frame where the progress first reaches each point
    t = np.unique(np.r_[np.arange(f0, f1, 0.1), float(f1)]) if f1 > f0 else np.array([float(f0)])
    v = progress.values(fc, t)
    D = np.full(A.K, np.nan)
    for k, pv in enumerate(A.vertex_pct()):
        d = v - pv
        hit = np.nonzero(np.abs(d) < 1e-6)[0]
        cross = np.nonzero(d[:-1] * d[1:] < 0)[0]
        i = min(hit[0] if len(hit) else 10 ** 9, cross[0] if len(cross) else 10 ** 9)
        if i == 10 ** 9:
            continue
        if len(hit) and hit[0] == i:
            D[k] = t[i]
        else:
            D[k] = t[i] + (t[i + 1] - t[i]) * (pv - v[i]) / (v[i + 1] - v[i])
    tan = np.gradient(pos, axis=0) if len(pos) > 1 else np.zeros_like(pos)
    tan /= np.maximum(np.linalg.norm(tan, axis=1, keepdims=True), 1e-12)
    return frames, pos, D, tan


def follow_matrices(cob, tangents, D=None):
    """Per frame, the turn Follow Curve gives (forward along the path, up toward the curve's Z)."""
    s = cob.nkpath
    up = np.array(cob.matrix_world)[:3, 2]
    return anim.follow_matrices(s.target, s.bone, tangents, up, s.forward_axis, s.up_axis, D)


# ------------------------------------------------------------------ which space the curve is in
# Local (space PARENT): the curve hangs from the target's parent, so one drive matrix (this
# frame's) maps the curve to the location channels on every frame.
# World (space WORLD) with a moving parent: the curve stays put in the world, so each frame
# needs that frame's drive matrix (sampled once and kept until the parent's keys change).
# Freeze Parent: a local curve held still for editing; the drive matrix of the moment it was
# frozen stands in for the parent.
DREF_KEY = "nkpath_dref"
_dcache = {}             # path name → (key, frames, (F,4,4))
_resample_pending = set()


def world_with_parent(cob):
    s = cob.nkpath
    return s.space == "WORLD" and s.target is not None and anim.has_parent(s.target, s.bone)


def frozen_matrix(cob):
    v = cob.get(DREF_KEY)
    if not cob.nkpath.freeze_parent or v is None or len(v) != 16:
        return None
    return np.array(list(v), float).reshape(4, 4)


def drive_for(cob, frames=None):
    """The matrix that turns the target's location values into the world as the curve sees
    it: (4,4), or (F,4,4) for a world-space curve whose target has a moving parent."""
    s = cob.nkpath
    D = frozen_matrix(cob)
    if D is not None:
        return D
    if frames is not None and world_with_parent(cob):
        return parent_frames(cob, frames)
    return np.asarray(anim.drive_matrix(s.target, s.bone), float)


def parent_frames(cob, frames, force=False):
    s = cob.nkpath
    key = (anim.parent_signature(s.target, s.bone), s.target.name, s.bone)
    hit = _dcache.get(cob.name)
    frames = np.asarray(frames, int)
    if not force and hit is not None and hit[0] == key and set(frames.tolist()) <= set(hit[1].tolist()):
        idx = {f: i for i, f in enumerate(hit[1].tolist())}
        return hit[2][[idx[f] for f in frames.tolist()]]
    lo, hi = int(frames.min()), int(frames.max())
    if hit is not None and hit[0] == key:
        lo, hi = min(lo, int(hit[1].min())), max(hi, int(hit[1].max()))
    allf = np.arange(lo, hi + 1)
    D = anim.drive_frames(bpy.context.scene, s.target, s.bone, allf)
    _dcache[cob.name] = (key, allf, D)
    return D[[int(f - lo) for f in frames.tolist()]]


def parent_moved(cob):
    """A world-space path whose target's parent animation changed since it was sampled."""
    if not world_with_parent(cob):
        return False
    s = cob.nkpath
    hit = _dcache.get(cob.name)
    return hit is None or hit[0] != (anim.parent_signature(s.target, s.bone), s.target.name, s.bone)


def _resample_later(name):
    """Stepping through frames isn't safe inside a depsgraph update: do it right after."""
    if name in _resample_pending:
        return

    def run():
        _resample_pending.discard(name)
        cob = bpy.data.objects.get(name)
        if cob is not None and can_drive(cob):
            sync(cob)
        return None
    _resample_pending.add(name)
    bpy.app.timers.register(run, first_interval=0.05)


def freeze(cob, on):
    """Freeze Parent: hold a local curve still (the parent's motion taken off) to edit it
    quickly; turning it off hangs it from the parent again, in the same place relative to it."""
    s = cob.nkpath
    if on and cob.get(DREF_KEY) is not None:
        return True                     # already frozen
    if not on and cob.get(DREF_KEY) is None:
        return False                    # not frozen
    if on:
        if s.space != "PARENT" or s.target is None or not parent_matches(cob, s.target, s.bone):
            return False
        D = np.asarray(anim.drive_matrix(s.target, s.bone), float)
        cob[DREF_KEY] = [float(x) for x in D.ravel()]
        mw = cob.matrix_world.copy()
        cob.parent = None
        cob.matrix_world = mw
        return True
    v = cob.get(DREF_KEY)                      # the flag is already off here: read the stored matrix
    D = np.array(list(v), float).reshape(4, 4) if v is not None and len(v) == 16 else \
        np.asarray(anim.drive_matrix(s.target, s.bone), float)
    rel = np.linalg.inv(D) @ np.array(cob.matrix_world)       # the curve relative to the target's space
    attach_to_parent(cob, s.target, s.bone)
    bpy.context.view_layer.update()
    import mathutils
    now = np.asarray(anim.drive_matrix(s.target, s.bone), float)
    cob.matrix_world = mathutils.Matrix((now @ rel).tolist())
    if DREF_KEY in cob:
        del cob[DREF_KEY]
    return True


def ensure_progress(cob):
    """The target gets its Progress curve the first time: from the old timing for paths made
    before 2.0, otherwise 0 → 100 % over the frame range."""
    s = cob.nkpath
    ob, bone = s.target, s.bone
    fc = progress.fcurve(ob, bone)
    if fc is not None and len(fc.keyframe_points):
        progress.ensure_prop(ob, bone)
        progress.paint(fc)
        return fc
    sp = next((x for x in cob.data.splines if x.type == "BEZIER"), None)
    legacy = stored_frames(cob) is not None
    if sp is not None and not legacy:
        n = len(sp.bezier_points)
        r = np.empty(n); sp.bezier_points.foreach_get("radius", r)
        t = np.empty(n); sp.bezier_points.foreach_get("tilt", t)
        legacy = not (np.allclose(r, 1.0) and np.allclose(t, 0.0))
    res = legacy_evaluate(cob) if legacy else None
    d = read_curve(cob)
    if res is not None and d is not None:
        frames, pos, _vf, _t = res
        A = progress.Arc(*d[:3])
        progress.set_from_samples(ob, bone, frames, A.project_sequence(pos), tol=1.0)
    else:
        f0, f1 = int(s.frame_start), int(max(s.frame_end, s.frame_start + 1))
        fc = progress.fcurve(ob, bone, create=True)
        progress.set_keys(fc, [(f0, 0.0), (f1, 100.0)])
    if sp is not None:
        n = len(sp.bezier_points)
        sp.bezier_points.foreach_set("radius", np.ones(n))
        sp.bezier_points.foreach_set("tilt", np.zeros(n))
    clear_frames(cob)
    progress.store_shape(cob)
    return progress.fcurve(ob, bone)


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
        return s.space == "WORLD" and not s.freeze_parent
    if s.space == "WORLD":
        return True                     # stays put in the world; each frame's parent is sampled
    if s.freeze_parent:
        return cob.get(DREF_KEY) is not None
    return s.space == "PARENT" and parent_matches(cob, ob, s.bone)


_sig = {}
_psig = {}


def signature(cob):
    """What the animation depends on, besides the parent's own motion."""
    sp = next((x for x in cob.data.splines if x.type == "BEZIER"), None)
    parts = [np.array(cob.matrix_basis).tobytes(), np.array(cob.matrix_parent_inverse).tobytes(),
             str((cob.parent.name if cob.parent else "", cob.parent_bone)).encode()]
    if sp is not None:
        n = len(sp.bezier_points)
        for key, k in (("co", 3), ("handle_left", 3), ("handle_right", 3)):
            a = np.empty(n * k); sp.bezier_points.foreach_get(key, a); parts.append(a.tobytes())
    return hash(b"|".join(parts))


def progress_signature(cob):
    s = cob.nkpath
    return progress.signature(progress.fcurve(s.target, s.bone)) if s.target is not None else None


def sync(cob):
    """Rewrite the target's location keys from the curve and its Progress."""
    global _busy
    if not can_drive(cob):
        return False
    s = cob.nkpath
    _busy = True
    try:
        ensure_progress(cob)
        progress.remap(cob, s.target, s.bone)
        res = evaluate(cob)
        if res is None:
            return False
        frames, pos, D, _tan = res
        lo = int(frames[0]); hi = int(frames[-1])
        if s.written_end > s.written_start:
            lo = min(lo, s.written_start); hi = max(hi, s.written_end)
        Dm = drive_for(cob, frames)
        anim.write_location(s.target, s.bone, frames, pos, clear=(lo, hi), D=Dm)
        now = bpy.context.scene.frame_current
        anim.show_now(s.target, anim.location_fcurves(s.target, s.bone), now)
        if s.follow_curve:
            fcs, _v = anim.write_follow(cob, s.target, s.bone, frames, follow_matrices(cob, _tan, Dm), (lo, hi))
            anim.show_now(s.follow_helper if s.follow_helper is not None and not anim.follow_uses_delta(s.target, s.bone)
                          else s.target, fcs, now)
        s.written_start, s.written_end = int(frames[0]), int(frames[-1])
        # a single key has no range: keep the last real one (used if every key is deleted)
        if frames[-1] > frames[0] and (s.frame_start, s.frame_end) != (int(frames[0]), int(frames[-1])):
            s.frame_start, s.frame_end = int(frames[0]), int(frames[-1])
        _sig[cob.name] = signature(cob)
        _psig[cob.name] = progress_signature(cob)
    finally:
        _busy = False
    return True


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
    """Kept for older install scripts: remember the curve as it is now."""
    progress.store_shape(cob)


PALETTE = ((1.0, 0.55, 0.1), (0.2, 0.75, 1.0), (1.0, 0.3, 0.6), (0.45, 0.9, 0.3), (1.0, 0.85, 0.2),
           (0.65, 0.45, 1.0), (0.2, 0.95, 0.8), (1.0, 0.45, 0.4))


def assign_color(cob):
    """A new path gets the next color nobody uses yet, so several paths are easy to tell apart."""
    used = [tuple(round(x, 3) for x in c.nkpath.color) for c in path_objects() if c != cob]
    for col in PALETTE:
        if tuple(round(x, 3) for x in col) not in used:
            break
    else:
        col = PALETTE[len(used) % len(PALETTE)]
    cob.nkpath.color = col


def path_objects():
    for ob in bpy.data.objects:
        s = getattr(ob, "nkpath", None)
        if s is not None and s.is_path and ob.type == "CURVE":
            yield ob


_pval = {}


def _preview(cob, scene):
    """The Progress slider was changed without a key: show the target there (until the
    frame changes or you key it)."""
    s = cob.nkpath
    o = progress.owner(s.target, s.bone)
    fc = progress.fcurve(s.target, s.bone)
    if o is None or fc is None or progress.PROP not in o:
        return False
    val = float(o[progress.PROP])
    last = _pval.get(cob.name)
    _pval[cob.name] = val
    if last is None or abs(val - last) < 1e-6:          # not touched by you (only animation)
        return False
    if abs(val - fc.evaluate(scene.frame_current)) < 1e-4:
        return False
    pts = progress.local_points(cob)
    if pts is None:
        return True
    M = np.array(cob.matrix_world)
    pw = progress.Arc(*pts).at_pct([val]) @ M[:3, :3].T + M[:3, 3]
    loc = anim.world_to_local(s.target, s.bone, pw, drive_for(cob))[0]
    global _busy
    _busy = True
    try:
        tgt = s.target.pose.bones[s.bone] if s.bone else s.target
        if np.abs(np.array(tgt.location) - loc).max() > 1e-6:
            tgt.location = loc
    finally:
        _busy = False
    return True


def _fix_renamed_bones():
    """A bone was renamed: Blender renamed its Path Progress F-Curve too, so find the bone by it."""
    import re
    for cob in path_objects():
        s = cob.nkpath
        ob = s.target
        if not s.bone or ob is None or ob.type != "ARMATURE" or s.bone in ob.pose.bones:
            continue
        cb = anim.channelbag(ob)
        if cb is None:
            continue
        taken = {c.nkpath.bone for c in path_objects() if c.nkpath.target == ob and c != cob}
        for fc in cb.fcurves:
            mt = re.fullmatch(r'pose\.bones\["(.+)"\]\["' + re.escape(progress.PROP) + r'"\]', fc.data_path)
            if mt and mt.group(1) in ob.pose.bones and mt.group(1) not in taken:
                s.bone = mt.group(1)
                break


def _fix_duplicates():
    """Two linked paths on the same object/bone (a duplicated curve) would fight: the copy stops
    driving and gets its own color. The one that was already driving (seen by sync) stays."""
    seen = {}
    for cob in sorted(path_objects(), key=lambda c: (c.name not in _sig, c.name)):
        s = cob.nkpath
        if not s.linked or s.target is None:
            continue
        key = (s.target.name, s.bone)
        if key in seen:
            s.linked = False
            if tuple(s.color) == tuple(seen[key].nkpath.color):
                assign_color(cob)
        else:
            seen[key] = cob


@bpy.app.handlers.persistent            # keep working after opening another .blend file
def on_depsgraph_update(scene, depsgraph):
    """Live: editing the curve, its Progress curve, or moving the target by hand."""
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
    try:
        mode = bpy.context.mode
        playing = bpy.context.screen is not None and bpy.context.screen.is_animation_playing
    except AttributeError:
        mode, playing = "", False
    try:
        _fix_renamed_bones()
        _fix_duplicates()
    except Exception as e:
        print("Motion Path: check failed:", e)
    for cob in path_objects():
        s = cob.nkpath
        if not s.live or not s.linked or not can_drive(cob):
            continue
        try:
            # the Progress curve was edited (Graph Editor, a new key, ...)
            if _psig.get(cob.name) != progress_signature(cob):
                sync(cob)
                continue
            if not playing and s.target.name in changed_objects and _preview(cob, scene):
                continue
        except Exception as e:
            print("Motion Path: progress update failed:", e)
        # world-space path: the parent's animation changed → sample it again, right after
        if not playing and parent_moved(cob) and cob.name in _dcache:
            _resample_later(cob.name)
            continue
        # two-way: the object/bone was moved by hand (Object or Pose Mode)
        if (s.edit_from_target and not playing and not s.freeze_parent and mode in {"OBJECT", "POSE"}
                and s.target.name in changed_objects and cob.data.name not in changed_curves):
            try:
                if edit_from_target(cob, scene):
                    continue
            except Exception as e:          # never break the user's transform
                print("Motion Path: edit from target failed:", e)
        # the curve changed (edited, extruded, moved...). A curve that only moved with its
        # parent (playback, posing the parent) keeps its signature and is skipped
        if _sig.get(cob.name) != signature(cob):
            sync(cob)


def _make_curve_object(context, ob, bone, P, HL, HR, radii, start, end, linked, key_times, follow=False, frames=None,
                       pct=None):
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
    assign_color(cob)
    s.target = ob
    s.bone = bone
    s.frame_start, s.frame_end = int(start), int(end)
    s.key_times = ",".join(str(int(t)) for t in key_times)
    s.bake_tolerance = default_tolerance(P)
    if frames is not None:
        set_frames(cob, frames)
    if follow:
        s.space = "PARENT"
        context.view_layer.update()      # (the curve isn't linked yet: nothing is written here)
        attach_to_parent(cob, ob, bone)
    if linked:
        s.rough_action = anim.backup_action(ob)      # before anything writes keys
        s.linked = True
        fc = progress.fcurve(ob, bone, create=True)
        if pct is not None and isinstance(pct, list):
            progress.set_keys(fc, pct)
        elif pct is not None:
            progress.set_from_samples(ob, bone, np.arange(int(start), int(start) + len(pct)), pct, tol=0.1)
        else:
            progress.set_keys(fc, [(int(start), 0.0), (int(end), 100.0)])
        progress.store_shape(cob)
        sync(cob)
    return cob


def create_default(context, ob, bone, start, end, p0, follow=False):
    """Target that doesn't move: a starter curve from where it is (to shape)."""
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
    With a parent and follow_parent (Local), the curve is the motion relative to the parent
    and hangs from it; otherwise (World) it is where the target goes in the world, and it
    stays put while still driving the target."""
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
    linked = True
    world_parented = anim.has_parent(ob, bone) and not follow
    # world space with a moving parent: the movement comes mostly from the parent, so with
    # Keyframes the points still sit on your pose frames, but every frame must stay on it
    exact = control == "AUTO" or world_parented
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
    pct = None
    if linked and not exact:
        # one Progress key per pose, at its point: the timing of your poses, easy to edit
        pct = list(zip(key_times, progress.Arc(P, HL, HR).vertex_pct()))
    elif linked:
        pct = progress.Arc(P, HL, HR).project_sequence(samples)
    cob = _make_curve_object(context, ob, bone, P, HL, HR, np.ones(len(P)), start, end, linked, key_times, follow,
                             pct=pct)
    return cob, linked, len(P)


ROT_TOL = 0.002        # rotation bake tolerance (radians, or quaternion units)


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
    Dm = drive_for(cob, full)
    vals = anim.world_to_local(s.target, s.bone, pos, Dm)
    # tolerance is a distance: split it over the three channels
    vf = np.asarray(vf, float)
    corners = core.path_corners(pos, vf[np.isfinite(vf)] - f0)
    fits = core.smart_bake(vals, tol / np.sqrt(3.0), merge, forced_corners=corners)
    lo, hi = int(full[0]), int(full[-1])
    if s.written_end > s.written_start:
        lo, hi = min(lo, s.written_start), max(hi, s.written_end)
    rot = None
    if s.follow_curve:
        # the turn along the path and your own rotation become one: plain rotation keys, no helper
        tan = np.gradient(pos, axis=0)
        tan /= np.maximum(np.linalg.norm(tan, axis=1, keepdims=True), 1e-12)
        mats = follow_matrices(cob, tan, Dm)
        own = anim.own_rotation_matrices(s.target, s.bone, full)
        F = np.asarray(mats, float)[:, :3, :3]
        if not s.bone and not anim.follow_uses_delta(s.target, s.bone):
            final = np.einsum("fij,fjk->fik", own, F)    # object + Copy Rotation (Before, local): own @ turn
        else:
            final = np.einsum("fij,fjk->fik", F, own)    # delta rotation, or a bone's Copy Rotation: turn @ own
        mode = (s.target.pose.bones[s.bone] if s.bone else s.target).rotation_mode
        rvals = anim.matrices_to_values(final, mode)
        rot = (rvals, core.smart_bake(rvals, ROT_TOL, merge))
    global _busy
    _busy = True
    try:
        counts = anim.write_baked(s.target, s.bone, f0, fits, vals, (lo, hi))
        if rot is not None:
            anim.remove_follow(cob, s.target, s.bone)
            fcs = anim.rotation_fcurves(s.target, s.bone, create=True)
            anim.write_baked(s.target, s.bone, f0, rot[1], rot[0], (lo, hi), fcs=fcs)
        s.linked = False
        if rot is not None:
            s.follow_curve = False          # the turn now lives in the rotation keys
    finally:
        _busy = False
    return counts


def smooth_path(cob, strength=0.5, iterations=4, only_selected=False, round_handles=True, keep_points=False):
    """Make the path flow: points move toward their neighbours and the handles get round.
    Every point keeps passing on its frame (the Progress keys follow the points)."""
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
    # every point keeps its frame: the Progress keys follow the points (progress.remap)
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
    where you put it. Before the first / after the last point the path grows. The Progress
    curve gets a key on this frame at the point's %, the other keys keep their places."""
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
    fc = progress.fcurve(ob, bone)
    res = evaluate(cob)
    if fc is None or res is None:
        return False
    progress.remap(cob, ob, bone)          # the keys match the curve as it is now
    q = loc
    if not bone:
        q = loc + np.array(ob.delta_location)
    world = drive_for(cob)
    pw = world[:3, :3] @ q + world[:3, 3]
    Minv = np.linalg.inv(np.array(cob.matrix_world))
    pl = Minv[:3, :3] @ pw + Minv[:3, 3]
    frames, _pos, D, _t = res
    ones = lambda m: np.ones(m)
    zeros = lambda m: np.zeros(m)
    global _busy
    _busy = True
    try:
        hit = np.nonzero(np.abs(np.nan_to_num(np.asarray(D), nan=-1e9) - f) < 0.5)[0]
        if len(hit):
            k = int(hit[0])
        elif f > frames[-1] or f < frames[0]:
            end = f > frames[-1]
            k = n - 1 if end else 0
            dirv = (pl - P[k]) / 3.0
            hl, hr = (pl - dirv, pl + dirv) if end else (pl + dirv, pl - dirv)
            if end:
                P = np.vstack([P, pl]); HL = np.vstack([HL, hl]); HR = np.vstack([HR, hr])
                k = n
            else:
                P = np.vstack([pl, P]); HL = np.vstack([hl, HL]); HR = np.vstack([hr, HR])
                k = 0
            _rebuild_spline(cob, P, HL, HR, ones(n + 1), zeros(n + 1))
            progress.remap(cob, ob, bone, extend=False)  # the old part kept its shape: keys stay
            progress.set_key(fc, f, 100.0 if end else 0.0)
            P = None
        else:
            # split the stretch exactly where the object is at frame f (de Casteljau)
            pct_f = float(progress.values(fc, [f])[0])
            A = progress.Arc(P, HL, HR)
            ql = A.at_pct([pct_f])[0]
            v = float(A.to_v([pct_f])[0])
            k = int(min(max(np.floor(v), 0), n - 2))
            ts = np.linspace(0.0, 1.0, 241)
            b0 = (1 - ts) ** 3; b1 = 3 * (1 - ts) ** 2 * ts; b2 = 3 * (1 - ts) * ts ** 2; b3 = ts ** 3
            curve = b0[:, None] * P[k] + b1[:, None] * HR[k] + b2[:, None] * HL[k + 1] + b3[:, None] * P[k + 1]
            t = float(ts[int(np.argmin(np.linalg.norm(curve - ql, axis=1)))])
            t = min(max(t, 0.02), 0.98)
            lerp = lambda a, b: a + (b - a) * t
            ab, bc, cd = lerp(P[k], HR[k]), lerp(HR[k], HL[k + 1]), lerp(HL[k + 1], P[k + 1])
            abc, bcd = lerp(ab, bc), lerp(bc, cd)
            m = lerp(abc, bcd)
            HR[k] = ab; HL[k + 1] = cd
            P = np.insert(P, k + 1, m, axis=0)
            HL = np.insert(HL, k + 1, abc, axis=0)
            HR = np.insert(HR, k + 1, bcd, axis=0)
            _rebuild_spline(cob, P, HL, HR, ones(n + 1), zeros(n + 1))
            progress.remap(cob, ob, bone)              # same shape, one more point: keys stay
            k = k + 1
        if P is not None:
            # move point k to where you put the target (its handles go along)
            dv = pl - P[k]
            P[k] += dv; HL[k] += dv; HR[k] += dv
            sp = cob.data.splines[0]
            sp.bezier_points.foreach_set("co", P.ravel())
            sp.bezier_points.foreach_set("handle_left", HL.ravel())
            sp.bezier_points.foreach_set("handle_right", HR.ravel())
            cob.data.update_tag()
            progress.remap(cob, ob, bone)              # the keys keep their places between points
            A = progress.Arc(P, HL, HR)
            progress.set_key(fc, f, A.vertex_pct()[k])
    finally:
        _busy = False
    sync(cob)
    return True


# ------------------------------------------------------------------ the path shows up only with its target
def _target_selected(cob, context):
    s = cob.nkpath
    ob = s.target
    if ob is None:
        return False
    try:
        if s.bone:
            # a bone's path: only in Pose Mode, with that bone selected
            return context.mode == "POSE" and context.active_object == ob and anim.bone_selected(ob, s.bone)
        return ob.select_get()
    except (ReferenceError, RuntimeError, AttributeError):
        return False


def update_visibility():
    """Timer: each motion path is shown only while its object/bone (or the path itself) is
    selected, so the viewport stays clean. Returns the next interval."""
    try:
        context = bpy.context
        vl = context.view_layer
        active = context.active_object
    except AttributeError:
        return 0.3
    if vl is None:
        return 0.3
    for cob in path_objects():
        s = cob.nkpath
        if not s.only_with_target or cob.name not in vl.objects:
            continue
        try:
            show = s.pinned or cob == active or cob.select_get() or _target_selected(cob, context)
            if cob.hide_get() == show:
                cob.hide_set(not show)
        except (RuntimeError, ReferenceError):
            pass
    return 0.3
