"""Test battery for Nakan Motion Tools, run inside an open Blender with a Dope Sheet area:

    exec(open("test_motion_tools.py").read()); result = run_all()

Everything happens in a temporary scene "NMT_QA" that is removed at the end, and the
Dope Sheet settings that the tests change are put back."""

import ctypes
import math
import random
import sys
import time

import bpy

PKG = next(k for k in sys.modules if k.endswith(".nakan_motion_tools") or k == "nakan_motion_tools")
core = sys.modules[PKG + ".core"]
tools = sys.modules[PKG + ".tools"]
rows = sys.modules[PKG + ".rows"]
rowfx = sys.modules[PKG + ".rowfx"]
dna = sys.modules[PKG + ".dna"]

RESULTS = []


def check(name, ok, info=""):
    RESULTS.append((name, bool(ok), str(info)[:300]))
    return ok


# ------------------------------------------------------------------ helpers
def ds_area():
    win = bpy.context.window_manager.windows[0]
    for a in win.screen.areas:
        if a.type == "DOPESHEET_EDITOR" and a.spaces.active.mode != "TIMELINE":
            return win, a
    raise RuntimeError("open a Dope Sheet")


def ctx():
    win, area = ds_area()
    reg = next(r for r in area.regions if r.type == "WINDOW")
    return dict(window=win, area=area, region=reg, space_data=area.spaces.active, screen=win.screen)


def redraw(n=1):
    win, area = ds_area()
    for _ in range(n):
        area.tag_redraw()
        bpy.ops.wm.redraw_timer(type="DRAW_WIN", iterations=1)


def setbit(ptr, struct, field, bit, on):
    off, typ = dna.offsets()[struct][field]
    ct = dna._CT[typ]
    v = ct.from_address(ptr + off)
    v.value = (v.value | bit) if on else (v.value & ~bit)


def key(idb, path, idx, frames_vals, group=None):
    for f, v in frames_vals:
        if idx is None:
            setattr_path(idb, path, v)
            idb.keyframe_insert(path, frame=f, group=group) if group else idb.keyframe_insert(path, frame=f)
        else:
            arr = getattr_path(idb, path)
            arr[idx] = v
            idb.keyframe_insert(path, index=idx, frame=f, group=group) if group else idb.keyframe_insert(path, index=idx, frame=f)


def getattr_path(idb, path):
    return idb.path_resolve(path)


def setattr_path(idb, path, v):
    if "." in path or "[" in path:
        head, _, tail = path.rpartition(".")
        setattr(idb.path_resolve(head), tail, v)
    else:
        setattr(idb, path, v)


def fcurves_of(idb):
    return core.id_fcurves(idb)


def select_keys(idb, which=None):
    for fc in fcurves_of(idb):
        for i, kp in enumerate(fc.keyframe_points):
            kp.select_control_point = which is None or i in which
            kp.select_left_handle = kp.select_right_handle = False


def deselect_all(scene):
    ids = [scene, scene.world] + list(bpy.data.materials) + list(bpy.data.node_groups)
    for ob in scene.objects:
        ids += [ob, ob.data, getattr(ob.data, "shape_keys", None)]
    for idb in ids:
        if idb is not None and getattr(idb, "animation_data", None):
            for fc in fcurves_of(idb):
                for kp in fc.keyframe_points:
                    kp.select_control_point = kp.select_left_handle = kp.select_right_handle = False


def sample(fc, a, b, n=60):
    return [fc.evaluate(a + (b - a) * k / n) for k in range(n + 1)]


def op(name, **kw):
    with bpy.context.temp_override(**ctx()):
        core.invalidate()
        return getattr(bpy.ops.nakan_motion, name)(**kw)


