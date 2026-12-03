import os; exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
# Read Clones v4: Instances = clones de verdade com os atributos; Weight do effector pelo nome (Effector)
src = grid_source(6, 6); out = generate(src); s = out.nakan_mograph
e = eff(out, "PLAIN"); e.position = (0, 0, 1)
f = fall(out, "SPHERE"); f.empty.location = (1, 1, 0); f.empty.empty_display_size = 2.0
bpy.context.view_layer.update(); runtime.mark_dirty(out); runtime.write_live(out)
print("effector name:", e.name)
rd = marker.get_reader()
print("reader inputs", [i.name for i in rd.interface.items_tree if getattr(i, "in_out", "") == "INPUT"],
      "outputs", [i.name for i in rd.interface.items_tree if getattr(i, "in_out", "") == "OUTPUT"])
me = bpy.data.meshes.new("R"); ro = bpy.data.objects.new("ReaderTest", me); sc.collection.objects.link(ro)
t = bpy.data.node_groups.new("RT", "GeometryNodeTree"); t.is_modifier = True
t.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
t.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
N, L = t.nodes, t.links
g = N.new("GeometryNodeGroup"); g.node_tree = rd
g.inputs["MoGraph Object"].default_value = out; g.inputs["Effector"].default_value = e.name
st = N.new("GeometryNodeStoreNamedAttribute"); st.data_type = "FLOAT"; st.domain = "INSTANCE"
st.inputs["Name"].default_value = "peso"
L.new(g.outputs["Instances"], st.inputs["Geometry"]); L.new(g.outputs["Weight"], st.inputs["Value"])
go = N.new("NodeGroupOutput"); L.new(st.outputs[0], go.inputs[0])
ro.modifiers.new("GN", "NODES").node_group = t
dg = bpy.context.evaluated_depsgraph_get()
gs = bpy.types.GeometrySet.from_evaluated_object(ro.evaluated_get(dg))
ip = gs.instances_pointcloud()
n = len(ip.points) if ip else 0
print("instances", n, "refs", [type(x).__name__ for x in gs.instance_references()][:3])
if n != 36: bug(f"instances {n}")
def arr(name):
    a = ip.attributes.get(name)
    if a is None: return None
    v = np.empty(n, np.float32); a.data.foreach_get("value", v); return v
peso = arr("peso"); w = arr("w_plain_1"); raw = arr("w_Plain 1")
print("peso max", None if peso is None else float(peso.max()), "w_plain_1 max", None if w is None else float(w.max()),
      "raw exists", raw is not None)
if peso is None or w is None or not np.allclose(peso, w) or float(w.max()) <= 0.1: bug("Weight output != w_plain_1")
# geometria real das instâncias (não proxies)
refs = gs.instance_references()
if not refs: bug("no instance references")
print("BUGS", len(BUGS))
