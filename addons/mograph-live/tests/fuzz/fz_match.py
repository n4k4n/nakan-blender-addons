import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
# Inheritance > Match: Nearest — Suzanne cheio de clones vira uma esfera cheia (mesmo lugar relativo)
def apply(ob):
    for o in bpy.context.view_layer.objects: o.select_set(False)
    bpy.context.view_layer.objects.active = ob; ob.select_set(True)
    bpy.ops.nakan_mograph.apply(); return bpy.context.view_layer.objects.active
def volume_mograph(fill, loc):
    bpy.ops.mesh.primitive_cube_add(size=0.3, location=loc); c = bpy.context.object
    o = apply(c); st = o.nakan_mograph
    with ov(o): bpy.ops.nakan_mograph.add_generator(kind="CLONER")
    st.clone_layout = "VOLUME"; st.fill_object = fill
    runtime.rt(o).source_dirty = True; runtime.write_live(o)
    return o
bpy.ops.mesh.primitive_monkey_add(size=4, location=(0, 0, 0)); mk = bpy.context.object
bpy.ops.mesh.primitive_uv_sphere_add(radius=1.8, location=(10, 0, 0)); sp = bpy.context.object
A = volume_mograph(mk, (30, 0, 0)); B = volume_mograph(sp, (31, 0, 0))
na, nb = len(runtime.rt(A).pipeline.clones), len(runtime.rt(B).pipeline.clones)
print("suzanne clones", na, "sphere clones", nb)
bpy.context.view_layer.objects.active = A
e = eff(A, "INHERIT"); e.target = B
res = {}
for match in ("INDEX", "NEAREST"):
    e.inherit_match = match; runtime.mark_dirty(A); runtime.write_live(A)
    P = runtime.rt(A).last_pos; M = np.array(A.matrix_world); Pw = P @ M[:3, :3].T + M[:3, 3]
    # todos na esfera?
    inside = np.linalg.norm(Pw - [10, 0, 0], axis=1) < 1.8 + 0.2
    # quanto cada clone anda (em relação ao próprio lugar relativo)
    R = runtime.rt(A).pipeline.clones.rest_pos; Rw = R @ M[:3, :3].T + M[:3, 3]
    travel = np.linalg.norm((Pw - [10, 0, 0]) - (Rw - Rw.mean(0)) * (1.8 / 2.0), axis=1)
    top = Rw[:, 2] > np.percentile(Rw[:, 2], 85)
    res[match] = float(travel.mean())
    print(match, "on sphere", float(inside.mean()), "mean mismatch %.3f" % travel.mean(),
          "top stays top", float((Pw[top, 2] > 0.5).mean()))
    if inside.mean() < 0.99: bug(f"{match}: clones not on the sphere")
if not res["NEAREST"] < 0.5 * res["INDEX"]: bug(f"nearest not closer {res}")
# um para um quando dá: posições finais sem repetir (Nearest)
e.inherit_match = "NEAREST"; runtime.mark_dirty(A); runtime.write_live(A)
P = np.round(runtime.rt(A).last_pos, 5)
dup = len(P) - len(np.unique(P, axis=0)); print("stacked clones", dup, "(expected", max(0, na - nb), "or less)")
if na <= nb and dup > 0: bug("nearest stacked clones with room to spare")
# com strength 0.5 fica no meio do caminho e o cache não refaz
e.strength = 0.5; runtime.mark_dirty(A); runtime.write_live(A); check(A, "half")
print("BUGS", len(BUGS))
