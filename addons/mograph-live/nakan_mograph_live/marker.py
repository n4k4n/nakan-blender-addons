"""Node group "NMG Marcar MoGraph": escolhe quais instâncias do GN viram clones.

Solte o node antes do Group Output (ou use o botão do painel). Entradas:
  Seleção  quais instâncias vão para o MoGraph (o resto continua aparecendo normal)
  ID       ordem dos clones (cascata do Step/Delay); padrão = ID ou índice
  Peso     vira a camada de Field "Atributo do GN" (0–1 por clone)
Ele só grava atributos nas instâncias (nmg_mark, nmg_id, nmg_weight): sem o
addon, o GN continua funcionando igual.
"""
import bpy

GROUP = "NMG Marcar MoGraph"


def get_group():
    t = bpy.data.node_groups.get(GROUP)
    if t is not None and t.bl_idname == "GeometryNodeTree":
        return t
    t = bpy.data.node_groups.new(GROUP, "GeometryNodeTree")
    t.description = ("Marca instâncias para o Nakan MoGraph Live: Seleção (quais), ID (ordem), "
                     "Peso (Field Atributo do GN)")
    io = t.interface
    io.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    s = io.new_socket("Seleção", in_out="INPUT", socket_type="NodeSocketBool")
    s.default_value = True
    s.description = "Quais instâncias viram clones"
    s = io.new_socket("ID", in_out="INPUT", socket_type="NodeSocketInt")
    s.description = "Ordem dos clones (Step/Delay); vazio = ID ou índice da instância"
    try:
        s.default_input = "ID_OR_INDEX"
    except Exception:
        try:
            s.default_input = "INDEX"
        except Exception:
            pass
    s = io.new_socket("Peso", in_out="INPUT", socket_type="NodeSocketFloat")
    s.default_value = 1.0; s.min_value = 0.0; s.max_value = 1.0
    s.description = "Peso por clone para a camada de Field 'Atributo do GN'"
    io.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    N, L = t.nodes, t.links
    gi = N.new("NodeGroupInput"); gi.location = (-600, 0)
    go = N.new("NodeGroupOutput"); go.location = (600, 0)
    geo = gi.outputs["Geometry"]
    x = -350
    for name, dtype, sock in (("nmg_mark", "BOOLEAN", "Seleção"), ("nmg_id", "INT", "ID"),
                              ("nmg_weight", "FLOAT", "Peso")):
        n = N.new("GeometryNodeStoreNamedAttribute"); n.data_type = dtype; n.domain = "INSTANCE"
        n.location = (x, 0); x += 300
        n.inputs["Name"].default_value = name
        L.new(geo, n.inputs["Geometry"])
        L.new(gi.outputs[sock], n.inputs["Value"])
        geo = n.outputs["Geometry"]
    L.new(geo, go.inputs["Geometry"])
    return t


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


classes = (NMG_OT_add_marker, NMG_OT_add_reader)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
