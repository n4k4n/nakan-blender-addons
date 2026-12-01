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
        paint(fc)
        # assigning the action again makes Blender evaluate the new property from now on
        ad = ob.animation_data
        act, slot = ad.action, ad.action_slot
        ad.action = act
        if slot is not None and ad.action_slot != slot:
            ad.action_slot = slot
    return fc


COLOR = (0x31 / 255, 0x0D / 255, 0x6E / 255)     # #310D6E


def paint(fc):
    """Path Progress gets its own color in the Graph Editor (unless you picked one)."""
    if fc is not None and fc.color_mode != "CUSTOM":
        fc.color_mode = "CUSTOM"
        fc.color = COLOR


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
    # points that were moved (not added or deleted): between two points that stayed, as many
    # old as new points left over → they are the same points, in order
    anchors = [(-1, -1)] + [(i, int(out[i])) for i in range(len(oldP)) if out[i] >= 0] + [(len(oldP), len(newP))]
    for (a, b), (c, d) in zip(anchors[:-1], anchors[1:]):
        if c - a == d - b and c - a > 1:
            for t in range(1, c - a):
                out[a + t] = b + t
    return out


def remap(cob, ob, bone, extend=True):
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
        f = _anchor_map(A, B, match_points(old[0], new[0]))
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
        if extend and fc is not None and len(fc.keyframe_points) >= 1:
            _extend_ends(fc, A, B, m)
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


def _extend_ends(fc, A, B, m):
    """Points added past the end (extrude): the animation gets longer, reaching the new end
    at the average speed it had; the same before the start."""
    kp = fc.keyframe_points
    n = len(kp)
    co = np.empty(n * 2); kp.foreach_get("co", co); co = co.reshape(-1, 2)
    x0, x1 = float(co[:, 0].min()), float(co[:, 0].max())
    speed = A.total / max(x1 - x0, 1.0)              # path length per frame, on average
    last, first = int(m[-1]), int(m[0])
    auto = kp[0].bl_rna.properties["handle_left_type"].enum_items["AUTO_CLAMPED"].value
    if 0 <= last < B.K - 1:
        extra = max((B.total - B.S[last]) / max(speed, 1e-9), 1.0)
        i = int(np.argmax(co[:, 0]))
        kp[i].handle_left_type = kp[i].handle_right_type = "AUTO_CLAMPED"
        p = kp.insert(round(x1 + extra), 100.0)
        p.interpolation = "BEZIER"
    if first > 0:
        extra = max(B.S[first] / max(speed, 1e-9), 1.0)
        i = int(np.argmin(co[:, 0]))
        kp[i].handle_left_type = kp[i].handle_right_type = "AUTO_CLAMPED"
        p = kp.insert(round(x0 - extra), 0.0)
        p.interpolation = "BEZIER"
    fc.update()


def _anchor_map(A, B, m):
    """% on the old curve → % on the new one when points were added, deleted or moved at
    the same time. The points that stayed put are anchors; in between, the place goes by
    length. Never reverses the order, so Progress never starts going back."""
    pairs = [(i, int(j)) for i, j in enumerate(m) if j >= 0]
    if not pairs:
        return lambda p: np.clip(np.asarray(p, float), 0.0, 100.0)
    X = [A.S[i] for i, _ in pairs]
    Y = [B.S[j] for _, j in pairs]
    if pairs[0][0] > 0:
        X.insert(0, 0.0); Y.insert(0, 0.0)
    if pairs[-1][0] < A.K - 1:
        X.append(A.total); Y.append(B.total)
    X = np.asarray(X); Y = np.maximum.accumulate(np.asarray(Y))
    keep = np.r_[True, np.diff(X) > 1e-12]
    X, Y = X[keep], Y[keep]

    def f(p):
        a = np.clip(np.asarray(p, float), 0.0, 100.0) / 100.0 * A.total
        return 100.0 * np.interp(a, X, Y) / B.total
    return f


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


