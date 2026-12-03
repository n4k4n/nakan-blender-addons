"""Nodes nativos de Geometry Nodes (rodam dentro de qualquer árvore, sem o addon calcular nada):

MoGraph Field     peso 0–1 de um falloff (Sphere, Box, Cylinder, Cone, Linear, Radial, Torus, Capsule) dirigido por um
                  Empty, com as mesmas contas do addon, para qualquer geometria
MoGraph Effector  Plain / Random / Noise / Step aplicados nas instâncias da sua árvore, com peso por
                  field (ligue um MoGraph Field)
"""
import bpy

FIELD = "MoGraph Field"
EFFECTOR = "MoGraph Effector"
_VERSION = 1

SHAPES = ("Sphere", "Box", "Cylinder", "Cone", "Linear", "Radial", "Torus", "Capsule")
_EFFECTOR_VERSION = 2
_FIELD_VERSION = 2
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


def _fresh(name, description, version=_VERSION):
    """Grupo novo, ou o antigo com os nodes refeitos. A interface fica (os sockets que faltam são
    criados depois), para as ligações nas árvores do usuário continuarem."""
    t = bpy.data.node_groups.get(name)
    if t is not None and t.bl_idname == "GeometryNodeTree" and t.get("nmg_v", 0) >= version:
        return t, False
    if t is None or t.bl_idname != "GeometryNodeTree":
        t = bpy.data.node_groups.new(name, "GeometryNodeTree")
    else:
        t.nodes.clear()
    t.description = description
    return t, True


def _socket(t, name, kind, io="INPUT", desc="", default=None, mn=None, mx=None, default_input=None, hide=False,
            subtype=None):
    for it in t.interface.items_tree:
        if getattr(it, "item_type", "") == "SOCKET" and it.in_out == io and it.name == name:
            return it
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
                           "Same math as the add-on's falloffs, so the same Empty gives the same result",
                    _FIELD_VERSION)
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
    _socket(t, "Ring", "NodeSocketFloat", desc="Torus: thickness of the tube (radius, in the Empty's size)",
            default=0.25, mn=0.001)
    _socket(t, "Length", "NodeSocketFloat", desc="Capsule: half the length of the straight part (in the Empty's size)",
            default=1.0, mn=0.0)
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
    tor_d = b.math("DIVIDE", b.math("SQRT", b.math("ADD", b.math("POWER", b.math("SUBTRACT", rxy, 1.0), 2.0),
                                                    b.math("MULTIPLY", z, z))),
                   b.math("MAXIMUM", gi.outputs["Ring"], 1e-6))
    torus = edge(tor_d)
    h = b.math("MAXIMUM", gi.outputs["Length"], 0.0)
    zc = b.math("SUBTRACT", z, b.math("MINIMUM", b.math("MAXIMUM", z, b.math("MULTIPLY", h, -1.0)), h))
    capsule = edge(b.math("SQRT", b.math("ADD", b.math("MULTIPLY", rxy, rxy), b.math("MULTIPLY", zc, zc))))
    w = _menu_switch(b, gi.outputs["Shape"], SHAPES, (sphere, box, cyl, cone, linear, radial, torus, capsule))
    inv_w = b.math("SUBTRACT", 1.0, w)
    sw = b.node("GeometryNodeSwitch", input_type="FLOAT")
    b.link(gi.outputs["Invert"], sw.inputs["Switch"]); b.link(w, sw.inputs["False"]); b.link(inv_w, sw.inputs["True"])
    b.link(sw.outputs[0], go.inputs["Weight"])
    t["nmg_v"] = _FIELD_VERSION
    return t


# ------------------------------------------------------------------ MoGraph Effector
def get_effector():
    t, new = _fresh(EFFECTOR, "Plain, Random, Noise or Step on the instances of your own tree, weighted by a field "
                              "(plug a MoGraph Field). Runs natively in Geometry Nodes", _EFFECTOR_VERSION)
    if not new:
        return t
    for it in list(t.interface.items_tree):      # v1 tinha 'Noise Speed' (andava com o tempo): virou W
        if getattr(it, "item_type", "") == "SOCKET" and it.name == "Noise Speed":
            t.interface.remove(it)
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
    _socket(t, "W", "NodeSocketFloat", desc="Fourth dimension of the noise: changes its pattern in place. "
                                         "Keyframe it to animate", default=0.0)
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
    # Noise: ruído 4D na posição (W é um slider: nada anda sozinho com o tempo)
    wtime = gi.outputs["W"]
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
    t["nmg_v"] = _EFFECTOR_VERSION
    return t


