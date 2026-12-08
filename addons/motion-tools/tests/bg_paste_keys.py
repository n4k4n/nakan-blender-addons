"""Copy Keys / Paste / Paste Flipped, tested in a background Blender (no window needed):

    blender -b --factory-startup --python bg_paste_keys.py -- <folder that holds nakan_motion_tools>

Prints one line: RESULT {"passed": n, "failed": n, "fails": [...]}"""

import importlib
import json
import random
import sys

import bpy
from mathutils import Matrix, Quaternion

sys.path.insert(0, sys.argv[sys.argv.index("--") + 1])
mt = importlib.import_module("nakan_motion_tools")
mt.register()
core = sys.modules["nakan_motion_tools.core"]

R = []


def check(name, ok, info=""):
    R.append((name, bool(ok), str(info)[:200]))


sc = bpy.context.scene
for ob in list(sc.objects):
    bpy.data.objects.remove(ob)
sc.frame_start, sc.frame_end = 1, 100

arm = bpy.data.armatures.new("MirRig")
rig = bpy.data.objects.new("MirRig", arm)
sc.collection.objects.link(rig)
bpy.context.view_layer.objects.active = rig
rig.select_set(True)
bpy.ops.object.mode_set(mode="EDIT")
a = arm.edit_bones.new("CTR wing_001.L")
a.head, a.tail, a.roll = (1.0, 0.1, 0.4), (1.6, 0.0, 0.3), 0.7
b = arm.edit_bones.new("CTR wing_002.L")
b.head, b.tail, b.roll = (1.6, 0.0, 0.3), (2.1, -0.2, 0.2), -0.3
b.parent = a
for eb in arm.edit_bones:
    eb.select = eb.select_head = eb.select_tail = True
bpy.ops.armature.symmetrize(direction="POSITIVE_X")
bpy.ops.object.mode_set(mode="POSE")

pb1, pb2 = rig.pose.bones["CTR wing_001.L"], rig.pose.bones["CTR wing_002.L"]
pb2.rotation_mode = "QUATERNION"
rig.pose.bones["CTR wing_002.R"].rotation_mode = "QUATERNION"
rnd = random.Random(5)
for f in (1, 9, 17, 30):
    pb1.location = [rnd.uniform(-0.3, 0.3) for _ in range(3)]
    pb1.rotation_euler = [rnd.uniform(-1, 1) for _ in range(3)]
    pb1.scale = [rnd.uniform(0.8, 1.2) for _ in range(3)]
    for p in ("location", "rotation_euler", "scale"):
        pb1.keyframe_insert(p, frame=f, group=pb1.name)
    pb2.rotation_quaternion = Quaternion((1, rnd.uniform(-.5, .5), rnd.uniform(-.5, .5), rnd.uniform(-.5, .5))).normalized()
    pb2.location = [rnd.uniform(-0.2, 0.2) for _ in range(3)]
    pb2.keyframe_insert("rotation_quaternion", frame=f, group=pb2.name)
    pb2.keyframe_insert("location", frame=f, group=pb2.name)
# easing on the .L side, so we also check that handles are mirrored
bag = core.channelbag(rig)
for pb in rig.pose.bones:
    pb.select = pb.name.endswith(".L")
for fc in bag.fcurves:
    for k in fc.keyframe_points:
        k.select_control_point = True
check("setup: easing applied on .L", bpy.ops.nakan_motion.easy_ease(side="BOTH", influence=60) == {"FINISHED"})
# the .R side already has some flat keys, like in a real rig
pr = rig.pose.bones["CTR wing_001.R"]
pr.keyframe_insert("location", frame=1, group=pr.name)
pr.keyframe_insert("location", frame=17, group=pr.name)


def pick(side):
    """Select the bones, channels and keys of one side (like clicking them in the editor)."""
    for pb in rig.pose.bones:
        pb.select = pb.name.endswith(side)
    for fc in bag.fcurves:
        on = fc.data_path.split('"')[1].endswith(side)
        fc.select = on
        if fc.group:
            fc.group.select = on
        for k in fc.keyframe_points:
            k.select_control_point = on


def only_channels(side):
    pick(side)
    for fc in bag.fcurves:
        for k in fc.keyframe_points:
            k.select_control_point = False


def worst_mirror(frames):
    S = Matrix.Diagonal((-1, 1, 1, 1))
    w = 0.0
    for f in frames:
        sc.frame_set(f)
        for n in ("CTR wing_001", "CTR wing_002"):
            L = rig.pose.bones[n + ".L"].matrix
            Rm = rig.pose.bones[n + ".R"].matrix
            want = S @ L @ S
            w = max(w, max(abs(want[i][j] - Rm[i][j]) for i in range(4) for j in range(4)))
    return w


frames = [1, 3, 5, 9, 13, 17, 23, 27, 30]

# 1. copy .L, pick the .R channels, Paste Flipped at the same frames
pick(".L")
bpy.ops.nakan_motion.copy_keys()
only_channels(".R")
bpy.ops.nakan_motion.paste_keys(flipped=True, at_playhead=False)
w = worst_mirror(frames)
check("Paste Flipped: .R is the exact mirror of .L on every frame (easing included)", w < 1e-4, w)
r_loc = [fc for fc in bag.fcurves if fc.data_path.endswith('wing_001.R"].location')]
check("Paste Flipped: the keys already in that range are replaced",
      all(len(fc.keyframe_points) == 4 for fc in r_loc), [len(fc.keyframe_points) for fc in r_loc])

