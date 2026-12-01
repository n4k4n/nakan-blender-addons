"""Animation side: sampling the target's world motion and writing location keys."""
import bpy
import numpy as np
from bpy_extras import anim_utils

INTERP_LINEAR = 1


# ------------------------------------------------------------------ target
def target_from_context(context):
    """(object, bone name or "") for the active object / active pose bone."""
    ob = context.active_object
    if ob is None:
        return None, ""
    if ob.type == "ARMATURE" and context.mode == "POSE" and context.active_pose_bone is not None:
        return ob, context.active_pose_bone.name
    return ob, ""


def _sel_owner(ob, name):
    """Where a bone's selection lives: the pose bone (Blender 5) or the bone (before)."""
    pb = ob.pose.bones.get(name) if ob.pose else None
    if pb is not None and "select" in pb.bl_rna.properties:
        return pb
    return ob.data.bones.get(name)


def bone_selected(ob, name):
    o = _sel_owner(ob, name)
    return bool(o is not None and o.select)


def select_only_bone(ob, name):
    for b in ob.data.bones:
        o = _sel_owner(ob, b.name)
        if o is not None:
            o.select = b.name == name
    if name in ob.data.bones:
        ob.data.bones.active = ob.data.bones[name]


def has_parent(ob, bone):
    if bone:
        pb = ob.pose.bones.get(bone)
        return pb is None or pb.parent is not None
    return ob.parent is not None


def label(ob, bone):
    return f"{ob.name} › {bone}" if bone else ob.name


def world_pos(ob, bone):
    if bone:
        pb = ob.pose.bones[bone]
        return np.array(ob.matrix_world @ pb.matrix.translation)
    return np.array(ob.matrix_world.translation)


def sample(scene, ob, bone, start, end):
    """World position per frame (start..end)."""
    cur, sub = scene.frame_current, scene.frame_subframe
    out = []
    try:
        for f in range(int(start), int(end) + 1):
            scene.frame_set(f)
            out.append(world_pos(ob, bone))
    finally:
        scene.frame_set(cur, subframe=sub)
    return np.array(out)


# ------------------------------------------------------------------ action access (Blender 4.4+ slotted actions)
def loc_path(bone):
    return f'pose.bones["{bone}"].location' if bone else "location"


def channelbag(ob, create=False):
    ad = ob.animation_data
    if ad is None:
        if not create:
            return None
        ad = ob.animation_data_create()
    act = ad.action
    if act is None:
        if not create:
            return None
        act = bpy.data.actions.new(f"{ob.name}Action")
        ad.action = act
    slot = ad.action_slot
    if slot is None:
        if not create:
            return None
        slot = act.slots.new(ob.id_type, ob.name)
        ad.action_slot = slot
    if create:
        return anim_utils.action_ensure_channelbag_for_slot(act, slot)
    return anim_utils.action_get_channelbag_for_slot(act, slot)


def refresh_animation(ob):
    """New F-Curves are only evaluated once Blender rebuilds the animation relations:
    assigning the action again does that."""
    ad = ob.animation_data
    if ad is None or ad.action is None:
        return
    act, slot = ad.action, ad.action_slot
    ad.action = act
    if slot is not None and ad.action_slot != slot:
        ad.action_slot = slot


def location_fcurves(ob, bone, create=False):
    cb = channelbag(ob, create)
    if cb is None:
        return [None, None, None]
    path = loc_path(bone)
    out = []
    for i in range(3):
        fc = cb.fcurves.find(path, index=i)
        if fc is None and create:
            fc = cb.fcurves.new(path, index=i, group_name=bone or "Object Transforms")
            made = True
        out.append(fc)
    if create and locals().get("made"):
        refresh_animation(ob)
    return out


def key_frames(ob, bone, start, end):
    """Frames with location keys inside the range (the rough poses)."""
    frames = set()
    for fc in location_fcurves(ob, bone):
        if fc is None:
            continue
        co = np.empty(len(fc.keyframe_points) * 2)
        fc.keyframe_points.foreach_get("co", co)
        for x in co[0::2]:
            f = int(round(x))
            if start <= f <= end:
                frames.add(f)
    return sorted(frames)