# ------------------------------------------------------------------ scene
def build_scene():
    sc = bpy.data.scenes.new("NMT_QA")
    win, area = ds_area()
    win.scene = sc
    sc.frame_start, sc.frame_end = 1, 120
    col = sc.collection
    import bmesh

    def mesh_ob(name, loc):
        me = bpy.data.meshes.new(name)
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1)
        bm.to_mesh(me)
        bm.free()
        ob = bpy.data.objects.new(name, me)
        col.objects.link(ob)
        ob.location = loc
        return ob

    obs = {}
    for k, name in enumerate(["Cube 10", "Cube 2", "cube 1"]):
        ob = mesh_ob(name, (k * 3, 0, 0))
        key(ob, "location", 0, [(1, 0), (20, 2), (40, 0)])
        key(ob, "rotation_euler", 2, [(5, 0), (30, 1)])
        obs[name] = ob
    # material with node animation
    ma = bpy.data.materials.new("NMT_Mat")
    ma.use_nodes = True
    ob = obs["Cube 2"]
    ob.data.materials.append(ma)
    ma.diffuse_color = (1, 0, 0, 1)
    key(ma, "diffuse_color", 0, [(1, 1), (30, 0)])
    nt = ma.node_tree
    vn = nt.nodes.new("ShaderNodeValue")
    vn.name = "Val"
    vn.outputs[0].default_value = 0
    nt.keyframe_insert('nodes["Val"].outputs[0].default_value', frame=1)
    vn.outputs[0].default_value = 1
    nt.keyframe_insert('nodes["Val"].outputs[0].default_value', frame=25)
    # shape keys
    ob = obs["cube 1"]
    ob.shape_key_add(name="Basis")
    sk = ob.shape_key_add(name="Up")
    sk.value = 0
    sk.keyframe_insert("value", frame=1)
    sk.value = 1
    sk.keyframe_insert("value", frame=15)
    # mesh data animation is rare: use a camera and a light instead
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
    col.objects.link(cam)
    key(cam.data, "lens", None, [(1, 35), (50, 50)])
    lt = bpy.data.objects.new("Lamp", bpy.data.lights.new("Lamp", "POINT"))
    col.objects.link(lt)
    key(lt.data, "energy", None, [(1, 10), (60, 100)])
    key(lt, "location", 2, [(1, 0), (10, 1)])
    # armature with 3 animated bones
    arm = bpy.data.armatures.new("Rig")
    rig = bpy.data.objects.new("Rig", arm)
    col.objects.link(rig)
    bpy.context.view_layer.objects.active = rig
    with bpy.context.temp_override(**ctx(), active_object=rig, object=rig, selected_objects=[rig]):
        bpy.ops.object.mode_set(mode="EDIT")
        for i, n in enumerate(["Root", "Arm", "Hand"]):
            b = arm.edit_bones.new(n)
            b.head, b.tail = (0, 0, i), (0, 0, i + 1)
        bpy.ops.object.mode_set(mode="OBJECT")
    for n in ["Root", "Arm", "Hand"]:
        pb = rig.pose.bones[n]
        key(pb, "location", 1, [(1, 0), (12, 1), (24, 0)], group=n)
        pb.rotation_mode = "XYZ"
        key(pb, "rotation_euler", 0, [(1, 0), (18, 1)], group=n)
    # hidden object
    hid = mesh_ob("Hidden", (0, 5, 0))
    key(hid, "location", 0, [(1, 0), (9, 1)])
    hid.hide_set(True)
    # world and scene
    if sc.world is None:
        sc.world = bpy.data.worlds.new("NMT_World")
    w = sc.world
    w.color = (0, 0, 0)
    key(w, "color", 0, [(1, 0), (40, 1)])
    key(sc, "gravity", 2, [(1, -9.8), (30, -5)])
    # geometry nodes modifier with an animated node
    gn = bpy.data.node_groups.new("NMT_GN", "GeometryNodeTree")
    gn.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    gn.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    gi = gn.nodes.new("NodeGroupInput")
    go = gn.nodes.new("NodeGroupOutput")
    tr = gn.nodes.new("GeometryNodeTransform")
    tr.name = "Tr"
    gn.links.new(gi.outputs[0], tr.inputs[0])
    gn.links.new(tr.outputs[0], go.inputs[0])
    gn.keyframe_insert('nodes["Tr"].inputs[2].default_value', index=0, frame=1)
    tr.inputs[2].default_value[0] = 2
    gn.keyframe_insert('nodes["Tr"].inputs[2].default_value', index=0, frame=20)
    md = obs["Cube 10"].modifiers.new("GN", "NODES")
    md.node_group = gn
    sc.timeline_markers.new("M1", frame=12)
    for ob in sc.objects:
        ob.select_set(True)
    return sc


def cleanup(sc, prev):
    """Remove only what the tests made: the NMT_QA scene, its objects and their data."""
    win, area = ds_area()
    win.scene = prev
    datas, acts = [], set()

    def act_of(idb):
        ad = getattr(idb, "animation_data", None)
        if ad is not None and ad.action is not None:
            acts.add(ad.action)

    act_of(sc)
    for ob in list(sc.objects):
        act_of(ob)
        if ob.data is not None:
            datas.append(ob.data)
            act_of(ob.data)
            key = getattr(ob.data, "shape_keys", None)
            if key is not None:
                act_of(key)
        for ms in ob.material_slots:
            if ms.material is not None and ms.material.name.startswith("NMT_"):
                act_of(ms.material)
                if ms.material.node_tree is not None:
                    act_of(ms.material.node_tree)
    w = sc.world if sc.world is not None and sc.world.name.startswith("NMT_") else None
    if w is not None:
        act_of(w)
    g = bpy.data.node_groups.get("NMT_GN")
    if g is not None:
        act_of(g)
    for ob in list(sc.objects):
        bpy.data.objects.remove(ob)
    for d in datas:
        try:
            if d.users == 0:
                getattr(bpy.data, {"MESH": "meshes", "CAMERA": "cameras", "LIGHT": "lights",
                                   "ARMATURE": "armatures"}.get(d.id_type, "meshes")).remove(d)
        except (ReferenceError, KeyError, RuntimeError):
            pass
    m = bpy.data.materials.get("NMT_Mat")
    if m is not None:
        bpy.data.materials.remove(m)
    if g is not None:
        bpy.data.node_groups.remove(g)
    bpy.data.scenes.remove(sc)
    if w is not None:
        bpy.data.worlds.remove(w)
    for a in acts:
        try:
            if a.users == 0:
                bpy.data.actions.remove(a)
        except ReferenceError:
            pass


