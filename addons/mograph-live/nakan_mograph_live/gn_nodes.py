"""Nodes nativos de Geometry Nodes (rodam dentro de qualquer árvore, sem o addon calcular nada):

MoGraph Field     peso 0–1 de um falloff (Sphere, Box, Cylinder, Cone, Linear, Radial) dirigido por um
                  Empty, com as mesmas contas do addon, para qualquer geometria
MoGraph Effector  Plain / Random / Noise / Step aplicados nas instâncias da sua árvore, com peso por
                  field (ligue um MoGraph Field)
"""
import bpy

FIELD = "MoGraph Field"
EFFECTOR = "MoGraph Effector"
_VERSION = 1

SHAPES = ("Sphere", "Box", "Cylinder", "Cone", "Linear", "Radial")
MODES = ("Plain", "Random", "Noise", "Step")


class _B:
    """Ajuda a montar árvores: nós de math encadeados com poucas linhas."""

    def __init__(self, tree):
        self.t = tree; self.N = tree.nodes; self.L = tree.links
        self.x = 0

    def node(self, kind, **props):
        n = self.N.new(kind)
        for k, v in props.items():
            setattr(n, k, v)
        n.location = (self.x, 0); self.x += 30
        return n

    def link(self, a, b):
        self.L.new(a, b)

    def _in(self, sock, v):
        if v is None:
            return
        if isinstance(v, (int, float, bool, tuple)):
            sock.default_value = v
        else:
            self.L.new(v, sock)

    def math(self, op, a=None, b=None, c=None):
        n = self.node("ShaderNodeMath", operation=op)
        for k, v in enumerate((a, b, c)):
            self._in(n.inputs[k], v)
        return n.outputs[0]

    def vmath(self, op, a=None, b=None, out="Vector"):
        n = self.node("ShaderNodeVectorMath", operation=op)
        for k, v in enumerate((a, b)):
            self._in(n.inputs[k], v)
        return n.outputs[out]

    def smooth01(self, v):
        """smoothstep(0,1,v) com clamp — o _smooth do motor."""
        n = self.node("ShaderNodeMapRange", data_type="FLOAT", interpolation_type="SMOOTHSTEP", clamp=True)
        self._in(n.inputs["Value"], v)
        n.inputs["From Min"].default_value = 0.0; n.inputs["From Max"].default_value = 1.0
        n.inputs["To Min"].default_value = 0.0; n.inputs["To Max"].default_value = 1.0
        return n.outputs["Result"]

    def sep(self, v):
        n = self.node("ShaderNodeSeparateXYZ")
        self._in(n.inputs[0], v)
        return n.outputs["X"], n.outputs["Y"], n.outputs["Z"]

    def combine(self, x, y, z):
        n = self.node("ShaderNodeCombineXYZ")
        for k, v in enumerate((x, y, z)):
            self._in(n.inputs[k], v)
        return n.outputs[0]


def _menu_switch(b, menu_socket, names, values, dtype="FLOAT"):
    ms = b.node("GeometryNodeMenuSwitch", data_type=dtype)
    while len(ms.enum_items) < len(names):
        ms.enum_items.new("x")
    for it, nm in zip(ms.enum_items, names):
        it.name = nm
    b.link(menu_socket, ms.inputs["Menu"])
    for nm, v in zip(names, values):
        b.link(v, ms.inputs[nm])
    return ms.outputs["Output"]


def _fresh(name, description):
    t = bpy.data.node_groups.get(name)
    if t is not None and t.bl_idname == "GeometryNodeTree" and t.get("nmg_v", 0) >= _VERSION:
        return t, False
    if t is None or t.bl_idname != "GeometryNodeTree":
        t = bpy.data.node_groups.new(name, "GeometryNodeTree")
    else:
        t.nodes.clear(); t.interface.clear()
    t.description = description
    return t, True


