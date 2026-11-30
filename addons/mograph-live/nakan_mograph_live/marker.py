"""Node group "NMG Marcar MoGraph": escolhe quais instâncias do GN viram clones.

Solte o node antes do Group Output (ou use o botão do painel). Entradas:
  Seleção    quais instâncias este node marca (o resto continua aparecendo normal)
  Principal  as marcadas com Principal viram os clones do MoGraph; as outras ficam
             guardadas como alvo (canal) para o Inheritance e não aparecem
  Canal      número do grupo das instâncias alvo (Inheritance → "Canal da fonte")
  ID         ordem dos clones (cascata do Step/Delay) e par principal ↔ alvo
  Peso       vira a camada de Field "Atributo do GN" (0–1 por clone)
Pode haver vários nodes no mesmo GN (um por grupo), juntados com Join Geometry.
Ele só grava atributos nas instâncias (nmg_mark, nmg_main, nmg_channel, nmg_id,
nmg_weight): sem o addon, o GN continua funcionando igual.
"""
import bpy

GROUP = "NMG Marcar MoGraph"

# (nome do socket, tipo do socket, atributo, tipo do atributo)
_FIELDS = (("Seleção", "NodeSocketBool", "nmg_mark", "BOOLEAN"),
           ("Principal", "NodeSocketBool", "nmg_main", "BOOLEAN"),
           ("Canal", "NodeSocketInt", "nmg_channel", "INT"),
           ("ID", "NodeSocketInt", "nmg_id", "INT"),
           ("Peso", "NodeSocketFloat", "nmg_weight", "FLOAT"))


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
            if name == "Seleção":
                s.default_value = True
                s.description = "Quais instâncias este node marca para o MoGraph"
            elif name == "Principal":
                s.default_value = True
                s.description = ("Ligado: as marcadas viram os clones do MoGraph. Desligado: ficam como alvo "
                                 "(Canal) para o Inheritance e não aparecem")
            elif name == "Canal":
                s.default_value = 1; s.min_value = 0
                s.description = "Número do grupo destas instâncias alvo (Inheritance → Canal da fonte)"
            elif name == "ID":
                s.description = "Ordem dos clones (Step/Delay/Cascata) e par principal ↔ alvo; vazio = ID ou índice"
                try:
                    s.default_input = "ID_OR_INDEX"
                except Exception:
                    try:
                        s.default_input = "INDEX"
                    except Exception:
                        pass
            elif name == "Peso":
                s.default_value = 1.0; s.min_value = 0.0; s.max_value = 1.0
                s.description = "Peso por clone para a camada de Field 'Atributo do GN'"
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
        if "Principal" not in _sockets(t) or "Canal" not in _sockets(t):
            _ensure_interface(t)        # versão antiga do node: atualiza no lugar
            _build_nodes(t)
            # nodes que já existiam: as entradas novas nascem com o valor zerado. Principal
            # ligado mantém o comportamento antigo (todas as marcadas viram clones).
            for tree in bpy.data.node_groups:
                for n in getattr(tree, "nodes", ()):
                    if n.bl_idname == "GeometryNodeGroup" and n.node_tree == t:
                        if not n.inputs["Principal"].is_linked:
                            n.inputs["Principal"].default_value = True
                        if not n.inputs["Canal"].is_linked:
                            n.inputs["Canal"].default_value = 1
        return t
    t = bpy.data.node_groups.new(GROUP, "GeometryNodeTree")
    t.description = ("Marca instâncias para o Nakan MoGraph Live: Seleção (quais), Principal (viram clones) "
                     "ou alvo de um Canal (Inheritance), ID (ordem e par), Peso (Field Atributo do GN)")
    _ensure_interface(t)
    _build_nodes(t)
    return t


def upgrade_existing():
    """Atualiza o node de marcação de arquivos antigos (chamado ao abrir/registrar)."""
    t = bpy.data.node_groups.get(GROUP)
    if t is not None and t.bl_idname == "GeometryNodeTree":
        get_group()


READER = "NMG Ler Clones"