def action_frame_range(ob, bone):
    ks = []
    for fc in location_fcurves(ob, bone):
        if fc is not None and len(fc.keyframe_points):
            co = np.empty(len(fc.keyframe_points) * 2)
            fc.keyframe_points.foreach_get("co", co)
            ks.extend(co[0::2])
    if not ks:
        return None
    return int(np.floor(min(ks))), int(np.ceil(max(ks)))


# ------------------------------------------------------------------ parent space
def parent_of(ob, bone):
    """(parent object, parent bone name) the target moves with, or (None, "")."""
    if bone:
        pb = ob.pose.bones.get(bone)
        if pb is not None and pb.parent is not None:
            return ob, pb.parent.name
        return None, ""
    if ob.parent is None:
        return None, ""
    return ob.parent, (ob.parent_bone if ob.parent_type == "BONE" else "")


def _safe_inv(M):
    try:
        return M.inverted()
    except ValueError:
        return M.inverted_safe()


def drive_matrix(ob, bone):
    """4x4 (current frame) that takes the location channel values (+ delta for objects)
    to world space. Without a parent it is constant; with one it moves with the parent."""
    if bone:
        pb = ob.pose.bones[bone]
        # the bone's own space (rest + parent), without its constraints (Follow Curve adds one)
        import mathutils
        rest = ob.convert_space(pose_bone=pb, matrix=mathutils.Matrix.Identity(4), from_space="LOCAL", to_space="POSE")
        return np.array(ob.matrix_world @ rest)
    # from the parent (not from the object's own matrices, which can be a step behind its
    # channels right after they were set)
    import mathutils
    par = ob.parent
    if par is None:
        return np.eye(4)
    if ob.parent_type == "BONE" and par.type == "ARMATURE" and ob.parent_bone in par.pose.bones:
        pb = par.pose.bones[ob.parent_bone]
        P = par.matrix_world @ pb.matrix @ mathutils.Matrix.Translation((0.0, pb.bone.length, 0.0))
    elif ob.parent_type in {"OBJECT", "ARMATURE"}:
        P = par.matrix_world
    else:                                   # vertex parents and the like: from the object itself
        return np.array(ob.matrix_world @ _safe_inv(ob.matrix_basis))
    return np.array(P @ ob.matrix_parent_inverse)


def _apply(M, P):
    return np.asarray(P, float) @ M[:3, :3].T + M[:3, 3]


def location_values(ob, bone):
    """Location channels (+ delta) as the drive matrix expects them."""
    if bone:
        return np.array(ob.pose.bones[bone].location)
    return np.array(ob.location) + np.array(ob.delta_location)


def sample_local(scene, ob, bone, start, end):
    """Movement relative to the parent: per frame, the location values mapped with the
    current frame's drive matrix (so the result sits where the target is now)."""
    cur, sub = scene.frame_current, scene.frame_subframe
    out = []
    try:
        for f in range(int(start), int(end) + 1):
            scene.frame_set(f)
            out.append(location_values(ob, bone))
    finally:
        scene.frame_set(cur, subframe=sub)
    return _apply(drive_matrix(ob, bone), np.array(out))


# ------------------------------------------------------------------ writing
def world_to_local(ob, bone, P, D=None):
    """World positions → values for the location channels. D: the drive matrix (4x4, the
    current frame's by default) or one per position (F,4,4) for a world-space path whose
    target has a moving parent."""
    D = drive_matrix(ob, bone) if D is None else np.asarray(D, float)
    if D.ndim == 3:
        Di = np.linalg.inv(D)
        Q = np.einsum("fij,fj->fi", Di[:, :3, :3], np.asarray(P, float)) + Di[:, :3, 3]
    else:
        Q = _apply(np.linalg.inv(D), P)
    if bone:
        return Q
    return Q - np.array(ob.delta_location)


