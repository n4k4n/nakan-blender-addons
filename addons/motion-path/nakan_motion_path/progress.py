"""Progress: how far along its path the target is, 0–100 %, like Trim Paths in After Effects.

It is an animatable property on the object (or pose bone). Its F-Curve in the Graph Editor
is the whole timing: the keys, handles and easing there decide where the target is on every
frame. When the path changes shape or gets more or fewer points, the keys are adjusted so
the target keeps passing the same places on the same frames (only the % values change)."""
import bpy
import numpy as np

from . import core, anim

PROP = "Path Progress"
SHAPE_KEY = "nkpath_shape"      # the curve as it was at the last sync (to adjust the keys)


# ------------------------------------------------------------------ the property and its F-Curve
def owner(ob, bone):
    if ob is None:
        return None
    if bone:
        return ob.pose.bones.get(bone) if ob.type == "ARMATURE" else None
    return ob


def data_path(bone):
    return f'pose.bones["{bone}"]["{PROP}"]' if bone else f'["{PROP}"]'


def ensure_prop(ob, bone):
    o = owner(ob, bone)
    if o is None:
        return None
    if PROP not in o:
        o[PROP] = 0.0
    try:
        o.id_properties_ui(PROP).update(
            min=0.0, max=100.0, soft_min=0.0, soft_max=100.0, precision=2,
            description="How far along its motion path: 0 = first point, 100 = last point. "
                        "Animate it in the Graph Editor to set the timing")
    except Exception:
        pass
    return o


def fcurve(ob, bone, create=False):
    if ob is None:
        return None
    cb = anim.channelbag(ob, create)
    if cb is None:
        return None
    dp = data_path(bone)
    fc = cb.fcurves.find(dp, index=0)
    if fc is None and create:
        ensure_prop(ob, bone)
        fc = cb.fcurves.new(dp, index=0, group_name=bone or "Object Transforms")
        # assigning the action again makes Blender evaluate the new property from now on
        ad = ob.animation_data
        act, slot = ad.action, ad.action_slot
        ad.action = act
        if slot is not None and ad.action_slot != slot:
            ad.action_slot = slot
    return fc


def key_range(fc):
    kp = fc.keyframe_points if fc is not None else None
    if not kp:
        return None
    co = np.empty(len(kp) * 2); kp.foreach_get("co", co)
    x = co[0::2]
    return float(x.min()), float(x.max())


def signature(fc):
    if fc is None:
        return None
    kp = fc.keyframe_points
    n = len(kp)
    parts = []
    for key in ("co", "handle_left", "handle_right"):
        a = np.empty(n * 2); kp.foreach_get(key, a); parts.append(a.tobytes())
    for key in ("interpolation", "easing"):
        a = np.empty(n, np.int32); kp.foreach_get(key, a); parts.append(a.tobytes())
    parts.append(str((fc.extrapolation, fc.mute, len(fc.modifiers))).encode())
    return hash(b"|".join(parts))


def values(fc, frames):
    v = np.array([fc.evaluate(float(f)) for f in frames], float)
    return np.clip(v, 0.0, 100.0)


def set_keys(fc, keys, interpolation="BEZIER"):
    """Replace every key with these (frame, value) pairs, auto-clamped handles."""
    kp = fc.keyframe_points
    kp.clear()
    kp.add(len(keys))
    for p, (f, v) in zip(kp, keys):
        p.co = (f, v)
        p.interpolation = interpolation
        p.handle_left_type = p.handle_right_type = "AUTO_CLAMPED"
    fc.update()


def set_from_samples(ob, bone, frames, pct, tol=0.05):
    """Progress keys from one value per frame: the fewest Bezier keys within `tol` %."""
    frames = np.asarray(frames, float)
    pct = np.clip(np.asarray(pct, float), 0.0, 100.0)
    fc = fcurve(ob, bone, create=True)
    kp = fc.keyframe_points
    kp.clear()
    if len(frames) < 2:
        kp.insert(frames[0] if len(frames) else 1.0, pct[0] if len(pct) else 0.0)
        fc.update()
        return fc
    keys, sl, sr = core.smart_bake(pct[:, None], tol, 0)[0]
    f0 = frames[0]
    kp.add(len(keys))
    for j, k in enumerate(keys):
        gp = (keys[j] - keys[j - 1]) if j > 0 else (keys[1] - keys[0])
        gn = (keys[j + 1] - keys[j]) if j < len(keys) - 1 else gp
        p = kp[j]
        f = f0 + k
        p.interpolation = "BEZIER"
        p.handle_left_type = p.handle_right_type = "FREE"
        p.co = (f, pct[k])
        p.handle_left = (f - gp / 3.0, pct[k] - sl[j] * gp / 3.0)
        p.handle_right = (f + gn / 3.0, pct[k] + sr[j] * gn / 3.0)
        t = "FREE" if abs(sl[j] - sr[j]) > 1e-9 else "ALIGNED"
        p.handle_left_type = p.handle_right_type = t
    fc.update()
    return fc


