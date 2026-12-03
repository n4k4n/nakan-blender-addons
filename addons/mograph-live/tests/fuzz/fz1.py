import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
src = grid_source(); out = generate(src)
src2 = grid_source(4, 4, "Grid2"); src2.location = (0, 0, 3); out2 = generate(src2)
bpy.context.view_layer.objects.active = out
# recursos
img = bpy.data.images.new("im", 16, 16); px = np.random.rand(16*16*4).astype(np.float32); img.pixels.foreach_set(px)
fn = os.path.join(S, "b.wav")
aud.Sound.sine(440, 48000).limit(0, 2).write(fn, 48000, aud.CHANNELS_MONO, aud.FORMAT_S16, aud.CONTAINER_WAV, aud.CODEC_PCM)
snd = bpy.data.sounds.load(fn)
bpy.ops.mesh.primitive_uv_sphere_add(radius=1.5); geo = bpy.context.object
vg = geo.vertex_groups.new(name="g"); vg.add([v.index for v in geo.data.vertices if v.co.z > 0], 1.0, "REPLACE")
bpy.ops.curve.primitive_bezier_circle_add(radius=2); crv = bpy.context.object
bpy.context.view_layer.objects.active = out
kinds = [k for k, *_ in props.EFFECTOR_KINDS]
shapes = [k for k, *_ in props.FALLOFF_SHAPES]
def setup_eff(e):
    k = e.kind
    if k == "SHADER": e.image = img
    if k == "SOUND": e.sound = snd
    if k == "INHERIT": e.target = out2
    if k in ("PLAIN","RANDOM","NOISE","STEP","FORMULA","TIME","SOUND","VOLUME","SHADER"): e.position = (0, 0, 1); e.rotation = (0.3, 0, 0.5)
    if k == "GN":
        with ov(out): bpy.ops.nakan_mograph.gnfx_new()
def setup_fall(f):
    sh = f.shape
    if sh == "TEXTURE": f.image = img
    if sh in ("GEOMETRY", "VERTEX_MAP"): f.empty = geo; f.vertex_group = "g"
    if sh == "CURVE": f.empty = crv
    if sh == "PAINT":
        ids = paint._clone_ids(out); paint.set_map(out, f.paint_key, ids[::2], np.ones(len(ids[::2])))
cnt = 0
for k in kinds:
    for sh in shapes:
        clear(out)
        try:
            e = eff(out, k); setup_eff(e)
            if k == "GROUP":
                e2 = eff(out, "PLAIN"); e2.position = (0,0,1); out.nakan_mograph.effector_index = 0
            if k == "REEFFECTOR":
                pass
            f = fall(out, sh); setup_fall(f)
            if k == "REEFFECTOR":   # coloca um Plain antes
                pe = eff(out, "PLAIN"); pe.position = (0,0,1)
                with ov(out):
                    out.nakan_mograph.effector_index = len(out.nakan_mograph.effectors) - 1
                    bpy.ops.nakan_mograph.effector_move(direction="UP")
        except Exception as ex:
            bug(f"setup {k}/{sh}", ex); continue
        for fr in (1, 2, 40, 3):
            sc.frame_set(fr)
            check(out, f"{k}/{sh}@{fr}")
        cnt += 1
print("combos", cnt, "bugs", len(BUGS))
