# SPDX-License-Identifier: GPL-3.0-or-later
"""Keyframe tools: interpolation, Easy Ease, clone / mirror / reverse, cascade offset,
align, delete static keys, ease & value copy, time offset."""

import random

import bpy
from bpy.props import BoolProperty, EnumProperty, FloatProperty, IntProperty, StringProperty

from . import core

_clip = {"ease": None, "values": None}
_order = []  # selection order of objects / bones ("Object" or "Object:Bone")


# ---------------------------------------------------------------- key helpers
def _snap(kp):
    return {"co": tuple(kp.co), "hl": tuple(kp.handle_left), "hr": tuple(kp.handle_right),
            "hlt": kp.handle_left_type, "hrt": kp.handle_right_type, "ip": kp.interpolation,
            "ty": kp.type, "ea": kp.easing, "back": kp.back, "amp": kp.amplitude, "per": kp.period}


def _apply(kp, d, select=True):
    kp.co = d["co"]
    kp.interpolation = d["ip"]
    kp.easing = d["ea"]
    kp.back, kp.amplitude, kp.period = d["back"], d["amp"], d["per"]
    kp.handle_left_type = "FREE"
    kp.handle_right_type = "FREE"
    kp.handle_left = d["hl"]
    kp.handle_right = d["hr"]
    kp.handle_left_type = d["hlt"]
    kp.handle_right_type = d["hrt"]
    kp.select_control_point = select
    kp.select_left_handle = kp.select_right_handle = False


def _put_all(fc, datas, select=True):
    """Insert every key first, then set handles and easing: inserting a key makes
    Blender adjust the handles of its neighbors, which would bend keys already pasted."""
    kps = fc.keyframe_points
    for d in datas:
        try:
            kps.insert(d["co"][0], d["co"][1], options={"FAST"}, keyframe_type=d["ty"])
        except TypeError:
            kps.insert(d["co"][0], d["co"][1], options={"FAST"})
    fc.update()
    xs = [kp.co[0] for kp in kps]
    for d in datas:
        x = d["co"][0]
        best = min(range(len(xs)), key=lambda i: abs(xs[i] - x))
        _apply(kps[best], d, select)
    return len(datas)


def _move(kp, dx=0.0, dy=0.0):
    x, y = kp.co
    hl, hr = kp.handle_left, kp.handle_right
    kp.co = (x + dx, y + dy)
    kp.handle_left = (hl[0] + dx, hl[1] + dy)
    kp.handle_right = (hr[0] + dx, hr[1] + dy)


def _deselect(fc):
    n = len(fc.keyframe_points)
    if n:
        fc.keyframe_points.foreach_set("select_control_point", [False] * n)
        fc.keyframe_points.foreach_set("select_left_handle", [False] * n)
        fc.keyframe_points.foreach_set("select_right_handle", [False] * n)


def _span(chans):
    t0, t1 = float("inf"), float("-inf")
    for ch in chans:
        kps = ch.fc.keyframe_points
        for i in ch.sel:
            x = kps[int(i)].co[0]
            t0, t1 = min(t0, x), max(t1, x)
    return t0, t1


def _done(op, n, what):
    if n:
        op.report({"INFO"}, "%d %s" % (n, what))
    else:
        op.report({"WARNING"}, "Nothing to do: select keyframes first")
    core.tag_redraw()
    return {"FINISHED"} if n else {"CANCELLED"}


class _KeyOp:
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.scene is not None


# ---------------------------------------------------------------- interpolation
class NMT_OT_interpolation(_KeyOp, bpy.types.Operator):
    """Auto Bezier, Linear or Hold on the selected keyframes"""
    bl_idname = "nakan_motion.interpolation"
    bl_label = "Interpolation"
    mode: EnumProperty(items=[("AUTO", "Auto Bezier", "Smooth auto-clamped handles"),
                              ("LINEAR", "Linear", "Straight lines"),
                              ("HOLD", "Hold", "Constant: jumps at the next key")])

    @classmethod
    def description(cls, context, props):
        return {"AUTO": "Auto Bezier: smooth automatic handles", "LINEAR": "Linear: constant speed",
                "HOLD": "Hold: keeps the value until the next key"}[props.mode]

    def execute(self, context):
        n = 0
        for ch in core.channels(context):
            kps = ch.fc.keyframe_points
            for i in ch.sel:
                kp = kps[int(i)]
                if self.mode == "AUTO":
                    kp.interpolation = "BEZIER"
                    kp.handle_left_type = kp.handle_right_type = "AUTO_CLAMPED"
                elif self.mode == "LINEAR":
                    kp.interpolation = "LINEAR"
                else:
                    kp.interpolation = "CONSTANT"
                n += 1
            ch.fc.update()
        return _done(self, n, "keys set to %s" % self.mode.title())


