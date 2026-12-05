import sys,os; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import *
from nakan_mograph_live import marker
# collection só com Empties: cada null vira um clone e o Tracer liga todos; mexer/animar um null atualiza
col = bpy.data.collections.new("Collection 1"); sc.collection.children.link(col)
es = []
for i in range(5):
    e = bpy.data.objects.new("Empty" if i == 0 else f"Empty.{i:03d}", None); col.objects.link(e)
    e.location = (i * 1.0, (i % 2) * 1.0, 0); es.append(e)
es[2].location = (2, 0, 0); es[2].keyframe_insert("location", frame=1)
es[2].location = (2, 0, 3); es[2].keyframe_insert("location", frame=10)
sc.frame_set(1)
out = generate(es[0], "COLLECTION") if False else None
sc.nakan_mograph.source_type = "COLLECTION"; sc.nakan_mograph.source_collection = col
for o in bpy.data.objects: o.select_set(False)
r = bpy.ops.nakan_mograph.generate(); print(r)
out = bpy.context.view_layer.objects.active
n = len(runtime.rt(out).pipeline.clones); print("clones", n, out.name)
if n != 5: bug(f"expected 5 clones, got {n}")
gens = marker.generators_of(out); print("generators", [(g.name, k) for g, k, m in gens])
if not any(k == "TRACER" for _, k, _ in gens): bug("no tracer")
print("collection hidden", col.hide_viewport)
if col.hide_viewport: bug("nulls hidden")
for f in range(2, 11):
    sc.frame_set(f)
P = runtime.rt(out).last_pos; print("pos frame 10", np.round(P, 2).tolist())
if abs(P[:, 2].max() - 3.0) > 1e-3: bug("animated null not followed")
print("BUGS", len(BUGS))
# collection ao vivo: novo null entra, null apagado sai
e6 = bpy.data.objects.new("Empty.005", None); col.objects.link(e6); e6.location = (5, 1, 0)
bpy.context.view_layer.update(); runtime.on_depsgraph_update(sc, bpy.context.evaluated_depsgraph_get()) if False else None
from nakan_mograph_live import source
for _ in range(5):
    if runtime._process() is None: break
n = len(runtime.rt(out).pipeline.clones); print("after add", n)
if n != 6: bug("new null not added")
bpy.data.objects.remove(es[1])
bpy.context.view_layer.update()            # o handler do depsgraph percebe sozinho
for _ in range(5):
    if runtime._process() is None: break
n = len(runtime.rt(out).pipeline.clones); print("after delete", n)
if n != 5: bug("deleted null still there")
print("BUGS", len(BUGS))