def write_channels(fcs, frames, vals, clear=None):
    """Replace the keys of these F-Curves inside the frame range (and `clear`) with one
    linear key per frame (vals[:, i] for fcs[i]). Hidden in the Graph Editor."""
    frames = np.asarray(frames, float)
    f0, f1 = frames.min(), frames.max()
    if clear is not None:
        f0, f1 = min(f0, clear[0]), max(f1, clear[1])
    for i, fc in enumerate(fcs):
        kp = fc.keyframe_points
        n = len(kp)
        co = np.empty(n * 2); kp.foreach_get("co", co); co = co.reshape(-1, 2)
        it = np.empty(n, np.int32); kp.foreach_get("interpolation", it)
        keep = (co[:, 0] < f0 - 0.5) | (co[:, 0] > f1 + 0.5)
        new_co = np.c_[frames, vals[:, i]]
        all_co = np.r_[co[keep], new_co]
        all_it = np.r_[it[keep], np.full(len(new_co), INTERP_LINEAR, np.int32)]
        o = np.argsort(all_co[:, 0], kind="stable")
        all_co, all_it = all_co[o], all_it[o]
        kp.clear()
        kp.add(len(all_co))
        kp.foreach_set("co", all_co.ravel())
        kp.foreach_set("interpolation", all_it)
        hl = all_co.copy(); hr = all_co.copy()
        kp.foreach_set("handle_left", hl.ravel()); kp.foreach_set("handle_right", hr.ravel())
        fc.hide = True          # one key per frame, written by the path: the Graph Editor shows Path Progress
        fc.update()


def write_location(ob, bone, frames, P_world, clear=None, D=None):
    """Replace the location keys inside the frame range (and `clear`) with one key per frame."""
    write_channels(location_fcurves(ob, bone, create=True), frames, world_to_local(ob, bone, P_world, D), clear)


def show_now(owner_id, fcs, frame):
    """Rewritten keys aren't shown until the frame changes: put this frame's values on the
    properties now, so the object or bone moves right away (e.g. while editing Path Progress)."""
    for fc in fcs:
        if fc is None:
            continue
        try:
            prop = owner_id.path_resolve(fc.data_path)
            v = fc.evaluate(frame)
            if abs(prop[fc.array_index] - v) > 1e-7:
                prop[fc.array_index] = v
        except (ValueError, TypeError, IndexError, AttributeError):
            pass


def drive_frames(scene, ob, bone, frames):
    """The drive matrix on each frame (the parent moving): (F,4,4). Steps through the frames."""
    cur, sub = scene.frame_current, scene.frame_subframe
    out = []
    try:
        for f in frames:
            scene.frame_set(int(f))
            out.append(np.asarray(drive_matrix(ob, bone), float))
    finally:
        scene.frame_set(cur, subframe=sub)
    return np.array(out)


def parent_signature(ob, bone):
    """Changes when anything that moves the target's parents changes: their keys and
    transforms (objects up the chain; for a bone, also its parent bones' keys)."""
    parts = []
    names = []
    if bone and ob.type == "ARMATURE":
        pb = ob.pose.bones.get(bone)
        p = pb.parent if pb is not None else None
        while p is not None:
            names.append(f'pose.bones["{p.name}"]')
            parts.append(np.array(p.matrix_basis).tobytes())
            p = p.parent
        chain = [ob]
    else:
        chain = []
    o = ob.parent
    while o is not None:
        chain.append(o)
        o = o.parent
    for o in chain:
        parts.append(np.array(o.matrix_basis).tobytes())
        parts.append(np.array(o.matrix_parent_inverse).tobytes())
        cb = channelbag(o)
        if cb is None:
            continue
        for fc in cb.fcurves:
            dp = fc.data_path
            if o == ob and bone:
                if not any(dp.startswith(n) for n in names) and dp.startswith("pose.bones"):
                    continue            # the target bone's own keys (and other bones) don't move it
            kp = fc.keyframe_points
            a = np.empty(len(kp) * 2); kp.foreach_get("co", a)
            parts.append(dp.encode() + bytes([fc.array_index]) + a.tobytes())
            for key in ("handle_left", "handle_right"):
                h = np.empty(len(kp) * 2); kp.foreach_get(key, h); parts.append(h.tobytes())
    return hash(b"|".join(parts))


