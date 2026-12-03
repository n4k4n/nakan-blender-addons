"""Node group "NMG Marcar MoGraph": escolhe quais instâncias do GN viram clones.

Solte o node antes do Group Output (ou use o botão do painel). Entradas:
  Seleção    quais instâncias este node marca (o resto continua aparecendo normal)
  Principal  as marcadas com Principal viram os clones do MoGraph; as outras ficam
             guardadas como alvo (canal) para o Inheritance e não aparecem
  Canal      número do grupo das instâncias alvo (Inheritance → "Source Channel")
  ID         ordem dos clones (cascata do Step/Delay) e par principal ↔ alvo
  Peso       vira a camada de Field "GN Attribute" (0–1 por clone)
Pode haver vários nodes no mesmo GN (um por grupo), juntados com Join Geometry.
Ele só grava atributos nas instâncias (nmg_mark, nmg_main, nmg_channel, nmg_id,
nmg_weight): sem o addon, o GN continua funcionando igual.
"""
import bpy
import numpy as np

GROUP = "MoGraph Mark"
READER = "MoGraph Read Clones"
TRACER = "MoGraph Tracer"
INFO = "MoGraph Clone Info"
NEAREST = "MoGraph Nearest Clone"

# versões < 1.0: nomes em português (renomear mantém as ligações e os valores)
_OLD = {
    GROUP: ("NMG Marcar MoGraph", {"Seleção": "Selection", "Principal": "Main", "Canal": "Channel",
                                   "Peso": "Weight"}),
    READER: ("NMG Ler Clones", {"Objeto MoGraph": "MoGraph Object", "Instâncias": "Instances", "Pontos": "Points"}),
    TRACER: ("NMG Tracer", {"Objeto MoGraph": "MoGraph Object", "Suave": "Smooth", "Arredondar": "Round Corners",
                            "Resolução": "Resolution", "Início": "Start", "Fim": "End", "Fechar": "Closed",
                            "Espessura": "Thickness", "Curva": "Curve"}),
}


def migrate_names():
    """Renomeia os node groups e as entradas de arquivos feitos antes da 1.0."""
    for new, (old, smap) in _OLD.items():
        t = bpy.data.node_groups.get(old)
        if t is None or t.bl_idname != "GeometryNodeTree" or bpy.data.node_groups.get(new) is not None:
            continue
        t.name = new
        for it in t.interface.items_tree:
            if it.item_type == "SOCKET" and it.name in smap:
                it.name = smap[it.name]

# (nome do socket, tipo do socket, atributo, tipo do atributo)
_FIELDS = (("Selection", "NodeSocketBool", "nmg_mark", "BOOLEAN"),
           ("Main", "NodeSocketBool", "nmg_main", "BOOLEAN"),
           ("Channel", "NodeSocketInt", "nmg_channel", "INT"),
           ("ID", "NodeSocketInt", "nmg_id", "INT"),
           ("Weight", "NodeSocketFloat", "nmg_weight", "FLOAT"))


def _sockets(t):
    return {it.name: it for it in t.interface.items_tree
            if it.item_type == "SOCKET" and it.in_out == "INPUT"}


def _ensure_interface(t):
    """Cria as entradas que faltam (arquivos com o node antigo ganham Principal e Canal
    sem perder as ligações das entradas que já existiam)."""
    io = t.interface
    have = _sockets(t)
    if "Geometry" not in have:
        io.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    for name, stype, _a, _d in _FIELDS:
        s = _sockets(t).get(name)
        if s is None:
            s = io.new_socket(name, in_out="INPUT", socket_type=stype)
            if name == "Selection":
                s.default_value = True
                s.description = "Which instances this node marks for MoGraph"
            elif name == "Main":
                s.default_value = True
                s.description = ("On: the marked instances become the MoGraph clones. Off: they're kept as targets (Channel) for "
                                 "Inheritance and stay hidden")
            elif name == "Channel":
                s.default_value = 1; s.min_value = 0
                s.description = "Group number of these target instances (Inheritance > Source Channel)"
            elif name == "ID":
                s.description = "Order of the clones (Step/Delay/ID Cascade) and main ↔ target pairing; empty = ID or index"
                try:
                    s.default_input = "ID_OR_INDEX"
                except Exception:
                    try:
                        s.default_input = "INDEX"
                    except Exception:
                        pass
            elif name == "Weight":
                s.default_value = 1.0; s.min_value = 0.0; s.max_value = 1.0
                s.description = "Weight per clone for the 'GN Attribute' falloff layer"
    # ordem: Geometry, Seleção, Principal, Canal, ID, Peso
    for name in ("Geometry",) + tuple(f[0] for f in _FIELDS):
        s = _sockets(t)[name]
        last = max(it.position for it in io.items_tree if it.item_type == "SOCKET")
        io.move(s, last + 1)
    if not any(it.item_type == "SOCKET" and it.in_out == "OUTPUT" for it in io.items_tree):
        io.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")


def _build_nodes(t):
    N, L = t.nodes, t.links
    for n in list(N):
        N.remove(n)
    gi = N.new("NodeGroupInput"); gi.location = (-700, 0)
    go = N.new("NodeGroupOutput"); go.location = (900, 0)
    geo = gi.outputs["Geometry"]
    x = -450
    for sock, _stype, name, dtype in _FIELDS:
        n = N.new("GeometryNodeStoreNamedAttribute"); n.data_type = dtype; n.domain = "INSTANCE"
        n.location = (x, 0); x += 260
        n.inputs["Name"].default_value = name
        L.new(geo, n.inputs["Geometry"])
        L.new(gi.outputs[sock], n.inputs["Value"])
        geo = n.outputs["Geometry"]
    L.new(geo, go.inputs["Geometry"])


def get_group():
    t = bpy.data.node_groups.get(GROUP)
    if t is not None and t.bl_idname == "GeometryNodeTree":
        if "Main" not in _sockets(t) or "Channel" not in _sockets(t):
            _ensure_interface(t)        # versão antiga do node: atualiza no lugar
            _build_nodes(t)
            # nodes que já existiam: as entradas novas nascem com o valor zerado. Principal
            # ligado mantém o comportamento antigo (todas as marcadas viram clones).
            for tree in bpy.data.node_groups:
                for n in getattr(tree, "nodes", ()):
                    if n.bl_idname == "GeometryNodeGroup" and n.node_tree == t:
                        if not n.inputs["Main"].is_linked:
                            n.inputs["Main"].default_value = True
                        if not n.inputs["Channel"].is_linked:
                            n.inputs["Channel"].default_value = 1
        return t
    t = bpy.data.node_groups.new(GROUP, "GeometryNodeTree")
    t.description = ("Marks instances for Nakan MoGraph Live: Selection (which ones), Main (they become clones) or the"
                     " target of a Channel (Inheritance), ID (order and pairing), Weight (GN Attribute falloff)")
    _ensure_interface(t)
    _build_nodes(t)
    return t


