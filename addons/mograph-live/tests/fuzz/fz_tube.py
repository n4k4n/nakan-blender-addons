import sys,os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from nakan_mograph_live import ui, marker
# Tube do Tracer/MoSpline no painel: os mesmos controles do 'Curve to hair shape', em painéis, com condicionais
PROPS=[]
class L:
    def __getattr__(s, n):
        if n in ("panel", "panel_prop"):
            return lambda *a, **k: (L(), L())
        def f(*a, **k):
            if n == "prop" and "text" in k: PROPS.append(k["text"])
            return L()
        return f
    def __setattr__(s, n, v): pass
src = grid_source()
for o in bpy.data.objects: o.select_set(False)
bpy.context.view_layer.objects.active = src; bpy.ops.nakan_mograph.apply()
out = [o for o in bpy.data.objects if o.nakan_mograph.is_output][0]
bpy.context.view_layer.objects.active = out
for op in ("add_tracer", "add_mospline"):
    getattr(bpy.ops.nakan_mograph, op)()
    bpy.context.view_layer.objects.active = out
gens = marker.generators_of(out)
print("gens", [(g.name, k) for g, k, m in gens])
def draw():
    PROPS.clear(); ui.Sec_generators.draw(type("X", (), {"layout": L()})(), bpy.context); return list(PROPS)
for g, k, m in gens:
    marker.mod_input(m, "Tube").value = False
p = draw(); print("tube off", p)
if "Width" in p: bug("tube controls with Tube off")
for g, k, m in gens:
    marker.mod_input(m, "Tube").value = True
    marker.mod_input(m, "Caps").value = True
    marker.mod_input(m, "Caps Merge").value = False
    marker.mod_input(m, "Caps Type").value = "Round"
p = draw(); print("tube on", p)
for need in ("Scale", "Width", "Height", "Caps Type", "Caps Merge", "Caps Resolution", "Tip Radius", "Twist", "Round Corners"):
    if need not in p: bug(f"missing {need}")
if "Caps Merge Distance" in p: bug("merge distance shown with merge off")
for g, k, m in gens:
    marker.mod_input(m, "Caps Merge").value = True
if "Caps Merge Distance" not in draw(): bug("merge distance hidden with merge on")
for g, k, m in gens:
    marker.mod_input(m, "Caps").value = False
if "Caps Type" in draw(): bug("caps settings shown with caps off")
print("BUGS", len(BUGS))