# ------------------------------------------------------------------ rotation (Follow Curve)
AXES = {"X": (1, 0, 0), "Y": (0, 1, 0), "Z": (0, 0, 1),
        "-X": (-1, 0, 0), "-Y": (0, -1, 0), "-Z": (0, 0, -1)}


def rotation_channel(ob, bone):
    """(data path, channel count, rotation mode) of the target's rotation."""
    t = ob.pose.bones[bone] if bone else ob
    mode = t.rotation_mode
    pre = f'pose.bones["{bone}"].' if bone else ""
    if mode == "QUATERNION":
        return pre + "rotation_quaternion", 4, mode
    if mode == "AXIS_ANGLE":
        return pre + "rotation_axis_angle", 4, mode
    return pre + "rotation_euler", 3, mode


def rotation_fcurves(ob, bone, create=False):
    cb = channelbag(ob, create)
    dp, n, _mode = rotation_channel(ob, bone)
    if cb is None:
        return [None] * n
    out = []
    for i in range(n):
        fc = cb.fcurves.find(dp, index=i)
        if fc is None and create:
            fc = cb.fcurves.new(dp, index=i, group_name=bone or "Object Transforms")
            made = True
        out.append(fc)
    if create and locals().get("made"):
        refresh_animation(ob)
    return out


def _orthonormal(M3):
    u, _s, vt = np.linalg.svd(np.asarray(M3, float))
    R = u @ vt
    if np.linalg.det(R) < 0:
        u[:, -1] *= -1
        R = u @ vt
    return R


def follow_matrices(ob, bone, tangents, up, forward_axis="Y", up_axis="Z", D=None):
    """World tangents (F,3) and an up vector (world) → per frame, the rotation (3x3, in the
    target's own channel space) that points its forward axis along the path and its up
    axis toward `up`. It acts like a parent's rotation: the target's own rotation goes on top."""
    T = np.asarray(tangents, float)
    up = np.asarray(up, float)
    up = up / max(np.linalg.norm(up), 1e-12)
    ef = np.array(AXES[forward_axis], float)
    eu = np.array(AXES[up_axis], float)
    if abs(ef @ eu) > 0.5:                              # same axis: take another up
        eu = np.array((0, 0, 1.0)) if abs(ef[2]) < 0.5 else np.array((0, 1.0, 0))
    E = np.stack([ef, eu, np.cross(ef, eu)], axis=1)    # local axes as columns
    D = np.asarray(drive_matrix(ob, bone) if D is None else D, float)
    if D.ndim == 3:
        Dinvs = [_orthonormal(d[:3, :3]).T for d in D]
    else:
        Dinvs = [_orthonormal(D[:3, :3]).T] * len(T)
    good = np.linalg.norm(T, axis=1) > 1e-9
    if not good.any():
        T = np.tile(np.array([0, 1.0, 0]), (len(T), 1))
        good[:] = True
    idx = np.nonzero(good)[0]
    out = []
    prev_side = None
    for i in range(len(T)):
        t = T[i] if good[i] else T[idx[np.argmin(np.abs(idx - i))]]       # holds: nearest real tangent
        t = t / np.linalg.norm(t)
        side = np.cross(t, up)
        if np.linalg.norm(side) < 1e-4:                 # going straight up/down: keep the last side
            side = prev_side if prev_side is not None else np.cross(t, np.array([1.0, 0, 0]))
            if np.linalg.norm(side) < 1e-6:
                side = np.cross(t, np.array([0, 1.0, 0]))
        side = side / np.linalg.norm(side)
        prev_side = side
        u = np.cross(side, t)
        W = np.stack([t, u, np.cross(t, u)], axis=1)    # where the local axes go, in the world
        out.append(Dinvs[i] @ W @ E.T)
    return out