# ------------------------------------------------------------------ smoothing the timing
def smooth_slopes(x, y, fixed, keep_ends=True):
    """Slopes (value per frame) at each key for the smoothest timing through the keys: a
    cubic spline with continuous acceleration, kept from overshooting (Progress never goes
    back between two keys that go forward). `fixed` = keys whose slope stays."""
    x = np.asarray(x, float); y = np.asarray(y, float)
    n = len(x)
    h = np.maximum(np.diff(x), 1e-9)
    d = np.diff(y) / h
    A = np.zeros((n, n)); b = np.zeros(n)
    for i in range(n):
        if fixed[i] or (keep_ends and i in (0, n - 1)):
            A[i, i] = 1.0; b[i] = np.nan          # filled by the caller's current slope
            continue
        if i == 0:
            A[i, 0], A[i, 1], b[i] = 2.0, 1.0, 3.0 * d[0]
        elif i == n - 1:
            A[i, n - 2], A[i, n - 1], b[i] = 1.0, 2.0, 3.0 * d[-1]
        else:
            A[i, i - 1] = 1.0 / h[i - 1]
            A[i, i] = 2.0 * (1.0 / h[i - 1] + 1.0 / h[i])
            A[i, i + 1] = 1.0 / h[i]
            b[i] = 3.0 * (d[i - 1] / h[i - 1] + d[i] / h[i])
    return A, b, d, h


def smooth_fcurve(fc, strength=1.0, only_selected=True, keep_ends=True):
    """Smooth the handles of the Progress keys: the keys stay on their frames and values,
    only the handles change so the speed flows from key to key. Returns how many keys."""
    kp = fc.keyframe_points
    n = len(kp)
    if n < 2:
        return 0
    co = np.empty(n * 2); kp.foreach_get("co", co); co = co.reshape(-1, 2)
    hl = np.empty(n * 2); kp.foreach_get("handle_left", hl); hl = hl.reshape(-1, 2)
    hr = np.empty(n * 2); kp.foreach_get("handle_right", hr); hr = hr.reshape(-1, 2)
    sel = np.zeros(n, bool); kp.foreach_get("select_control_point", sel)
    x, y = co[:, 0], co[:, 1]
    # current slope at each key (average of both handles)
    def slope(hx, hy):
        dx = hx - x
        return np.where(np.abs(dx) > 1e-9, (hy - y) / np.where(np.abs(dx) > 1e-9, dx, 1.0), 0.0)
    cur = 0.5 * (slope(hl[:, 0], hl[:, 1]) + slope(hr[:, 0], hr[:, 1]))
    it = np.empty(n, np.int32); kp.foreach_get("interpolation", it)
    movable = sel.copy() if (only_selected and sel.any()) else np.ones(n, bool)
    if not movable.any():
        return 0
    A, b, d, h = smooth_slopes(x, y, ~movable, keep_ends)
    known = np.isnan(b)
    b[known] = cur[known]
    m = np.linalg.solve(A, b)
    # no overshoot: flat where the timing holds or turns, limited elsewhere (Fritsch–Carlson)
    for i in range(n):
        if known[i]:
            continue
        nb = [d[j] for j in (i - 1, i) if 0 <= j < n - 1]
        if any(abs(v) < 1e-9 for v in nb) or (len(nb) == 2 and nb[0] * nb[1] < 0):
            m[i] = 0.0
        elif nb and np.sign(m[i]) != np.sign(nb[0]):
            m[i] = 0.0
    for k in range(n - 1):
        if abs(d[k]) < 1e-9:
            continue
        a, bb = m[k] / d[k], m[k + 1] / d[k]
        r = a * a + bb * bb
        if r > 9.0:
            t = 3.0 / np.sqrt(r)
            if not known[k]:
                m[k] = t * a * d[k]
            if not known[k + 1]:
                m[k + 1] = t * bb * d[k]
    s = min(max(strength, 0.0), 1.0)
    m = np.where(known, cur, (1 - s) * cur + s * m)
    hp = np.r_[h[0], h]; hn = np.r_[h, h[-1]]           # gap before / after each key
    for i in np.nonzero(movable)[0]:
        p = kp[i]
        p.handle_left_type = p.handle_right_type = "FREE"
        p.handle_left = (x[i] - hp[i] / 3.0, y[i] - m[i] * hp[i] / 3.0)
        p.handle_right = (x[i] + hn[i] / 3.0, y[i] + m[i] * hn[i] / 3.0)
        p.handle_left_type = p.handle_right_type = "ALIGNED"
        if i < n - 1:
            p.interpolation = "BEZIER"
    fc.update()
    return int(movable.sum())
