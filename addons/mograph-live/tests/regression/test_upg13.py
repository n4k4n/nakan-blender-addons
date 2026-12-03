import sys; sys.path.insert(0, (__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/../.."))
import bpy
bpy.ops.wm.read_factory_settings(use_empty=True)
import nakan_mograph_live as A; A.register()
from nakan_mograph_live import gn_nodes, marker
t = bpy.data.node_groups.new("U", "GeometryNodeTree")
f = t.nodes.new("GeometryNodeGroup"); f.node_tree = gn_nodes.get_field()
r = t.nodes.new("GeometryNodeGroup"); r.node_tree = marker.get_reader()
m = t.nodes.new("ShaderNodeMath"); t.links.new(f.outputs["Weight"], m.inputs[0])
j = t.nodes.new("GeometryNodeJoinGeometry"); t.links.new(r.outputs["Points"], j.inputs[0])
f.inputs["Softness"].default_value = 0.7
gn_nodes.get_field()["nmg_v"] = 1; marker.get_reader()["nmg_v"] = 2
marker.upgrade_existing()
print("field v", bpy.data.node_groups["MoGraph Field"]["nmg_v"], "reader v", bpy.data.node_groups["MoGraph Read Clones"]["nmg_v"])
print("links", len(t.links), [l.from_socket.name for l in t.links], "softness kept", f.inputs["Softness"].default_value, "Ring" in f.inputs)