def own_rotation_matrices(ob, bone, frames):
    """The target's own rotation (its keys, or its current value) as 3x3 matrices, one per frame."""
    import mathutils
    owner = ob.pose.bones[bone] if bone else ob
    _dp, n, mode = rotation_channel(ob, bone)
    fcs = rotation_fcurves(ob, bone)
    attr = {"QUATERNION": "rotation_quaternion", "AXIS_ANGLE": "rotation_axis_angle"}.get(mode, "rotation_euler")
    static = list(getattr(owner, attr))
    out = np.empty((len(frames), 3, 3))
    for i, f in enumerate(frames):
        v = [fc.evaluate(float(f)) if fc is not None else static[c] for c, fc in enumerate(fcs)]
        if mode == "QUATERNION":
            M = mathutils.Quaternion(v).normalized().to_matrix()
        elif mode == "AXIS_ANGLE":
            M = mathutils.Matrix.Rotation(v[0], 3, mathutils.Vector(v[1:4]).normalized() if any(v[1:4]) else (0, 1, 0))
        else:
            M = mathutils.Euler(v, mode).to_matrix()
        out[i] = np.array(M)
    return out


def matrices_to_values(mats, mode):
    """3x3 rotations → channel values for a rotation mode (continuous from frame to frame)."""
    import mathutils
    nch = 3 if mode not in ("QUATERNION", "AXIS_ANGLE") else 4
    out = np.empty((len(mats), nch))
    prev_q = prev_e = None
    for i, M in enumerate(mats):
        B = mathutils.Matrix(np.asarray(M).tolist())
        if mode in ("QUATERNION", "AXIS_ANGLE"):
            q = B.to_quaternion()
            if prev_q is not None and prev_q.dot(q) < 0:
                q.negate()
            prev_q = q
            if mode == "QUATERNION":
                out[i] = (q.w, q.x, q.y, q.z)
            else:
                ax, ang = q.to_axis_angle()
                out[i] = (ang, ax.x, ax.y, ax.z)
        else:
            e = B.to_euler(mode, prev_e) if prev_e is not None else B.to_euler(mode)
            prev_e = e
            out[i] = (e.x, e.y, e.z)
    return out


# Follow Curve works like a parent turning with the path, so your own rotation keys stay free:
# - objects in Euler or Quaternion mode: the delta rotation channels (applied before yours);
# - bones (and Axis Angle objects): a hidden helper empty holds the turn, and a Copy Rotation
#   constraint ("Path Follow", Before Original, owner local / target world) puts it before your rotation.
FOLLOW_CONSTRAINT = "Path Follow"


def follow_uses_delta(ob, bone):
    return not bone and ob.rotation_mode != "AXIS_ANGLE"


def delta_fcurves(ob, create=False):
    cb = channelbag(ob, create)
    quat = ob.rotation_mode == "QUATERNION"
    dp, n = ("delta_rotation_quaternion", 4) if quat else ("delta_rotation_euler", 3)
    if cb is None:
        return [None] * n
    out = []
    for i in range(n):
        fc = cb.fcurves.find(dp, index=i)
        if fc is None and create:
            fc = cb.fcurves.new(dp, index=i, group_name="Object Transforms")
            made = True
        out.append(fc)
    if create and locals().get("made"):
        refresh_animation(ob)
    return out


def follow_constraint(ob, bone):
    owner = ob.pose.bones[bone] if bone else ob
    return owner.constraints.get(FOLLOW_CONSTRAINT)