# ---------------------------------------------------------------- Easy Ease (F9)
def _flat_side(fc, i, side, infl):
    kps = fc.keyframe_points
    kp = kps[i]
    x, y = kp.co
    if side == "in":
        if i > 0:
            dx = (x - kps[i - 1].co[0]) * infl
            kps[i - 1].interpolation = "BEZIER"
        else:
            dx = max(x - kp.handle_left[0], 1.0)
        kp.handle_left_type = "FREE"
        kp.handle_left = (x - dx, y)
    else:
        if i + 1 < len(kps):
            dx = (kps[i + 1].co[0] - x) * infl
        else:
            dx = max(kp.handle_right[0] - x, 1.0)
        kp.interpolation = "BEZIER"
        kp.handle_right_type = "FREE"
        kp.handle_right = (x + dx, y)


class NMT_OT_easy_ease(_KeyOp, bpy.types.Operator):
    """Easy Ease (After Effects F9): flat handles, speed 0, 33% influence"""
    bl_idname = "nakan_motion.easy_ease"
    bl_label = "Easy Ease"
    side: EnumProperty(items=[("BOTH", "Easy Ease", "In and out (F9)"),
                              ("IN", "Ease In", "Only the incoming side (Shift F9)"),
                              ("OUT", "Ease Out", "Only the outgoing side (Ctrl Shift F9)")], default="BOTH")
    influence: FloatProperty(name="Influence", default=33.333, min=0.1, max=100.0, subtype="PERCENTAGE")

    @classmethod
    def description(cls, context, props):
        return {"BOTH": "Easy Ease (F9): eases in and out, speed 0 at the keys, 33% influence",
                "IN": "Easy Ease In (Shift F9): eases only the arrival at the keys",
                "OUT": "Easy Ease Out (Ctrl Shift F9): eases only the departure from the keys"}[props.side]

    def execute(self, context):
        n = 0
        inf = self.influence / 100.0
        for ch in core.channels(context):
            for i in ch.sel:
                i = int(i)
                if self.side in {"BOTH", "IN"}:
                    _flat_side(ch.fc, i, "in", inf)
                if self.side in {"BOTH", "OUT"}:
                    _flat_side(ch.fc, i, "out", inf)
                n += 1
            ch.fc.update()
        return _done(self, n, "keys eased")


# ---------------------------------------------------------------- clone / mirror / reverse
def _mirror_data(datas, m):
    """Key data mirrored in time around m (x -> m - x), handles and easing swapped.
    datas are in time order; the interpolation moves to the key that now starts the segment."""
    swap = {"EASE_IN": "EASE_OUT", "EASE_OUT": "EASE_IN"}
    out = []
    for j, d in enumerate(datas):
        e = dict(d)
        e["co"] = (m - d["co"][0], d["co"][1])
        e["hl"] = (m - d["hr"][0], d["hr"][1])
        e["hr"] = (m - d["hl"][0], d["hl"][1])
        e["hlt"], e["hrt"] = d["hrt"], d["hlt"]
        src = datas[j - 1] if j > 0 else d
        e["ip"] = src["ip"]
        e["ea"] = swap.get(src["ea"], src["ea"])
        out.append(e)
    return out


class NMT_OT_clone(_KeyOp, bpy.types.Operator):
    """Clone the selected keys to the playhead, keeping their spacing"""
    bl_idname = "nakan_motion.clone"
    bl_label = "Clone Keys"
    mirror: BoolProperty(name="Mirror", default=False)

    @classmethod
    def description(cls, context, props):
        return ("Clone & Mirror: pastes the selected keys time-reversed from the playhead (there and back)"
                if props.mirror else "Clone: pastes a copy of the selected keys at the playhead, keeping the spacing")

    def execute(self, context):
        chans = core.channels(context)
        if not chans:
            return _done(self, 0, "")
        s0, s1 = _span(chans)
        now = context.scene.frame_current + context.scene.frame_subframe
        n = 0
        for ch in chans:
            kps = ch.fc.keyframe_points
            datas = [_snap(kps[int(i)]) for i in ch.sel]
            if self.mirror:
                new = _mirror_data(datas, now + s1)
            else:
                d0 = now - s0
                new = []
                for d in datas:
                    e = dict(d)
                    e["co"] = (d["co"][0] + d0, d["co"][1])
                    e["hl"] = (d["hl"][0] + d0, d["hl"][1])
                    e["hr"] = (d["hr"][0] + d0, d["hr"][1])
                    new.append(e)
            _deselect(ch.fc)
            n += _put_all(ch.fc, new)
            ch.fc.update()
        return _done(self, n, "keys mirrored at the playhead" if self.mirror else "keys cloned at the playhead")