# ------------------------------------------------------------------ expand states
def expanders(sc):
    """(label, setter(on)) for every expand flag in the scene."""
    out = []
    for ob in sc.objects:
        out.append(("ob:" + ob.name, lambda on, p=ob.as_pointer(): setbit(p, "Object", "nlaflag", rows.OB_ADS_COLLAPSED, not on)))
        if ob.animation_data:
            out.append(("adt:" + ob.name, lambda on, p=ob.animation_data.as_pointer(): setbit(p, "AnimData", "flag", rows.ADT_UI_EXPANDED, on)))
            for fc in fcurves_of(ob):
                if fc.group is not None:
                    out.append(("grp", lambda on, g=fc.group: setattr(g, "show_expanded", on)))
        sk = getattr(ob.data, "shape_keys", None)
        if sk is not None:
            out.append(("key", lambda on, p=sk.as_pointer(): setbit(p, "Key", "flag", rows.KEY_DS_EXPAND, on)))
        for ms in ob.material_slots:
            if ms.material:
                out.append(("mat", lambda on, p=ms.material.as_pointer(): setbit(p, "Material", "flag", rows.MA_DS_EXPAND, on)))
                if ms.material.node_tree:
                    out.append(("ntree", lambda on, p=ms.material.node_tree.as_pointer(): setbit(p, "bNodeTree", "flag", rows.NTREE_DS_EXPAND, on)))
        spec = rows.DATA_EXPAND.get(ob.type)
        if spec and ob.data is not None:
            out.append(("data:" + ob.name, lambda on, p=ob.data.as_pointer(), s=spec: setbit(p, s[0], s[1], s[2], on)))
    g = bpy.data.node_groups.get("NMT_GN")
    if g:
        out.append(("gn", lambda on, p=g.as_pointer(): setbit(p, "bNodeTree", "flag", rows.NTREE_DS_EXPAND, on)))
    if sc.world:
        out.append(("world", lambda on, p=sc.world.as_pointer(): setbit(p, "World", "flag", rows.WO_DS_EXPAND, on)))
    out.append(("scene", lambda on, p=sc.as_pointer(): setbit(p, "Scene", "flag", rows.SCE_DS_COLLAPSED, not on)))
    if sc.animation_data:
        out.append(("sadt", lambda on, p=sc.animation_data.as_pointer(): setbit(p, "AnimData", "flag", rows.ADT_UI_EXPANDED, on)))
    return out


def layout_now():
    redraw(1)
    c = ctx()
    with bpy.context.temp_override(**c):
        return rows.layout_for(bpy.context, c["area"], c["region"], c["space_data"])


# ------------------------------------------------------------------ tests: rows
def test_rows_random(sc, n=300, seed=7):
    rnd = random.Random(seed)
    sp = ctx()["space_data"]
    ds = sp.dopesheet
    ex = expanders(sc)
    rig = sc.objects["Rig"]
    fails = []
    for it in range(n):
        for _lbl, f in ex:
            f(rnd.random() < 0.6)
        ds.show_summary = rnd.random() < 0.85
        ds.show_expanded_summary = rnd.random() < 0.9
        ds.show_only_selected = rnd.random() < 0.5
        ds.show_hidden = rnd.random() < 0.3
        ds.use_datablock_sort = rnd.random() < 0.8
        for prop in ("show_materials", "show_shapekeys", "show_cameras", "show_lights", "show_worlds",
                     "show_scenes", "show_nodes", "show_modifiers", "show_transforms", "show_armatures"):
            setattr(ds, prop, rnd.random() < 0.85)
        for ob in sc.objects:
            if ob.name != "Hidden":
                ob.select_set(rnd.random() < 0.7)
        for pb in rig.pose.bones:
            pb.select = rnd.random() < 0.6
            pb.hide = rnd.random() < 0.15
        lay, why = layout_now()
        if lay is None:
            fails.append((it, why))
    check("rows: %d random Dope Sheet states match Blender" % n, not fails, fails[:5])