def upgrade_existing():
    """Atualiza o node de marcação de arquivos antigos (chamado ao abrir/registrar)."""
    migrate_names()
    t = bpy.data.node_groups.get(GROUP)
    if t is not None and t.bl_idname == "GeometryNodeTree":
        get_group()
    # grupos de versões anteriores: refeitos por dentro (as ligações continuam)
    if bpy.data.node_groups.get(READER) is not None:
        get_reader()
    from . import gn_nodes
    if bpy.data.node_groups.get(gn_nodes.FIELD) is not None:
        gn_nodes.get_field()
    if bpy.data.node_groups.get(gn_nodes.EFFECTOR) is not None:
        gn_nodes.get_effector()




_READER_VERSION = 4


def get_reader():
    """Node group que traz o resultado de um objeto MoGraph para qualquer GN.
    Versões antigas são refeitas por dentro no mesmo grupo (as ligações dos usuários continuam)."""
    t = bpy.data.node_groups.get(READER)
    if t is not None and t.bl_idname == "GeometryNodeTree" and t.get("nmg_v", 0) >= _READER_VERSION:
        return t
    if t is None or t.bl_idname != "GeometryNodeTree":
        t = bpy.data.node_groups.new(READER, "GeometryNodeTree")
    else:
        t.nodes.clear()
    t.description = ("The result of a Nakan MoGraph object. Instances: the clones themselves (the real pieces, ready "
                     "to edit, realize or shade), with every clone attribute. Points: one point per clone with "
                     "rotation/scale. Weight: the weight of the effector named in Effector, on either")
    io = t.interface

    def sock(name, in_out, stype, desc=""):
        for it in io.items_tree:
            if getattr(it, "item_type", "") == "SOCKET" and it.in_out == in_out and it.name == name:
                return it
        s_ = io.new_socket(name, in_out=in_out, socket_type=stype)
        s_.description = desc
        return s_
    sock("MoGraph Object", "INPUT", "NodeSocketObject", "The _MoGraph object to read")
    sock("Effector", "INPUT", "NodeSocketString",
         "Name of an effector as it shows in the list (e.g. Plain 2): its weight comes out of Weight")
    sock("Instances", "OUTPUT", "NodeSocketGeometry",
         "The clones themselves (the real pieces), with color, clone_index, piece_index, progress, speed, "
         "w_<effector>… Realize them, edit them, or read the attributes in a material (Attribute: Instancer)")
    sock("Points", "OUTPUT", "NodeSocketGeometry", "One point per clone with rotation, scale and the same attributes")
    sock("Trails", "OUTPUT", "NodeSocketGeometry",
         "One curve per clone through its last positions (set Trail Frames in the MoGraph panel). "
         "Point attribute trail_age: 0 = now, 1 = oldest")
    ws = sock("Weight", "OUTPUT", "NodeSocketFloat",
              "Weight (0–1) of the effector named in Effector, now. A field: use it on Instances or Points "
              "(e.g. Color Ramp → Store Named Attribute for a material)")
    try:
        ws.structure_type = "FIELD"
    except Exception:
        pass
    N, L = t.nodes, t.links
    gi = N.new("NodeGroupInput"); gi.location = (-800, 0)
    go = N.new("NodeGroupOutput"); go.location = (900, 0)
    oi = N.new("GeometryNodeObjectInfo"); oi.location = (-600, 0); oi.transform_space = "RELATIVE"
    L.new(gi.outputs[0], oi.inputs["Object"])
    sep = N.new("GeometryNodeSeparateComponents"); sep.location = (-400, 0)
    L.new(oi.outputs["Geometry"], sep.inputs[0])
    # só as instâncias dos clones (o resto da fonte, com Keep Rest, não tem clone_index)
    has = N.new("GeometryNodeInputNamedAttribute"); has.data_type = "INT"; has.location = (-400, -250)
    has.inputs["Name"].default_value = "clone_index"
    nb = N.new("FunctionNodeBooleanMath"); nb.operation = "NOT"; nb.location = (-200, -250)
    L.new(has.outputs["Exists"], nb.inputs[0])
    keep = N.new("GeometryNodeDeleteGeometry"); keep.domain = "INSTANCE"; keep.location = (-200, 0)
    L.new(sep.outputs["Instances"], keep.inputs["Geometry"]); L.new(nb.outputs[0], keep.inputs["Selection"])
    L.new(keep.outputs[0], go.inputs["Instances"])
    # exibição Box/Points no viewport: o transform verdadeiro do clone está em nmg_xform
    xf = N.new("GeometryNodeInputNamedAttribute"); xf.data_type = "FLOAT4X4"; xf.location = (-200, -450)
    xf.inputs["Name"].default_value = "nmg_xform"
    sit = N.new("GeometryNodeSetInstanceTransform"); sit.location = (0, -150)
    L.new(keep.outputs[0], sit.inputs["Instances"]); L.new(xf.outputs["Exists"], sit.inputs["Selection"])
    L.new(xf.outputs["Attribute"], sit.inputs["Transform"])
    s1 = N.new("GeometryNodeStoreNamedAttribute"); s1.data_type = "QUATERNION"; s1.domain = "INSTANCE"
    s1.inputs["Name"].default_value = "rotation"; s1.location = (200, -150)
    L.new(sit.outputs[0], s1.inputs["Geometry"])
    L.new(N.new("GeometryNodeInputInstanceRotation").outputs[0], s1.inputs["Value"])
    s2 = N.new("GeometryNodeStoreNamedAttribute"); s2.data_type = "FLOAT_VECTOR"; s2.domain = "INSTANCE"
    s2.inputs["Name"].default_value = "scale"; s2.location = (400, -150)
    L.new(s1.outputs[0], s2.inputs["Geometry"])
    L.new(N.new("GeometryNodeInputInstanceScale").outputs[0], s2.inputs["Value"])
    i2p = N.new("GeometryNodeInstancesToPoints"); i2p.location = (600, -150)
    L.new(s2.outputs[0], i2p.inputs["Instances"])
    rm = N.new("GeometryNodeRemoveAttribute"); rm.location = (750, -150)
    try:
        rm.inputs["Pattern Mode"].default_value = "Wildcard"
    except Exception:
        pass
    rm.inputs["Name"].default_value = "nmg_*"
    L.new(i2p.outputs[0], rm.inputs["Geometry"])
    L.new(rm.outputs[0], go.inputs["Points"])
    L.new(sep.outputs["Curve"], go.inputs["Trails"])
    # Weight: o atributo "w_" + nome do effector (o addon grava os dois nomes: exato e w_plain_2)
    pre = N.new("FunctionNodeInputString"); pre.location = (300, -600); pre.string = "w_"
    js = N.new("GeometryNodeStringJoin"); js.location = (500, -550)
    L.new(gi.outputs["Effector"], js.inputs["Strings"])
    L.new(pre.outputs[0], js.inputs["Strings"])          # a última ligação entra primeiro: "w_" + nome
    wa = N.new("GeometryNodeInputNamedAttribute"); wa.data_type = "FLOAT"; wa.location = (700, -550)
    L.new(js.outputs[0], wa.inputs["Name"])
    L.new(wa.outputs["Attribute"], go.inputs["Weight"])
    t["nmg_v"] = _READER_VERSION
    return t