# ------------------------------------------------------------------ arc length along the curve
class Arc:
    """The curve measured by length: % ↔ position, and "vertex coordinate" v = k + u (point k,
    plus u of the way to the next point, by length)."""

    def __init__(self, P, HL, HR, n=48):
        P = np.asarray(P, float)
        self.K = len(P)
        self.pos, seg, _frac, self.s = core.dense(P, HL, HR, n)
        self.total = max(float(self.s[-1]), 1e-12)
        self.S = np.r_[0.0, [self.s[np.nonzero(seg == k - 1)[0][-1]] for k in range(1, self.K)]]

    def vertex_pct(self):
        return 100.0 * self.S / self.total

    def at_pct(self, pct):
        arc = np.clip(np.asarray(pct, float), 0.0, 100.0) / 100.0 * self.total
        return np.stack([np.interp(arc, self.s, self.pos[:, i]) for i in range(3)], axis=-1)

    def to_v(self, pct):
        arc = np.clip(np.asarray(pct, float), 0.0, 100.0) / 100.0 * self.total
        k = np.clip(np.searchsorted(self.S, arc, side="right") - 1, 0, self.K - 2)
        L = np.maximum(self.S[k + 1] - self.S[k], 1e-12)
        return k + np.clip((arc - self.S[k]) / L, 0.0, 1.0)

    def from_v(self, v):
        v = np.clip(np.asarray(v, float), 0.0, self.K - 1)
        k = np.clip(np.floor(v).astype(int), 0, self.K - 2)
        arc = self.S[k] + (v - k) * (self.S[k + 1] - self.S[k])
        return 100.0 * arc / self.total

    def project(self, Q, hint_pct=None):
        """% of the nearest place on the curve to each point (the hint breaks ties on loops)."""
        Q = np.atleast_2d(np.asarray(Q, float))
        d = np.linalg.norm(Q[:, None, :] - self.pos[None, :, :], axis=2)
        j = np.argmin(d, axis=1)
        if hint_pct is not None:
            # several places about as near (a loop crossing itself): the one nearest the hint
            hint = np.atleast_1d(np.asarray(hint_pct, float)) / 100.0 * self.total
            near = d <= d[np.arange(len(Q)), j][:, None] + 1e-3 * self.total
            cost = np.where(near, np.abs(self.s[None, :] - hint[:, None]), np.inf)
            j = np.argmin(cost, axis=1)
        # refine between the two dense samples around the nearest one
        out = np.empty(len(Q))
        for i, (q, k) in enumerate(zip(Q, j)):
            best = (np.inf, self.s[k])
            for a in (k - 1, k):
                if a < 0 or a + 1 >= len(self.pos):
                    continue
                seg = self.pos[a + 1] - self.pos[a]
                L2 = float(seg @ seg)
                t = 0.0 if L2 < 1e-24 else float(np.clip((q - self.pos[a]) @ seg / L2, 0.0, 1.0))
                dd = float(np.linalg.norm(self.pos[a] + t * seg - q))
                if dd < best[0]:
                    best = (dd, self.s[a] + t * (self.s[a + 1] - self.s[a]))
            out[i] = best[1]
        return 100.0 * out / self.total

    def project_sequence(self, Q):
        """% for points visited in order (a movement): never jumps back along the curve."""
        Q = np.atleast_2d(np.asarray(Q, float))
        out = np.empty(len(Q))
        prev = 0.0
        back = 0.02 * self.total
        for i, q in enumerate(Q):
            d = np.linalg.norm(self.pos - q, axis=1)
            d = np.where(self.s < prev - back, np.inf, d)
            j = int(np.argmin(d))
            prev = max(prev, self.s[j]) if self.s[j] >= prev - back else prev
            out[i] = 100.0 * self.s[j] / self.total
        return np.maximum.accumulate(out)


# ------------------------------------------------------------------ keeping the places when the curve changes
def local_points(cob):
    sp = next((x for x in cob.data.splines if x.type == "BEZIER"), None)
    if sp is None or len(sp.bezier_points) < 2:
        return None
    bp = sp.bezier_points
    n = len(bp)
    out = []
    for key in ("co", "handle_left", "handle_right"):
        a = np.empty(n * 3); bp.foreach_get(key, a); out.append(a.reshape(-1, 3))
    return out


def stored_shape(cob):
    v = cob.get(SHAPE_KEY)
    if v is None:
        return None
    a = np.array(list(v), float)
    if len(a) % 9:
        return None
    a = a.reshape(3, -1, 3)
    return a[0], a[1], a[2]


def store_shape(cob, pts=None):
    pts = pts if pts is not None else local_points(cob)
    if pts is None:
        return
    cob[SHAPE_KEY] = [float(x) for x in np.concatenate([p.ravel() for p in pts])]


def match_points(oldP, newP, tol=1e-5):
    """Old index → new index for points that did not move (in order); -1 = gone."""
    out = np.full(len(oldP), -1)
    j = 0
    for i, p in enumerate(oldP):
        k = j
        while k < len(newP) and np.linalg.norm(newP[k] - p) > tol:
            k += 1
        if k < len(newP):
            out[i] = k
            j = k + 1
    return out