def test_rows_pose_mode(sc):
    rig = sc.objects["Rig"]
    sp = ctx()["space_data"]
    sp.dopesheet.show_only_selected = True
    bpy.context.view_layer.objects.active = rig
    for ob in sc.objects:
        ob.select_set(False)
    with bpy.context.temp_override(**ctx(), active_object=rig, object=rig):
        bpy.ops.object.mode_set(mode="POSE")
    bad = []
    for sel in ([True, False, False], [False, True, True], [True, True, True], [False, False, False]):
        for pb, s in zip(rig.pose.bones, sel):
            pb.select = s
        lay, why = layout_now()
        if lay is None:
            bad.append(why)
    # the tools must see only the selected bones
    for pb, s in zip(rig.pose.bones, [False, True, False]):
        pb.select = s
    deselect_all(sc)
    select_keys(rig)
    with bpy.context.temp_override(**ctx()):
        core.invalidate()
        chans = core.channels(bpy.context)
    bones = {c.bone for c in chans}
    with bpy.context.temp_override(**ctx(), active_object=rig, object=rig):
        bpy.ops.object.mode_set(mode="OBJECT")
    check("rows: pose mode + Only Show Selected match Blender", not bad, bad)
    check("tools: Only Show Selected sees only the selected bones (Blender 5 selection)", bones == {"Arm"}, bones)


def test_rows_action_editor(sc):
    sp = ctx()["space_data"]
    old = sp.mode
    rig = sc.objects["Rig"]
    bpy.context.view_layer.objects.active = rig
    # a second slot in the same Action, used by another object
    other = bpy.data.objects.new("Rig2", None)
    sc.collection.objects.link(other)
    other.animation_data_create()
    other.animation_data.action = rig.animation_data.action
    other.location.x = 1
    other.keyframe_insert("location", index=0, frame=1)
    sp.mode = "ACTION"
    redraw(2)
    bad = []
    rnd = random.Random(3)
    act = rig.animation_data.action
    for it in range(25):
        for s in act.slots:
            s.show_expanded = rnd.random() < 0.7
        for fc in fcurves_of(rig):
            if fc.group:
                fc.group.show_expanded = rnd.random() < 0.5
        sp.dopesheet.show_only_selected = rnd.random() < 0.5
        sp.dopesheet.show_summary = rnd.random() < 0.8
        lay, why = layout_now()
        if lay is None:
            bad.append(why)
    sp.mode = old
    other.animation_data.action = None
    bpy.data.objects.remove(other)
    redraw(2)
    check("rows: Action Editor (25 states) match Blender", not bad, bad[:3])


def _all_open(sc):
    for _l, f in expanders(sc):
        f(True)
    ds = ctx()["space_data"].dopesheet
    ds.show_summary = ds.show_expanded_summary = True
    ds.show_only_selected = False
    ds.show_hidden = False
    for p in ("show_materials", "show_shapekeys", "show_cameras", "show_lights", "show_worlds",
              "show_scenes", "show_nodes", "show_modifiers", "show_transforms", "show_armatures"):
        setattr(ds, p, True)
    for pb in sc.objects["Rig"].pose.bones:
        pb.hide = False


def test_masking_and_guard(sc):
    _all_open(sc)
    lay, why = layout_now()
    if not check("rows: everything open is verified", lay is not None, why):
        return
    c = ctx()
    reg = c["region"]
    got = rowfx._layouts.get(reg.as_pointer())
    check("draw: the overlay is active on this Dope Sheet", got is not None)
    if not got:
        return
    lay, masked = got
    kinds = [r.kind for r in lay.rows]
    expect = {i for i, r in enumerate(lay.rows) if r.is_open_parent and r.kind != "SUMMARY"}
    check("draw: every open parent row is hidden (Summary kept)", masked == expect, (masked ^ expect))
    check("draw: no F-Curve row is hidden", not any(kinds[i] == "FCURVE" for i in masked))

    class Ev:
        def __init__(self, x, y, shift=False):
            self.mouse_region_x, self.mouse_region_y = x, y
            self.shift = shift
            self.ctrl = self.alt = False

    def px(i):
        ymin, ymax = lay.row_y(i)
        x, y = reg.view2d.view_to_region(10.0, (ymin + ymax) / 2, clip=False)
        return x, y

    bad = []
    with bpy.context.temp_override(**c):
        for i in range(len(lay.rows)):
            x, y = px(i)
            if y < 0 or y > reg.height - lay.scrub:
                continue
            hit = rowfx._hit(bpy.context, Ev(x, y))
            if hit != (i in masked):
                bad.append((i, kinds[i], hit))
        x, y = reg.width // 2, reg.height - 3
        scrub_hit = rowfx._hit(bpy.context, Ev(x, y))
    check("click guard: clicks on hidden rows are blocked, others pass", not bad, bad[:5])
    check("click guard: the time scrub bar is never blocked", not scrub_hit)