# ------------------------------------------------------------------ dados por clone como fields
_INFO_OUTPUTS = (
    # (saída, tipo do socket, tipo do Sample Index, atributo; None = posição)
    ("Position", "NodeSocketVector", "FLOAT_VECTOR", None),
    ("Rotation", "NodeSocketRotation", "QUATERNION", "rotation"),
    ("Scale", "NodeSocketVector", "FLOAT_VECTOR", "scale"),
    ("Rest Position", "NodeSocketVector", "FLOAT_VECTOR", "rest_position"),
    ("Offset", "NodeSocketVector", "FLOAT_VECTOR", "offset"),
    ("Velocity", "NodeSocketVector", "FLOAT_VECTOR", "velocity"),
    ("Speed", "NodeSocketFloat", "FLOAT", "speed"),
    ("Progress", "NodeSocketFloat", "FLOAT", "progress"),
    ("Color", "NodeSocketColor", "FLOAT_COLOR", "color"),
    ("ID", "NodeSocketInt", "INT", "clone_id"),
    ("Piece Index", "NodeSocketInt", "INT", "piece_index"),
)
_INFO_DESC = {
    "Position": "Where the clone is now",
    "Rotation": "The clone's rotation now",
    "Scale": "The clone's scale now",
    "Rest Position": "Where the clone was before the effectors",
    "Offset": "Position minus Rest Position: how far the effectors moved it",
    "Velocity": "Units per second, from the previous frame",
    "Speed": "Length of Velocity",
    "Progress": "How far the clone went towards its Inheritance target (0–1; the last Inheritance of the stack)",
    "Color": "The clone's color (effectors with Color on)",
    "ID": "The clone's ID (Mark node ID, or its index)",
    "Piece Index": "Which piece/object of the source it is",
}
_INFO_VERSION = 1


def _build_info(name, nearest):
    t = bpy.data.node_groups.get(name)
    if t is not None and t.bl_idname == "GeometryNodeTree" and t.get("nmg_v", 0) >= _INFO_VERSION:
        return t
    if t is None or t.bl_idname != "GeometryNodeTree":
        t = bpy.data.node_groups.new(name, "GeometryNodeTree")
    else:
        t.nodes.clear()
        t.interface.clear()
    if nearest:
        t.description = ("Data of the clone of a MoGraph object nearest to each point (Position input). Use it to "
                         "drive any geometry with the clones: color, scale, weight of an effector…")
    else:
        t.description = ("Data of each clone of a MoGraph object as fields (Index input = which clone). Use it "
                         "after Instance on Points, or on any geometry with one element per clone")
    io = t.interface
    s = io.new_socket("MoGraph Object", in_out="INPUT", socket_type="NodeSocketObject")
    s.description = "The _MoGraph object to read"
    if nearest:
        s = io.new_socket("Position", in_out="INPUT", socket_type="NodeSocketVector")
        s.default_input = "POSITION"; s.hide_value = True
        s.description = "Where to look for the nearest clone (default: the position of each element)"
    else:
        s = io.new_socket("Index", in_out="INPUT", socket_type="NodeSocketInt")
        s.default_input = "INDEX"; s.hide_value = True
        s.description = "Which clone (default: the index of each element)"
    s = io.new_socket("Attribute", in_out="INPUT", socket_type="NodeSocketString")
    s.description = "Any other attribute of the clones, e.g. w_plain (weight of the effector 'Plain')"
    for nm, st, _dt, _a in _INFO_OUTPUTS:
        o = io.new_socket(nm, in_out="OUTPUT", socket_type=st)
        o.description = _INFO_DESC.get(nm, "")
    o = io.new_socket("Attribute Value", in_out="OUTPUT", socket_type="NodeSocketFloat")
    o.description = "Value of the attribute named in the Attribute input"
    if nearest:
        o = io.new_socket("Distance", in_out="OUTPUT", socket_type="NodeSocketFloat")
        o.description = "Distance to the nearest clone"
        o = io.new_socket("Clone Index", in_out="OUTPUT", socket_type="NodeSocketInt")
        o.description = "Index of the nearest clone"
    o = io.new_socket("Count", in_out="OUTPUT", socket_type="NodeSocketInt")
    o.description = "Number of clones"
    N, L = t.nodes, t.links
    gi = N.new("NodeGroupInput"); gi.location = (-900, 0)
    go = N.new("NodeGroupOutput"); go.location = (600, 0)
    rd = N.new("GeometryNodeGroup"); rd.node_tree = get_reader(); rd.location = (-650, 200)
    L.new(gi.outputs["MoGraph Object"], rd.inputs[0])
    pts = rd.outputs["Points"]
    if nearest:
        sn = N.new("GeometryNodeSampleNearest"); sn.domain = "POINT"; sn.location = (-400, -400)
        L.new(pts, sn.inputs["Geometry"]); L.new(gi.outputs["Position"], sn.inputs["Sample Position"])
        idx = sn.outputs["Index"]
    else:
        idx = gi.outputs["Index"]
    y = 400
    sampled = {}
    for nm, _st, dt, attr in list(_INFO_OUTPUTS) + [("Attribute Value", None, "FLOAT", "__attr__")]:
        if attr is None:
            val = N.new("GeometryNodeInputPosition").outputs[0]
        else:
            na = N.new("GeometryNodeInputNamedAttribute"); na.data_type = dt; na.location = (-400, y)
            if attr == "__attr__":
                L.new(gi.outputs["Attribute"], na.inputs["Name"])
            else:
                na.inputs["Name"].default_value = attr
            val = na.outputs["Attribute"]
        si = N.new("GeometryNodeSampleIndex"); si.data_type = dt; si.domain = "POINT"; si.location = (0, y)
        L.new(pts, si.inputs["Geometry"]); L.new(val, si.inputs["Value"]); L.new(idx, si.inputs["Index"])
        L.new(si.outputs[0], go.inputs[nm])
        sampled[nm] = si.outputs[0]
        y -= 160
    if nearest:
        dm = N.new("ShaderNodeVectorMath"); dm.operation = "DISTANCE"; dm.location = (300, -1600)
        L.new(sampled["Position"], dm.inputs[0]); L.new(gi.outputs["Position"], dm.inputs[1])
        L.new(dm.outputs["Value"], go.inputs["Distance"])
        L.new(idx, go.inputs["Clone Index"])
    ds = N.new("GeometryNodeAttributeDomainSize"); ds.location = (0, -1800)
    for attr in ("component", "component_type"):          # o nome mudou entre versões
        if hasattr(ds, attr):
            setattr(ds, attr, "POINTCLOUD")
            break
    L.new(pts, ds.inputs[0])
    L.new(ds.outputs["Point Count"], go.inputs["Count"])
    t["nmg_v"] = _INFO_VERSION
    return t