def ensure_follow_helper(cob, ob, bone):
    """The hidden empty that turns with the path, and the constraint that uses it."""
    s = cob.nkpath
    h = s.follow_helper
    if h is None or h.name not in bpy.data.objects:
        h = bpy.data.objects.new(f"{cob.name} · Follow", None)
        coll = cob.users_collection[0] if cob.users_collection else bpy.context.scene.collection
        coll.objects.link(h)
        h.empty_display_size = 0.01
        h.hide_select = True
        h.hide_render = True
        h.rotation_mode = "QUATERNION"
        s.follow_helper = h
    try:
        if h.visible_get():
            h.hide_set(True)
    except RuntimeError:
        pass
    owner = ob.pose.bones[bone] if bone else ob
    con = owner.constraints.get(FOLLOW_CONSTRAINT)
    if con is None:
        con = owner.constraints.new("COPY_ROTATION")
        con.name = FOLLOW_CONSTRAINT
        while owner.constraints.find(con.name) > 0:     # first in the stack
            owner.constraints.move(owner.constraints.find(con.name), 0)
    con.target = h
    con.mix_mode = "BEFORE"
    con.target_space = "WORLD"           # the helper has no parent: its world turn is the path's turn
    con.owner_space = "LOCAL"
    con.use_x = con.use_y = con.use_z = True
    con.invert_x = con.invert_y = con.invert_z = False
    return h


def write_follow(cob, ob, bone, frames, mats, clear):
    """Write the path's turn (per frame) where it acts like a parent."""
    if follow_uses_delta(ob, bone):
        vals = matrices_to_values(mats, ob.rotation_mode)
        write_channels(delta_fcurves(ob, create=True), frames, vals, clear)
        return delta_fcurves(ob), vals
    h = ensure_follow_helper(cob, ob, bone)
    vals = matrices_to_values(mats, "QUATERNION")
    fcs = rotation_fcurves(h, "", create=True)
    write_channels(fcs, frames, vals, clear)
    return fcs, vals


def remove_follow(cob, ob, bone):
    """Follow Curve off: the target's rotation is only yours again."""
    s = cob.nkpath
    ad = ob.animation_data
    if not bone and ad is not None and ad.action is not None:
        cb = channelbag(ob)
        if cb is not None:
            for dp in ("delta_rotation_euler", "delta_rotation_quaternion"):
                for fc in [f for f in cb.fcurves if f.data_path == dp]:
                    cb.fcurves.remove(fc)
        ob.delta_rotation_euler = (0, 0, 0)
        ob.delta_rotation_quaternion = (1, 0, 0, 0)
    owner = ob.pose.bones.get(bone) if bone else ob
    if owner is not None:
        con = owner.constraints.get(FOLLOW_CONSTRAINT)
        if con is not None:
            owner.constraints.remove(con)
    h = s.follow_helper
    if h is not None:
        act = h.animation_data.action if h.animation_data else None
        bpy.data.objects.remove(h)
        if act is not None and act.users == 0:
            bpy.data.actions.remove(act)
        s.follow_helper = None


def backup_action(ob):
    ad = ob.animation_data
    if ad is None or ad.action is None:
        return None
    cp = ad.action.copy()
    cp.name = f"{ad.action.name} (rough)"
    cp.use_fake_user = True
    return cp


def restore_location(ob, bone, backup):
    """Put the rough location keys back from the backup action."""
    ad = ob.animation_data
    if backup is None or ad is None or ad.action is None or ad.action_slot is None:
        return False
    slot = backup.slots.get(ad.action_slot.identifier)
    if slot is None:
        return False
    src = anim_utils.action_get_channelbag_for_slot(backup, slot)
    path = loc_path(bone)
    dst = location_fcurves(ob, bone, create=True)
    for i in range(3):
        s = src.fcurves.find(path, index=i) if src is not None else None
        d = dst[i]
        d.keyframe_points.clear()
        d.hide = False
        if s is None or not len(s.keyframe_points):
            continue
        n = len(s.keyframe_points)
        d.keyframe_points.add(n)
        for key in ("co", "handle_left", "handle_right"):
            a = np.empty(n * 2); s.keyframe_points.foreach_get(key, a); d.keyframe_points.foreach_set(key, a)
        for key in ("interpolation", "handle_left_type", "handle_right_type", "easing"):
            a = np.empty(n, np.int32); s.keyframe_points.foreach_get(key, a); d.keyframe_points.foreach_set(key, a)
        d.update()
    return True