# 2. no channel picked: goes straight to the mirror pair, creating the curves
for fc in list(bag.fcurves):
    if ".R" in fc.data_path:
        bag.fcurves.remove(fc)
pick(".L")
bpy.ops.nakan_motion.copy_keys()
for fc in bag.fcurves:
    fc.select = False
    if fc.group:
        fc.group.select = False
bpy.ops.nakan_motion.paste_keys(flipped=True, at_playhead=False)
w = worst_mirror(frames)
check("Paste Flipped with nothing picked: creates the .R curves and mirrors", w < 1e-4, w)

# 3. at the playhead
pick(".L")
bpy.ops.nakan_motion.copy_keys()
only_channels(".R")
sc.frame_current = 40
bpy.ops.nakan_motion.paste_keys(flipped=True, at_playhead=True)
xs = sorted({round(k.co[0], 3) for fc in bag.fcurves if ".R" in fc.data_path for k in fc.keyframe_points})
check("Paste Flipped at the playhead (first key on frame 40)", xs == [1, 9, 17, 30, 40, 48, 56, 69], xs)

# 4. back from .R to .L also works (flip_name both ways)
pick(".R")
for fc in bag.fcurves:
    for k in fc.keyframe_points:
        k.select_control_point = ".R" in fc.data_path and k.co[0] < 35
bpy.ops.nakan_motion.copy_keys()
only_channels(".L")
before = worst_mirror(frames)
bpy.ops.nakan_motion.paste_keys(flipped=True, at_playhead=False)
check("Paste Flipped from .R back to .L keeps the mirror", worst_mirror(frames) < 1e-4 and before < 1e-4)

# 5. plain Paste from one bone onto another bone's channels keeps the values
pl = [fc for fc in bag.fcurves if fc.data_path.endswith('wing_001.L"].location') and fc.array_index == 0][0]
vals = [round(k.co[1], 6) for k in pl.keyframe_points]
pick(".L")
for fc in bag.fcurves:
    if "wing_001.L" not in fc.data_path:
        for k in fc.keyframe_points:
            k.select_control_point = False
bpy.ops.nakan_motion.copy_keys()
only_channels(".R")
for pb in rig.pose.bones:
    pb.select = pb.name == "CTR wing_001.R"
for fc in bag.fcurves:
    fc.select = "wing_001.R" in fc.data_path
    if fc.group:
        fc.group.select = fc.group.name == "CTR wing_001.R"
bpy.ops.nakan_motion.paste_keys(flipped=False, at_playhead=False)
pr0 = [fc for fc in bag.fcurves if fc.data_path.endswith('wing_001.R"].location') and fc.array_index == 0][0]
got = [round(k.co[1], 6) for k in pr0.keyframe_points if k.co[0] < 35]
check("Paste (not flipped) onto another bone keeps the values", got == vals, (got, vals))
w2 = [fc for fc in bag.fcurves if "wing_002.R" in fc.data_path and fc.data_path.endswith("location") and fc.array_index == 0][0]
check("Paste (not flipped) leaves the bones not picked alone",
      all(k.co[0] != 1 or abs(k.co[1] - vals[0]) > 1e-6 for k in w2.keyframe_points))

# 7. the real case: .R keys selected (not the channels), plus a stray channel picked
for fc in list(bag.fcurves):
    if ".R" in fc.data_path:
        for k in list(fc.keyframe_points)[1:]:
            fc.keyframe_points.remove(fc.keyframe_points[1])
pick(".L")
bpy.ops.nakan_motion.copy_keys()
for pb in rig.pose.bones:
    pb.select = False
for fc in bag.fcurves:
    fc.select = False
    if fc.group:
        fc.group.select = False
    for k in fc.keyframe_points:
        k.select_control_point = ".R" in fc.data_path
check("Paste Flipped onto selected .R keys: done", bpy.ops.nakan_motion.paste_keys(flipped=True, at_playhead=False) == {"FINISHED"})
check("Paste Flipped onto selected .R keys: exact mirror", worst_mirror(frames) < 1e-4, worst_mirror(frames))
pick(".L")
bpy.ops.nakan_motion.copy_keys()
for fc in list(bag.fcurves):
    if ".R" in fc.data_path:
        bag.fcurves.remove(fc)
for fc in bag.fcurves:
    for k in fc.keyframe_points:
        k.select_control_point = False
    fc.select = fc.data_path.endswith('wing_001.L"].scale') and fc.array_index == 0
check("Paste Flipped with an unrelated channel picked: goes to the mirror bone",
      bpy.ops.nakan_motion.paste_keys(flipped=True, at_playhead=False) == {"FINISHED"} and worst_mirror(frames) < 1e-4)

# 6. undo-friendly: nothing copied → Paste is disabled
mt.tools._clip["keys"] = None
check("Paste is disabled before anything is copied", not bpy.ops.nakan_motion.paste_keys.poll())

passed = sum(1 for r in R if r[1])
print("RESULT " + json.dumps({"passed": passed, "failed": len(R) - passed, "fails": [r for r in R if not r[1]],
                              "names": [r[0] for r in R]}))