def _pixels_of_rows(lay, idx, reg, img, area):
    """Count key-colored pixels inside the given rows of the screenshot."""
    W, H = img.size
    th = bpy.context.preferences.themes[0].common.anim
    keycols = [tuple(int(round(c * 255)) for c in th.keyframe[:3]),
               tuple(int(round(c * 255)) for c in th.keyframe_selected[:3])]
    px = list(img.pixels)
    count = {}
    for i in idx:
        ymin, ymax = lay.row_y(i)
        _, y0 = reg.view2d.view_to_region(0, ymin + 3, clip=False)
        _, y1 = reg.view2d.view_to_region(0, ymax - 3, clip=False)
        n = 0
        for yy in range(max(0, y0), min(reg.height - int(lay.scrub) - 2, y1) + 1):
            Y = (reg.y - area.y) + yy
            if not 0 <= Y < H:
                continue
            for xx in range(4, reg.width - 20, 2):
                X = (reg.x - area.x) + xx
                o = (Y * W + X) * 4
                r, g, b = (int(round(px[o + k] * 255)) for k in range(3))
                if any(abs(r - kc[0]) < 18 and abs(g - kc[1]) < 18 and abs(b - kc[2]) < 18 for kc in keycols):
                    n += 1
        count[i] = n
    return count


def test_pixels(sc):
    import os
    import tempfile
    _all_open(sc)
    sc.frame_current = 1
    win, area = ds_area()
    redraw(2)
    path = os.path.join(tempfile.gettempdir(), "nmt_qa.png")
    with bpy.context.temp_override(window=win, area=area, screen=win.screen):
        bpy.ops.screen.screenshot_area(filepath=path)
        bpy.ops.screen.screenshot_area(filepath=path)
    img = bpy.data.images.load(path, check_existing=False)
    try:
        c = ctx()
        reg = c["region"]
        lay, masked = rowfx._layouts[reg.as_pointer()]
        visible = [i for i in range(len(lay.rows))
                   if reg.view2d.view_to_region(0, lay.row_y(i)[1], clip=False)[1] < reg.height - lay.scrub - 4
                   and reg.view2d.view_to_region(0, lay.row_y(i)[0], clip=False)[1] > 4]
        hidden = [i for i in visible if i in masked]
        shown = [i for i in visible if lay.rows[i].kind == "FCURVE"]
        ch = _pixels_of_rows(lay, hidden, reg, img, area)
        cs = _pixels_of_rows(lay, shown, reg, img, area)
        check("pixels: hidden rows show no keyframes (%d rows)" % len(hidden), hidden and all(v == 0 for v in ch.values()), ch)
        check("pixels: F-Curve rows still show their keys (%d rows)" % len(shown), shown and all(v > 0 for v in cs.values()), cs)
    finally:
        bpy.data.images.remove(img)


def test_scales_and_scroll(sc):
    """Rows must line up at other interface scales, keyframe sizes and when scrolled."""
    P = bpy.context.preferences
    keep = (P.view.ui_scale, P.themes[0].dopesheet_editor.keyframe_scale_factor)
    bad = []
    try:
        for ui, kf in ((1.0, 1.0), (1.5, 1.0), (1.25, 1.6), (2.0, 1.0)):
            P.view.ui_scale = ui
            P.themes[0].dopesheet_editor.keyframe_scale_factor = kf
            for scroll in (0, 3):
                _all_open(sc)
                redraw(2)
                c = ctx()
                with bpy.context.temp_override(**c):
                    for _ in range(scroll):
                        bpy.ops.view2d.scroll_down(deltax=0, deltay=40)
                n0 = len(RESULTS)
                test_pixels(sc)
                test_masking_and_guard(sc)
                bad += ["%s/%s/%d: %s %s" % (ui, kf, scroll, r[0], r[2][:60]) for r in RESULTS[n0:] if not r[1]]
                del RESULTS[n0:]
                with bpy.context.temp_override(**c):
                    bpy.ops.view2d.scroll_up(deltax=0, deltay=400)
    finally:
        P.view.ui_scale, P.themes[0].dopesheet_editor.keyframe_scale_factor = keep
        redraw(2)
    check("scales: rows line up at 4 interface scales, 2 key sizes, scrolled or not", not bad, bad[:4])


def test_toggle_off(sc):
    prefs = rowfx._prefs()
    prefs.clean_rows = False
    prefs.object_gaps = False
    redraw(2)
    c = ctx()
    off = rowfx._layouts.get(c["region"].as_pointer()) is None
    prefs.clean_rows = True
    redraw(2)
    on_masked = rowfx._layouts.get(c["region"].as_pointer())
    prefs.object_gaps = True
    check("toggle: both off draws nothing", off)
    check("toggle: Clean Rows alone works", on_masked is not None and len(on_masked[1]) > 0)


