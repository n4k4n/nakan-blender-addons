exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
bpy.ops.mesh.primitive_grid_add(x_subdivisions=9, y_subdivisions=0, size=10); g=bpy.context.object
bpy.ops.nakan_mograph.apply(); o=bpy.context.view_layer.objects.active
e=eff(o,"PLAIN"); e.position=(0,0,1)
with ov(o): bpy.ops.nakan_mograph.falloff_add(shape="CASCADE", target="EFFECTOR")
f=e.falloffs[0]; print("mode",f.cascade_mode,"contour",f.contour)
def W(): runtime.mark_dirty(o); runtime.write_live(o); return np.round(runtime.rt(o).pipeline.last_weights[-1],2)
n=len(runtime.rt(o).pipeline.clones); print("n",n)
for ov_ in (0.0,1.0):
    f.cascade_width=ov_
    for off in (0,0.5,1): f.cascade_offset=off; print("overlap",ov_,"off",off,W())
f.cascade_width=0.0; f.cascade_offset=0.5
for ea in (0,1): f.cascade_ease=ea; print("ease",ea,W())
f.cascade_reverse=True; print("rev",W())

f.cascade_reverse=False; f.cascade_shift=5; f.cascade_offset=0.25; print("shift5", W())
f.cascade_shift=0; f.cascade_width=1.0; f.cascade_offset=0.5; f.cascade_ease=0; print("all together", W())
f.cascade_width=0.0; f.cascade_offset=0.52; print("one by one", W())
print("BUGS",len(BUGS))