# ------------------------------------------------------------------ MoGraph MoSpline
MOSPLINE = "MoGraph MoSpline"
_MOSPLINE_VERSION = 1


def get_mospline():
    """Uma curva que nasce de cada clone/ponto (como o MoSpline do C4D): comprimento, curvatura,
    espiral, ruído e gravidade; o peso (ligue um MoGraph Field ou o w_<effector>) faz crescer."""
    t, new = _fresh(MOSPLINE, "One curve grows out of each instance or point, along its local Z: Length, Curl, Spiral, "
                              "Noise and Gravity. Plug a MoGraph Field (or a w_<effector> attribute) in Weight to grow "
                              "them where the field is", _MOSPLINE_VERSION)
    if not new:
        return t
    S = "NodeSocket"
    _socket(t, "Geometry", S + "Geometry", desc="Instances (e.g. Read Clones > Instances), points or mesh vertices")
    _socket(t, "Weight", S + "Float", desc="0–1 per clone. Plug a MoGraph Field, or Named Attribute w_<effector>",
            default=1.0, mn=0.0, mx=1.0, subtype="FACTOR")
    _socket(t, "Grow by Weight", S + "Bool", desc="The weight grows the curve (End × weight)", default=True)
    _socket(t, "Length by Weight", S + "Bool", desc="The weight also scales the length", default=False)
    _socket(t, "Length", S + "Float", desc="Length of each curve", default=1.0, mn=0.0, subtype="DISTANCE")
    _socket(t, "Start", S + "Float", desc="Where the curve starts (0–1)", default=0.0, mn=0.0, mx=1.0, subtype="FACTOR")
    _socket(t, "End", S + "Float", desc="Where the curve ends (0–1). Animate 0→1 to grow", default=1.0, mn=0.0,
            mx=1.0, subtype="FACTOR")
    _socket(t, "Resolution", S + "Int", desc="Points per curve", default=24, mn=1, mx=512)
    _socket(t, "Direction", S + "Vector", desc="Turns the growth direction (the clone's local Z) by this rotation",
            subtype="EULER")
    _socket(t, "Curl", S + "Float", desc="Bends each curve by this angle in total (around its local X)",
            default=0.0, subtype="ANGLE")
    _socket(t, "Spiral Radius", S + "Float", desc="Radius of a spiral around the growth direction", default=0.0,
            mn=0.0, subtype="DISTANCE")
    _socket(t, "Spiral Turns", S + "Float", desc="Turns of the spiral along the curve", default=3.0)
    _socket(t, "Noise", S + "Float", desc="Random wiggle (grows along the curve)", default=0.0, mn=0.0,
            subtype="DISTANCE")
    _socket(t, "Noise Scale", S + "Float", desc="How many wiggles along the curve", default=2.0, mn=0.0)
    _socket(t, "Seed", S + "Int", desc="Changes the noise", default=0)
    _socket(t, "Gravity", S + "Float", desc="Pulls the tip down (world −Z), proportional to the length", default=0.0)
    _socket(t, "Radius", S + "Float", desc="Curve radius (thickness of the tube)", default=0.02, mn=0.0,
            subtype="DISTANCE")
    _socket(t, "Taper", S + "Float", desc="The radius thins out to the tip (1 = point)", default=1.0, mn=0.0, mx=1.0,
            subtype="FACTOR")
    _socket(t, "Tube", S + "Bool", desc="Off: just the curves; on: a mesh tube with Radius", default=False)
    _socket(t, "Curves", S + "Geometry", io="OUTPUT",
            desc="One curve per clone. Point attributes: mospline_u (0 at the root, 1 at the tip), clone_index")
    b = _B(t)
    N, L = b.N, b.L
    gi = b.node("NodeGroupInput"); go = b.node("NodeGroupOutput")
    G = gi.outputs
    # --- raízes: instâncias (com a rotação delas), nuvem de pontos e vértices de malha
    sep = b.node("GeometryNodeSeparateComponents"); b.link(G["Geometry"], sep.inputs[0])
    sr = b.node("GeometryNodeStoreNamedAttribute", data_type="QUATERNION", domain="INSTANCE")
    sr.inputs["Name"].default_value = "rotation"
    b.link(sep.outputs["Instances"], sr.inputs["Geometry"])
    b.link(b.node("GeometryNodeInputInstanceRotation").outputs[0], sr.inputs["Value"])
    i2p = b.node("GeometryNodeInstancesToPoints"); b.link(sr.outputs[0], i2p.inputs["Instances"])
    m2p = b.node("GeometryNodeMeshToPoints"); b.link(sep.outputs["Mesh"], m2p.inputs["Mesh"])
    jn = b.node("GeometryNodeJoinGeometry")
    for g_ in (m2p.outputs[0], sep.outputs["Point Cloud"], i2p.outputs[0]):
        b.link(g_, jn.inputs[0])
    sw_ = b.node("GeometryNodeStoreNamedAttribute", data_type="FLOAT", domain="POINT")
    sw_.inputs["Name"].default_value = "_ms_w"
    b.link(jn.outputs[0], sw_.inputs["Geometry"]); b.link(G["Weight"], sw_.inputs["Value"])
    roots = sw_.outputs[0]
    ds = b.node("GeometryNodeAttributeDomainSize")
    for attr in ("component", "component_type"):
        if hasattr(ds, attr):
            setattr(ds, attr, "POINTCLOUD")
            break
    b.link(roots, ds.inputs[0])
    n = ds.outputs["Point Count"]
    res = b.math("MAXIMUM", G["Resolution"], 1.0)
    per = b.math("ADD", res, 1.0)
    pts = b.node("GeometryNodePoints"); b.link(b.math("MULTIPLY", n, per), pts.inputs["Count"])
    idx = b.node("GeometryNodeInputIndex").outputs[0]
    clone = b.math("FLOOR", b.math("DIVIDE", idx, per))
    k = b.math("SUBTRACT", idx, b.math("MULTIPLY", clone, per))
    s = b.math("DIVIDE", k, res)

    def samp(dtype, val):
        si = b.node("GeometryNodeSampleIndex", data_type=dtype, domain="POINT")
        b.link(roots, si.inputs["Geometry"]); b.link(val, si.inputs["Value"]); b.link(clone, si.inputs["Index"])
        return si.outputs[0]

    def named(dtype, name):
        na = b.node("GeometryNodeInputNamedAttribute", data_type=dtype)
        na.inputs["Name"].default_value = name
        return na.outputs["Attribute"]
    origin = samp("FLOAT_VECTOR", b.node("GeometryNodeInputPosition").outputs[0])
    rot = samp("QUATERNION", named("QUATERNION", "rotation"))
    w = samp("FLOAT", named("FLOAT", "_ms_w"))
    # crescer e comprimento pelo peso: x × (1 − on + on × w)
    def by_w(x, on):
        return b.math("MULTIPLY", x, b.math("ADD", b.math("SUBTRACT", 1.0, on), b.math("MULTIPLY", on, w)))
    end = by_w(G["End"], G["Grow by Weight"])
    length = by_w(G["Length"], G["Length by Weight"])
    u = b.math("ADD", G["Start"], b.math("MULTIPLY", b.math("SUBTRACT", end, G["Start"]), s))
    # curvatura: arco no plano YZ local (Curl = ângulo total)
    c = G["Curl"]
    tiny = b.math("LESS_THAN", b.math("ABSOLUTE", c), 1e-4)
    cs = b.math("ADD", c, b.math("MULTIPLY", tiny, 1e-4))
    ang = b.math("MULTIPLY", cs, u)
    yl = b.math("MULTIPLY", b.math("DIVIDE", b.math("SUBTRACT", 1.0, b.math("COSINE", ang)), cs), length)
    zl = b.math("MULTIPLY", b.math("DIVIDE", b.math("SINE", ang), cs), length)
    a2 = b.math("MULTIPLY", b.math("MULTIPLY", G["Spiral Turns"], 6.28318531), u)
    xs = b.math("MULTIPLY", G["Spiral Radius"], b.math("SUBTRACT", b.math("COSINE", a2), 1.0))
    ys = b.math("MULTIPLY", G["Spiral Radius"], b.math("SINE", a2))
    local = b.combine(xs, b.math("ADD", yl, ys), zl)
    e2r = b.node("FunctionNodeEulerToRotation"); b.link(G["Direction"], e2r.inputs[0])
    rr = b.node("FunctionNodeRotateRotation", rotation_space="LOCAL")
    b.link(rot, rr.inputs["Rotation"]); b.link(e2r.outputs[0], rr.inputs["Rotate By"])
    rv = b.node("FunctionNodeRotateVector"); b.link(local, rv.inputs["Vector"]); b.link(rr.outputs[0], rv.inputs["Rotation"])
    # ruído (cresce ao longo da curva) e gravidade (−Z do mundo)
    nz = b.node("ShaderNodeTexNoise", noise_dimensions="4D")
    b.link(b.combine(b.math("MULTIPLY", u, G["Noise Scale"]), 0.0, 0.0), nz.inputs["Vector"])
    b.link(b.math("ADD", b.math("MULTIPLY", clone, 7.31), G["Seed"]), nz.inputs["W"])
    nz.inputs["Scale"].default_value = 1.0; nz.inputs["Detail"].default_value = 1.0
    amp = b.math("MULTIPLY", b.math("MULTIPLY", G["Noise"], 2.0), u)
    sc_n = b.node("ShaderNodeVectorMath", operation="SCALE")
    b.link(b.vmath("SUBTRACT", nz.outputs["Color"], (0.5, 0.5, 0.5)), sc_n.inputs[0]); b.link(amp, sc_n.inputs["Scale"])
    noff = sc_n.outputs["Vector"]
    grav = b.combine(0.0, 0.0, b.math("MULTIPLY", b.math("MULTIPLY", b.math("MULTIPLY", G["Gravity"], -1.0),
                                                                    b.math("MULTIPLY", u, u)), length))
    p = b.vmath("ADD", b.vmath("ADD", origin, rv.outputs[0]), b.vmath("ADD", noff, grav))
    sp = b.node("GeometryNodeSetPosition"); b.link(pts.outputs[0], sp.inputs["Geometry"]); b.link(p, sp.inputs["Position"])
    st1 = b.node("GeometryNodeStoreNamedAttribute", data_type="FLOAT", domain="POINT")
    st1.inputs["Name"].default_value = "mospline_u"
    b.link(sp.outputs[0], st1.inputs["Geometry"]); b.link(s, st1.inputs["Value"])
    st2 = b.node("GeometryNodeStoreNamedAttribute", data_type="INT", domain="POINT")
    st2.inputs["Name"].default_value = "clone_index"
    b.link(st1.outputs[0], st2.inputs["Geometry"]); b.link(clone, st2.inputs["Value"])
    p2c = b.node("GeometryNodePointsToCurves")
    b.link(st2.outputs[0], p2c.inputs["Points"]); b.link(clone, p2c.inputs["Curve Group ID"]); b.link(k, p2c.inputs["Weight"])
    # raio afinando na ponta
    rad = b.math("MULTIPLY", G["Radius"], b.math("SUBTRACT", 1.0, b.math("MULTIPLY", G["Taper"], named("FLOAT", "mospline_u"))))
    scr = b.node("GeometryNodeSetCurveRadius"); b.link(p2c.outputs[0], scr.inputs["Curve"]); b.link(rad, scr.inputs["Radius"])
    circ = b.node("GeometryNodeCurvePrimitiveCircle"); circ.inputs["Resolution"].default_value = 8
    circ.inputs["Radius"].default_value = 1.0
    c2m = b.node("GeometryNodeCurveToMesh")
    b.link(scr.outputs[0], c2m.inputs["Curve"]); b.link(circ.outputs["Curve"], c2m.inputs["Profile Curve"])
    b.link(b.node("GeometryNodeInputRadius").outputs[0], c2m.inputs["Scale"])
    if "Fill Caps" in c2m.inputs:
        c2m.inputs["Fill Caps"].default_value = True
    tube = b.node("GeometryNodeSwitch", input_type="GEOMETRY")
    b.link(G["Tube"], tube.inputs["Switch"]); b.link(scr.outputs[0], tube.inputs["False"]); b.link(c2m.outputs[0], tube.inputs["True"])
    b.link(tube.outputs[0], go.inputs["Curves"])
    t["nmg_v"] = _MOSPLINE_VERSION
    return t


# ------------------------------------------------------------------ Curve to hair shape (tubo)
HAIR_SHAPE = "Curve to hair shape"


def get_hair_shape():
    """O node group 'Curve to hair shape' do Nakan (perfil, afinamento, twist, caps, UV), embutido no
    addon. Se o arquivo já tem um com esse nome, usa o do arquivo."""
    import os
    t = bpy.data.node_groups.get(HAIR_SHAPE)
    if t is not None and t.bl_idname == "GeometryNodeTree":
        return t
    path = os.path.join(os.path.dirname(__file__), "assets", "curve_to_hair_shape.blend")
    with bpy.data.libraries.load(path, link=False) as (src, dst):
        dst.node_groups = [HAIR_SHAPE]
    t = bpy.data.node_groups.get(HAIR_SHAPE)
    return t