def test_perf(sc):
    # many curves: 60 objects x 30 curves
    obs = []
    for k in range(60):
        ob = bpy.data.objects.new("Perf%02d" % k, None)
        sc.collection.objects.link(ob)
        for p in ("location", "rotation_euler", "scale"):
            for i in range(3):
                for f in range(1, 40, 6):
                    getattr(ob, p)[i] = f * 0.1
                    ob.keyframe_insert(p, index=i, frame=f)
        for j in range(21):
            ob["p%d" % j] = 0.0
            ob.keyframe_insert('["p%d"]' % j, frame=1)
            ob["p%d" % j] = 1.0
            ob.keyframe_insert('["p%d"]' % j, frame=30)
        obs.append(ob)
    _all_open(sc)
    lay, why = layout_now()
    c = ctx()
    t = time.perf_counter()
    for _ in range(10):
        with bpy.context.temp_override(**c):
            rows.layout_for(bpy.context, c["area"], c["region"], c["space_data"])
    ms = (time.perf_counter() - t) * 100
    nf = sum(1 for r in lay.rows if r.kind == "FCURVE") if lay else 0
    check("perf: %d visible F-Curves verified" % nf, lay is not None, why)
    check("perf: row layout %.2f ms per redraw" % ms, ms < 8.0, ms)
    for ob in obs:
        if ob.animation_data and ob.animation_data.action:
            bpy.data.actions.remove(ob.animation_data.action)
        bpy.data.objects.remove(ob)


# ------------------------------------------------------------------ tests: tools
def fresh(sc, name, keys=((1, 0.0), (11, 10.0), (21, 0.0))):
    ob = bpy.data.objects.new(name, None)
    sc.collection.objects.link(ob)
    for f, v in keys:
        ob.location.x = v
        ob.keyframe_insert("location", index=0, frame=f)
    ob.select_set(True)
    return ob


def fc0(ob):
    return fcurves_of(ob)[0]


def solo(sc, *keep):
    for ob in sc.objects:
        ob.select_set(ob in keep)
    ds = ctx()["space_data"].dopesheet
    ds.show_only_selected = True
    deselect_all(sc)


