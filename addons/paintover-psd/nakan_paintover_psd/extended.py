# SPDX-License-Identifier: GPL-3.0-or-later
"""Extended Canvas: one PSD that covers what the camera sees on several frames.

Instead of rendering each frame and stitching, the camera is looked at on every
listed frame, and a temporary camera is made that sees all of it at once. Then
the usual Paintover PSD runs once with that camera, so masks, normals and
shadows come out whole, without seams.

Three kinds of camera move:
- NODAL: a perspective camera that only rotates (pan, tilt, roll, also zoom).
  There is no parallax, so a wider camera at the same point sees exactly what
  every frame saw. The frames show up as quadrilaterals (keystoned), not
  rectangles: that is how a rotated view lands on a flat canvas.
- ORTHO: an orthographic camera that only slides (and keeps its rotation). The
  frames are rectangles at their real distance from each other.

- MOVING: a perspective camera that also changes position. That has parallax,
  so no flat image is exact: the canvas is rendered from the middle of the
  move (mean position and direction), wide enough to see what every frame saw.
  The frame outlines are placed at a reference depth (where the frames' center
  rays hit the scene), so things at that depth line up with each frame, and
  nearer or farther things are seen a bit as from the middle of the move.

An orthographic camera that rotates is refused.
"""

import math

import numpy as np
from mathutils import Matrix, Vector

POS_TOL = 1e-3          # how far the camera may drift and still count as not moving
ROT_TOL = math.radians(0.05)
MAX_HALF_ANGLE = math.radians(75)   # a flat canvas can't hold more than ~150 degrees
MAX_SIDE = 30000        # PSD limit
MAX_PIXELS = 150_000_000


class ExtendedError(RuntimeError):
    pass


def parse_frames(items):
    out = []
    for it in items:
        if it.frame not in out:
            out.append(it.frame)
    return out


def _render_size(scene):
    r = scene.render
    pct = r.resolution_percentage / 100.0
    return max(1, int(r.resolution_x * pct)), max(1, int(r.resolution_y * pct))


def sample(context, frames):
    """Camera on each frame: [(frame, camera name, world matrix, kind, corners)].
    corners: the frame's 4 corners in camera space (view_frame order)."""
    scene = context.scene
    keep = scene.frame_current, scene.frame_subframe
    out = []
    try:
        for f in frames:
            scene.frame_set(f)
            cam = scene.camera
            if cam is None or cam.type != "CAMERA":
                raise ExtendedError("No camera on frame %d" % f)
            dg = context.evaluated_depsgraph_get()
            ev = cam.evaluated_get(dg)
            corners = [Vector(c) for c in ev.data.view_frame(scene=scene)]
            out.append((f, cam.name, ev.matrix_world.copy(), ev.data.type, corners))
    finally:
        scene.frame_set(keep[0], subframe=keep[1])
    return out


def _rot(m):
    return m.to_quaternion().normalized()


def classify(samples):
    kinds = {s[3] for s in samples}
    if len(kinds) > 1 or not kinds <= {"PERSP", "ORTHO"}:
        raise ExtendedError("Extended Canvas needs a perspective or orthographic camera, the "
                            "same kind on every frame (no panoramic cameras)")
    kind = kinds.pop()
    p0 = samples[0][2].translation
    q0 = _rot(samples[0][2])
    drift = max((s[2].translation - p0).length for s in samples)
    turn = max(q0.rotation_difference(_rot(s[2])).angle for s in samples)
    turn = min(turn, 2 * math.pi - turn)
    if kind == "PERSP":
        return "NODAL" if drift <= POS_TOL else "MOVING"
    if turn <= ROT_TOL:
        return "ORTHO"
    raise ExtendedError("The orthographic camera rotates between the frames: only slides can "
                        "be joined")


def _mean_rotation(samples):
    """Orientation looking at the middle of the move: mean forward and mean up."""
    fwd = Vector()
    up = Vector()
    for s in samples:
        m3 = s[2].to_3x3().normalized()
        fwd += -m3.col[2]
        up += m3.col[1]
    if fwd.length < 1e-6:
        raise ExtendedError("The camera turns too far between the frames (it faces opposite "
                            "ways): a flat canvas can't hold it")
    fwd.normalize()
    up = up - fwd * up.dot(fwd)
    if up.length < 1e-6:
        up = Vector((0, 0, 1)) - fwd * fwd.z
        if up.length < 1e-6:
            up = Vector((0, 1, 0))
    up.normalize()
    right = fwd.cross(up)
    rot = Matrix((right, up, -fwd)).transposed()  # columns: X, Y, Z of the camera
    return rot