def write_baked(ob, bone, f0, fits, values, clear, fcs=None):
    """Replace the location keys inside `clear` with Bezier keys from core.smart_bake.
    fits[c] = (key indices, left slopes, right slopes); values[:, c] = value per frame
    (index 0 = frame f0). Returns the key count per channel."""
    if fcs is None:
        fcs = location_fcurves(ob, bone, create=True)
    counts = []
    for c, fc in enumerate(fcs):
        keys, sl, sr = fits[c]
        v = values[:, c]
        kp = fc.keyframe_points
        n = len(kp)
        old = []
        if n:
            co = np.empty(n * 2); kp.foreach_get("co", co); co = co.reshape(-1, 2)
            hl = np.empty(n * 2); kp.foreach_get("handle_left", hl); hl = hl.reshape(-1, 2)
            hr = np.empty(n * 2); kp.foreach_get("handle_right", hr); hr = hr.reshape(-1, 2)
            it = np.empty(n, np.int32); kp.foreach_get("interpolation", it)
            lt = np.empty(n, np.int32); kp.foreach_get("handle_left_type", lt)
            rt = np.empty(n, np.int32); kp.foreach_get("handle_right_type", rt)
            keep = (co[:, 0] < clear[0] - 0.5) | (co[:, 0] > clear[1] + 0.5)
            old = [(co[i], hl[i], hr[i], it[i], lt[i], rt[i]) for i in np.nonzero(keep)[0]]
        kp.clear()
        rows = list(old)
        new = []
        for j, k in enumerate(keys):
            gp = (keys[j] - keys[j - 1]) if j > 0 else (keys[1] - keys[0] if len(keys) > 1 else 1)
            gn = (keys[j + 1] - keys[j]) if j < len(keys) - 1 else gp
            f = f0 + k
            new.append((np.array([f, v[k]]),
                        np.array([f - gp / 3.0, v[k] - sl[j] * gp / 3.0]),
                        np.array([f + gn / 3.0, v[k] + sr[j] * gn / 3.0]),
                        abs(sl[j] - sr[j]) > 1e-9))
        kp.add(len(rows) + len(new))
        allk = [(r[0][0], "old", r) for r in rows] + [(nk[0][0], "new", nk) for nk in new]
        allk.sort(key=lambda x: x[0])
        for i, (_f, kind, r) in enumerate(allk):
            p = kp[i]
            if kind == "old":
                p.handle_left_type = "FREE"; p.handle_right_type = "FREE"
                p.co, p.handle_left, p.handle_right = r[0], r[1], r[2]
            else:
                p.interpolation = "BEZIER"
                p.handle_left_type = "FREE"; p.handle_right_type = "FREE"
                p.co, p.handle_left, p.handle_right = r[0], r[1], r[2]
                t = "FREE" if r[3] else "ALIGNED"
                p.handle_left_type = t; p.handle_right_type = t
                p.handle_left, p.handle_right = r[1], r[2]
        if old:
            # keys outside the range keep their interpolation and handle types
            idx = [i for i, (_f, kind, _r) in enumerate(allk) if kind == "old"]
            it = np.empty(len(kp), np.int32); kp.foreach_get("interpolation", it)
            lt = np.empty(len(kp), np.int32); kp.foreach_get("handle_left_type", lt)
            rt = np.empty(len(kp), np.int32); kp.foreach_get("handle_right_type", rt)
            for i, (_f, _kind, r) in zip(idx, [x for x in allk if x[1] == "old"]):
                it[i], lt[i], rt[i] = r[3], r[4], r[5]
            kp.foreach_set("interpolation", it); kp.foreach_set("handle_left_type", lt); kp.foreach_set("handle_right_type", rt)
        fc.hide = False
        fc.update()
        counts.append(len(new))
    return counts