def get_reader():
    """Node group que traz o resultado de um objeto MoGraph para qualquer GN."""
    t = bpy.data.node_groups.get(READER)
    if t is not None and t.bl_idname == "GeometryNodeTree":
        return t
    t = bpy.data.node_groups.new(READER, "GeometryNodeTree")
    t.description = ("Resultado de um objeto do Nakan MoGraph: instâncias (com color, clone_index, piece_index, "
                     "atributos do GN e w_<effector>) ou pontos com rotation/scale")
    io = t.interface
    s = io.new_socket("Objeto MoGraph", in_out="INPUT", socket_type="NodeSocketObject")
    s.description = "O objeto _MoGraph a ler"
    io.new_socket("Instâncias", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    io.new_socket("Pontos", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    N, L = t.nodes, t.links
    gi = N.new("NodeGroupInput"); gi.location = (-800, 0)
    go = N.new("NodeGroupOutput"); go.location = (700, 0)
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
    L.new(keep.outputs[0], go.inputs["Instâncias"])
    s1 = N.new("GeometryNodeStoreNamedAttribute"); s1.data_type = "QUATERNION"; s1.domain = "INSTANCE"
    s1.inputs["Name"].default_value = "rotation"; s1.location = (0, -150)
    L.new(keep.outputs[0], s1.inputs["Geometry"])
    L.new(N.new("GeometryNodeInputInstanceRotation").outputs[0], s1.inputs["Value"])
    s2 = N.new("GeometryNodeStoreNamedAttribute"); s2.data_type = "FLOAT_VECTOR"; s2.domain = "INSTANCE"
    s2.inputs["Name"].default_value = "scale"; s2.location = (200, -150)
    L.new(s1.outputs[0], s2.inputs["Geometry"])
    L.new(N.new("GeometryNodeInputInstanceScale").outputs[0], s2.inputs["Value"])
    i2p = N.new("GeometryNodeInstancesToPoints"); i2p.location = (450, -150)
    L.new(s2.outputs[0], i2p.inputs["Instances"])
    rm = N.new("GeometryNodeRemoveAttribute"); rm.location = (600, -150)
    try:
        rm.inputs["Pattern Mode"].default_value = "Wildcard"
    except Exception:
        pass
    rm.inputs["Name"].default_value = "nmg_*"
    L.new(i2p.outputs[0], rm.inputs["Geometry"])
    L.new(rm.outputs[0], go.inputs["Pontos"])
    return t


TRACER = "NMG Tracer"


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
    t.description = ("Curva pelos clones de um objeto MoGraph, na ordem do ID. Anime Fim (ou Início) para a "
                     "curva se desenrolar; ela acompanha os clones em Live Edit e no bake")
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
    sock("Objeto MoGraph", "NodeSocketObject", desc="O objeto _MoGraph cujos clones a curva liga")
    sock("Suave", "NodeSocketBool", True, desc="Ligado: curva suave passando pelos clones (Catmull-Rom). "
                                               "Desligado: retas entre os clones")
    sock("Arredondar", "NodeSocketFloat", 0.0, 0.0, None, "Com Suave desligado: raio dos cantos (0 = canto vivo)",
         "DISTANCE")
    sock("Resolução", "NodeSocketInt", 12, 1, 64, "Pontos entre dois clones (curva suave e cantos arredondados)")
    sock("Início", "NodeSocketFloat", 0.0, 0.0, 1.0, "Onde a curva começa (0–1)", "FACTOR")
    sock("Fim", "NodeSocketFloat", 1.0, 0.0, 1.0, "Onde a curva termina (0–1). Anime de 0 a 1 para desenrolar",
         "FACTOR")
    sock("Fechar", "NodeSocketBool", False, desc="Liga o último clone ao primeiro")
    sock("Espessura", "NodeSocketFloat", 0.0, 0.0, None, "0 = só a curva; maior que 0 = tubo com esse raio",
         "DISTANCE")
    io.new_socket("Curva", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    N, L = t.nodes, t.links
    gi = N.new("NodeGroupInput"); gi.location = (-1400, 0)
    go = N.new("NodeGroupOutput"); go.location = (1600, 0)
    rd = N.new("GeometryNodeGroup"); rd.node_tree = get_reader(); rd.location = (-1150, 0)
    L.new(gi.outputs["Objeto MoGraph"], rd.inputs["Objeto MoGraph"])
    ci = N.new("GeometryNodeInputNamedAttribute"); ci.data_type = "INT"; ci.location = (-1150, -250)
    ci.inputs["Name"].default_value = "clone_index"
    p2c = N.new("GeometryNodePointsToCurves"); p2c.location = (-900, 0)
    L.new(rd.outputs["Pontos"], p2c.inputs["Points"]); L.new(ci.outputs["Attribute"], p2c.inputs["Weight"])
    cyc = N.new("GeometryNodeSetSplineCyclic"); cyc.location = (-700, 0)
    L.new(p2c.outputs[0], cyc.inputs["Geometry"]); L.new(gi.outputs["Fechar"], cyc.inputs["Cyclic"])
    # suave: Catmull-Rom com resolução
    cr = N.new("GeometryNodeCurveSplineType"); cr.location = (-450, 200)
    try:
        cr.spline_type = "CATMULL_ROM"
    except Exception:
        _menu(cr, "Type", "Catmull Rom")
    L.new(cyc.outputs[0], cr.inputs["Curve"])
    res = N.new("GeometryNodeSetSplineResolution"); res.location = (-250, 200)
    L.new(cr.outputs[0], res.inputs["Geometry"]); L.new(gi.outputs["Resolução"], res.inputs["Resolution"])
    rs1 = N.new("GeometryNodeResampleCurve"); rs1.location = (-50, 200)
    _menu(rs1, "Mode", "Evaluated")
    L.new(res.outputs[0], rs1.inputs["Curve"])
    # retas com cantos arredondados (Fillet)
    fil = N.new("GeometryNodeFilletCurve"); fil.location = (-450, -150)
    _menu(fil, "Mode", "Poly")
    L.new(cyc.outputs[0], fil.inputs["Curve"]); L.new(gi.outputs["Arredondar"], fil.inputs["Radius"])
    if "Count" in fil.inputs:
        L.new(gi.outputs["Resolução"], fil.inputs["Count"])
    if "Limit Radius" in fil.inputs:
        fil.inputs["Limit Radius"].default_value = True
    sw = N.new("GeometryNodeSwitch"); sw.input_type = "GEOMETRY"; sw.location = (200, 0)
    L.new(gi.outputs["Suave"], sw.inputs["Switch"])
    L.new(fil.outputs[0], sw.inputs["False"]); L.new(rs1.outputs[0], sw.inputs["True"])
    # desenrolar
    trim = N.new("GeometryNodeTrimCurve"); trim.location = (450, 0)
    _menu(trim, "Mode", "Factor")
    L.new(sw.outputs[0], trim.inputs["Curve"])
    fac = [s for s in trim.inputs if s.type == "VALUE" and s.name in ("Start", "End")]
    starts = [s for s in fac if s.name == "Start"]; ends = [s for s in fac if s.name == "End"]
    if starts and ends:
        L.new(gi.outputs["Início"], starts[0]); L.new(gi.outputs["Fim"], ends[0])
    # tubo opcional
    circ = N.new("GeometryNodeCurvePrimitiveCircle"); circ.location = (700, -300)
    L.new(gi.outputs["Espessura"], circ.inputs["Radius"])
    L.new(gi.outputs["Resolução"], circ.inputs["Resolution"])
    c2m = N.new("GeometryNodeCurveToMesh"); c2m.location = (950, -100)
    L.new(trim.outputs[0], c2m.inputs["Curve"]); L.new(circ.outputs["Curve"], c2m.inputs["Profile Curve"])
    if "Fill Caps" in c2m.inputs:
        c2m.inputs["Fill Caps"].default_value = True
    gt = N.new("FunctionNodeCompare"); gt.data_type = "FLOAT"; gt.operation = "GREATER_THAN"; gt.location = (950, 200)
    L.new(gi.outputs["Espessura"], gt.inputs[0]); gt.inputs[1].default_value = 0.0
    sw2 = N.new("GeometryNodeSwitch"); sw2.input_type = "GEOMETRY"; sw2.location = (1300, 0)
    L.new(gt.outputs[0], sw2.inputs["Switch"])
    L.new(trim.outputs[0], sw2.inputs["False"]); L.new(c2m.outputs[0], sw2.inputs["True"])
    L.new(sw2.outputs[0], go.inputs["Curva"])
    return t


class NMG_OT_add_tracer(bpy.types.Operator):
    bl_idname = "nakan_mograph.add_tracer"
    bl_label = "Criar Tracer (curva pelos clones)"
    bl_description = ("Cria um objeto com uma curva que passa pelos clones deste MoGraph na ordem do ID "
                      "(node 'NMG Tracer', também no menu Add → Group). Anime Fim para a curva se desenrolar")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        ob = context.object
        return ob is not None and ob.nakan_mograph.is_output

    def execute(self, context):
        src = context.object
        tracer = get_tracer()
        t = bpy.data.node_groups.new(f"{src.name} · Tracer", "GeometryNodeTree")
        t.is_modifier = True
        t.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
        t.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
        go = t.nodes.new("NodeGroupOutput"); go.location = (300, 0)
        g = t.nodes.new("GeometryNodeGroup"); g.node_tree = tracer; g.location = (0, 0)
        g.inputs["Objeto MoGraph"].default_value = src
        t.links.new(g.outputs["Curva"], go.inputs[0])
        cu = bpy.data.curves.new(f"{src.name}_Tracer", "CURVE")
        ob = bpy.data.objects.new(f"{src.name}_Tracer", cu)
        (src.users_collection[0] if src.users_collection else context.scene.collection).objects.link(ob)
        ob.matrix_world = src.matrix_world
        ob.modifiers.new("Tracer", "NODES").node_group = t
        self.report({"INFO"}, f"'{ob.name}': ajuste Suave, Arredondar, Início/Fim e Espessura no modificador.")
        return {"FINISHED"}


class NMG_OT_add_reader(bpy.types.Operator):
    bl_idname = "nakan_mograph.add_reader"
    bl_label = "Usar em outro Geometry Nodes"
    bl_description = ("Cria um objeto com Geometry Nodes que lê este MoGraph pelo node 'NMG Ler Clones' "
                      "(instâncias ou pontos com atributos). O node também fica no menu Add → Group")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        ob = context.object
        return ob is not None and ob.nakan_mograph.is_output

    def execute(self, context):
        src = context.object
        reader = get_reader()
        t = bpy.data.node_groups.new(f"{src.name} · leitura", "GeometryNodeTree")
        t.is_modifier = True
        t.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
        t.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
        go = t.nodes.new("NodeGroupOutput"); go.location = (300, 0)
        g = t.nodes.new("GeometryNodeGroup"); g.node_tree = reader; g.location = (0, 0)
        g.inputs["Objeto MoGraph"].default_value = src
        t.links.new(g.outputs["Pontos"], go.inputs[0])
        me = bpy.data.meshes.new(f"{src.name}_Leitura")
        ob = bpy.data.objects.new(f"{src.name}_Leitura", me)
        (src.users_collection[0] if src.users_collection else context.scene.collection).objects.link(ob)
        ob.matrix_world = src.matrix_world
        ob.modifiers.new("Ler MoGraph", "NODES").node_group = t
        self.report({"INFO"}, f"'{ob.name}': edite '{t.name}' no Geometry Nodes (saída Pontos ou Instâncias).")
        return {"FINISHED"}


def gn_modifier(ob):
    if ob is None:
        return None
    for m in reversed(ob.modifiers):
        if m.type == "NODES" and m.node_group is not None and not m.node_group.name.startswith("NMG Clones Output"):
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
    bl_label = "Marcar instâncias para o MoGraph"
    bl_description = ("Coloca o node 'NMG Marcar MoGraph' antes do Group Output do Geometry Nodes deste objeto. "
                      "Ligue Seleção/ID/Peso para escolher quais instâncias viram clones")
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
            self.report({"INFO"}, f"'{tree.name}' já tem o node {GROUP}.")
            return {"CANCELLED"}
        if tree.users > 1:
            self.report({"WARNING"}, f"'{tree.name}' é usado por {tree.users} objetos: todos ganham a marcação.")
        g = insert(tree)
        if g is None:
            self.report({"ERROR"}, "Não achei o Group Output com geometria nesse node tree.")
            return {"CANCELLED"}
        from . import runtime
        for o in bpy.data.objects:
            if runtime.is_live(o) and o.nakan_mograph.source_object == ob:
                runtime.rt(o).source_dirty = True
                runtime.mark_dirty(o)
        self.report({"INFO"}, f"Node {GROUP} adicionado em '{tree.name}'.")
        return {"FINISHED"}


def _target(context):
    ob = context.object
    if ob is not None and ob.nakan_mograph.is_output:
        return ob.nakan_mograph.source_object
    return ob


classes = (NMG_OT_add_marker, NMG_OT_add_reader, NMG_OT_add_tracer)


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


def unregister():
    while _on_load in bpy.app.handlers.load_post:
        bpy.app.handlers.load_post.remove(_on_load)
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