class NMT_OT_reverse(_KeyOp, bpy.types.Operator):
    """Time-reverse the selected keys inside their span"""
    bl_idname = "nakan_motion.reverse"
    bl_label = "Time-Reverse Keys"

    def execute(self, context):
        chans = core.channels(context)
        if not chans:
            return _done(self, 0, "")
        s0, s1 = _span(chans)
        n = 0
        for ch in chans:
            kps = ch.fc.keyframe_points
            datas = [_snap(kps[int(i)]) for i in ch.sel]
            for i in sorted((int(i) for i in ch.sel), reverse=True):
                kps.remove(kps[i], fast=True)
            n += _put_all(ch.fc, _mirror_data(datas, s0 + s1))
            ch.fc.update()
        return _done(self, n, "keys time-reversed")


# ---------------------------------------------------------------- groups (objects / bones)
def _groups(chans):
    g = {}
    for ch in chans:
        g.setdefault(ch.group_key, []).append(ch)
    return g


def _group_first(chs):
    return min(ch.fc.keyframe_points[int(ch.sel[0])].co[0] for ch in chs)


def _group_last(chs):
    return max(ch.fc.keyframe_points[int(ch.sel[-1])].co[0] for ch in chs)


def _move_group(chs, d):
    if abs(d) < 1e-9:
        return 0
    n = 0
    for ch in chs:
        kps = ch.fc.keyframe_points
        for i in ch.sel:
            _move(kps[int(i)], d)
            n += 1
        ch.fc.update()
    return n


def cascade_groups(context, fresh=False):
    """[(name, [Channel])] in the order chosen for the cascade."""
    st = context.scene.nakan_motion
    g = _groups(core.channels(context) if fresh else core.channels_cached(context))
    items = [(("%s:%s" % k) if k[1] else k[0], chs) for k, chs in g.items()]
    order = st.cascade_order
    if order == "SELECTION":
        rank = {n: i for i, n in enumerate(_order)}
        items.sort(key=lambda it: (rank.get(it[0], len(rank)), it[0]))
    elif order == "NAME":
        items.sort(key=lambda it: it[0])
    elif order == "TIME":
        items.sort(key=lambda it: (_group_first(it[1]), it[0]))
    elif order == "RANDOM":
        items.sort(key=lambda it: it[0])
        random.Random(st.cascade_seed).shuffle(items)
    if st.cascade_reverse:
        items.reverse()
    return items


class NMT_OT_cascade(_KeyOp, bpy.types.Operator):
    """Offset the selected keys object by object (or bone by bone) in cascade, following
    the curve of the Cascade graph"""
    bl_idname = "nakan_motion.cascade"
    bl_label = "Offset"

    def execute(self, context):
        st = context.scene.nakan_motion
        items = cascade_groups(context, fresh=True)
        if len(items) < 2:
            self.report({"WARNING"}, "Select keys on 2 or more objects or bones")
            return {"CANCELLED"}
        n_it = len(items)
        total = st.cascade_frames * ((n_it - 1) if st.cascade_per_item else 1)
        base = min(_group_first(chs) for _n, chs in items)
        if not st.cascade_align:
            base = _group_first(items[0][1])
        n = 0
        for i, (_name, chs) in enumerate(items):
            x = i / (n_it - 1)
            e = core.bezier_y_at_x(st.cascade_x1, st.cascade_y1, st.cascade_x2, st.cascade_y2, x)
            off = total * e
            if st.cascade_round:
                off = round(off)
            if st.cascade_align:
                d = base + off - _group_first(chs)
            else:
                d = off if i else 0.0
            n += _move_group(chs, d)
        self.report({"INFO"}, "%d items offset over %g frames" % (n_it, total))
        core.tag_redraw()
        return {"FINISHED"}


