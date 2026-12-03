import sys,os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from nakan_mograph_live import ui, ops
class L:
    def __init__(s): s.texts=[]
    def __getattr__(s, n):
        def f(*a, **k):
            if "text" in k and isinstance(k["text"], str): LAB.append(k["text"])
            return L2
        if n in ("panel", "panel_prop"):
            return lambda *a, **k: (L2, L2)
        return f
    def __setattr__(s,n,v): pass
LAB=[]; L2=L()
class P:  # fake panel
    layout=L2
src = grid_source(); 
for o in bpy.data.objects: o.select_set(False)
bpy.context.view_layer.objects.active = src
r = bpy.ops.nakan_mograph.apply(); print(r)
out = [o for o in bpy.data.objects if o.nakan_mograph.is_output][0]
bpy.context.view_layer.objects.active = out
runtime.on_frame_change(sc) if hasattr(runtime,'on_frame_change') else None
kinds = [i.identifier for i in props.NMG_Effector.bl_rna.properties["kind"].enum_items] if hasattr(props,'NMG_Effector') else None
s=out.nakan_mograph
from nakan_mograph_live import effector_ops
kinds = [i[0] for i in bpy.types.NAKAN_MOGRAPH_OT_effector_add.bl_rna.properties["kind"].enum_items] if False else [i.identifier for i in bpy.ops.nakan_mograph.effector_add.get_rna_type().properties["kind"].enum_items]
shapes = [i.identifier for i in bpy.ops.nakan_mograph.falloff_add.get_rna_type().properties["shape"].enum_items]
for k in kinds:
    bpy.ops.nakan_mograph.effector_add(kind=k)
for i,e in enumerate(s.effectors):
    s.effector_index=i
    for sh in shapes[:]:
        pass
for cls in list(ui.classes) + list(ui.SECTIONS) + [ui.Sec_generators]:
    for i in range(len(s.effectors)):
        s.effector_index=i
        try:
            pass
            object.__setattr__(p,'layout',L2) if False else None
            cls.draw(type("X",(),{"layout":L2})(), bpy.context)
            if hasattr(cls,"draw_header_preset"): cls.draw_header_preset(type("X",(),{"layout":L2})(), bpy.context)
        except Exception as ex: bug(f"draw {cls.__name__} {s.effectors[i].kind}", ex)
# falloffs all shapes on effector 1
s.effector_index=1
for sh in shapes:
    bpy.ops.nakan_mograph.falloff_add(shape=sh, target="EFFECTOR")
try: ui.draw_effector(L2, s.effectors[1])
except Exception as ex: bug("falloffs", ex)
# no-output state
bpy.context.view_layer.objects.active = src
for o in [src, None]:
    bpy.context.view_layer.objects.active = o
    try: ui.NMG_PT_main.draw(type("X",(),{"layout":L2})(), bpy.context)
    except Exception as ex: bug("main", ex)
print(sorted(set(LAB)))
print("BUGS", len(BUGS))