def reference_depth(context, samples):
    """How far ahead the frames look: where their center rays hit the scene
    (median), else the focus distance, else 10 m."""
    scene = context.scene
    dg = context.evaluated_depsgraph_get()
    hits = []
    for s in samples:
        m3 = s[2].to_3x3().normalized()
        cx = sum(c.x for c in s[4]) / 4
        cy = sum(c.y for c in s[4]) / 4
        cz = s[4][0].z
        d = (m3 @ Vector((cx, cy, cz))).normalized()
        fwd = -m3.col[2]
        ok, loc, *_ = scene.ray_cast(dg, s[2].translation, d)
        if ok:
            hits.append((loc - s[2].translation).dot(fwd))
    hits = [h for h in hits if h > 1e-4]
    if hits:
        hits.sort()
        return hits[len(hits) // 2]
    cam = scene.camera
    if cam is not None and cam.type == "CAMERA" and cam.data.dof.focus_distance > 0:
        return cam.data.dof.focus_distance
    return 10.0


def plan(context, samples, mode):
    """The temporary camera and where each frame lands on the canvas.
    Returns dict(rot, loc, kind, lens|ortho_scale, shift, width, height, outlines)."""
    scene = context.scene
    w0, h0 = _render_size(scene)
    pts = []        # per frame: [(x, y)] on the canvas plane
    density = 0.0   # pixels per plane unit, the sharpest frame wins
    depth = None
    if mode in ("NODAL", "MOVING"):
        rot = _mean_rotation(samples)
        rinv = rot.transposed()
        loc = sum((s[2].translation for s in samples), Vector()) / len(samples)
        lim = math.cos(MAX_HALF_ANGLE)
        if mode == "MOVING":
            depth = reference_depth(context, samples)
        for s in samples:
            m3 = s[2].to_3x3().normalized()
            quad = []
            for c in s[4]:
                if mode == "MOVING":
                    # the corner's point at the reference depth, seen from the middle
                    world = s[2].translation + m3 @ (Vector(c) * (depth / -c.z))
                    d = rinv @ (world - loc)
                    if d.length < 1e-9:
                        raise ExtendedError("The camera passes through the reference depth")
                else:
                    d = rinv @ (m3 @ Vector(c))
                d.normalize()
                if -d.z < lim:
                    raise ExtendedError(
                        "The camera turns too far for one flat canvas (more than about %d "
                        "degrees in total). Use fewer frames or split the move in two PSDs"
                        % round(2 * math.degrees(MAX_HALF_ANGLE)))
                quad.append((d.x / -d.z, d.y / -d.z))
            pts.append(quad)
            if mode == "MOVING":
                # the frame's width on the canvas plane (mean of top and bottom edges)
                (ax, ay), (bx, by), (cx_, cy_), (dx, dy) = quad
                cw = (math.hypot(ax - dx, ay - dy) + math.hypot(bx - cx_, by - cy_)) / 2
            else:
                cw = max(c.x for c in s[4]) - min(c.x for c in s[4])
                cw /= -s[4][0].z  # view_frame of a perspective camera is at some depth
            density = max(density, w0 / cw)
    else:
        rot = samples[0][2].to_3x3().normalized()
        rinv = rot.transposed()
        p0 = samples[0][2].translation
        depths = []
        for s in samples:
            m = s[2]
            quad = []
            for c in s[4]:
                world = m @ Vector((c.x, c.y, 0.0))
                local = rinv @ (world - p0)
                quad.append((local.x, local.y))
            depths.append((rinv @ (m.translation - p0)).z)
            pts.append(quad)
            cw = max(c.x for c in s[4]) - min(c.x for c in s[4])
            density = max(density, w0 / cw)
    xs = [x for q in pts for x, _ in q]
    ys = [y for q in pts for _, y in q]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    width = int(math.ceil((x1 - x0) * density - 1e-6))
    height = int(math.ceil((y1 - y0) * density - 1e-6))
    # grow the plane a hair so the pixel grid is exact
    x1 = x0 + width / density
    y0 = y1 - height / density
    if max(width, height) > MAX_SIDE or width * height > MAX_PIXELS:
        raise ExtendedError("The canvas would be %d x %d px. Lower the Resolution %% in Output "
                            "Properties, or use fewer frames" % (width, height))
    outlines = []
    for s, quad in zip(samples, pts):
        outlines.append((s[0], [((x - x0) * density, (y1 - y) * density) for x, y in quad]))
    out = dict(mode=mode, rot=rot, width=width, height=height, outlines=outlines,
               frames=[s[0] for s in samples], depth=depth)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    if mode in ("NODAL", "MOVING"):
        out["loc"] = loc
        out["lens"] = 36.0 / (x1 - x0)
        out["shift"] = (cx / (x1 - x0), cy / (x1 - x0))
    else:
        back = max(depths)   # the camera furthest back (local +Z) sees everything ahead
        out["loc"] = p0 + rot @ Vector((cx, cy, back))
        out["ortho_scale"] = x1 - x0
        out["shift"] = (0.0, 0.0)
        out["clip_extra"] = back - min(depths)
    return out


class Camera:
    """Put the temporary camera and canvas size in place for the renders, and put
    everything back afterwards (camera, resolution, markers, the temp objects)."""

    def __init__(self, context, p):
        self.context = context
        self.scene = context.scene
        self.p = p
        self.saved = []
        self.ob = self.data = None

    def _set(self, owner, attr, value):
        self.saved.append((owner, attr, getattr(owner, attr)))
        setattr(owner, attr, value)

    def __enter__(self):
        import bpy
        scene, p = self.scene, self.p
        src = scene.camera
        data = src.data.copy()
        data.name = "NK Extended Canvas"
        if data.animation_data:
            data.animation_data_clear()
        data.type = "ORTHO" if p["mode"] == "ORTHO" else "PERSP"
        data.sensor_fit = "HORIZONTAL"
        data.sensor_width = 36.0
        if p["mode"] != "ORTHO":
            data.lens_unit = "MILLIMETERS"
            data.lens = p["lens"]
        else:
            data.ortho_scale = p["ortho_scale"]
            data.clip_end = data.clip_end + p["clip_extra"]
        data.shift_x, data.shift_y = p["shift"]
        ob = bpy.data.objects.new("NK Extended Canvas", data)
        ob.matrix_world = Matrix.Translation(p["loc"]) @ p["rot"].to_4x4()
        scene.collection.objects.link(ob)
        self.ob, self.data = ob, data
        # cameras bound to markers would switch back when the render starts
        for mk in scene.timeline_markers:
            if mk.camera is not None:
                self._set(mk, "camera", None)
        r = scene.render
        self._set(scene, "camera", ob)
        self._set(r, "resolution_x", p["width"])
        self._set(r, "resolution_y", p["height"])
        self._set(r, "resolution_percentage", 100)
        self._set(r, "pixel_aspect_x", 1.0)
        self._set(r, "pixel_aspect_y", 1.0)
        self._set(r, "use_border", False)
        self.context.view_layer.update()
        return self

    def __exit__(self, *exc):
        import bpy
        for owner, attr, value in reversed(self.saved):
            try:
                setattr(owner, attr, value)
            except (AttributeError, ReferenceError, TypeError):
                pass
        if self.ob is not None:
            bpy.data.objects.remove(self.ob)
        if self.data is not None:
            bpy.data.cameras.remove(self.data)
        return False


# ------------------------------------------------------------------ outlines

def outline_masks(p, thickness=None):
    """[(name, alpha crop u8, (y0, x0))]: one antialiased outline per frame."""
    w, h = p["width"], p["height"]
    if thickness is None:
        thickness = max(2.0, round(min(w, h) / 500.0))
    half = thickness / 2.0
    out = []
    for frame, quad in p["outlines"]:
        q = np.array(quad, np.float64)
        xa = int(max(0, math.floor(q[:, 0].min() - half - 1)))
        xb = int(min(w, math.ceil(q[:, 0].max() + half + 1)))
        ya = int(max(0, math.floor(q[:, 1].min() - half - 1)))
        yb = int(min(h, math.ceil(q[:, 1].max() + half + 1)))
        if xb <= xa or yb <= ya:
            continue
        alpha = np.zeros((yb - ya, xb - xa), np.float32)
        for i in range(4):
            ax, ay = q[i]
            bx, by = q[(i + 1) % 4]
            # only the band around this edge
            ex0 = int(max(xa, math.floor(min(ax, bx) - half - 1)))
            ex1 = int(min(xb, math.ceil(max(ax, bx) + half + 1)))
            ey0 = int(max(ya, math.floor(min(ay, by) - half - 1)))
            ey1 = int(min(yb, math.ceil(max(ay, by) + half + 1)))
            if ex1 <= ex0 or ey1 <= ey0:
                continue
            px = np.arange(ex0, ex1, dtype=np.float64) + 0.5
            py = np.arange(ey0, ey1, dtype=np.float64)[:, None] + 0.5
            dx, dy = bx - ax, by - ay
            ll = dx * dx + dy * dy
            t = np.clip(((px - ax) * dx + (py - ay) * dy) / ll, 0, 1) if ll > 0 else 0.0
            dist = np.hypot(px - (ax + t * dx), py - (ay + t * dy))
            a = np.clip(half + 0.5 - dist, 0, 1).astype(np.float32)
            sub = alpha[ey0 - ya:ey1 - ya, ex0 - xa:ex1 - xa]
            np.maximum(sub, a, out=sub)
        out.append(("Frame %d" % frame,
                    (np.clip(alpha, 0, 1) * 255 + 0.5).astype(np.uint8), (ya, xa)))
    return out