class NMT_OT_align(_KeyOp, bpy.types.Operator):
    """Align the selected keys of each object (or bone)"""
    bl_idname = "nakan_motion.align"
    bl_label = "Align Keys"
    to: EnumProperty(items=[("PLAYHEAD", "Start → Playhead", "First key of each item to the playhead"),
                            ("PLAYHEAD_END", "End → Playhead", "Last key of each item to the playhead"),
                            ("LEFT", "Left", "First keys to the earliest one"),
                            ("RIGHT", "Right", "Last keys to the latest one")])

    @classmethod
    def description(cls, context, props):
        return {"PLAYHEAD": "Moves the selected keys of each object/bone so their first key is at the playhead",
                "PLAYHEAD_END": "Moves the selected keys of each object/bone so their last key is at the playhead",
                "LEFT": "Lines up the first selected key of every object/bone with the earliest one",
                "RIGHT": "Lines up the last selected key of every object/bone with the latest one"}[props.to]

    def execute(self, context):
        g = _groups(core.channels(context))
        if not g:
            return _done(self, 0, "")
        now = context.scene.frame_current + context.scene.frame_subframe
        lo = min(_group_first(c) for c in g.values())
        hi = max(_group_last(c) for c in g.values())
        n = 0
        for chs in g.values():
            if self.to == "PLAYHEAD":
                d = now - _group_first(chs)
            elif self.to == "PLAYHEAD_END":
                d = now - _group_last(chs)
            elif self.to == "LEFT":
                d = lo - _group_first(chs)
            else:
                d = hi - _group_last(chs)
            n += _move_group(chs, d)
        if not n:
            self.report({"INFO"}, "Already aligned")
            return {"FINISHED"}
        return _done(self, n, "keys aligned")


# ---------------------------------------------------------------- static keys
def _flat_segment(kps, i, j, tol):
    a, b = kps[i], kps[j]
    v = a.co[1]
    if abs(b.co[1] - v) > tol:
        return False
    if a.interpolation in {"CONSTANT", "LINEAR"}:
        return True
    if a.interpolation != "BEZIER":
        return False
    return abs(a.handle_right[1] - v) <= tol and abs(b.handle_left[1] - v) <= tol


class NMT_OT_delete_static(_KeyOp, bpy.types.Operator):
    """Delete keyframes that don't change anything (the value stays the same around them).
    Uses the selected keys, or every key of the visible channels when none is selected"""
    bl_idname = "nakan_motion.delete_static"
    bl_label = "Delete Static Keys"
    tolerance: FloatProperty(name="Tolerance", default=0.0001, min=0.0, precision=5)
    remove_curves: BoolProperty(name="Remove Static Curves", default=False,
                                description="Also remove F-Curves left with a single key")

    def execute(self, context):
        chans = core.channels(context)
        whole = not chans
        if whole:
            chans = core.channels(context, need_selection=False)
        n = removed_curves = 0
        tol = self.tolerance
        for ch in chans:
            fc = ch.fc
            kps = fc.keyframe_points
            cand = set(range(len(kps))) if whole else {int(i) for i in ch.sel}
            nk = len(kps)
            const_ext = fc.extrapolation == "CONSTANT"
            dead = []
            for i in sorted(cand):
                if nk < 2:
                    break
                left = _flat_segment(kps, i - 1, i, tol) if i > 0 else const_ext
                right = _flat_segment(kps, i, i + 1, tol) if i + 1 < nk else const_ext
                if i == 0 and not (i + 1 < nk and _flat_segment(kps, 0, 1, tol)):
                    continue
                if i == nk - 1 and not (i > 0 and _flat_segment(kps, i - 1, i, tol)):
                    continue
                if left and right:
                    dead.append(i)
            # never delete every key: keep the first one of a fully static curve
            if len(dead) >= len(kps):
                dead = dead[1:]
            for i in sorted(dead, reverse=True):
                kps.remove(kps[i], fast=True)
                n += 1
            fc.update()
            if self.remove_curves and len(kps) == 1 and ch.bag is not None:
                try:
                    ch.bag.fcurves.remove(fc)
                    removed_curves += 1
                except Exception:
                    pass
        msg = "static keys deleted" + (" · %d curves removed" % removed_curves if removed_curves else "")
        if not n and not removed_curves:
            self.report({"INFO"}, "No static keys found")
            return {"CANCELLED"}
        return _done(self, n, msg)


