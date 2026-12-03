exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
bpy.ops.mesh.primitive_grid_add(x_subdivisions=10, y_subdivisions=1, size=10); g=bpy.context.object
bpy.ops.mesh.primitive_grid_add(x_subdivisions=10, y_subdivisions=1, size=10, location=(0,0,5)); t=bpy.context.object
for o in bpy.context.view_layer.objects: o.select_set(False)
bpy.context.view_layer.objects.active=g; g.select_set(True)
bpy.ops.nakan_mograph.apply(); o=bpy.context.view_layer.objects.active; s=o.nakan_mograph
e=eff(o,"INHERIT"); e.target=t; e.seq_on=True
def W(): runtime.mark_dirty(o); runtime.write_live(o); return np.round(runtime.rt(o).pipeline.last_weights[-1],2)
for off in (0,0.3,0.6,1): e.seq_offset=off; print(off, W())
f=fall(o,"LINEAR"); f.empty.location=(5,0,0); f.empty.rotation_euler=(0,1.5708,0); f.softness=1
e.seq_offset=0.4; print("linear falloff order", W())
e.seq_reverse=True; print("rev", W())
print("BUGS", len(BUGS))
