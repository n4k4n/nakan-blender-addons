exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
bpy.ops.mesh.primitive_cube_add(location=(10, 2, 1)); c1 = bpy.context.object
bpy.ops.mesh.primitive_cube_add(location=(13, 2, 1)); c2 = bpy.context.object
c1.select_set(True); bpy.context.view_layer.objects.active = c1; bpy.ops.object.join()
c1.rotation_euler=(0,0,0.5); bpy.context.view_layer.update()
before=sorted(tuple(round(x,2) for x in (c1.matrix_world@v.co)) for v in c1.data.vertices)
bpy.ops.nakan_mograph.apply(); o=bpy.context.view_layer.objects.active
with ov(o): bpy.ops.nakan_mograph.add_generator(kind="PARTS")
runtime.write_live(o); bpy.context.view_layer.update()
dg=bpy.context.evaluated_depsgraph_get()
me=bpy.data.meshes.new_from_object(o.evaluated_get(dg),depsgraph=dg) if False else None
pts=[]
for inst in dg.object_instances:
    if inst.is_instance and inst.parent and inst.parent.name==o.name:
        for v in inst.object.data.vertices: pts.append(tuple(round(x,2) for x in (inst.matrix_world@v.co)))
print(len(pts), sorted(set(pts))==sorted(set(before)))