def remap(cob, ob, bone):
    """The curve changed since the last sync: adjust the Progress keys so the target keeps
    passing the same places on the same frames. Same number of points: each key keeps its
    place between the same two points (by length). Points added or deleted: each key goes
    to the nearest place on the new curve. Marks follow their points."""
    old = stored_shape(cob)
    new = local_points(cob)
    if new is None:
        return False
    if old is None:
        store_shape(cob, new)
        return False
    if len(old[0]) == len(new[0]) and all(np.allclose(a, b, atol=1e-7) for a, b in zip(old, new)):
        return False
    A, B = Arc(*old), Arc(*new)
    same = len(old[0]) == len(new[0])
    if same:
        f = lambda p: B.from_v(A.to_v(p))
    else:
        f = lambda p: B.project(A.at_pct(p), p)
    fc = fcurve(ob, bone)
    if fc is not None and len(fc.keyframe_points):
        kp = fc.keyframe_points
        n = len(kp)
        co = np.empty(n * 2); kp.foreach_get("co", co); co = co.reshape(-1, 2)
        hl = np.empty(n * 2); kp.foreach_get("handle_left", hl); hl = hl.reshape(-1, 2)
        hr = np.empty(n * 2); kp.foreach_get("handle_right", hr); hr = hr.reshape(-1, 2)
        y = co[:, 1]
        ny = f(y)
        e = 0.05
        slope = (f(np.clip(y + e, 0, 100)) - f(np.clip(y - e, 0, 100))) / np.maximum(
            np.clip(y + e, 0, 100) - np.clip(y - e, 0, 100), 1e-9)
        slope = np.clip(slope, 0.0, 20.0)
        hl[:, 1] = ny + (hl[:, 1] - y) * slope
        hr[:, 1] = ny + (hr[:, 1] - y) * slope
        co[:, 1] = ny
        lt = np.empty(n, np.int32); kp.foreach_get("handle_left_type", lt)
        rt = np.empty(n, np.int32); kp.foreach_get("handle_right_type", rt)
        free = kp[0].bl_rna.properties["handle_left_type"].enum_items["FREE"].value
        kp.foreach_set("handle_left_type", np.full(n, free, np.int32))
        kp.foreach_set("handle_right_type", np.full(n, free, np.int32))
        kp.foreach_set("co", co.ravel())
        kp.foreach_set("handle_left", hl.ravel())
        kp.foreach_set("handle_right", hr.ravel())
        kp.foreach_set("handle_left_type", lt)
        kp.foreach_set("handle_right_type", rt)
        fc.update()
    if not same:
        m = match_points(old[0], new[0])
        marks = cob.nkpath.marks
        for i in range(len(marks) - 1, -1, -1):
            k = marks[i].vertex
            nk = int(m[k]) if 0 <= k < len(m) else -1
            if nk < 0:
                remove_mark(cob, i)
            else:
                marks[i].vertex = nk
    store_shape(cob, new)
    return True


def set_key(fc, frame, value):
    """Key at this frame (replacing one already there)."""
    fc.keyframe_points.insert(float(frame), float(np.clip(value, 0.0, 100.0)))
    fc.update()


def stretch(fc, old_range, new_range):
    """Move the keys so old_range becomes new_range (the timing keeps its shape)."""
    (a0, a1), (b0, b1) = old_range, new_range
    if a1 <= a0 or b1 <= b0:
        return
    sc = (b1 - b0) / (a1 - a0)
    kp = fc.keyframe_points
    n = len(kp)
    for key in ("co", "handle_left", "handle_right"):
        a = np.empty(n * 2); kp.foreach_get(key, a); a = a.reshape(-1, 2)
        a[:, 0] = b0 + (a[:, 0] - a0) * sc
        kp.foreach_set(key, a.ravel())
    fc.update()


# ------------------------------------------------------------------ marks
def mark_frames(cob, D):
    """Frame where the target passes each mark's point (nan if it never gets there)."""
    out = []
    for m in cob.nkpath.marks:
        out.append(float(D[m.vertex]) if 0 <= m.vertex < len(D) else float("nan"))
    return out


def remove_mark(cob, i):
    marks = cob.nkpath.marks
    m = marks[i]
    sc = bpy.context.scene
    tm = sc.timeline_markers.get(m.marker) if m.marker else None
    if tm is not None:
        sc.timeline_markers.remove(tm)
    marks.remove(i)


def update_markers(cob, D):
    """Scene markers (Timeline, Dope Sheet, Graph Editor) on the frame of each mark."""
    try:
        sc = bpy.context.scene
    except AttributeError:
        return
    for m, f in zip(cob.nkpath.marks, mark_frames(cob, D)):
        if not np.isfinite(f):
            continue
        tm = sc.timeline_markers.get(m.marker) if m.marker else None
        if tm is None:
            tm = sc.timeline_markers.new(m.name or "Mark", frame=int(round(f)))
            m.marker = tm.name
        else:
            if tm.name != (m.name or "Mark"):
                tm.name = m.name or "Mark"
                m.marker = tm.name
            if tm.frame != int(round(f)):
                tm.frame = int(round(f))
