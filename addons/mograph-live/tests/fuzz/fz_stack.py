import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
# Pilhas aleatórias de 2 a 4 effectors (com falloffs, Follow Clones ligado/desligado, um valor animado).
# Para cada pilha: sem NaN; o mesmo frame dá o mesmo resultado tocando ou pulando; parado, nada treme.
import random
random.seed(int(os.environ.get("NMG_SEED", "7")))
KINDS = ["PLAIN", "RANDOM", "NOISE", "STEP", "PUSH_APART", "DELAY", "SPRING", "VOLUME"]
SHAPES = ["SPHERE", "BOX", "CASCADE", "NOISE", "LINEAR"]
bpy.ops.mesh.primitive_cube_add(size=3, location=(0, 0, 3)); vol = bpy.context.object
src = grid_source(6, 6, "StackSrc"); out = generate(src); s = out.nakan_mograph
TRIALS = int(os.environ.get("NMG_TRIALS", "24"))
for trial in range(TRIALS):
    while len(s.effectors):
        s.effectors.remove(0)
    kinds = [random.choice(KINDS) for _ in range(random.randint(2, 4))]
    tag = f"#{trial} " + "+".join(kinds)
    try:
        bpy.context.view_layer.objects.active = out
        for k in kinds:
            e = eff(out, k)
            e.falloff_follow = random.random() < 0.7
            if k in ("PLAIN", "STEP"):
                e.position = (random.uniform(-2, 2), random.uniform(-2, 2), random.uniform(0, 4))
                e.scale = (random.choice([0.0, 0.5, 1.0, 1.5]),) * 3
            elif k in ("RANDOM", "NOISE"):
                e.position = (1.0, 1.0, 1.0)
            elif k == "PUSH_APART":
                e.distance = random.choice([0.05, 0.2, 0.5]); e.stabilize = random.choice([0.0, 0.5])
            elif k == "VOLUME":
                e.target = vol; e.position = (0, 0, 0); e.scale = (0.0, 0.0, 0.0)
            if k not in ("VOLUME",) and random.random() < 0.6:
                fo = fall(out, random.choice(SHAPES))
                if fo.shape == "CASCADE":
                    fo.cascade_mode = "OFFSET"; fo.cascade_order = random.choice(["ID", "RANDOM", "FALLOFF"])
                    fo.cascade_offset = 0.0; fo.keyframe_insert("cascade_offset", frame=1)
                    fo.cascade_offset = 1.0; fo.keyframe_insert("cascade_offset", frame=20)
                elif fo.empty is not None:
                    fo.empty.empty_display_size = 2.0
                    fo.empty.location = (random.uniform(-2, 2), 0, random.uniform(0, 3))
        movers = [e for e in s.effectors if e.kind in ("PLAIN", "RANDOM", "NOISE", "STEP")]
        if not movers:                       # garante movimento: um Plain no topo que sobe e desce
            e0 = eff(out, "PLAIN"); e0.position = (0.0, 0.0, 3.0); e0.falloff_follow = True
            s.effectors.move(len(s.effectors) - 1, 0); e0 = s.effectors[0]
            tag += " (+PLAIN)"
        else:
            e0 = movers[0]
            while len(e0.falloffs):          # o effector animado age em todos (o sorteio pode pôr a caixa longe)
                fo = e0.falloffs[0]
                if fo.empty is not None:
                    bpy.data.objects.remove(fo.empty, do_unlink=True)
                e0.falloffs.remove(0)
        if e0.kind == "NOISE":
            e0.noise_w = 0.0; e0.keyframe_insert("noise_w", frame=1); e0.noise_w = 3.0; e0.keyframe_insert("noise_w", frame=30)
        else:
            e0.strength = 0.0; e0.keyframe_insert("strength", frame=1); e0.strength = 1.0; e0.keyframe_insert("strength", frame=25)
        bpy.context.view_layer.update()
        runtime.mark_dirty(out, user_edit=False)
        r = runtime.rt(out); r.edit_t = 0.0
        sc.frame_set(1)
        first = None
        for fr in range(1, 31):
            sc.frame_set(fr)
            if not np.isfinite(r.last_pos).all() or not np.isfinite(r.last_scl).all() or not np.isfinite(r.last_rot).all():
                bug(f"{tag} NaN at frame {fr}"); break
            if fr == 1:
                first = r.last_pos.copy()
        moved = float(np.abs(r.last_pos - first).max())
        played = r.last_pos.copy(); played_s = r.last_scl.copy()
        sc.frame_set(4); sc.frame_set(30)
        dj = max(float(np.abs(played - r.last_pos).max()), float(np.abs(played_s - r.last_scl).max()))
        sc.frame_set(29); sc.frame_set(30); again = r.last_pos.copy()
        dr = float(np.abs(again - played).max())
        print(f"{tag:55s} follow={[int(e.falloff_follow) for e in s.effectors]} moved {moved:.2f} play/jump {dj:.2e} replay {dr:.2e}")
        if moved < 1e-6:
            bug(f"{tag} nothing animated (test setup)")
        if dj > 1e-4:
            bug(f"{tag} frame 30 differs played vs jumped ({dj:.3g})")
        if dr > 1e-4:
            bug(f"{tag} frame 30 differs on replay ({dr:.3g})")
        for e in s.effectors:
            for fo in list(e.falloffs):
                if fo.empty is not None:
                    bpy.data.objects.remove(fo.empty, do_unlink=True)
            e.animation_data_clear() if hasattr(e, "animation_data_clear") else None
        if out.animation_data:
            out.animation_data_clear()
    except Exception as ex:
        bug(tag, ex)
print("BUGS", len(BUGS))