def test_tools(sc):
    sp = ctx()["space_data"]
    sp.dopesheet.show_hidden = False
    st = sc.nakan_motion

    # Easy Ease
    a = fresh(sc, "T_Ease")
    solo(sc, a)
    select_keys(a)
    op("easy_ease", side="BOTH")
    kps = fc0(a).keyframe_points
    flat = all(abs(k.handle_left[1] - k.co[1]) < 1e-5 and abs(k.handle_right[1] - k.co[1]) < 1e-5 for k in kps)
    infl = (kps[0].handle_right[0] - kps[0].co[0]) / (kps[1].co[0] - kps[0].co[0])
    check("Easy Ease: speed 0 (flat handles)", flat)
    check("Easy Ease: 33% influence", abs(infl - 1 / 3) < 0.002, infl)
    check("Easy Ease: keys stay in place", [tuple(k.co) for k in kps] == [(1, 0), (11, 10), (21, 0)])

    # Ease In only
    b = fresh(sc, "T_In")
    solo(sc, b)
    select_keys(b, {1})
    before_r = tuple(fc0(b).keyframe_points[1].handle_right)
    op("easy_ease", side="IN")
    k = fc0(b).keyframe_points[1]
    check("Ease In: only the incoming handle changes",
          abs(k.handle_left[1] - 10) < 1e-5 and tuple(k.handle_right) == before_r)

    # Interpolation
    select_keys(b)
    op("interpolation", mode="LINEAR")
    check("Linear button", all(k.interpolation == "LINEAR" for k in fc0(b).keyframe_points))
    op("interpolation", mode="HOLD")
    check("Hold button", all(k.interpolation == "CONSTANT" for k in fc0(b).keyframe_points))

    # Clone
    c = fresh(sc, "T_Clone")
    solo(sc, c)
    select_keys(c)
    sc.frame_current = 50
    orig = sample(fc0(c), 1, 21)
    op("clone", mirror=False)
    f = fc0(c)
    xs = sorted(k.co[0] for k in f.keyframe_points)
    check("Clone: keys copied to the playhead with the same spacing", xs == [1, 11, 21, 50, 60, 70], xs)
    check("Clone: the copy moves the same way", max(abs(p - q) for p, q in zip(orig, sample(f, 50, 70))) < 1e-4)

    # Clone Mirror
    d = fresh(sc, "T_Mirror", ((1, 0.0), (5, 8.0), (21, 10.0)))
    solo(sc, d)
    select_keys(d)
    for k in fc0(d).keyframe_points:
        k.interpolation = "BEZIER"
    op("easy_ease", side="BOTH")
    sc.frame_current = 30
    orig = sample(fc0(d), 1, 21)
    op("clone", mirror=True)
    f = fc0(d)
    back = sample(f, 30, 50)
    check("Clone Mirror: plays back in reverse from the playhead",
          max(abs(p - q) for p, q in zip(orig, reversed(back))) < 1e-3)

    # Time-Reverse
    e = fresh(sc, "T_Rev", ((1, 0.0), (4, 9.0), (21, 10.0)))
    solo(sc, e)
    select_keys(e)
    op("easy_ease", side="OUT")
    orig = sample(fc0(e), 1, 21)
    select_keys(e)
    op("reverse")
    rev = sample(fc0(e), 1, 21)
    check("Time-Reverse: the curve is the same played backwards",
          max(abs(p - q) for p, q in zip(orig, reversed(rev))) < 1e-3)
    check("Time-Reverse: same number of keys", len(fc0(e).keyframe_points) == 3)

    # Align
    g1 = fresh(sc, "T_A1", ((3, 0.0), (13, 1.0)))
    g2 = fresh(sc, "T_A2", ((8, 0.0), (20, 1.0)))
    solo(sc, g1, g2)
    select_keys(g1)
    select_keys(g2)
    sc.frame_current = 40
    op("align", to="PLAYHEAD")
    starts = [fc0(o).keyframe_points[0].co[0] for o in (g1, g2)]
    check("Align Start → playhead (per object)", starts == [40, 40], starts)
    op("align", to="PLAYHEAD_END")
    ends = [fc0(o).keyframe_points[-1].co[0] for o in (g1, g2)]
    check("Align End → playhead", ends == [40, 40], ends)
    fc0(g1).keyframe_points[0].co.x  # noqa
    op("align", to="LEFT")
    starts = [fc0(o).keyframe_points[0].co[0] for o in (g1, g2)]
    check("Align Left", starts[0] == starts[1], starts)
    op("align", to="RIGHT")
    ends = [fc0(o).keyframe_points[-1].co[0] for o in (g1, g2)]
    check("Align Right", ends[0] == ends[1], ends)

    # Delete Static Keys
    h = fresh(sc, "T_Static", ((1, 0.0), (10, 5.0), (20, 5.0), (30, 5.0), (40, 0.0)))
    for k in fc0(h).keyframe_points:
        k.interpolation = "LINEAR"
    solo(sc, h)
    orig = sample(fc0(h), 1, 40, 117)
    op("delete_static")
    after = sample(fc0(h), 1, 40, 117)
    check("Delete Static: removes the key that changes nothing", len(fc0(h).keyframe_points) == 4,
          [tuple(k.co) for k in fc0(h).keyframe_points])
    check("Delete Static: animation identical", max(abs(p - q) for p, q in zip(orig, after)) < 1e-6)

    # Ease Copy / Paste
    i1 = fresh(sc, "T_EC1")
    i2 = fresh(sc, "T_EC2", ((1, 0.0), (21, 5.0), (41, 0.0)))
    solo(sc, i1, i2)
    select_keys(i1, {1})
    op("easy_ease", side="BOTH", influence=70)
    with bpy.context.temp_override(**ctx()):
        src = (core.Seg(fc0(i1), 0, 1).read("in"), core.Seg(fc0(i1), 1, 2).read("out"))
    deselect_all(sc)
    select_keys(i1, {1})
    op("copy_ease")
    deselect_all(sc)
    select_keys(i2, {1})
    op("paste_ease", side="BOTH")
    dst = (core.Seg(fc0(i2), 0, 1).read("in"), core.Seg(fc0(i2), 1, 2).read("out"))
    check("Ease Copy/Paste: influence and speed match",
          all(abs(a - b) < 1e-3 for x, y in zip(src, dst) for a, b in zip(x, y)), (src, dst))
    check("Ease Copy/Paste: keys stay in place", [tuple(k.co) for k in fc0(i2).keyframe_points] == [(1, 0), (21, 5), (41, 0)])

    # Copy / Paste Values
    deselect_all(sc)
    select_keys(i1, {1})
    op("copy_values")
    deselect_all(sc)
    select_keys(i2, {1})
    op("paste_values")
    check("Copy/Paste Values", abs(fc0(i2).keyframe_points[1].co[1] - 10.0) < 1e-6)

    # Time Offset
    j = fresh(sc, "T_Time", ((1, 0.0), (10, 1.0), (20, 0.0)))
    solo(sc, j)
    m = sc.timeline_markers.new("M", frame=15)
    st.time_scope = "VISIBLE"
    st.time_frames = 5
    st.time_markers = True
    sc.frame_current = 10
    op("time_offset", where="AFTER", sign=1)
    xs = [k.co[0] for k in fc0(j).keyframe_points]
    check("Time Offset: keys from the playhead move", xs == [1, 15, 25], xs)
    check("Time Offset: markers move too", m.frame == 20, m.frame)
    op("time_offset", where="BEFORE", sign=-1)
    xs = [k.co[0] for k in fc0(j).keyframe_points]
    check("Time Offset: keys before the playhead move back", xs == [-4, 15, 25], xs)
    sc.timeline_markers.remove(m)

    # Cascade
    cs = [fresh(sc, "T_C%d" % k, ((1, 0.0), (10, 1.0))) for k in range(4)]
    solo(sc, *cs)
    for o in cs:
        select_keys(o)
    st.cascade_order = "NAME"
    st.cascade_frames = 3
    st.cascade_per_item = True
    st.cascade_align = True
    st.cascade_round = True
    st.cascade_reverse = False
    st.cascade_x1, st.cascade_y1, st.cascade_x2, st.cascade_y2 = 0.0, 0.0, 1.0, 1.0
    op("cascade")
    starts = [fc0(o).keyframe_points[0].co[0] for o in cs]
    check("Cascade linear: 3 frames per item", starts == [1, 4, 7, 10], starts)
    op("cascade")
    starts2 = [fc0(o).keyframe_points[0].co[0] for o in cs]
    check("Cascade: clicking again gives the same result", starts2 == starts, starts2)

    # Speed graph model
    k1 = fresh(sc, "T_Speed", ((1, 0.0), (21, 10.0), (41, 0.0)))
    k2 = fresh(sc, "T_Speed2", ((1, 0.0), (21, 10.0), (41, 0.0)))
    solo(sc, k1, k2)
    select_keys(k1, {0, 1})
    select_keys(k2, {0, 1})
    with bpy.context.temp_override(**ctx()):
        core.invalidate()
        mdl = core.build_model(bpy.context)
        ok = mdl.ok
        if ok:
            mdl.apply(0, "out", infl=0.8)
            mdl.apply(0, "in", speed=0.5)
        core.invalidate()
        mdl = core.build_model(bpy.context)
        r_out = mdl.segs[0].read("out")
        r_in = mdl.segs[0].read("in")
    check("Speed graph: model on 2 objects", ok)
    check("Speed graph: influence 80% applied and read back", abs(r_out[0] - 0.8) < 1e-3, r_out)
    check("Speed graph: speed 0.5 applied and read back", abs(r_in[1] - 0.5) < 1e-3, r_in)
    same = all(abs(a - b) < 1e-6 for a, b in zip(sample(fc0(k1), 1, 41), sample(fc0(k2), 1, 41)))
    check("Speed graph: both objects get the same easing", same)
    check("Speed graph: keys never move", [tuple(k.co) for k in fc0(k1).keyframe_points] == [(1, 0), (21, 10), (41, 0)])
    # derivative check: graph speed vs real derivative of the curve
    with bpy.context.temp_override(**ctx()):
        core.invalidate()
        mdl = core.build_model(bpy.context)
        sg = mdl.segs[0]
        us, sps = sg.speed_samples(48)
        samples = list(zip(us.tolist(), sps.tolist()))
    f = fc0(k1)
    avg = 10.0 / 20.0
    errs = []
    for t, v in samples:
        x = 1 + 20 * t
        eps = 1e-3
        dv = (f.evaluate(min(x + eps, 21)) - f.evaluate(max(x - eps, 1))) / (min(x + eps, 21) - max(x - eps, 1))
        errs.append(abs(dv / avg - v))
    check("Speed graph: drawn speed = derivative of the curve", max(errs) < 0.02, max(errs))

    for o in [a, b, c, d, e, g1, g2, h, i1, i2, j, k1, k2] + cs:
        if o.animation_data and o.animation_data.action:
            bpy.data.actions.remove(o.animation_data.action)
        bpy.data.objects.remove(o)


