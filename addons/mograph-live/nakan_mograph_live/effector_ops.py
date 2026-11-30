"""Operadores da pilha de effectors e dos falloffs."""
import bpy
import numpy as np
from bpy.props import EnumProperty, IntProperty, StringProperty

from . import runtime
from .props import EFFECTOR_KINDS, FALLOFF_SHAPES

EMPTY_DISPLAY = {"SPHERE": "SPHERE", "BOX": "CUBE", "CYLINDER": "CIRCLE", "CONE": "CONE",
                 "LINEAR": "SINGLE_ARROW", "TEXTURE": "IMAGE"}


def _out(context):
    ob = context.object
    return ob if ob is not None and ob.nakan_mograph.is_output else None


def _clones_center_size(ob):
    r = runtime.peek(ob)
    if r is not None and r.pipeline is not None and len(r.pipeline.clones):
        c = r.pipeline.clones
        mw = np.array(ob.matrix_world)
        lo = mw[:3, :3] @ c.bbox_min + mw[:3, 3]; hi = mw[:3, :3] @ c.bbox_max + mw[:3, 3]
        return (lo + hi) * 0.5, float(np.linalg.norm(hi - lo)) * 0.5
    return np.array(ob.matrix_world.translation), 1.0


def _owner(s, target):
    if target == "PUSH":
        # compatibilidade: o primeiro effector Push Apart (cria se não houver)
        for i, e in enumerate(s.effectors):
            if e.kind == "PUSH_APART":
                return e
        return runtime.add_push_effector(s)
    if target == "DYN":
        return s.dynamics
    if 0 <= s.effector_index < len(s.effectors):
        return s.effectors[s.effector_index]
    return None


class NMG_OT_effector_add(bpy.types.Operator):
    bl_idname = "nakan_mograph.effector_add"
    bl_label = "Adicionar effector"
    bl_description = "Adiciona um effector no fim da pilha"
    bl_options = {"REGISTER", "UNDO"}
    kind: EnumProperty(items=EFFECTOR_KINDS)

    @classmethod
    def poll(cls, context):
        return _out(context) is not None

    def execute(self, context):
        ob = _out(context)
        s = ob.nakan_mograph
        e = s.effectors.add()
        e.kind = self.kind
        label = dict((k, n) for k, n, *_ in EFFECTOR_KINDS)[self.kind]
        e.name = f"{label} {sum(1 for x in s.effectors if x.kind == self.kind)}"
        if self.kind == "RANDOM":
            e.position = (0.1, 0.1, 0.1); e.rotation = (0.3, 0.3, 0.3)
        elif self.kind == "NOISE":
            e.position = (0.1, 0.1, 0.1)
        elif self.kind == "PLAIN":
            e.position = (0.0, 0.0, 0.5)
        elif self.kind == "STEP":
            e.scale = (0.3, 0.3, 0.3)
        elif self.kind == "PUSH_APART":
            e.position = (0, 0, 0)
        elif self.kind == "TARGET":
            c, size = _clones_center_size(ob)
            t = bpy.data.objects.new(f"{ob.name} Alvo", None)
            t.empty_display_type = "SPHERE"; t.empty_display_size = size * 0.15
            t.location = (c[0], c[1], c[2] + size * 1.5)
            (ob.users_collection[0] if ob.users_collection else context.scene.collection).objects.link(t)
            e.target = t
        elif self.kind == "SHADER":
            c, size = _clones_center_size(ob)
            t = bpy.data.objects.new(f"{ob.name} Projeção", None)
            t.empty_display_type = "IMAGE"; t.empty_display_size = size * 1.2
            t.location = (c[0], c[1], c[2] + size * 0.6)
            (ob.users_collection[0] if ob.users_collection else context.scene.collection).objects.link(t)
            e.target = t
            e.position = (0.0, 0.0, size * 0.3)
        elif self.kind == "FORMULA":
            e.position = (0.0, 0.0, 0.3)
        elif self.kind == "TIME":
            e.rotation = (0.0, 0.0, 1.0)
        s.effector_index = len(s.effectors) - 1
        runtime.mark_dirty(ob)
        return {"FINISHED"}


class NMG_OT_effector_remove(bpy.types.Operator):
    bl_idname = "nakan_mograph.effector_remove"
    bl_label = "Remover effector"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        ob = _out(context)
        return ob is not None and len(ob.nakan_mograph.effectors) > 0

    def execute(self, context):
        ob = _out(context)
        s = ob.nakan_mograph
        s.effectors.remove(s.effector_index)
        s.effector_index = max(0, min(s.effector_index, len(s.effectors) - 1))
        from . import gnfx
        gnfx.remove_helpers(ob)              # índices mudaram: os auxiliares se refazem
        runtime.mark_dirty(ob)
        return {"FINISHED"}


