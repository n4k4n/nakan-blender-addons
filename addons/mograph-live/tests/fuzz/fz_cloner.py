exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
from nakan_mograph_live import ui
bpy.ops.mesh.primitive_cube_add(size=1, location=(2,3,0)); cb=bpy.context.object
bpy.ops.nakan_mograph.apply(); o=bpy.context.view_layer.objects.active; s=o.nakan_mograph
with ov(o): print(bpy.ops.nakan_mograph.add_generator(kind="CLONER"))
runtime.write_live(o); r=runtime.rt(o)
def P(): return np.round(r.pipeline.clones.rest_pos if hasattr(r.pipeline.clones,'rest_pos') else r.pipeline.clones.pos,2)
c=r.pipeline.clones; print("linear", len(c), np.round(c.rest_position if hasattr(c,'rest_position') else 0,2)[:3] if False else "")
for L,exp in (("LINEAR",5),("GRID",27),("RADIAL",8),("HONEYCOMB",25)):
    s.clone_layout=L; r.source_dirty=True; runtime.mark_dirty(o); runtime.write_live(o)
    n=len(runtime.rt(o).pipeline.clones)
    if n!=exp: bug(f"{L} count {n}")
    print(L, n)
s.lin_count=0; s.clone_layout="LINEAR"; runtime.write_live(o); print("zero", len(runtime.rt(o).pipeline.clones))
s.lin_count=4; s.lin_scale=0.5; s.lin_rotation=(0,0,0.3); runtime.write_live(o)
eff(o,"RANDOM").position=(0,0,1); runtime.write_live(o)
dg=bpy.context.evaluated_depsgraph_get()
pts=[]
for inst in dg.object_instances:
    if inst.is_instance and inst.parent and inst.parent.name==o.name: pts.append(tuple(np.round(inst.matrix_world.translation,2)))
print("instances", len(pts), pts[:4])
try:
    ui.draw_clone_settings(type("L",(),{"__getattr__":lambda s_,n:(lambda *a,**k: s_)})(), s)
except Exception as ex: bug("ui",ex)
with ov(o): print(bpy.ops.nakan_mograph.bake())
oname=o.name; bpy.ops.wm.save_as_mainfile(filepath=S+"/cloner.blend"); bpy.ops.wm.open_mainfile(filepath=S+"/cloner.blend")
print("reopen layout", bpy.data.objects[oname].nakan_mograph.clone_layout)
print("BUGS", len(BUGS))