# ---------------------------------------------------------------- ease copy
def _side_of(fc, i, side):
    kps = fc.keyframe_points
    if side == "in":
        if i == 0:
            return None
        sg = core.Seg(fc, i - 1, i)
    else:
        if i + 1 >= len(kps):
            return None
        sg = core.Seg(fc, i, i + 1)
    return {"ip": sg.a.interpolation, "val": sg.read(side)}


class NMT_OT_copy_ease(_KeyOp, bpy.types.Operator):
    """Copy the easing (influence and speed, in and out) of the first selected key"""
    bl_idname = "nakan_motion.copy_ease"
    bl_label = "Copy Ease"

    def execute(self, context):
        m = core.build_model(context)
        chans = core.channels(context)
        if not chans:
            return _done(self, 0, "")
        ch = m.ref[0] if m.ref else chans[0]
        i = int(ch.sel[0])
        _clip["ease"] = {"in": _side_of(ch.fc, i, "in"), "out": _side_of(ch.fc, i, "out")}
        e = _clip["ease"]
        txt = []
        for s in ("in", "out"):
            if e[s]:
                txt.append("%s %d%%" % (s, round(e[s]["val"][0] * 100)))
        self.report({"INFO"}, "Ease copied (%s)" % ", ".join(txt))
        return {"FINISHED"}


class NMT_OT_paste_ease(_KeyOp, bpy.types.Operator):
    """Paste the copied easing on the selected keys"""
    bl_idname = "nakan_motion.paste_ease"
    bl_label = "Paste Ease"
    side: EnumProperty(items=[("BOTH", "Both", ""), ("IN", "In", ""), ("OUT", "Out", "")], default="BOTH")

    @classmethod
    def poll(cls, context):
        return _clip["ease"] is not None

    def execute(self, context):
        e = _clip["ease"]
        n = 0
        for ch in core.channels(context):
            fc = ch.fc
            kps = fc.keyframe_points
            for i in ch.sel:
                i = int(i)
                for side in ("in", "out"):
                    if self.side not in {"BOTH", side.upper()} or not e[side]:
                        continue
                    if side == "in" and i == 0 or side == "out" and i + 1 >= len(kps):
                        continue
                    sg = core.Seg(fc, i - 1, i) if side == "in" else core.Seg(fc, i, i + 1)
                    ip = e[side]["ip"]
                    if ip != "BEZIER":
                        sg.a.interpolation = ip
                    else:
                        sg.write(side, *e[side]["val"])
                n += 1
            fc.update()
        return _done(self, n, "keys with pasted ease")


class NMT_OT_copy_values(_KeyOp, bpy.types.Operator):
    """Copy the values of the selected keys"""
    bl_idname = "nakan_motion.copy_values"
    bl_label = "Copy Values"

    def execute(self, context):
        clip = {}
        first = None
        for ch in core.channels(context):
            vals = [ch.fc.keyframe_points[int(i)].co[1] for i in ch.sel]
            clip[(ch.fc.data_path, ch.fc.array_index)] = vals
            if first is None:
                first = vals
        if first is None:
            return _done(self, 0, "")
        _clip["values"] = {"map": clip, "first": first}
        self.report({"INFO"}, "%d values copied" % sum(len(v) for v in clip.values()))
        return {"FINISHED"}


class NMT_OT_paste_values(_KeyOp, bpy.types.Operator):
    """Paste the copied values on the selected keys (same property first, else the first
    copied curve), keeping their easing"""
    bl_idname = "nakan_motion.paste_values"
    bl_label = "Paste Values"

    @classmethod
    def poll(cls, context):
        return _clip["values"] is not None

    def execute(self, context):
        c = _clip["values"]
        n = 0
        for ch in core.channels(context):
            src = c["map"].get((ch.fc.data_path, ch.fc.array_index)) or c["first"]
            kps = ch.fc.keyframe_points
            for k, i in enumerate(ch.sel):
                kp = kps[int(i)]
                v = src[min(k, len(src) - 1)]
                _move(kp, 0.0, v - kp.co[1])
                n += 1
            ch.fc.update()
        return _done(self, n, "values pasted")


