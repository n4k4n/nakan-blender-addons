"""Presets de transição para texto/logo (Fase 9)."""
import math
import bpy
import numpy as np
from bpy.props import EnumProperty

from . import runtime

PRESETS = [
    ("ASSEMBLE", "Montar a partir de pedaços", "Os pedaços chegam espalhados e se encaixam da esquerda para a direita"),
    ("SHATTER", "Estilhaçar e remontar", "Estilhaça da esquerda para a direita e volta a montar"),
    ("DISSOLVE", "Dissolver em pedaços", "Desfaz em pedaços que sobem, giram e somem"),
]


def _linear_keys(ob):
    ad = ob.animation_data
    if not ad or not ad.action:
        return
    fcs = []
    try:
        for layer in ad.action.layers:
            for strip in layer.strips:
                cb = strip.channelbag(ad.action_slot) if ad.action_slot else None
                if cb:
                    fcs.extend(cb.fcurves)
    except AttributeError:
        fcs = list(getattr(ad.action, "fcurves", []))
    for fc in fcs:
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"


class NMG_OT_text_preset(bpy.types.Operator):
    bl_idname = "nakan_mograph.text_preset"
    bl_label = "Aplicar preset"
    bl_description = ("Monta a pilha de effectors e um Empty de varredura com keyframes. "
                      "Substitui os effectors atuais")
    bl_options = {"REGISTER", "UNDO"}
    preset: EnumProperty(items=PRESETS)

    @classmethod
    def poll(cls, context):
        ob = context.object
        return ob is not None and ob.nakan_mograph.is_output

    def execute(self, context):
        ob = context.object
        s = ob.nakan_mograph
        r = runtime.rt(ob)
        runtime.ensure_pipeline(ob)
        c = r.pipeline.clones
        mw = np.array(ob.matrix_world)
        lo = mw[:3, :3] @ c.bbox_min + mw[:3, 3]; hi = mw[:3, :3] @ c.bbox_max + mw[:3, 3]
        size = float(np.linalg.norm(hi - lo))
        ctr = (lo + hi) * 0.5
        h = max(float(hi[1] - lo[1]), size * 0.1)
        start = s.text.preset_start; dur = max(2, s.text.preset_duration)
        # limpar a pilha (e Empties criados por presets anteriores)
        for e in list(s.effectors):
            for f in e.falloffs:
                if f.empty is not None and f.empty.get("nmg_preset"):
                    bpy.data.objects.remove(f.empty)
        s.effectors.clear()
        coll = ob.users_collection[0] if ob.users_collection else context.scene.collection
        em = bpy.data.objects.new(f"{ob.name} Varredura", None)
        em.empty_display_type = "SINGLE_ARROW"; em.empty_display_size = h * 0.8
        em["nmg_preset"] = True
        coll.objects.link(em)
        margin = h * 1.5
        x0, x1 = lo[0] - margin, hi[0] + margin

        def key(x, frame):
            em.location = (x, ctr[1], ctr[2]); em.keyframe_insert("location", frame=frame)

        def add(kind, name, **kw):
            e = s.effectors.add(); e.kind = kind; e.name = name
            e.position = (0, 0, 0); e.rotation = (0, 0, 0); e.scale = (1, 1, 1)
            for k, v in kw.items():
                setattr(e, k, v)
            return e

        def lin(e, softness):
            f = e.falloffs.add(); f.shape = "LINEAR"; f.empty = em; f.softness = softness
            return f

        soft = h * 1.2
        if self.preset == "ASSEMBLE":
            # lado +X do plano = espalhado; o plano anda para a direita e monta o que ficou para trás
            em.rotation_euler = (0, -math.pi / 2, 0)
            key(x0, start); key(x1, start + dur)
            e = add("RANDOM", "Espalhar", position=(h * 1.5, h * 1.5, h * 1.5), rotation=(3.0, 3.0, 3.0),
                    scale=(0.2, 0.2, 0.2), seed=1)
            lin(e, soft)
            add("SPRING", "Encaixe", stiffness=0.18, damping=0.22)
        elif self.preset == "SHATTER":
            em.rotation_euler = (0, math.pi / 2, 0)            # lado −X (já passou) = estilhaçado
            half = dur // 2
            key(x0, start); key(x1, start + half); key(x1, start + half + max(1, dur // 6)); key(x0, start + dur)
            e = add("RANDOM", "Estilhaçar", position=(h * 0.8, h * 0.8, h * 0.8), rotation=(2.5, 2.5, 2.5), seed=2)
            lin(e, soft)
            add("SPRING", "Mola", stiffness=0.15, damping=0.18)
        else:
            em.rotation_euler = (0, math.pi / 2, 0)
            key(x0, start); key(x1, start + dur)
            e1 = add("RANDOM", "Espalhar", position=(h, h, h), rotation=(3.0, 3.0, 3.0), seed=3)
            lin(e1, soft)
            e2 = add("PLAIN", "Subir e sumir", position=(0, 0, h * 2.5), scale=(0.0, 0.0, 0.0))
            lin(e2, soft * 1.5)
            add("DELAY", "Suavizar", delay=0.6)
        _linear_keys(em)
        s.effector_index = 0
        sc = context.scene
        if sc.frame_end < start + dur + 30:
            sc.frame_end = start + dur + 30
        s.bake_start, s.bake_end = sc.frame_start, sc.frame_end
        runtime.mark_dirty(ob)
        # sem Live Edit a timeline só toca depois do bake: liga o Live Edit para ver na hora
        if not runtime.is_live(ob) and context.window is not None and not bpy.app.background:
            try:
                with context.temp_override(object=ob, active_object=ob):
                    bpy.ops.nakan_mograph.live_edit("INVOKE_DEFAULT")
            except RuntimeError:
                pass
        self.report({"INFO"}, f"Preset aplicado: frames {start}–{start + dur} · Live Edit ligado (Bake para render)")
        return {"FINISHED"}


classes = (NMG_OT_text_preset,)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