class NMG_OT_effector_move(bpy.types.Operator):
    bl_idname = "nakan_mograph.effector_move"
    bl_label = "Mover effector"
    bl_description = "Muda a ordem na pilha (a ordem importa)"
    bl_options = {"REGISTER", "UNDO"}
    direction: EnumProperty(items=[("UP", "Subir", ""), ("DOWN", "Descer", "")])

    @classmethod
    def poll(cls, context):
        ob = _out(context)
        return ob is not None and len(ob.nakan_mograph.effectors) > 1

    def execute(self, context):
        ob = _out(context)
        s = ob.nakan_mograph
        i = s.effector_index
        j = i - 1 if self.direction == "UP" else i + 1
        if 0 <= j < len(s.effectors):
            s.effectors.move(i, j)
            s.effector_index = j
            # auxiliares do effector GN guardam as entradas do node group: trocam de nome junto
            a = bpy.data.objects.get(f"NMG_GNFX_{ob.name}_{i}"); b = bpy.data.objects.get(f"NMG_GNFX_{ob.name}_{j}")
            if a is not None:
                a.name = "NMG_GNFX_tmp_swap"
            if b is not None:
                b.name = f"NMG_GNFX_{ob.name}_{i}"
            if a is not None:
                a.name = f"NMG_GNFX_{ob.name}_{j}"
            runtime.mark_dirty(ob)
        return {"FINISHED"}


class NMG_OT_falloff_add(bpy.types.Operator):
    bl_idname = "nakan_mograph.falloff_add"
    bl_label = "Adicionar falloff"
    bl_description = "Adiciona um falloff. Formas com área criam um Empty para mover/escalar/animar no viewport"
    bl_options = {"REGISTER", "UNDO"}
    shape: EnumProperty(items=FALLOFF_SHAPES)
    target: StringProperty(default="EFFECTOR", options={"HIDDEN"})

    @classmethod
    def poll(cls, context):
        return _out(context) is not None

    def execute(self, context):
        ob = _out(context)
        s = ob.nakan_mograph
        owner = _owner(s, self.target)
        if owner is None:
            self.report({"ERROR"}, "Selecione um effector primeiro.")
            return {"CANCELLED"}
        f = owner.falloffs.add()
        f.shape = self.shape
        if len(owner.falloffs) > 1:
            f.blend = "MAX"
        if self.shape == "CASCADE":
            f.cascade_start = float(context.scene.frame_current)
            f.contour = "SMOOTH"            # cada clone acelera e freia
            f.show_remap = True
        if self.shape in EMPTY_DISPLAY:
            c, size = _clones_center_size(ob)
            label = dict((k, n) for k, n, *_ in FALLOFF_SHAPES)[self.shape]
            em = bpy.data.objects.new(f"{ob.name} Falloff {label}", None)
            em.empty_display_type = EMPTY_DISPLAY[self.shape]
            em.empty_display_size = max(size * 0.5, 0.05)
            em.location = c
            if self.shape == "LINEAR":
                em.location = (c[0], c[1], c[2] - size)        # começa abaixo: suba para varrer
                f.softness = 0.3
            if self.shape == "TEXTURE":
                em.empty_display_size = max(size * 1.2, 0.05)
                em.location = (c[0], c[1], c[2] + size * 0.6)
            (ob.users_collection[0] if ob.users_collection else context.scene.collection).objects.link(em)
            f.empty = em
        owner.falloff_index = len(owner.falloffs) - 1
        runtime.mark_dirty(ob)
        return {"FINISHED"}


class NMG_OT_falloff_remove(bpy.types.Operator):
    bl_idname = "nakan_mograph.falloff_remove"
    bl_label = "Remover falloff"
    bl_description = "Remove o falloff (e o Empty dele, se ninguém mais usa)"
    bl_options = {"REGISTER", "UNDO"}
    target: StringProperty(default="EFFECTOR", options={"HIDDEN"})
    index: IntProperty(default=-1, options={"HIDDEN"})

    def execute(self, context):
        ob = _out(context)
        if ob is None:
            return {"CANCELLED"}
        s = ob.nakan_mograph
        owner = _owner(s, self.target)
        if owner is None or not len(owner.falloffs):
            return {"CANCELLED"}
        i = self.index if self.index >= 0 else owner.falloff_index
        if not (0 <= i < len(owner.falloffs)):
            return {"CANCELLED"}
        em = owner.falloffs[i].empty
        owner.falloffs.remove(i)
        owner.falloff_index = max(0, min(owner.falloff_index, len(owner.falloffs) - 1))
        if em is not None:
            still = any(f.empty == em for e in s.effectors for f in e.falloffs) or \
                any(f.empty == em for f in s.push_apart.falloffs) or \
                any(f.empty == em for f in s.dynamics.falloffs)
            if not still and em.name.startswith(ob.name):
                bpy.data.objects.remove(em)
        runtime.mark_dirty(ob)
        return {"FINISHED"}


class NMG_UL_effectors(bpy.types.UIList):
    bl_idname = "NMG_UL_effectors"

    def draw_item(self, context, layout, data, item, icon, active_data, active_propname, index):
        icons = {k: ic for k, _n, _d, ic, _i in EFFECTOR_KINDS}
        row = layout.row(align=True)
        row.prop(item, "enabled", text="")
        row.prop(item, "name", text="", emboss=False, icon=icons.get(item.kind, "DOT"))
        if len(item.falloffs):
            row.label(text="", icon="MOD_WARP")


classes = (NMG_OT_effector_add, NMG_OT_effector_remove, NMG_OT_effector_move, NMG_OT_falloff_add,
           NMG_OT_falloff_remove, NMG_UL_effectors)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