def _socket(t, name, kind, io="INPUT", desc="", default=None, mn=None, mx=None, default_input=None, hide=False,
            subtype=None):
    s = t.interface.new_socket(name, in_out=io, socket_type=kind)
    s.description = desc
    if subtype:
        try:
            s.subtype = subtype
        except Exception:
            pass
    if default is not None:
        s.default_value = default
    if mn is not None:
        s.min_value = mn
    if mx is not None:
        s.max_value = mx
    if default_input:
        s.default_input = default_input
    if hide:
        s.hide_value = True
    return s


# ------------------------------------------------------------------ MoGraph Field
def get_field():
    t, new = _fresh(FIELD, "Weight 0–1 of a MoGraph falloff shape placed by an Empty, for any geometry. "
                           "Same math as the add-on's falloffs, so the same Empty gives the same result")
    if not new:
        return t
    _socket(t, "Shape", "NodeSocketMenu", desc="Falloff shape (in the Empty's space)")
    _socket(t, "Empty", "NodeSocketObject", desc="The Empty that places, scales and rotates the falloff")
    _socket(t, "Size", "NodeSocketFloat", desc="The Empty's Display Size (falloff Empties made by the add-on use it)",
            default=1.0, mn=0.0001)
    _socket(t, "Softness", "NodeSocketFloat", desc="Width of the soft edge", default=0.25, mn=0.0, mx=1.0,
            subtype="FACTOR")
    _socket(t, "Angle", "NodeSocketFloat", desc="Radial: how far the wipe goes around from the Empty's X axis",
            default=3.14159265, mn=0.0, mx=6.28318531, subtype="ANGLE")
    _socket(t, "Invert", "NodeSocketBool", desc="1 − weight")
    _socket(t, "Position", "NodeSocketVector", desc="Where to measure (default: the position of each element)",
            default_input="POSITION", hide=True)
    _socket(t, "Weight", "NodeSocketFloat", io="OUTPUT", desc="0 outside, 1 inside")
    b = _B(t)
    gi = b.node("NodeGroupInput"); go = b.node("NodeGroupOutput")
    oi = b.node("GeometryNodeObjectInfo", transform_space="RELATIVE")
    b.link(gi.outputs["Empty"], oi.inputs["Object"])
    inv = b.node("FunctionNodeInvertMatrix"); b.link(oi.outputs["Transform"], inv.inputs[0])
    tp = b.node("FunctionNodeTransformPoint")
    b.link(gi.outputs["Position"], tp.inputs["Vector"]); b.link(inv.outputs["Matrix"], tp.inputs["Transform"])
    q = b.vmath("DIVIDE", tp.outputs[0], b.combine(gi.outputs["Size"], gi.outputs["Size"], gi.outputs["Size"]))
    x, y, z = b.sep(q)
    soft = b.math("MAXIMUM", gi.outputs["Softness"], 1e-6)

    def edge(d):
        return b.smooth01(b.math("DIVIDE", b.math("SUBTRACT", 1.0, d), soft))
    sphere = edge(b.vmath("LENGTH", q, out="Value"))
    box = edge(b.math("MAXIMUM", b.math("MAXIMUM", b.math("ABSOLUTE", x), b.math("ABSOLUTE", y)), b.math("ABSOLUTE", z)))
    rxy = b.math("SQRT", b.math("ADD", b.math("MULTIPLY", x, x), b.math("MULTIPLY", y, y)))
    cyl = b.math("MINIMUM", edge(rxy), edge(b.math("ABSOLUTE", z)))
    zpos = b.math("GREATER_THAN", z, 0.0)
    cone_h = edge(b.math("ADD", z, b.math("MULTIPLY", b.math("SUBTRACT", 1.0, zpos), 1e9)))
    cone = b.math("MULTIPLY", b.math("MINIMUM", cone_h, edge(b.math("DIVIDE", rxy, b.math("MAXIMUM", z, 1e-9)))), zpos)
    linear = b.smooth01(b.math("SUBTRACT", 0.5, b.math("DIVIDE", z, soft)))
    tau = 6.28318531
    ang = b.math("DIVIDE", b.math("FLOORED_MODULO", b.math("ARCTAN2", y, x), tau), tau)
    sweep = b.math("DIVIDE", gi.outputs["Angle"], tau)
    rad_w = b.smooth01(b.math("DIVIDE", b.math("SUBTRACT", sweep, ang), b.math("MULTIPLY", soft, 0.25)))
    full = b.math("GREATER_THAN", sweep, 0.99999)
    radial = b.math("MAXIMUM", rad_w, full)
    w = _menu_switch(b, gi.outputs["Shape"], SHAPES, (sphere, box, cyl, cone, linear, radial))
    inv_w = b.math("SUBTRACT", 1.0, w)
    sw = b.node("GeometryNodeSwitch", input_type="FLOAT")
    b.link(gi.outputs["Invert"], sw.inputs["Switch"]); b.link(w, sw.inputs["False"]); b.link(inv_w, sw.inputs["True"])
    b.link(sw.outputs[0], go.inputs["Weight"])
    t["nmg_v"] = _VERSION
    return t


