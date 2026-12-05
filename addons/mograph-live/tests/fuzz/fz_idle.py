import sys,os,time; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
# MoGraph parado não pode ficar recalculando: pré-roll pendente que deixou de ser necessário se resolve
src = grid_source(4, 4)
for o in bpy.data.objects: o.select_set(False)
bpy.context.view_layer.objects.active = src; bpy.ops.nakan_mograph.apply()
out = [o for o in bpy.data.objects if o.nakan_mograph.is_output][0]
bpy.context.view_layer.objects.active = out
e = eff(out, "DELAY")
sc.frame_set(40)
r = runtime.rt(out)
r.edit_t = time.perf_counter(); runtime.mark_dirty(out); runtime.write_live(out)
print("pending while editing", r.preroll_pending)
# tira o Delay (nada mais precisa de histórico) e espera o slider "parar"
s = out.nakan_mograph; s.effectors.remove(len(s.effectors) - 1)
time.sleep(runtime.PREROLL_DEFER + 0.05)
calls = 0; again = 0.0
while again is not None and calls < 20:
    again = runtime._process(); calls += 1
print("process calls until idle", calls, "pending", r.preroll_pending)
if again is not None or r.preroll_pending: bug("MoGraph keeps recomputing while idle")
print("BUGS", len(BUGS))
