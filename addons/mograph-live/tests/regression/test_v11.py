import sys, os, numpy as np
sys.path.insert(0, (__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/../.."))
import bpy, bmesh, aud
bpy.ops.wm.read_factory_settings(use_empty=True)
import nakan_mograph_live as A
A.register()
from nakan_mograph_live import runtime, marker
S = os.path.dirname(os.path.abspath(__file__))
sc = bpy.context.scene
# fonte: grid 6x6 de cubos via GN
me = bpy.data.meshes.new("s"); src = bpy.data.objects.new("Grid", me); sc.collection.objects.link(src)
t = bpy.data.node_groups.new("G", "GeometryNodeTree"); t.is_modifier = True
t.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
t.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
N, L = t.nodes, t.links
go = N.new("NodeGroupOutput"); g = N.new("GeometryNodeMeshGrid")
g.inputs["Vertices X"].default_value = 6; g.inputs["Vertices Y"].default_value = 6
g.inputs["Size X"].default_value = 5; g.inputs["Size Y"].default_value = 5
cube = N.new("GeometryNodeMeshCube"); cube.inputs["Size"].default_value = (0.2,) * 3
iop = N.new("GeometryNodeInstanceOnPoints")
L.new(g.outputs[0], iop.inputs["Points"]); L.new(cube.outputs[0], iop.inputs["Instance"]); L.new(iop.outputs[0], go.inputs[0])
src.modifiers.new("GN", "NODES").node_group = t
bpy.context.view_layer.objects.active = src; src.select_set(True)
sc.nakan_mograph.source_type = "OBJECT"
bpy.ops.nakan_mograph.generate()
out = bpy.context.view_layer.objects.active; s = out.nakan_mograph
def P(): return runtime.rt(out).last_pos
def eff(kind):
    with bpy.context.temp_override(object=out, active_object=out):
        bpy.ops.nakan_mograph.effector_add(kind=kind)
    return s.effectors[-1]
def clear():
    while len(s.effectors): s.effectors.remove(0)
def fall(shape):
    with bpy.context.temp_override(object=out, active_object=out):
        bpy.ops.nakan_mograph.falloff_add(shape=shape)
    return s.effectors[s.effector_index].falloffs[-1]
rest = runtime.rt(out).pipeline.clones.rest_pos.copy()
clear()
# ---- Spline
e = eff("SPLINE"); runtime.write_live(out)
cu = e.target
pl = __import__("nakan_mograph_live.extras", fromlist=["x"]).curve_polyline(out, cu)[1]
r = np.linalg.norm(P() - np.array(cu.location), axis=1)
print("spline closed", pl.closed, "radius mean/std", round(r.mean(), 3), round(r.std(), 3), "n", len(P()))
p0 = P().copy(); e.spline_offset = 0.25; runtime.write_live(out)
print("spline offset moved", round(float(np.linalg.norm(P() - p0, axis=1).mean()), 3))
e.spline_mode = "NEAREST"; e.spline_offset = 0; runtime.write_live(out)
r = np.linalg.norm(P() - np.array(cu.location), axis=1); print("nearest radius std", round(r.std(), 4))
clear()
# ---- Volume
e = eff("VOLUME"); runtime.write_live(out)
moved = np.linalg.norm(P() - rest, axis=1) > 1e-4
print("volume moved", int(moved.sum()), "of", len(rest))
clear()
# ---- Group
e1 = eff("GROUP"); e1.group_size = 1; e1.strength = 0.5
e2 = eff("PLAIN"); e2.position = (0, 0, 1)
e3 = eff("PLAIN"); e3.position = (0, 0, 1)
runtime.write_live(out)
print("group dz", round(float((P() - rest)[:, 2].mean()), 3), "(expect 1.5)")
clear()
# ---- Sound: gera wav com seno a cada meio segundo
fn = os.path.join(S, "beep.wav")
tone = aud.Sound.sine(220, 48000).limit(0, 0.5).join(aud.Sound.silence(48000).limit(0, 0.5)).join(aud.Sound.sine(1760, 48000).limit(0, 0.5))
tone.write(fn, 48000, aud.CHANNELS_MONO, aud.FORMAT_S16, aud.CONTAINER_WAV, aud.CODEC_PCM)
snd = bpy.data.sounds.load(fn)
e = eff("SOUND"); e.sound = snd; e.sound_start = 1; e.position = (0, 0, 1); e.scale = (1, 1, 1); e.sound_smooth = 0
for f in (5, 18, 30):
    sc.frame_set(f); runtime.write_live(out)
    print("sound frame", f, "dz", round(float((P() - rest)[:, 2].mean()), 3))
e.sound_mode = "SPECTRUM"
sc.frame_set(5); runtime.write_live(out); dz5 = (P() - rest)[:, 2]
sc.frame_set(30); runtime.write_live(out); dz30 = (P() - rest)[:, 2]
print("spectrum low band peak idx", int(np.argmax(dz5)), "high band peak idx", int(np.argmax(dz30)), "n", len(dz5))
clear(); sc.frame_set(1)
# ---- Fields: Radial, Vertex Map, Curve
e = eff("PLAIN"); e.position = (0, 0, 1)
f = fall("RADIAL"); f.angle = np.pi; f.softness = 0.0
runtime.write_live(out)
up = (P() - rest)[:, 2] > 0.5
print("radial half", int(up.sum()), "of", len(rest), "all up y>=0?", bool(np.all(rest[up, 1] >= -1e-6 - 0.3)))
e.falloffs.remove(0)
# vertex map: plano com grupo pesando x>0
pm = bpy.data.meshes.new("pl"); bm = bmesh.new(); bmesh.ops.create_grid(bm, x_segments=10, y_segments=10, size=3); bm.to_mesh(pm); bm.free()
po = bpy.data.objects.new("VM", pm); sc.collection.objects.link(po)
vg = po.vertex_groups.new(name="right")
for v in pm.vertices:
    if v.co.x > 0: vg.add([v.index], 1.0, "REPLACE")
f = fall("VERTEX_MAP"); f.empty = po; f.vertex_group = "right"; runtime.write_live(out)
up = (P() - rest)[:, 2] > 0.5
print("vertex map up", int(up.sum()), "x>0 all", bool(np.all(rest[up, 0] > 0)))
e.falloffs.remove(0)
f = fall("CURVE"); f.empty = bpy.data.objects[s.name if False else out.name + " Spline"] if (out.name + " Spline") in bpy.data.objects else None
f.curve_mode = "ALONG"; runtime.write_live(out)
dz = (P() - rest)[:, 2]
print("curve along range", round(float(dz.min()), 2), round(float(dz.max()), 2))
f.curve_mode = "DISTANCE"; f.distance = 0.5; runtime.write_live(out)
print("curve distance some", int(((P() - rest)[:, 2] > 0.01).sum()))
e.falloffs.remove(0)
# ---- image sequence on Texture field
seqdir = os.path.join(S, "seq"); os.makedirs(seqdir, exist_ok=True)
for k in (1, 2, 3):
    im = bpy.data.images.new(f"f{k}", 8, 8)
    px = np.zeros((8, 8, 4), np.float32); px[..., 3] = 1
    if k == 2: px[..., :3] = 1.0
    im.pixels.foreach_set(px.ravel()); im.filepath_raw = os.path.join(seqdir, f"img_{k:04d}.png"); im.file_format = "PNG"; im.save()
    bpy.data.images.remove(im)
img = bpy.data.images.load(os.path.join(seqdir, "img_0001.png")); img.source = "SEQUENCE"
f = fall("TEXTURE"); f.image = img
for fr in (1, 2, 3):
    sc.frame_set(fr); runtime.write_live(out)
    print("sequence frame", fr, "dz", round(float((P() - rest)[:, 2].mean()), 2))
e.falloffs.remove(0)
clear(); sc.frame_set(1)
# ---- GN data: velocity, progress, Clone Info / Nearest Clone
e = eff("PLAIN"); e.position = (0, 0, 0)
e.keyframe_insert("position", frame=1); e.position = (0, 0, 2.4); e.keyframe_insert("position", frame=25)
for fr in (1, 2, 3):
    sc.frame_set(fr); runtime.write_live(out)
pt = runtime.passthrough(runtime.rt(out))
print("attrs", sorted(k for k in pt if not k.startswith("w_")), "vz", round(float(pt["velocity"][:, 2].mean()), 3),
      "speed", round(float(pt["speed"].mean()), 3))
inh_mesh = bpy.data.meshes.new("tg"); bm = bmesh.new(); bmesh.ops.create_icosphere(bm, subdivisions=2, radius=2); bm.to_mesh(inh_mesh); bm.free()
tg = bpy.data.objects.new("TG", inh_mesh); sc.collection.objects.link(tg)
ei = eff("INHERIT"); ei.target = tg; ei.strength = 0.4
runtime.write_live(out)
pt = runtime.passthrough(runtime.rt(out)); print("progress", round(float(pt["progress"].mean()), 3))
# outro objeto lê com Clone Info: pontos no grid, set position = Position do clone
rm = bpy.data.meshes.new("r"); rd = bpy.data.objects.new("Reader", rm); sc.collection.objects.link(rd)
t2 = bpy.data.node_groups.new("R", "GeometryNodeTree"); t2.is_modifier = True
t2.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
t2.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
N, L = t2.nodes, t2.links
go2 = N.new("NodeGroupOutput")
pts = N.new("GeometryNodePoints"); pts.inputs["Count"].default_value = 36
ci = N.new("GeometryNodeGroup"); ci.node_tree = marker.get_info()
ci.inputs["MoGraph Object"].default_value = out
ci.inputs["Attribute"].default_value = runtime.weight_attr_name(ei.name)
sp = N.new("GeometryNodeSetPosition")
L.new(pts.outputs[0], sp.inputs["Geometry"]); L.new(ci.outputs["Position"], sp.inputs["Position"])
st = N.new("GeometryNodeStoreNamedAttribute"); st.data_type = "FLOAT"; st.domain = "POINT"; st.inputs["Name"].default_value = "prog"
L.new(sp.outputs[0], st.inputs["Geometry"]); L.new(ci.outputs["Progress"], st.inputs["Value"])
st2 = N.new("GeometryNodeStoreNamedAttribute"); st2.data_type = "INT"; st2.domain = "POINT"; st2.inputs["Name"].default_value = "cnt"
L.new(st.outputs[0], st2.inputs["Geometry"]); L.new(ci.outputs["Count"], st2.inputs["Value"])
st3 = N.new("GeometryNodeStoreNamedAttribute"); st3.data_type = "FLOAT"; st3.domain = "POINT"; st3.inputs["Name"].default_value = "wv"
L.new(st2.outputs[0], st3.inputs["Geometry"]); L.new(ci.outputs["Attribute Value"], st3.inputs["Value"])
L.new(st3.outputs[0], go2.inputs[0])
rd.modifiers.new("GN", "NODES").node_group = t2
dg = bpy.context.evaluated_depsgraph_get()
gs = bpy.types.GeometrySet.from_evaluated_object(rd.evaluated_get(dg))
pc = gs.pointcloud
co = np.empty(len(pc.points) * 3, np.float32); pc.attributes["position"].data.foreach_get("vector", co)
pr = np.empty(len(pc.points), np.float32); pc.attributes["prog"].data.foreach_get("value", pr)
cn = np.empty(len(pc.points), np.int32); pc.attributes["cnt"].data.foreach_get("value", cn)
wv = np.empty(len(pc.points), np.float32); pc.attributes["wv"].data.foreach_get("value", wv)
M = np.array(out.matrix_world)
lp = P() @ M[:3, :3].T + M[:3, 3]
print("clone info pos err", float(np.abs(co.reshape(-1, 3) - lp).max()), "progress", round(float(pr.mean()), 3),
      "count", int(cn[0]), "attr", round(float(wv.mean()), 3))
ng = N.new("GeometryNodeGroup"); ng.node_tree = marker.get_nearest(); ng.inputs["MoGraph Object"].default_value = out
st4 = N.new("GeometryNodeStoreNamedAttribute"); st4.data_type = "FLOAT"; st4.domain = "POINT"; st4.inputs["Name"].default_value = "dist"
L.new(st3.outputs[0], st4.inputs["Geometry"]); L.new(ng.outputs["Distance"], st4.inputs["Value"]); L.new(st4.outputs[0], go2.inputs[0])
dg = bpy.context.evaluated_depsgraph_get()
gs = bpy.types.GeometrySet.from_evaluated_object(rd.evaluated_get(dg)); pc = gs.pointcloud
dd = np.empty(len(pc.points), np.float32); pc.attributes["dist"].data.foreach_get("value", dd)
print("nearest dist max (points sit on clones)", float(dd.max()))
# bake keeps the new attributes
s.bake_start, s.bake_end = 1, 5
with bpy.context.temp_override(object=out, active_object=out):
    print(bpy.ops.nakan_mograph.bake())
print("bake attrs", [a.name for a in s.bake_mesh.attributes if a.name in ("velocity", "progress", "rest_position", "clone_id")])
# ---- trails (bake on: lê do bake)
s.trail_frames = 4
dg = bpy.context.evaluated_depsgraph_get(); sc.frame_set(5)
gs = bpy.types.GeometrySet.from_evaluated_object(out.evaluated_get(bpy.context.evaluated_depsgraph_get()))
cv = gs.curves
print("baked trails curves", None if cv is None else (len(cv.curves), len(cv.points)))
with bpy.context.temp_override(object=out, active_object=out):
    bpy.ops.nakan_mograph.clear_bake()
for fr in (10, 11, 12, 13, 14, 15):
    sc.frame_set(fr); runtime.write_live(out)
gs = bpy.types.GeometrySet.from_evaluated_object(out.evaluated_get(bpy.context.evaluated_depsgraph_get()))
cv = gs.curves
print("live trails", None if cv is None else (len(cv.curves), len(cv.points)), "live mesh verts", len(s.live_mesh.vertices))
co = np.empty(len(cv.points) * 3, np.float32); cv.attributes["position"].data.foreach_get("vector", co)
age = np.empty(len(cv.points), np.float32); cv.attributes["trail_age"].data.foreach_get("value", age)
print("trail z (curve 0)", np.round(co.reshape(-1, 3)[:5, 2], 3), "age", np.round(age[:5], 2))
inst = gs.instances_pointcloud(); print("instances", len(inst.points))
