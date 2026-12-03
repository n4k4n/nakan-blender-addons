import sys
sys.path.insert(0, (__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/../.."))
import bpy
bpy.ops.wm.read_factory_settings(use_empty=True)
# node de marcação no formato da 0.15.2
t = bpy.data.node_groups.new("NMG Marcar MoGraph", "GeometryNodeTree")
io = t.interface
io.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
s = io.new_socket("Seleção", in_out="INPUT", socket_type="NodeSocketBool"); s.default_value = True
io.new_socket("ID", in_out="INPUT", socket_type="NodeSocketInt")
s = io.new_socket("Peso", in_out="INPUT", socket_type="NodeSocketFloat"); s.default_value = 1.0
io.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
gi = t.nodes.new("NodeGroupInput"); go = t.nodes.new("NodeGroupOutput")
t.links.new(gi.outputs["Geometry"], go.inputs["Geometry"])
# uso numa tree do usuário, com ligação no ID e um valor no Peso
u = bpy.data.node_groups.new("User", "GeometryNodeTree")
n = u.nodes.new("GeometryNodeGroup"); n.node_tree = t
idx = u.nodes.new("GeometryNodeInputIndex"); u.links.new(idx.outputs[0], n.inputs["ID"])
n.inputs["Peso"].default_value = 0.4
import nakan_mograph_live as A
A.register()
from nakan_mograph_live import marker
marker.upgrade_existing()
print("group name:", t.name)
print("sockets:", [i.name for i in t.interface.items_tree if i.item_type == "SOCKET"])
print("ID link kept:", n.inputs["ID"].is_linked, "| Weight kept:", round(n.inputs["Weight"].default_value, 2))
print("defaults Main/Channel:", n.inputs["Main"].default_value, n.inputs["Channel"].default_value)
# tracer antigo
from nakan_mograph_live import marker as M
tr = bpy.data.node_groups.new("NMG Tracer", "GeometryNodeTree")
tr.interface.new_socket("Suave", in_out="INPUT", socket_type="NodeSocketBool")
tr.interface.new_socket("Curva", in_out="OUTPUT", socket_type="NodeSocketGeometry")
M.migrate_names()
print("tracer:", tr.name, [i.name for i in tr.interface.items_tree])
print("store nodes:", sorted(x.inputs["Name"].default_value for x in t.nodes if x.bl_idname == "GeometryNodeStoreNamedAttribute"))