def run_all():
    RESULTS.clear()
    win, area = ds_area()
    prev = win.scene
    sp = area.spaces.active
    ds = sp.dopesheet
    keep = {p: getattr(ds, p) for p in ("show_summary", "show_expanded_summary", "show_only_selected", "show_hidden",
                                         "use_datablock_sort", "show_materials", "show_shapekeys", "show_cameras",
                                         "show_lights", "show_worlds", "show_scenes", "show_nodes", "show_modifiers",
                                         "show_transforms", "show_armatures")}
    keep_mode = sp.mode
    prefs = rowfx._prefs()
    keep_prefs = (prefs.clean_rows, prefs.keep_summary, prefs.object_gaps)
    prefs.clean_rows = prefs.keep_summary = prefs.object_gaps = True
    sp.mode = "DOPESHEET"
    sc = build_scene()
    t0 = time.time()
    try:
        for t in (test_rows_random, test_rows_pose_mode, test_rows_action_editor, test_masking_and_guard,
                  test_pixels, test_scales_and_scroll, test_toggle_off, test_tools, test_perf):
            try:
                t(sc)
            except Exception as ex:
                import traceback
                check(t.__name__ + " crashed", False, traceback.format_exc()[-600:])
    finally:
        cleanup(sc, prev)
        for p, v in keep.items():
            setattr(ds, p, v)
        sp.mode = keep_mode
        prefs.clean_rows, prefs.keep_summary, prefs.object_gaps = keep_prefs
    passed = sum(1 for r in RESULTS if r[1])
    return {"passed": passed, "failed": len(RESULTS) - passed, "seconds": round(time.time() - t0, 1),
            "fails": [r for r in RESULTS if not r[1]], "all": [r[0] for r in RESULTS if r[1]]}