# ------------------------------------------------------------------ MoGraph Effector
def get_effector():
    t, new = _fresh(EFFECTOR, "Plain, Random, Noise or Step on the instances of your own tree, weighted by a field "
                              "(plug a MoGraph Field). Runs natively in Geometry Nodes")
    if not new:
        return t
    _socket(t, "Instances", "NodeSocketGeometry", desc="Instances to move, rotate and scale")
    _socket(t, "Mode", "NodeSocketMenu", desc="Plain: fixed values · Random: per instance · Noise: 3D noise at the "
                                              "instance position · Step: grows with the index")
    _socket(t, "Weight", "NodeSocketFloat", desc="Where and how much (0–1). Plug a MoGraph Field here",
            default=1.0, mn=0.0, mx=1.0, subtype="FACTOR")
    _socket(t, "Strength", "NodeSocketFloat", desc="Multiplies everything", default=1.0)
    _socket(t, "Position", "NodeSocketVector", desc="Offset (world axes)", subtype="TRANSLATION")
    _socket(t, "Rotation", "NodeSocketVector", desc="Rotation (local, radians)", subtype="EULER")
    _socket(t, "Scale", "NodeSocketFloat", desc="Scale multiplier (1 = no change)", default=1.0)
    _socket(t, "Seed", "NodeSocketInt", desc="Random/Noise variation")
    _socket(t, "Noise Scale", "NodeSocketFloat", desc="Size of the noise", default=1.0, mn=0.001)
    _socket(t, "Noise Speed", "NodeSocketFloat", desc="Noise animation per second (0 = still)", default=0.5)
    _socket(t, "Instances", "NodeSocketGeometry", io="OUTPUT")
    _socket(t, "Weight", "NodeSocketFloat", io="OUTPUT", desc="The weight used on each instance (Weight × Strength)")
    b = _B(t)
    gi = b.node("NodeGroupInput"); go = b.node("NodeGroupOutput")
    w = b.math("MULTIPLY", gi.outputs["Weight"], gi.outputs["Strength"])
    one = b.combine(1.0, 1.0, 1.0)
    # Random: −1…1 por instância (ID), três canais por vetor
    rv = []
    for k in range(3):
        r = b.node("FunctionNodeRandomValue", data_type="FLOAT_VECTOR")
        r.inputs["Min"].default_value = (-1.0, -1.0, -1.0); r.inputs["Max"].default_value = (1.0, 1.0, 1.0)
        b.link(b.math("ADD", gi.outputs["Seed"], float(k * 7919)), r.inputs["Seed"])
        rv.append(r.outputs["Value"])
    # Noise: ruído 4D na posição de repouso (W = tempo × velocidade)
    tm = b.node("GeometryNodeInputSceneTime")
    wtime = b.math("MULTIPLY", tm.outputs["Seconds"], gi.outputs["Noise Speed"])
    pos = b.node("GeometryNodeInputPosition").outputs[0]
    nv = []
    for k in range(3):
        nz = b.node("ShaderNodeTexNoise", noise_dimensions="4D")
        nz.inputs["Detail"].default_value = 0.0
        sh = b.vmath("ADD", pos, b.combine(b.math("MULTIPLY", gi.outputs["Seed"], 13.17 + k), float(k) * 31.7, 0.0))
        b.link(b.vmath("DIVIDE", sh, b.combine(gi.outputs["Noise Scale"], gi.outputs["Noise Scale"],
                                               gi.outputs["Noise Scale"])), nz.inputs["Vector"])
        b.link(wtime, nz.inputs["W"])
        nv.append(b.vmath("MULTIPLY", b.vmath("SUBTRACT", nz.outputs["Color"], (0.5, 0.5, 0.5)), (3.2, 3.2, 3.2)))
    # Step: índice / (quantidade − 1)
    idx = b.node("GeometryNodeInputIndex").outputs[0]
    ds = b.node("GeometryNodeAttributeDomainSize")
    for attr in ("component", "component_type"):
        if hasattr(ds, attr):
            setattr(ds, attr, "INSTANCES")
            break
    b.link(gi.outputs["Instances"], ds.inputs[0])
    step = b.math("DIVIDE", idx, b.math("MAXIMUM", b.math("SUBTRACT", ds.outputs["Instance Count"], 1.0), 1.0))
    stepv = b.combine(step, step, step)
    # fator por canal: [posição, rotação, escala] para cada modo
    # um Menu Switch só (o menu da entrada não pode alimentar vários) → índice → Index Switch por canal
    mode_i = b.node("GeometryNodeMenuSwitch", data_type="INT")
    while len(mode_i.enum_items) < len(MODES):
        mode_i.enum_items.new("x")
    for k, (it, nm) in enumerate(zip(mode_i.enum_items, MODES)):
        it.name = nm
        mode_i.inputs[nm].default_value = k
    b.link(gi.outputs["Mode"], mode_i.inputs["Menu"])

    def pick(vals):
        sw = b.node("GeometryNodeIndexSwitch", data_type="VECTOR")
        while len(sw.index_switch_items) < len(vals):
            sw.index_switch_items.new()
        b.link(mode_i.outputs["Output"], sw.inputs["Index"])
        for k, v in enumerate(vals):
            b.link(v, sw.inputs[str(k)])
        return sw.outputs[0]
    fp = pick((one, rv[0], nv[0], stepv))
    fr = pick((one, rv[1], nv[1], stepv))
    fs_v = pick((one, rv[2], nv[2], stepv))
    fs = b.sep(fs_v)[0]
    sc_n = b.node("ShaderNodeVectorMath", operation="SCALE"); b.link(b.vmath("MULTIPLY", gi.outputs["Position"], fp),
                                                                      sc_n.inputs[0]); b.link(w, sc_n.inputs["Scale"])
    tr = sc_n.outputs["Vector"]
    ro_n = b.node("ShaderNodeVectorMath", operation="SCALE"); b.link(b.vmath("MULTIPLY", gi.outputs["Rotation"], fr),
                                                                      ro_n.inputs[0]); b.link(w, ro_n.inputs["Scale"])
    e2r = b.node("FunctionNodeEulerToRotation"); b.link(ro_n.outputs["Vector"], e2r.inputs[0])
    s_amt = b.math("ADD", 1.0, b.math("MULTIPLY", b.math("MULTIPLY", b.math("SUBTRACT", gi.outputs["Scale"], 1.0), fs), w))
    ti = b.node("GeometryNodeTranslateInstances"); ti.inputs["Local Space"].default_value = False
    b.link(gi.outputs["Instances"], ti.inputs["Instances"]); b.link(tr, ti.inputs["Translation"])
    ri = b.node("GeometryNodeRotateInstances"); ri.inputs["Local Space"].default_value = True
    b.link(ti.outputs[0], ri.inputs["Instances"]); b.link(e2r.outputs[0], ri.inputs["Rotation"])
    si = b.node("GeometryNodeScaleInstances"); si.inputs["Local Space"].default_value = True
    b.link(ri.outputs[0], si.inputs["Instances"]); b.link(b.combine(s_amt, s_amt, s_amt), si.inputs["Scale"])
    b.link(si.outputs[0], go.inputs["Instances"])
    b.link(w, go.inputs["Weight"])
    t["nmg_v"] = _VERSION
    return t