# ---------------------------------------------------------------- time offset
class NMT_OT_time_offset(_KeyOp, bpy.types.Operator):
    """Move every key before or after the playhead (Shift: 10 times the frames)"""
    bl_idname = "nakan_motion.time_offset"
    bl_label = "Time Offset"
    where: EnumProperty(items=[("BEFORE", "Before", ""), ("AFTER", "After", "")])
    sign: IntProperty(default=1, min=-1, max=1)
    times: FloatProperty(default=1.0, options={"SKIP_SAVE", "HIDDEN"})

    @classmethod
    def description(cls, context, props):
        side = "before" if props.where == "BEFORE" else "from"
        way = "later (+)" if props.sign > 0 else "earlier (−)"
        return "Moves every key %s the playhead %s by the frames in the field. Shift: ×10" % (side, way)

    def invoke(self, context, event):
        self.times = 10.0 if event.shift else 1.0
        return self.execute(context)

    def execute(self, context):
        st = context.scene.nakan_motion
        scene = context.scene
        now = scene.frame_current + scene.frame_subframe
        d = st.time_frames * self.times * self.sign
        after = self.where == "AFTER"

        def hit(x):
            return x >= now - 1e-6 if after else x < now - 1e-6

        everything = st.time_scope == "ALL"
        chans = core.channels(context, need_selection=False, everything=everything)
        n = 0
        for ch in chans:
            kps = ch.fc.keyframe_points
            moved = False
            for kp in kps:
                if hit(kp.co[0]):
                    _move(kp, d)
                    n += 1
                    moved = True
            if moved:
                ch.fc.update()
        nm = 0
        if st.time_markers:
            for mk in scene.timeline_markers:
                if hit(mk.frame):
                    mk.frame = int(round(mk.frame + d))
                    nm += 1
        ns = 0
        if st.time_nla:
            owners = {idb.as_pointer(): idb for idb, _o, _b in core.scope_ids(context, everything)}
            for idb in owners.values():
                ad = getattr(idb, "animation_data", None)
                if not ad:
                    continue
                for tr in ad.nla_tracks:
                    strips = [s for s in tr.strips if hit(s.frame_start)]
                    strips.sort(key=lambda s: s.frame_start, reverse=d > 0)
                    for s in strips:
                        try:
                            if d > 0:
                                s.frame_end_ui += d
                                s.frame_start_ui += d
                            else:
                                s.frame_start_ui += d
                                s.frame_end_ui += d
                            ns += 1
                        except Exception:
                            pass
        if st.time_range and after:
            scene.frame_end = max(scene.frame_start, int(round(scene.frame_end + d)))
        extra = []
        if nm:
            extra.append("%d markers" % nm)
        if ns:
            extra.append("%d strips" % ns)
        self.report({"INFO"}, "%d keys moved %+g frames%s" % (n, d, (" · " + ", ".join(extra)) if extra else ""))
        core.tag_redraw()
        return {"FINISHED"} if (n or nm or ns) else {"CANCELLED"}


def selection_info(context):
    chans = core.channels_cached(context)
    if not chans:
        return None
    s0, s1 = _span(chans)
    return s1 - s0, sum(len(c.sel) for c in chans), len(_groups(chans))


# ---------------------------------------------------------------- selection order
def _track(scene, depsgraph=None):
    try:
        if bpy.context.screen and bpy.context.screen.is_animation_playing:
            return
        vl = bpy.context.view_layer
        cur = [o.name for o in vl.objects.selected]
        ob = vl.objects.active
        if ob is not None and ob.type == "ARMATURE" and ob.mode == "POSE":
            cur += ["%s:%s" % (ob.name, pb.name) for pb in ob.pose.bones if core.bone_selected(pb)]
    except Exception:
        return
    cs = set(cur)
    keep = [n for n in _order if n in cs]
    new = sorted(n for n in cs if n not in set(keep))
    _order[:] = keep + new


CLASSES = (NMT_OT_interpolation, NMT_OT_easy_ease, NMT_OT_clone, NMT_OT_reverse, NMT_OT_cascade,
           NMT_OT_align, NMT_OT_delete_static, NMT_OT_copy_ease, NMT_OT_paste_ease,
           NMT_OT_copy_values, NMT_OT_paste_values, NMT_OT_time_offset)


def register():
    for c in CLASSES:
        bpy.utils.register_class(c)
    if _track not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(_track)


def unregister():
    if _track in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(_track)
    for c in reversed(CLASSES):
        bpy.utils.unregister_class(c)