def get_info():
    return _build_info(INFO, False)


def get_nearest():
    return _build_info(NEAREST, True)


def _menu(node, name, value):
    """Define um modo que no Blender 5.x pode ser socket de menu ou propriedade do node."""
    s = node.inputs.get(name)
    if s is not None and s.type == "MENU":
        try:
            s.default_value = value
            return
        except Exception:
            pass
    for attr in ("mode", name.lower()):
        if hasattr(node, attr):
            try:
                setattr(node, attr, value.upper().replace(" ", "_"))
                return
            except Exception:
                pass


def get_tracer():
    """Curva que passa pelos clones de um MoGraph na ordem do ID (como o Tracer do C4D)."""
    t = bpy.data.node_groups.get(TRACER)
    if t is not None and t.bl_idname == "GeometryNodeTree":
        return t
    t = bpy.data.node_groups.new(TRACER, "GeometryNodeTree")
    t.description = ("A curve through the clones of a MoGraph object, in ID order. Animate End (or Start) to grow the "
                     "curve; it follows the clones live and from the bake")
    io = t.interface

    def sock(name, stype, default=None, mn=None, mx=None, desc="", sub=None):
        s = io.new_socket(name, in_out="INPUT", socket_type=stype)
        if default is not None:
            s.default_value = default
        if mn is not None:
            s.min_value = mn
        if mx is not None:
            s.max_value = mx
        if sub:
            s.subtype = sub
        s.description = desc
        return s
    sock("MoGraph Object", "NodeSocketObject", desc="The _MoGraph object whose clones the curve connects")
    sock("Smooth", "NodeSocketBool", True, desc="On: a smooth curve through the clones (Catmull-Rom). Off: straight lines between the clones")
    sock("Round Corners", "NodeSocketFloat", 0.0, 0.0, None, "With Smooth off: the corner radius (0 = sharp corner)",
         "DISTANCE")
    sock("Resolution", "NodeSocketInt", 12, 1, 64, "Points between two clones (smooth curve and rounded corners)")
    sock("Start", "NodeSocketFloat", 0.0, 0.0, 1.0, "Where the curve starts (0–1)", "FACTOR")
    sock("End", "NodeSocketFloat", 1.0, 0.0, 1.0, "Where the curve ends (0–1). Animate from 0 to 1 to grow it",
         "FACTOR")
    sock("Closed", "NodeSocketBool", False, desc="Connects the last clone to the first")
    sock("Thickness", "NodeSocketFloat", 0.0, 0.0, None, "0 = just the curve; above 0 = a tube with this radius",
         "DISTANCE")
    io.new_socket("Curve", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    N, L = t.nodes, t.links
    gi = N.new("NodeGroupInput"); gi.location = (-1400, 0)
    go = N.new("NodeGroupOutput"); go.location = (1600, 0)
    rd = N.new("GeometryNodeGroup"); rd.node_tree = get_reader(); rd.location = (-1150, 0)
    L.new(gi.outputs["MoGraph Object"], rd.inputs["MoGraph Object"])
    ci = N.new("GeometryNodeInputNamedAttribute"); ci.data_type = "INT"; ci.location = (-1150, -250)
    ci.inputs["Name"].default_value = "clone_index"
    p2c = N.new("GeometryNodePointsToCurves"); p2c.location = (-900, 0)
    L.new(rd.outputs["Points"], p2c.inputs["Points"]); L.new(ci.outputs["Attribute"], p2c.inputs["Weight"])
    cyc = N.new("GeometryNodeSetSplineCyclic"); cyc.location = (-700, 0)
    L.new(p2c.outputs[0], cyc.inputs["Geometry"]); L.new(gi.outputs["Closed"], cyc.inputs["Cyclic"])
    # suave: Catmull-Rom com resolução
    cr = N.new("GeometryNodeCurveSplineType"); cr.location = (-450, 200)
    try:
        cr.spline_type = "CATMULL_ROM"
    except Exception:
        _menu(cr, "Type", "Catmull Rom")
    L.new(cyc.outputs[0], cr.inputs["Curve"])
    res = N.new("GeometryNodeSetSplineResolution"); res.location = (-250, 200)
    L.new(cr.outputs[0], res.inputs["Geometry"]); L.new(gi.outputs["Resolution"], res.inputs["Resolution"])
    rs1 = N.new("GeometryNodeResampleCurve"); rs1.location = (-50, 200)
    _menu(rs1, "Mode", "Evaluated")
    L.new(res.outputs[0], rs1.inputs["Curve"])
    # retas com cantos arredondados (Fillet)
    fil = N.new("GeometryNodeFilletCurve"); fil.location = (-450, -150)
    _menu(fil, "Mode", "Poly")
    L.new(cyc.outputs[0], fil.inputs["Curve"]); L.new(gi.outputs["Round Corners"], fil.inputs["Radius"])
    if "Count" in fil.inputs:
        L.new(gi.outputs["Resolution"], fil.inputs["Count"])
    if "Limit Radius" in fil.inputs:
        fil.inputs["Limit Radius"].default_value = True
    sw = N.new("GeometryNodeSwitch"); sw.input_type = "GEOMETRY"; sw.location = (200, 0)
    L.new(gi.outputs["Smooth"], sw.inputs["Switch"])
    L.new(fil.outputs[0], sw.inputs["False"]); L.new(rs1.outputs[0], sw.inputs["True"])
    # desenrolar
    trim = N.new("GeometryNodeTrimCurve"); trim.location = (450, 0)
    _menu(trim, "Mode", "Factor")
    L.new(sw.outputs[0], trim.inputs["Curve"])
    fac = [s for s in trim.inputs if s.type == "VALUE" and s.name in ("Start", "End")]
    starts = [s for s in fac if s.name == "Start"]; ends = [s for s in fac if s.name == "End"]
    if starts and ends:
        L.new(gi.outputs["Start"], starts[0]); L.new(gi.outputs["End"], ends[0])
    # tubo opcional
    circ = N.new("GeometryNodeCurvePrimitiveCircle"); circ.location = (700, -300)
    L.new(gi.outputs["Thickness"], circ.inputs["Radius"])
    L.new(gi.outputs["Resolution"], circ.inputs["Resolution"])
    c2m = N.new("GeometryNodeCurveToMesh"); c2m.location = (950, -100)
    L.new(trim.outputs[0], c2m.inputs["Curve"]); L.new(circ.outputs["Curve"], c2m.inputs["Profile Curve"])
    if "Fill Caps" in c2m.inputs:
        c2m.inputs["Fill Caps"].default_value = True
    gt = N.new("FunctionNodeCompare"); gt.data_type = "FLOAT"; gt.operation = "GREATER_THAN"; gt.location = (950, 200)
    L.new(gi.outputs["Thickness"], gt.inputs[0]); gt.inputs[1].default_value = 0.0
    sw2 = N.new("GeometryNodeSwitch"); sw2.input_type = "GEOMETRY"; sw2.location = (1300, 0)
    L.new(gt.outputs[0], sw2.inputs["Switch"])
    L.new(trim.outputs[0], sw2.inputs["False"]); L.new(c2m.outputs[0], sw2.inputs["True"])
    L.new(sw2.outputs[0], go.inputs["Curve"])
    return t


def generators_of(ob):
    """Objetos Tracer/MoSpline que leem este MoGraph: [(objeto, 'TRACER'|'MOSPLINE', modificador)]."""
    from . import gn_nodes
    tr = bpy.data.node_groups.get(TRACER)
    rd = bpy.data.node_groups.get(READER)
    ms = bpy.data.node_groups.get(gn_nodes.MOSPLINE)
    out = []
    for o in bpy.data.objects:
        if o == ob:
            continue
        for m in o.modifiers:
            if m.type != "NODES" or m.node_group is None:
                continue
            nodes = m.node_group.nodes
            groups = [n for n in nodes if n.bl_idname == "GeometryNodeGroup" and n.node_tree is not None]
            reads = any(n.node_tree in (tr, rd) and "MoGraph Object" in n.inputs
                        and n.inputs["MoGraph Object"].default_value == ob for n in groups)
            if not reads:
                continue
            if m.node_group.get("nmg_kind") == "TRAIL":
                out.append((o, "TRAIL", m))
            elif tr is not None and any(n.node_tree == tr for n in groups):
                out.append((o, "TRACER", m))
            elif ms is not None and any(n.node_tree == ms for n in groups):
                out.append((o, "MOSPLINE", m))
            break
    return out


def mod_input(m, name):
    """O valor de uma entrada exposta no modificador (para desenhar com layout.prop(x, 'value'))."""
    for it in m.node_group.interface.items_tree:
        if getattr(it, "item_type", "") == "SOCKET" and it.in_out == "INPUT" and it.name == name:
            try:
                return getattr(m.properties.inputs, it.identifier)
            except Exception:
                return None
    return None


class NMG_OT_generator_select(bpy.types.Operator):
    bl_idname = "nakan_mograph.generator_select"
    bl_label = "Select"
    bl_description = "Selects this Tracer/MoSpline object (to give it a material, for example)"
    bl_options = {"REGISTER", "UNDO"}
    name: bpy.props.StringProperty(options={"HIDDEN"})

    def execute(self, context):
        o = bpy.data.objects.get(self.name)
        if o is None:
            return {"CANCELLED"}
        for x in context.selected_objects:
            x.select_set(False)
        try:
            o.hide_set(False)
            o.select_set(True)
            context.view_layer.objects.active = o
        except RuntimeError:
            self.report({"WARNING"}, "The object is not in this view layer")
        return {"FINISHED"}


class NMG_OT_generator_remove(bpy.types.Operator):
    bl_idname = "nakan_mograph.generator_remove"
    bl_label = "Delete"
    bl_description = "Deletes this Tracer/MoSpline object"
    bl_options = {"REGISTER", "UNDO"}
    name: bpy.props.StringProperty(options={"HIDDEN"})

    def execute(self, context):
        o = bpy.data.objects.get(self.name)
        if o is None:
            return {"CANCELLED"}
        ngs = [m.node_group for m in o.modifiers if m.type == "NODES" and m.node_group is not None]
        data = o.data
        bpy.data.objects.remove(o)
        for ng in ngs:
            if ng.users == 0:
                bpy.data.node_groups.remove(ng)
        if data is not None and data.users == 0 and isinstance(data, bpy.types.Curve):
            bpy.data.curves.remove(data)
        return {"FINISHED"}


def expose_group_inputs(t, g, skip=()):
    """Copia as entradas do node group `g` para a interface da árvore `t` e liga do Group Input:
    os controles aparecem no painel do modificador (não só dentro do node)."""
    gi = t.nodes.new("NodeGroupInput"); gi.location = (g.location.x - 300, g.location.y - 150)
    for it in g.node_tree.interface.items_tree:
        if getattr(it, "item_type", "") != "SOCKET" or it.in_out != "INPUT" or it.name in skip \
                or it.socket_type == "NodeSocketGeometry":
            continue
        ns = t.interface.new_socket(it.name, in_out="INPUT", socket_type=it.socket_type)
        ns.description = it.description
        for a in ("default_value", "min_value", "max_value", "subtype"):
            if hasattr(it, a) and hasattr(ns, a):
                try:
                    setattr(ns, a, getattr(it, a))
                except Exception:
                    pass
        if it.name in gi.outputs and it.name in g.inputs:
            t.links.new(gi.outputs[it.name], g.inputs[it.name])
    return gi


_TUBE_SKIP = {"Curve"}


def _copy_socket(t, it, parent=None, name=None):
    ns = t.interface.new_socket(name or it.name, in_out="INPUT", socket_type=it.socket_type, parent=parent)
    ns.description = it.description
    for a in ("default_value", "min_value", "max_value", "subtype"):
        if hasattr(it, a) and hasattr(ns, a):
            try:
                setattr(ns, a, getattr(it, a))
            except Exception:
                pass
    return ns


def _link_by_id(t, gi, outer, node, inner):
    so = next((x for x in gi.outputs if x.identifier == outer.identifier), None)
    si = next((x for x in node.inputs if x.identifier == inner.identifier), None)
    if so is not None and si is not None:
        t.links.new(so, si)


def build_generator_tree(src, kind):
    """Árvore do objeto Tracer/MoSpline: o gerador + tubo opcional pelo 'Curve to hair shape',
    com todos os controles no modificador (o tubo em painéis)."""
    from . import gn_nodes
    t = bpy.data.node_groups.new(f"{src.name} {GEN_NAMES[kind]}", "GeometryNodeTree")
    t.is_modifier = True
    t["nmg_kind"] = kind
    io = t.interface
    io.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    io.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    N, L = t.nodes, t.links
    go = N.new("NodeGroupOutput"); go.location = (1100, 0)
    pairs = []                                  # (socket de fora, node, socket de dentro)
    if kind == "TRACER":
        g = N.new("GeometryNodeGroup"); g.node_tree = get_tracer(); g.location = (0, 0)
        g.inputs["MoGraph Object"].default_value = src
        g.inputs["Thickness"].default_value = 0.0         # o tubo é o hair shape
        for it in g.node_tree.interface.items_tree:
            if getattr(it, "item_type", "") == "SOCKET" and it.in_out == "INPUT" \
                    and it.name not in ("MoGraph Object", "Thickness"):
                pairs.append((_copy_socket(t, it), g, it))
        curve = g.outputs["Curve"]
        rad = N.new("GeometryNodeSetCurveRadius"); rad.location = (250, 0)   # raio 1: Scale = espessura
        rad.inputs["Radius"].default_value = 1.0
        L.new(curve, rad.inputs["Curve"]); curve = rad.outputs[0]
        weight_attr = None
    elif kind == "TRAIL":
        # rastro de movimento: as curvas Trails do Read Clones (uma por clone, pelas últimas posições),
        # viradas para a raiz ficar no clone e a ponta no fim do rastro (Tip Radius afina a cauda)
        rd = N.new("GeometryNodeGroup"); rd.node_tree = get_reader(); rd.location = (0, 0)
        rd.inputs["MoGraph Object"].default_value = src
        # curvas sem comprimento (clone parado) saem; as curtas afinam (raio = comprimento / 2 × Scale, até 1):
        # o rastro nasce fino e some quando o clone para, sem o cap redondo inchar numa curva quase sem tamanho
        sl = N.new("GeometryNodeSplineLength"); sl.location = (0, -250)
        dz = N.new("FunctionNodeCompare"); dz.data_type = "FLOAT"; dz.operation = "LESS_THAN"; dz.location = (150, -250)
        L.new(sl.outputs["Length"], dz.inputs[0]); dz.inputs[1].default_value = 1e-5
        dl = N.new("GeometryNodeDeleteGeometry"); dl.domain = "CURVE"; dl.location = (150, 0)
        L.new(rd.outputs["Trails"], dl.inputs["Geometry"]); L.new(dz.outputs[0], dl.inputs["Selection"])
        rev = N.new("GeometryNodeReverseCurve"); rev.location = (300, 0)
        L.new(dl.outputs[0], rev.inputs["Curve"])
        rad = N.new("GeometryNodeSetCurveRadius"); rad.location = (450, 0)
        trail_len = sl.outputs["Length"]
        rad_node = rad
        L.new(rev.outputs[0], rad.inputs["Curve"]); curve = rad.outputs[0]
        weight_attr = None
    else:
        rd = N.new("GeometryNodeGroup"); rd.node_tree = get_reader(); rd.location = (-300, 0)
        rd.inputs["MoGraph Object"].default_value = src
        g = N.new("GeometryNodeGroup"); g.node_tree = gn_nodes.get_mospline(); g.location = (0, 0)
        L.new(rd.outputs["Points"], g.inputs["Geometry"])   # transforms certos mesmo com Display Box/Points
        g.inputs["Tube"].default_value = False
        weight_attr = io.new_socket("Weight Attribute", in_out="INPUT", socket_type="NodeSocketString")
        weight_attr.description = ("Name of a clone attribute used as the weight, e.g. w_plain (an effector's weight). "
                                   "Empty = Weight")
        for it in g.node_tree.interface.items_tree:
            if getattr(it, "item_type", "") == "SOCKET" and it.in_out == "INPUT" \
                    and it.socket_type != "NodeSocketGeometry" and it.name != "Tube":
                pairs.append((_copy_socket(t, it), g, it))
        curve = g.outputs["Curves"]
    # tubo pelo Curve to hair shape
    hs = N.new("GeometryNodeGroup"); hs.node_tree = gn_nodes.get_hair_shape(); hs.location = (500, -200)
    tube = io.new_socket("Tube", in_out="INPUT", socket_type="NodeSocketBool")
    tube.description = "Turns the curve into a mesh with your 'Curve to hair shape' (profile, taper, twist, caps, UV)"
    tube.default_value = False
    panels = {}
    root = io.new_panel("Tube", default_closed=True)
    for it in hs.node_tree.interface.items_tree:
        if getattr(it, "item_type", "") != "SOCKET" or it.in_out != "INPUT" or it.name in _TUBE_SKIP \
                or it.socket_type == "NodeSocketGeometry":
            continue
        par = getattr(it, "parent", None)
        pname = par.name if par is not None and getattr(par, "item_type", "") == "PANEL" and par.name else None
        if pname and pname not in panels:
            panels[pname] = io.new_panel(f"Tube: {pname}", default_closed=True)
        ns = _copy_socket(t, it, parent=panels.get(pname, root))
        if kind == "MOSPLINE" and it.name == "Scale":
            ns.default_value = 1.0               # o raio já vem do Radius do MoSpline
        pairs.append((ns, hs, it))
    gi = N.new("NodeGroupInput"); gi.location = (-600, -300)
    for outer, node, inner in pairs:
        _link_by_id(t, gi, outer, node, inner)
    if kind == "TRAIL":
        sc_in = next((o for o, nd, i in pairs if nd == hs and i.name == "Scale"), None)
        dv = N.new("ShaderNodeMath"); dv.operation = "DIVIDE"; dv.use_clamp = True; dv.location = (300, -250)
        L.new(trail_len, dv.inputs[0])
        mul = N.new("ShaderNodeMath"); mul.operation = "MULTIPLY"; mul.location = (150, -400)
        mul.inputs[1].default_value = 2.0
        if sc_in is not None:
            L.new(next(x for x in gi.outputs if x.identifier == sc_in.identifier), mul.inputs[0])
        else:
            mul.inputs[0].default_value = 0.05
        L.new(mul.outputs[0], dv.inputs[1])
        L.new(dv.outputs[0], rad_node.inputs["Radius"])
    for outer, node, inner in pairs:             # menus: o padrão só vale depois de ligado
        if outer.socket_type == "NodeSocketMenu":
            try:
                outer.default_value = inner.default_value
            except Exception:
                pass
    if weight_attr is not None:
        na = N.new("GeometryNodeInputNamedAttribute"); na.data_type = "FLOAT"; na.location = (-300, -400)
        L.new(next(x for x in gi.outputs if x.identifier == weight_attr.identifier), na.inputs["Name"])
        sw = N.new("GeometryNodeSwitch"); sw.input_type = "FLOAT"; sw.location = (-150, -350)
        L.new(na.outputs["Exists"], sw.inputs["Switch"])
        wl = [l for l in L if l.to_node == g and l.to_socket.name == "Weight"]
        for l in wl:
            L.new(l.from_socket, sw.inputs["False"]); L.remove(l)
        L.new(na.outputs["Attribute"], sw.inputs["True"])
        L.new(sw.outputs[0], g.inputs["Weight"])
    L.new(curve, hs.inputs["Curve"])
    swt = N.new("GeometryNodeSwitch"); swt.input_type = "GEOMETRY"; swt.location = (850, 0)
    L.new(next(x for x in gi.outputs if x.identifier == tube.identifier), swt.inputs["Switch"])
    L.new(curve, swt.inputs["False"]); L.new(hs.outputs[0], swt.inputs["True"])
    L.new(swt.outputs[0], go.inputs[0])
    return t


GEN_NAMES = {"TRACER": "Tracer", "MOSPLINE": "MoSpline", "TRAIL": "Trail"}


def _new_generator_object(src, kind):
    from . import output
    t = build_generator_tree(src, kind)
    nm = f"{src.name}_{GEN_NAMES[kind]}"
    cu = bpy.data.curves.new(nm, "CURVE")
    ob = bpy.data.objects.new(nm, cu)
    output.link_helper(src, ob)
    ob.matrix_world = src.matrix_world
    mod = ob.modifiers.new(GEN_NAMES[kind], "NODES")
    mod.node_group = t
    return ob, mod


class NMG_OT_add_tracer(bpy.types.Operator):
    bl_idname = "nakan_mograph.add_tracer"
    bl_label = "Create Tracer (Curve Through Clones)"
    bl_description = ("Creates an object with a curve through the clones of this MoGraph in ID order (the 'MoGraph "
                      "Tracer' node, also in Add > MoGraph in Geometry Nodes). Animate End to grow the curve; Tube "
                      "makes it a mesh with 'Curve to hair shape'")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        ob = context.object
        return ob is not None and ob.nakan_mograph.is_output

    def execute(self, context):
        ob, _mod = _new_generator_object(context.object, "TRACER")
        self.report({"INFO"}, f"'{ob.name}': its settings are in the MoGraph panel (Generator > Curves) and on its modifier.")
        return {"FINISHED"}


class NMG_OT_add_mospline(bpy.types.Operator):
    bl_idname = "nakan_mograph.add_mospline"
    bl_label = "Create MoSpline (Curves From Clones)"
    bl_description = ("Creates an object where a curve grows out of each clone of this MoGraph (the 'MoGraph MoSpline' "
                      "node, also in Add > MoGraph in Geometry Nodes). Grow them with End or with a field in Weight")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        ob = context.object
        return ob is not None and ob.nakan_mograph.is_output

    def execute(self, context):
        src = context.object
        ob, mod = _new_generator_object(src, "MOSPLINE")
        r = __import__(__package__ + ".runtime", fromlist=["x"]).peek(src)
        if r is not None and r.pipeline is not None and len(r.pipeline.clones):
            c = r.pipeline.clones
            v = mod_input(mod, "Length")
            if v is not None:
                v.value = float(max(np.linalg.norm(c.bbox_max - c.bbox_min) * 0.15, 0.05))
        self.report({"INFO"}, f"'{ob.name}': its settings are in the MoGraph panel (Generator > Curves) and on its modifier.")
        return {"FINISHED"}


class NMG_OT_add_trail(bpy.types.Operator):
    bl_idname = "nakan_mograph.add_trail"
    bl_label = "Create Trail (Motion Trail Behind Each Clone)"
    bl_description = ("Creates an object with a curve behind each clone through its last positions, so every move "
                      "leaves a trail. Trail Frames sets how long it is; Tube makes it a mesh with 'Curve to hair shape'")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        ob = context.object
        return ob is not None and ob.nakan_mograph.is_output

    def execute(self, context):
        src = context.object
        if src.nakan_mograph.trail_frames == 0:
            src.nakan_mograph.trail_frames = 20
        ob, _mod = _new_generator_object(src, "TRAIL")
        self.report({"INFO"}, f"'{ob.name}': its settings are in the MoGraph panel (Generator > Curves).")
        return {"FINISHED"}


class NMG_OT_add_reader(bpy.types.Operator):
    bl_idname = "nakan_mograph.add_reader"
    bl_label = "Use in Another Geometry Nodes Tree"
    bl_description = ("Creates an object with Geometry Nodes that reads this MoGraph with the 'MoGraph Read Clones' "
                      "node (instances, or points with attributes). The node is also in Add > MoGraph in Geometry Nodes")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        ob = context.object
        return ob is not None and ob.nakan_mograph.is_output

    def execute(self, context):
        src = context.object
        reader = get_reader()
        t = bpy.data.node_groups.new(f"{src.name} Reader", "GeometryNodeTree")
        t.is_modifier = True
        t.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
        t.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
        go = t.nodes.new("NodeGroupOutput"); go.location = (300, 0)
        g = t.nodes.new("GeometryNodeGroup"); g.node_tree = reader; g.location = (0, 0)
        g.inputs["MoGraph Object"].default_value = src
        t.links.new(g.outputs["Points"], go.inputs[0])
        me = bpy.data.meshes.new(f"{src.name}_Reader")
        ob = bpy.data.objects.new(f"{src.name}_Reader", me)
        from . import output
        output.link_helper(src, ob)
        ob.matrix_world = src.matrix_world
        ob.modifiers.new("Read MoGraph", "NODES").node_group = t
        self.report({"INFO"}, f"'{ob.name}': edit '{t.name}' in Geometry Nodes (Points or Instances output).")
        return {"FINISHED"}


def gn_modifier(ob):
    if ob is None:
        return None
    for m in reversed(ob.modifiers):
        from . import output
        if m.type == "NODES" and m.node_group is not None and not output.is_output_tree(m.node_group):
            return m
    return None


def has_marker(tree):
    return any(n.bl_idname == "GeometryNodeGroup" and n.node_tree is not None and n.node_tree.name == GROUP
               for n in tree.nodes)


def insert(tree):
    """Põe o node antes do Group Output (na primeira entrada de geometria). Retorna o node."""
    out = next((n for n in tree.nodes if n.bl_idname == "NodeGroupOutput" and n.is_active_output), None) \
        or next((n for n in tree.nodes if n.bl_idname == "NodeGroupOutput"), None)
    if out is None:
        return None
    sock = next((s for s in out.inputs if s.type == "GEOMETRY"), None)
    if sock is None:
        return None
    g = tree.nodes.new("GeometryNodeGroup")
    g.node_tree = get_group()
    g.location = (out.location.x - 220, out.location.y)
    out.location.x += 60
    if sock.links:
        src = sock.links[0].from_socket
        tree.links.remove(sock.links[0])
        tree.links.new(src, g.inputs["Geometry"])
    tree.links.new(g.outputs["Geometry"], sock)
    return g


class NMG_OT_add_marker(bpy.types.Operator):
    bl_idname = "nakan_mograph.add_marker"
    bl_label = "Mark Instances for MoGraph"
    bl_description = ("Puts the 'MoGraph Mark' node before the Group Output of this object's Geometry Nodes. Connect "
                      "Selection, ID and Weight to choose which instances become clones")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        ob = _target(context)
        return gn_modifier(ob) is not None

    def execute(self, context):
        ob = _target(context)
        mod = gn_modifier(ob)
        tree = mod.node_group
        if has_marker(tree):
            self.report({"INFO"}, f"'{tree.name}' already has the node {GROUP}.")
            return {"CANCELLED"}
        if tree.users > 1:
            self.report({"WARNING"}, f"'{tree.name}' is used by {tree.users} objects: all of them get the marking.")
        g = insert(tree)
        if g is None:
            self.report({"ERROR"}, "Couldn't find a Group Output with geometry in that node tree.")
            return {"CANCELLED"}
        from . import runtime
        for o in bpy.data.objects:
            if runtime.is_live(o) and o.nakan_mograph.source_object == ob:
                runtime.rt(o).source_dirty = True
                runtime.mark_dirty(o)
        self.report({"INFO"}, f"Added the {GROUP} node to '{tree.name}'.")
        return {"FINISHED"}


def _target(context):
    ob = context.object
    if ob is not None and ob.nakan_mograph.is_output:
        return ob.nakan_mograph.source_object
    return ob


# ------------------------------------------------------------------ Shift+A → MoGraph (Geometry Nodes)
_NODE_KINDS = (
    ("MARK", "Mark", "Marks which instances become clones (Selection, Main, Channel, ID, Weight)", "CHECKMARK"),
    ("READ", "Read Clones", "Brings the result of a MoGraph object into this tree (instances or points)", "IMPORT"),
    ("TRACER", "Tracer", "A curve through the clones of a MoGraph object, in ID order", "CURVE_BEZCURVE"),
    ("INFO", "Clone Info", "Position, rotation, scale, velocity, Inheritance progress, color, effector weights… of "
                           "each clone, as fields (by index)", "INFO"),
    ("NEAREST", "Nearest Clone", "The same data from the clone nearest to each point of any geometry", "SNAP_ON"),
    ("FIELD", "Field", "Weight of a falloff shape (Sphere, Box, Linear, Radial…) placed by an Empty, for any geometry",
     "MOD_WARP"),
    ("EFFECTOR", "Effector", "Plain, Random, Noise or Step on the instances of this tree, weighted by a field",
     "FORCE_FORCE"),
    ("MOSPLINE", "MoSpline", "One curve grows out of each instance or point: Length, Curl, Spiral, Noise, Gravity, "
                             "grown by a weight (field)", "CURVE_PATH"),
)


def _group_for(kind):
    from . import gn_nodes
    return {"MARK": get_group, "READ": get_reader, "TRACER": get_tracer, "INFO": get_info,
            "NEAREST": get_nearest, "FIELD": gn_nodes.get_field, "EFFECTOR": gn_nodes.get_effector,
            "MOSPLINE": gn_nodes.get_mospline}[kind]()


class NMG_OT_add_group_node(bpy.types.Operator):
    bl_idname = "nakan_mograph.add_group_node"
    bl_label = "Add MoGraph Node"
    bl_description = "Adds a Nakan MoGraph node to this Geometry Nodes tree"
    bl_options = {"REGISTER", "UNDO"}

    kind: bpy.props.EnumProperty(items=[(k, n, d) for k, n, d, _i in _NODE_KINDS])

    @classmethod
    def description(cls, context, props):
        return next((d for k, _n, d, _i in _NODE_KINDS if k == props.kind), cls.bl_description)

    @classmethod
    def poll(cls, context):
        sp = context.space_data
        return sp is not None and sp.type == "NODE_EDITOR" and sp.edit_tree is not None \
            and sp.edit_tree.bl_idname == "GeometryNodeTree"

    def invoke(self, context, event):
        g = _group_for(self.kind)
        if context.space_data.edit_tree == g:
            self.report({"ERROR"}, "Can't add a node group inside itself.")
            return {"CANCELLED"}
        return bpy.ops.node.add_node("INVOKE_DEFAULT", type="GeometryNodeGroup", use_transform=True,
                                     settings=[{"name": "node_tree", "value": f"bpy.data.node_groups[{g.name!r}]"}])

    def execute(self, context):
        g = _group_for(self.kind)
        tree = context.space_data.edit_tree
        n = tree.nodes.new("GeometryNodeGroup")
        n.node_tree = g
        return {"FINISHED"}


class NODE_MT_nakan_mograph(bpy.types.Menu):
    bl_idname = "NODE_MT_nakan_mograph"
    bl_label = "MoGraph"

    def draw(self, context):
        layout = self.layout
        layout.operator_context = "INVOKE_REGION_WIN"
        for k, n, _d, icon in _NODE_KINDS:
            layout.operator("nakan_mograph.add_group_node", text=n, icon=icon).kind = k


def _add_menu(self, context):
    sp = context.space_data
    if sp is not None and getattr(sp, "tree_type", "") == "GeometryNodeTree":
        self.layout.separator()
        self.layout.menu(NODE_MT_nakan_mograph.bl_idname, icon="MOD_PARTICLE_INSTANCE")


classes = (NMG_OT_add_marker, NMG_OT_add_reader, NMG_OT_add_tracer, NMG_OT_add_mospline, NMG_OT_add_trail, NMG_OT_generator_select,
           NMG_OT_generator_remove, NMG_OT_add_group_node, NODE_MT_nakan_mograph)


@bpy.app.handlers.persistent
def _on_load(_):
    try:
        upgrade_existing()       # node de marcação antigo ganha Principal e Canal
    except Exception:
        pass


def register():
    for c in classes:
        bpy.utils.register_class(c)
    if _on_load not in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.append(_on_load)
    menu = getattr(bpy.types, "NODE_MT_add", None)
    if menu is not None:
        menu.append(_add_menu)
    try:
        upgrade_existing()
    except Exception:
        pass


def unregister():
    menu = getattr(bpy.types, "NODE_MT_add", None)
    if menu is not None:
        try:
            menu.remove(_add_menu)
        except Exception:
            pass
    while _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
