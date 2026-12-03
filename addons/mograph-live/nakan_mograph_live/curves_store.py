"""Curvas desenhadas pelo usuário (contorno 'Curve' dos falloffs): cada uma é um node Float Curve
dentro de um node group escondido, para o Blender desenhar o widget e salvar no .blend."""
import uuid

import bpy

TREE = ".NMG Falloff Curves"
LUT = 64
_cache = {}


def _tree():
    t = bpy.data.node_groups.get(TREE)
    if t is None:
        t = bpy.data.node_groups.new(TREE, "ShaderNodeTree")
        t.use_fake_user = True
    return t


def node_for(f, create=True):
    """O node Float Curve deste falloff (cria na primeira vez)."""
    t = bpy.data.node_groups.get(TREE)
    key = f.curve_key
    if t is not None and key:
        n = t.nodes.get(key)
        if n is not None:
            return n
    if not create:
        return None
    t = _tree()
    if not key:
        key = "c_" + uuid.uuid4().hex[:10]
        f.curve_key = key
    n = t.nodes.new("ShaderNodeFloatCurve")
    n.name = key
    m = n.mapping
    pts = m.curves[0].points          # começa com uma curva em S (acelera e freia)
    pts[0].location = (0.0, 0.0); pts[1].location = (1.0, 1.0)
    pts.new(0.25, 0.06); pts.new(0.75, 0.94)
    for q in pts:
        q.handle_type = "AUTO"
    m.update()
    return n


def lut(f):
    """A curva em LUT amostras 0→1 (tupla, para entrar na chave de cache do motor)."""
    n = node_for(f, create=False)
    if n is None:
        return ()
    m = n.mapping
    try:
        m.initialize()
    except Exception:
        pass
    c = m.curves[0]
    return tuple(round(float(m.evaluate(c, i / (LUT - 1))), 5) for i in range(LUT))


class NMG_OT_falloff_curve_init(bpy.types.Operator):
    bl_idname = "nakan_mograph.falloff_curve_init"
    bl_label = "Draw a Curve"
    bl_description = "Creates the curve of this falloff layer to draw on"
    bl_options = {"REGISTER", "UNDO"}
    path: bpy.props.StringProperty(options={"HIDDEN"})

    def execute(self, context):
        ob = context.object
        try:
            f = ob.path_resolve(self.path)
        except Exception:
            return {"CANCELLED"}
        node_for(f)
        from . import runtime
        runtime.mark_dirty(ob)
        return {"FINISHED"}


# ------------------------------------------------------------------ vigia: mexeu na curva → recalcula
_seen = {}


def _watch():
    """O widget de curva nem sempre avisa o depsgraph: confere as curvas em uso 4x por segundo
    (só quando existe alguma) e recalcula o MoGraph cuja curva mudou."""
    try:
        from . import runtime
        if bpy.data.node_groups.get(TREE) is None:
            return 0.5
        for ob in runtime._outputs():
            s = ob.nakan_mograph
            fs = [f for e in s.effectors for f in e.falloffs if f.contour == "CURVE" and f.curve_key]
            fs += [f for f in s.push_apart.falloffs if f.contour == "CURVE" and f.curve_key]
            for f in fs:
                k = (ob.name, f.curve_key)
                v = lut(f)
                if k in _seen and _seen[k] != v:
                    runtime.mark_dirty(ob)
                _seen[k] = v
    except Exception:
        pass
    return 0.25


def register():
    bpy.utils.register_class(NMG_OT_falloff_curve_init)
    if not bpy.app.background and not bpy.app.timers.is_registered(_watch):
        bpy.app.timers.register(_watch, first_interval=1.0, persistent=True)


def unregister():
    if bpy.app.timers.is_registered(_watch):
        bpy.app.timers.unregister(_watch)
    bpy.utils.unregister_class(NMG_OT_falloff_curve_init)
