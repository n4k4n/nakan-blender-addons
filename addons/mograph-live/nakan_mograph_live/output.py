"""Objeto de saída: uma malha de pontos com os dados dos clones + um GN mínimo.

A malha guarda F frames × N clones (F = 1 no Live Edit). Atributos por ponto:
  position    posição do clone
  nmg_rot     rotação (QUATERNION)
  nmg_scale   escala
  nmg_index   qual filho da collection de pedaços instanciar

O node tree lê o frame atual com Scene Time, faz Sample Index no bloco do
frame (e no seguinte, para interpolar subframes → motion blur) e instancia
os pedaços com Instance on Points. Como tudo fica dentro do .blend, o bake
renderiza no farm sem precisar do addon instalado nos workers.
"""
import bpy
import numpy as np

TREE_NAME = ".MoGraph Clones Output v11"     # o ponto esconde o grupo do menu Add
MOD_NAME = "MoGraph Output (automatic)"


def is_output_tree(tree):
    return tree is not None and (tree.name.startswith("NMG Clones Output")
                                 or tree.name.startswith(".MoGraph Clones Output"))

ATTR_ROT = "nmg_rot"
ATTR_SCALE = "nmg_scale"
ATTR_INDEX = "nmg_index"
ATTR_COLOR = "nmg_color"
ATTR_DEAD = "nmg_dead"        # bake com quantidade variável: slot sem clone neste frame (ausente = vivo)


# ------------------------------------------------------------------ node tree
def _display_refs(N, L, gi, pieces, ind, math, sample, base0, count):
    """Modo de exibição só no viewport (o render é sempre completo). As instâncias continuam as
    mesmas (posição, rotação, escala, atributos): só muda a geometria que cada uma mostra, então
    Read Clones / Clone Info / Tracer leem igual.
      0 Full    os pedaços
      1 Box     a caixa de cada pedaço
      2 Points  um ponto por clone, no centro do pedaço
    Display Percent: mostra só essa porcentagem dos clones (os outros ficam vazios)."""
    x0, y0 = -200, -1300
    isv = N.new("GeometryNodeIsViewport"); isv.location = (x0, y0)
    mode_raw = math("MULTIPLY", isv.outputs[0], gi.outputs["Display"], (x0 + 150, y0))
    # Deform: as instâncias são um vértice invisível por clone (Read Clones/Tracer leem por elas);
    # quem obedece o Display é a malha deformada, então aqui fica sempre no modo 0
    mode = math("MULTIPLY", mode_raw, math("SUBTRACT", 1.0, gi.outputs["Deform"], (x0, y0 + 150)), (x0 + 150, y0 + 150))
    pct = math("SUBTRACT", 100.0, math("MULTIPLY", isv.outputs[0],
                                       math("SUBTRACT", 100.0, gi.outputs["Display Percent"], (x0 + 150, y0 - 300)),
                                       (x0 + 300, y0 - 300)), (x0 + 450, y0 - 300))
    # Box/Points: uma referência por clone, todas com a MESMA geometria (um cubo ou um ponto: a GPU
    # instancia de uma vez), com a caixa do pedaço do clone no transform dela (nmg_bctr/nmg_bsize,
    # escritos pelo addon nesses modos; num bake antigo sem eles, caixas de 0.2)
    cube = N.new("GeometryNodeMeshCube"); cube.location = (x0, y0 - 600)
    cube.inputs["Size"].default_value = (1.0, 1.0, 1.0)
    for k in ("Vertices X", "Vertices Y", "Vertices Z"):
        cube.inputs[k].default_value = 2
    dot = N.new("GeometryNodePoints"); dot.location = (x0, y0 - 800)
    dot.inputs["Count"].default_value = 1; dot.inputs["Radius"].default_value = 0.5
    is_pts = math("COMPARE", mode, 2.0, (x0 + 150, y0 - 900))
    shape = N.new("GeometryNodeSwitch"); shape.input_type = "GEOMETRY"; shape.location = (x0 + 300, y0 - 700)
    L.new(is_pts, shape.inputs["Switch"]); L.new(cube.outputs[0], shape.inputs["False"])
    L.new(dot.outputs[0], shape.inputs["True"])
    nbc = N.new("GeometryNodeInputNamedAttribute"); nbc.data_type = "FLOAT_VECTOR"; nbc.location = (x0, y0 - 450)
    nbc.inputs["Name"].default_value = "nmg_bctr"
    nbs = N.new("GeometryNodeInputNamedAttribute"); nbs.data_type = "FLOAT_VECTOR"; nbs.location = (x0, y0 - 1000)
    nbs.inputs["Name"].default_value = "nmg_bsize"
    bc = sample("FLOAT_VECTOR", nbc.outputs["Attribute"], base0, (x0 + 150, y0 - 450))
    bs = sample("FLOAT_VECTOR", nbs.outputs["Attribute"], base0, (x0 + 150, y0 - 1000))
    ln = N.new("ShaderNodeVectorMath"); ln.operation = "LENGTH"; ln.location = (x0 + 300, y0 - 1100)
    L.new(bs, ln.inputs[0])
    has = math("GREATER_THAN", ln.outputs["Value"], 0.0, (x0 + 450, y0 - 1100))
    sw_s = N.new("GeometryNodeSwitch"); sw_s.input_type = "VECTOR"; sw_s.location = (x0 + 600, y0 - 1000)
    L.new(has, sw_s.inputs["Switch"]); sw_s.inputs["False"].default_value = (0.2, 0.2, 0.2)
    L.new(bs, sw_s.inputs["True"])
    # Points: o ponto tem o tamanho de ~40% da média da caixa
    avg = N.new("ShaderNodeVectorMath"); avg.operation = "DOT_PRODUCT"; avg.location = (x0 + 750, y0 - 1150)
    L.new(sw_s.outputs[0], avg.inputs[0]); avg.inputs[1].default_value = (0.4 / 3, 0.4 / 3, 0.4 / 3)
    psz = N.new("ShaderNodeCombineXYZ"); psz.location = (x0 + 900, y0 - 1150)
    for k in range(3):
        L.new(avg.outputs["Value"], psz.inputs[k])
    sw_p = N.new("GeometryNodeSwitch"); sw_p.input_type = "VECTOR"; sw_p.location = (x0 + 1000, y0 - 1000)
    L.new(is_pts, sw_p.inputs["Switch"]); L.new(sw_s.outputs[0], sw_p.inputs["False"])
    L.new(psz.outputs[0], sw_p.inputs["True"])
    bpts = N.new("GeometryNodePoints"); bpts.location = (x0 + 600, y0 - 450)
    L.new(count, bpts.inputs["Count"]); L.new(bc, bpts.inputs["Position"])
    biop = N.new("GeometryNodeInstanceOnPoints"); biop.location = (x0 + 1000, y0 - 500)
    L.new(bpts.outputs[0], biop.inputs["Points"]); L.new(shape.outputs[0], biop.inputs["Instance"])
    L.new(sw_p.outputs[0], biop.inputs["Scale"])
    proxy_refs = biop.outputs[0]
    isw = N.new("GeometryNodeIndexSwitch"); isw.data_type = "GEOMETRY"; isw.location = (x0 + 1100, y0 - 500)
    while len([sk for sk in isw.inputs if sk.name != "Index" and sk.bl_idname != "NodeSocketVirtual"]) < 3:
        isw.index_switch_items.new()
    items = [sk for sk in isw.inputs if sk.name != "Index" and sk.bl_idname != "NodeSocketVirtual"]
    L.new(mode, isw.inputs["Index"])
    L.new(pieces, items[0]); L.new(proxy_refs, items[1]); L.new(proxy_refs, items[2])
    # um item vazio primeiro no Join: os clones escondidos pelo
    # Display Percent apontam para ele; os outros, para o seu item + 1
    # (Geometry to Instance sem geometria não cria instância: um ponto de raio 0, que não aparece)
    zp = N.new("GeometryNodePoints"); zp.location = (x0 + 950, y0 - 800)
    zp.inputs["Count"].default_value = 1; zp.inputs["Radius"].default_value = 0.0
    empty = N.new("GeometryNodeGeometryToInstance"); empty.location = (x0 + 1100, y0 - 800)
    L.new(zp.outputs[0], empty.inputs[0])
    jn = N.new("GeometryNodeJoinGeometry"); jn.location = (x0 + 1300, y0 - 600)
    L.new(isw.outputs[0], jn.inputs[0])
    L.new(empty.outputs[0], jn.inputs[0])            # a última ligação entra primeiro no Join
    cidx = N.new("GeometryNodeInputIndex"); cidx.location = (x0 + 300, y0 + 150)
    ism = N.new("GeometryNodeIndexSwitch"); ism.data_type = "INT"; ism.location = (x0 + 600, y0 + 150)
    while len([sk for sk in ism.inputs if sk.name != "Index" and sk.bl_idname != "NodeSocketVirtual"]) < 3:
        ism.index_switch_items.new()
    its = [sk for sk in ism.inputs if sk.name != "Index" and sk.bl_idname != "NodeSocketVirtual"]
    L.new(mode, ism.inputs["Index"])
    L.new(ind, its[0]); L.new(cidx.outputs[0], its[1]); L.new(cidx.outputs[0], its[2])
    rv = N.new("FunctionNodeRandomValue"); rv.data_type = "FLOAT"; rv.location = (x0 + 450, y0 + 350)
    rv.inputs["Seed"].default_value = 7919
    fl = [sk for sk in rv.inputs if sk.enabled and sk.type == "VALUE" and sk.name in ("Min", "Max")]
    fl[0].default_value = 0.0; fl[1].default_value = 100.0
    vis = math("SUBTRACT", 1.0, math("GREATER_THAN", [o for o in rv.outputs if o.enabled][0], pct,
                                     (x0 + 600, y0 + 450)), (x0 + 750, y0 + 350))
    fin_idx = math("MULTIPLY", vis, math("ADD", ism.outputs[0], 1.0, (x0 + 750, y0 + 150)), (x0 + 900, y0 + 250))
    return jn.outputs[0], fin_idx, mode, mode_raw, pct


def _build_tree():
    t = bpy.data.node_groups.new(TREE_NAME, "GeometryNodeTree")
    t.is_modifier = True
    iface = t.interface
    iface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    iface.new_socket("Pieces", in_out="INPUT", socket_type="NodeSocketCollection")
    s = iface.new_socket("Count", in_out="INPUT", socket_type="NodeSocketInt"); s.min_value = 0
    iface.new_socket("Frame Start", in_out="INPUT", socket_type="NodeSocketInt")
    s = iface.new_socket("Frame Count", in_out="INPUT", socket_type="NodeSocketInt")
    s.default_value = 1; s.min_value = 1
    iface.new_socket("Source", in_out="INPUT", socket_type="NodeSocketObject")
    iface.new_socket("Output Points", in_out="INPUT", socket_type="NodeSocketBool")
    iface.new_socket("Keep Rest", in_out="INPUT", socket_type="NodeSocketBool")
    s = iface.new_socket("Trail Frames", in_out="INPUT", socket_type="NodeSocketInt"); s.min_value = 0
    s = iface.new_socket("Display", in_out="INPUT", socket_type="NodeSocketInt"); s.min_value = 0; s.max_value = 2
    s = iface.new_socket("Display Percent", in_out="INPUT", socket_type="NodeSocketFloat")
    s.default_value = 100.0; s.min_value = 0.0; s.max_value = 100.0
    iface.new_socket("Deform", in_out="INPUT", socket_type="NodeSocketBool")
    iface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")

    N, L = t.nodes, t.links
    gi = N.new("NodeGroupInput"); gi.location = (-1400, 0)
    go = N.new("NodeGroupOutput"); go.location = (900, 0)

    def math(op, a=None, b=None, loc=(0, 0)):
        n = N.new("ShaderNodeMath"); n.operation = op; n.location = loc
        for k, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                n.inputs[k].default_value = v
            else:
                L.new(v, n.inputs[k])
        return n.outputs[0]

    time = N.new("GeometryNodeInputSceneTime"); time.location = (-1400, -300)
    idx = N.new("GeometryNodeInputIndex"); idx.location = (-1400, -500)
    count = gi.outputs["Count"]

    # f = clamp(frame − start, 0, count − 1); f0 = floor(f); f1 = min(f0+1, count−1)
    rel = math("SUBTRACT", time.outputs["Frame"], gi.outputs["Frame Start"], (-1200, -300))
    last = math("SUBTRACT", gi.outputs["Frame Count"], 1.0, (-1200, -150))
    relc = math("MINIMUM", math("MAXIMUM", rel, 0.0, (-1050, -300)), last, (-900, -300))
    f0 = math("FLOOR", relc, None, (-750, -300))
    frac = math("SUBTRACT", relc, f0, (-600, -250))
    f1 = math("MINIMUM", math("ADD", f0, 1.0, (-600, -400)), last, (-450, -400))
    base0 = math("ADD", math("MULTIPLY", f0, count, (-450, -550)), idx.outputs[0], (-300, -550))
    base1 = math("ADD", math("MULTIPLY", f1, count, (-300, -700)), idx.outputs[0], (-150, -700))

    def sample(dtype, value_socket, index, loc):
        n = N.new("GeometryNodeSampleIndex"); n.data_type = dtype; n.domain = "POINT"
        n.location = loc
        L.new(gi.outputs["Geometry"], n.inputs["Geometry"])
        L.new(value_socket, n.inputs["Value"])
        L.new(index, n.inputs["Index"])
        return n.outputs[0]

    def named(dtype, name, loc):
        n = N.new("GeometryNodeInputNamedAttribute"); n.data_type = dtype; n.location = loc
        n.inputs["Name"].default_value = name
        return n.outputs["Attribute"]

    pos_attr = N.new("GeometryNodeInputPosition"); pos_attr.location = (-300, 300)
    rot_attr = named("QUATERNION", ATTR_ROT, (-300, 150))
    scl_attr = named("FLOAT_VECTOR", ATTR_SCALE, (-300, 0))
    ind_attr = named("INT", ATTR_INDEX, (-300, -150))

    def mixed(dtype, mix_type, value, loc):
        a = sample(dtype, value, base0, (loc[0], loc[1]))
        b = sample(dtype, value, base1, (loc[0], loc[1] - 180))
        m = N.new("ShaderNodeMix"); m.data_type = mix_type; m.location = (loc[0] + 200, loc[1])
        if mix_type == "VECTOR":
            m.factor_mode = "UNIFORM"
        L.new(frac, m.inputs["Factor"])
        ins = [s for s in m.inputs if s.enabled]
        L.new(a, ins[1]); L.new(b, ins[2])
        return [o for o in m.outputs if o.enabled][0]

    pos = mixed("FLOAT_VECTOR", "VECTOR", pos_attr.outputs["Position"], (0, 500))
    rot = mixed("QUATERNION", "ROTATION", rot_attr, (0, 150))
    scl = mixed("FLOAT_VECTOR", "VECTOR", scl_attr, (0, -200))
    ind = sample("INT", ind_attr, base0, (0, -550))
    col_attr = named("FLOAT_COLOR", ATTR_COLOR, (-300, -300))
    col = sample("FLOAT_COLOR", col_attr, base0, (0, -750))

    # os pontos do frame atual (bloco f0 da malha de dados), com TODOS os atributos:
    # o que veio do GN (cor, floats, IDs…) chega nas instâncias pelo Instance on Points
    gidx = N.new("GeometryNodeInputIndex"); gidx.location = (-150, 750)
    lo_ = math("MULTIPLY", f0, count, (0, 900))
    hi_ = math("ADD", lo_, count, (150, 900))
    ge = math("GREATER_THAN", gidx.outputs[0], math("SUBTRACT", lo_, 0.5, (150, 1050)), (300, 800))
    lt = math("LESS_THAN", gidx.outputs[0], math("SUBTRACT", hi_, 0.5, (300, 1050)), (300, 950))
    keep = math("MULTIPLY", ge, lt, (450, 850))
    notk = math("SUBTRACT", 1.0, keep, (600, 850))
    dg = N.new("GeometryNodeDeleteGeometry"); dg.domain = "POINT"; dg.location = (300, 600)
    L.new(gi.outputs["Geometry"], dg.inputs["Geometry"])
    dead = named("BOOLEAN", ATTR_DEAD, (450, 1050))
    dele = math("ADD", notk, dead, (700, 950))
    cmpn = N.new("FunctionNodeCompare"); cmpn.data_type = "FLOAT"; cmpn.operation = "GREATER_THAN"; cmpn.location = (750, 850)
    L.new(dele, cmpn.inputs[0]); cmpn.inputs[1].default_value = 0.5
    L.new(cmpn.outputs[0], dg.inputs["Selection"])
    m2p = N.new("GeometryNodeMeshToPoints"); m2p.location = (450, 600)
    L.new(dg.outputs[0], m2p.inputs[0])
    sp = N.new("GeometryNodeSetPosition"); sp.location = (450, 400)
    L.new(m2p.outputs[0], sp.inputs["Geometry"])
    L.new(pos, sp.inputs["Position"])

    class _P:   # mantém o resto do código igual (pts.outputs[0])
        outputs = [sp.outputs[0]]
    pts = _P

    ci = N.new("GeometryNodeCollectionInfo"); ci.location = (450, 150)
    ci.transform_space = "ORIGINAL"
    L.new(gi.outputs["Pieces"], ci.inputs["Collection"])
    ci.inputs["Separate Children"].default_value = True
    ci.inputs["Reset Children"].default_value = True

    refs, ref_index, disp_mode, disp_mode_raw, disp_pct = _display_refs(N, L, gi, ci.outputs[0], ind, math, sample, base0, count)
    iop = N.new("GeometryNodeInstanceOnPoints"); iop.location = (700, 0)
    L.new(pts.outputs[0], iop.inputs["Points"])
    L.new(refs, iop.inputs["Instance"])
    iop.inputs["Pick Instance"].default_value = True
    L.new(ref_index, iop.inputs["Instance Index"])
    L.new(rot, iop.inputs["Rotation"])
    L.new(scl, iop.inputs["Scale"])

    def store(geo, dtype, domain, name, value, loc):
        n = N.new("GeometryNodeStoreNamedAttribute"); n.data_type = dtype; n.domain = domain
        n.location = loc
        n.inputs["Name"].default_value = name
        L.new(geo, n.inputs["Geometry"])
        L.new(value, n.inputs["Value"])
        return n.outputs[0]

    # Box/Points: a geometria mostrada leva a caixa no transform da instância; o transform
    # verdadeiro do clone vai em nmg_xform para o Read Clones (Clone Info, Tracer) ler certo
    ctf = N.new("FunctionNodeCombineTransform"); ctf.location = (700, -300)
    L.new(pos, ctf.inputs["Translation"]); L.new(rot, ctf.inputs["Rotation"]); L.new(scl, ctf.inputs["Scale"])
    gx = store(iop.outputs[0], "FLOAT4X4", "INSTANCE", "nmg_xform", ctf.outputs[0], (850, -100))
    swx = N.new("GeometryNodeSwitch"); swx.input_type = "GEOMETRY"; swx.location = (950, 0)
    L.new(math("GREATER_THAN", disp_mode, 0.5, (850, -300)), swx.inputs["Switch"])
    L.new(iop.outputs[0], swx.inputs["False"]); L.new(gx, swx.inputs["True"])
    # atributos para outro GN ler (Object Info → este objeto)
    g = store(swx.outputs[0], "INT", "INSTANCE", "clone_index", idx.outputs[0], (900, 100))
    g = store(g, "INT", "INSTANCE", "piece_index", ind, (1100, 100))
    # cor por clone: no material use Attribute (Instancer) com o nome "color"
    g = store(g, "FLOAT_COLOR", "INSTANCE", "color", col, (1300, 100))
    # atributos internos do addon (nmg_*) não precisam aparecer para o usuário
    def clean(geo, loc):
        rm = N.new("GeometryNodeRemoveAttribute"); rm.location = loc
        try:
            rm.inputs["Pattern Mode"].default_value = "Wildcard"
        except Exception:
            pass
        rm.inputs["Name"].default_value = "nmg_*"
        L.new(geo, rm.inputs["Geometry"])
        return rm.outputs[0]
    # (nas instâncias não: o node trocaria a referência ao objeto por geometria copiada)
    # saída só pontos: posição + rotation/scale/piece_index/clone_index
    p_ = store(pts.outputs[0], "QUATERNION", "POINT", "rotation", rot, (900, -250))
    p_ = store(p_, "FLOAT_VECTOR", "POINT", "scale", scl, (1100, -250))
    p_ = store(p_, "INT", "POINT", "piece_index", ind, (1300, -250))
    p_ = store(p_, "INT", "POINT", "clone_index", idx.outputs[0], (1500, -250))
    p_ = store(p_, "FLOAT_COLOR", "POINT", "color", col, (1700, -250))
    p_ = clean(p_, (1850, -250))
    sw = N.new("GeometryNodeSwitch"); sw.input_type = "GEOMETRY"; sw.location = (1900, 0)
    L.new(gi.outputs["Output Points"], sw.inputs["Switch"])
    L.new(g, sw.inputs["False"]); L.new(p_, sw.inputs["True"])
    go.location = (1900, 0)
    L.new(sw.outputs[0], go.inputs[0])

    # Dependência: o objeto fonte (ex.: com o Fracture/GN) continua sendo
    # avaliado mesmo oculto, para o addon ler as instâncias dele.
    # Com Keep Rest (node "NMG Marcar MoGraph" na fonte), o resto da fonte
    # (instâncias não marcadas e geometria normal) aparece junto dos clones.
    dep = N.new("GeometryNodeObjectInfo"); dep.location = (-1400, 400)
    dep.transform_space = "RELATIVE"
    dep.label = "Source (rest, without the marked ones)"
    L.new(gi.outputs["Source"], dep.inputs["Object"])
    mk = named("BOOLEAN", "nmg_mark", (1500, 500))
    dl = N.new("GeometryNodeDeleteGeometry"); dl.domain = "INSTANCE"; dl.location = (1700, 450)
    L.new(dep.outputs["Geometry"], dl.inputs["Geometry"])
    L.new(mk, dl.inputs["Selection"])
    sw2 = N.new("GeometryNodeSwitch"); sw2.input_type = "GEOMETRY"; sw2.location = (1900, 350)
    L.new(gi.outputs["Keep Rest"], sw2.inputs["Switch"])
    L.new(dl.outputs[0], sw2.inputs["True"])
    jn = N.new("GeometryNodeJoinGeometry"); jn.location = (2100, 0)
    L.new(sw2.outputs[0], jn.inputs[0])
    L.new(sw.outputs[0], jn.inputs[0])
    # modo vértices (deformador): os clones são os vértices da fonte; a saída é a própria malha
    # com cada vértice na posição do seu clone (e a cor como atributo "color" nos pontos)
    dsep = N.new("GeometryNodeSeparateComponents"); dsep.location = (1500, 750)
    L.new(dep.outputs["Geometry"], dsep.inputs[0])
    dsp = N.new("GeometryNodeSetPosition"); dsp.location = (1700, 750)
    L.new(dsep.outputs["Mesh"], dsp.inputs["Geometry"]); L.new(pos, dsp.inputs["Position"])
    dcol = store(dsp.outputs[0], "FLOAT_COLOR", "POINT", "color", col, (1850, 750))
    # Viewport Display no Deform: Full = a malha, Box = a caixa da malha deformada,
    # Points = só os vértices (com o Show %)
    dbb = N.new("GeometryNodeBoundBox"); dbb.location = (1850, 900)
    L.new(dcol, dbb.inputs[0])
    dm2p = N.new("GeometryNodeMeshToPoints"); dm2p.location = (1850, 1050)
    L.new(dcol, dm2p.inputs[0])
    dmax = N.new("ShaderNodeVectorMath"); dmax.operation = "LENGTH"; dmax.location = (1700, 1150)
    dsub = N.new("ShaderNodeVectorMath"); dsub.operation = "SUBTRACT"; dsub.location = (1550, 1150)
    L.new(dbb.outputs["Max"], dsub.inputs[0]); L.new(dbb.outputs["Min"], dsub.inputs[1])
    L.new(dsub.outputs[0], dmax.inputs[0])
    vcount = N.new("GeometryNodeAttributeDomainSize"); vcount.location = (1550, 1300)
    L.new(dcol, vcount.inputs[0])
    # raio do ponto: ~1,5% da diagonal, menor quando há muitos vértices
    rad = math("DIVIDE", math("MULTIPLY", dmax.outputs["Value"], 0.06, (1700, 1300)),
               math("POWER", math("MAXIMUM", vcount.outputs["Point Count"], 1.0, (1700, 1450)), 0.33, (1850, 1450)),
               (1850, 1300))
    L.new(rad, dm2p.inputs["Radius"])
    drv = N.new("FunctionNodeRandomValue"); drv.data_type = "FLOAT"; drv.location = (1850, 1200)
    drv.inputs["Seed"].default_value = 7919
    fl = [sk for sk in drv.inputs if sk.enabled and sk.type == "VALUE" and sk.name in ("Min", "Max")]
    fl[0].default_value = 0.0; fl[1].default_value = 100.0
    ddel = N.new("GeometryNodeDeleteGeometry"); ddel.domain = "POINT"; ddel.location = (2000, 1050)
    L.new(dm2p.outputs[0], ddel.inputs["Geometry"])
    L.new(math("GREATER_THAN", [o for o in drv.outputs if o.enabled][0], disp_pct, (2000, 1200)),
          ddel.inputs["Selection"])
    dis = N.new("GeometryNodeIndexSwitch"); dis.data_type = "GEOMETRY"; dis.location = (2150, 850)
    while len([sk for sk in dis.inputs if sk.name != "Index" and sk.bl_idname != "NodeSocketVirtual"]) < 3:
        dis.index_switch_items.new()
    dits = [sk for sk in dis.inputs if sk.name != "Index" and sk.bl_idname != "NodeSocketVirtual"]
    L.new(disp_mode_raw, dis.inputs["Index"])
    L.new(dcol, dits[0]); L.new(dbb.outputs["Bounding Box"], dits[1]); L.new(ddel.outputs[0], dits[2])
    dsw = N.new("GeometryNodeSwitch"); dsw.input_type = "GEOMETRY"; dsw.location = (2300, 700)
    L.new(gi.outputs["Deform"], dsw.inputs["Switch"]); L.new(dis.outputs[0], dsw.inputs["True"])
    L.new(dsw.outputs[0], jn.inputs[0])
    # rastros: uma curva por clone com as posições dos últimos frames (do bake, ou do histórico ao vivo)
    H = math("MINIMUM", gi.outputs["Trail Frames"], f0, (1200, 1400))
    tot = math("MULTIPLY", count, math("ADD", H, 1.0, (1350, 1450)), (1500, 1400))
    tp = N.new("GeometryNodePoints"); tp.location = (1650, 1400)
    L.new(tot, tp.inputs["Count"])
    ti = N.new("GeometryNodeInputIndex"); ti.location = (1200, 1600)
    clone = math("FLOORED_MODULO", ti.outputs[0], count, (1350, 1600))
    k = math("FLOOR", math("DIVIDE", ti.outputs[0], math("MAXIMUM", count, 1.0, (1350, 1750)), (1500, 1700)), None,
             (1650, 1700))
    srcf = math("MAXIMUM", math("SUBTRACT", f0, k, (1800, 1700)), 0.0, (1950, 1700))
    base = math("ADD", math("MULTIPLY", srcf, count, (2100, 1700)), clone, (2250, 1700))
    tpos = sample("FLOAT_VECTOR", pos_attr.outputs["Position"], base, (2400, 1650))
    tsp = N.new("GeometryNodeSetPosition"); tsp.location = (2400, 1400)
    L.new(tp.outputs[0], tsp.inputs["Geometry"]); L.new(tpos, tsp.inputs["Position"])
    age = math("DIVIDE", k, math("MAXIMUM", H, 1.0, (2400, 1850)), (2550, 1850))
    tg = store(tsp.outputs[0], "FLOAT", "POINT", "trail_age", age, (2550, 1400))
    tg = store(tg, "INT", "POINT", "clone_index", clone, (2700, 1400))
    p2c = N.new("GeometryNodePointsToCurves"); p2c.location = (2850, 1400)
    L.new(tg, p2c.inputs["Points"]); L.new(clone, p2c.inputs["Curve Group ID"])
    L.new(math("MULTIPLY", k, -1.0, (2700, 1600)), p2c.inputs["Weight"])
    on = math("GREATER_THAN", H, 0.5, (2850, 1600))
    sw3 = N.new("GeometryNodeSwitch"); sw3.input_type = "GEOMETRY"; sw3.location = (3000, 1400)
    L.new(on, sw3.inputs["Switch"]); L.new(p2c.outputs[0], sw3.inputs["True"])
    L.new(sw3.outputs[0], jn.inputs[0])
    for lk in list(go.inputs[0].links):
        L.remove(lk)
    go.location = (2300, 0)
    L.new(jn.outputs[0], go.inputs[0])
    return t


def get_tree():
    t = bpy.data.node_groups.get(TREE_NAME)
    if t is None or t.bl_idname != "GeometryNodeTree":
        t = _build_tree()
    return t


def _socket_id(tree, name):
    for it in tree.interface.items_tree:
        if getattr(it, "item_type", "") == "SOCKET" and it.in_out == "INPUT" and it.name == name:
            return it.identifier
    raise KeyError(name)


def get_modifier(ob):
    for m in ob.modifiers:
        if m.type == "NODES" and is_output_tree(m.node_group):
            return m
    return None


def ensure_tree(ob):
    """Migra objetos criados com uma versão anterior do node tree."""
    mod = get_modifier(ob)
    if mod is not None and mod.name != MOD_NAME:
        mod.name = MOD_NAME
        mod.show_expanded = False
    if mod is not None and mod.node_group.name != TREE_NAME:
        s = ob.nakan_mograph
        pieces = s.pieces_collection
        old_src = None
        try:
            old_src = getattr(mod.properties.inputs, _socket_id(mod.node_group, "Source")).value
        except Exception:
            pass
        mod.node_group = get_tree()
        set_inputs(ob, pieces=pieces, output_points=bool(s.output_points))
        if old_src is not None:
            set_inputs(ob, source=old_src)
        # versões < 0.2: parâmetros de fratura só existiam no modificador
        if s.source_object is not None:
            from . import fracture
            fmod = fracture.get_mod(s.source_object)
            if fmod is not None:
                fracture.read_params(fmod, s.fracture)
                from . import runtime
                runtime.rt(ob).fracture_dirty = False
    return mod


def set_inputs(ob, **values):
    mod = get_modifier(ob)
    if mod is None:
        return
    tree = mod.node_group
    inputs = mod.properties.inputs  # API do Blender 5.x (não é mais IDProperty)
    for key, v in values.items():
        try:
            sid = _socket_id(tree, key.replace("_", " ").title())
        except KeyError:
            continue                       # node tree de uma versão antiga (é atualizado no próximo cálculo)
        item = getattr(inputs, sid)
        if item.value != v:
            item.value = v
    ob.update_tag()


# ------------------------------------------------------------------ dados
def _ensure_attrs(me):
    a = me.attributes
    if ATTR_ROT not in a:
        a.new(ATTR_ROT, "QUATERNION", "POINT")
    if ATTR_SCALE not in a:
        a.new(ATTR_SCALE, "FLOAT_VECTOR", "POINT")
    if ATTR_INDEX not in a:
        a.new(ATTR_INDEX, "INT", "POINT")
    if ATTR_COLOR not in a:
        a.new(ATTR_COLOR, "FLOAT_COLOR", "POINT")
    if ATTR_DEAD not in a:
        a.new(ATTR_DEAD, "BOOLEAN", "POINT")


_STATIC = {"rest_position", "clone_id", "nmg_bctr", "nmg_bsize"}
_written = {}     # (malha, atributo) → (id do array, total): pula reescrever o que não mudou


def _write_extra(me, extra):
    """Atributos do GN que passam para os clones. Cada array tem N linhas (repete em
    todos os frames) ou F×N linhas (já por frame, achatado)."""
    a = me.attributes
    old = set(me.get("nmg_pass", []))
    keep = set()
    total = len(me.vertices)
    for nm, arr in (extra or {}).items():
        arr = np.asarray(arr)
        if arr.ndim == 2 and arr.shape[1] == 4:
            dtype, key = "FLOAT_COLOR", "color"; arr = arr.astype(np.float32)
        elif arr.ndim == 2 and arr.shape[1] == 3:
            dtype, key = "FLOAT_VECTOR", "vector"; arr = arr.astype(np.float32)
        elif arr.dtype == bool:
            dtype, key = "BOOLEAN", "value"
        elif np.issubdtype(arr.dtype, np.integer):
            dtype, key = "INT", "value"; arr = arr.astype(np.int32)
        else:
            dtype, key = "FLOAT", "value"; arr = arr.astype(np.float32)
        if not arr.shape[0] or total % arr.shape[0]:
            continue
        frames = total // arr.shape[0]
        if nm in a and (a[nm].data_type != dtype or a[nm].domain != "POINT"):
            a.remove(a[nm])
        if nm not in a:
            a.new(nm, dtype, "POINT")
            _written.pop((me.session_uid, nm), None)
        if nm in _STATIC:              # arrays guardados pelo runtime enquanto os clones não mudam
            src_id = id(extra[nm])
            if frames == 1 and _written.get((me.session_uid, nm)) == (src_id, total):
                keep.add(nm)
                continue
            _written[(me.session_uid, nm)] = (src_id, total) if frames == 1 else None
        full = np.concatenate([arr] * frames) if frames > 1 else arr
        a[nm].data.foreach_set(key, full.ravel())
        keep.add(nm)
    for nm in old - keep:
        if nm in a:
            a.remove(a[nm])
    me["nmg_pass"] = sorted(keep)


def write_frames(me, pos, rot, scale, index, color=None, extra=None, alive=None):
    """pos (F,N,3), rot (F,N,4), scale (F,N,3), index (N,) ou (F,N), color (F,N,3) ou None → malha de pontos.
    extra: {nome: (N,…)} atributos do GN que passam para as instâncias."""
    pos = np.asarray(pos, dtype=np.float32).reshape(-1, 3)
    total = len(pos)
    if len(me.vertices) != total or len(me.polygons) or len(me.edges):
        me.clear_geometry()
        me.vertices.add(total)
    _ensure_attrs(me)
    a = me.attributes
    a["position"].data.foreach_set("vector", pos.ravel())
    a[ATTR_ROT].data.foreach_set("value", np.asarray(rot, dtype=np.float32).ravel())
    a[ATTR_SCALE].data.foreach_set("vector", np.asarray(scale, dtype=np.float32).ravel())
    index = np.asarray(index, dtype=np.int32)
    if index.size != total:              # (N,) → repete em todos os frames
        n = index.size
        index = np.tile(index, total // n if n else 0)
    a[ATTR_INDEX].data.foreach_set("value", index.ravel())
    if color is None:
        # sem cor do MoGraph: branco com alfa 0 (no material, "Use in Materials" deixa a cor original)
        rgba = np.ones((total, 4), np.float32); rgba[:, 3] = 0.0
    else:
        c = np.asarray(color, dtype=np.float32)
        if c.shape[-1] == 4:
            rgba = c.reshape(-1, 4)
        else:
            c3 = c.reshape(-1, 3)
            rgba = np.concatenate([c3, np.ones((len(c3), 1), np.float32)], 1)
    a[ATTR_COLOR].data.foreach_set("color", rgba.ravel())
    dead = np.zeros(total, bool) if alive is None else ~np.asarray(alive, bool).reshape(-1)
    a[ATTR_DEAD].data.foreach_set("value", dead)
    _write_extra(me, extra)
    me.update()


def read_frame(me, n, frame_idx):
    """Lê (pos, rot, scale, index) de um frame da malha de dados."""
    total = len(me.vertices)
    if n == 0 or total < n:
        return None
    a = me.attributes
    pos = np.empty(total * 3, np.float32); a["position"].data.foreach_get("vector", pos)
    rot = np.empty(total * 4, np.float32); a[ATTR_ROT].data.foreach_get("value", rot)
    scl = np.empty(total * 3, np.float32); a[ATTR_SCALE].data.foreach_get("vector", scl)
    ind = np.empty(total, np.int32); a[ATTR_INDEX].data.foreach_get("value", ind)
    f = int(np.clip(frame_idx, 0, total // n - 1))
    s = slice(f * n, (f + 1) * n)
    dd = np.zeros(total, bool)
    if ATTR_DEAD in a:
        a[ATTR_DEAD].data.foreach_get("value", dd)
    m = ~dd[s]
    return (pos.reshape(-1, 3)[s][m].astype(np.float64), rot.reshape(-1, 4)[s][m].astype(np.float64),
            scl.reshape(-1, 3)[s][m].astype(np.float64), ind[s][m])


def new_data_mesh(name):
    me = bpy.data.meshes.new(name)
    me.use_fake_user = True
    _ensure_attrs(me)
    return me


def helpers_collection(ob):
    """Collection "<nome> Helpers" ao lado do MoGraph: Empties de falloff, alvos, Tracer…"""
    name = f"{ob.name} Helpers"
    parent = ob.users_collection[0] if ob.users_collection else bpy.context.scene.collection
    coll = None
    for c in parent.children:
        if c.get("nmg_helpers_of") == ob.name or c.name == name:
            coll = c
            break
    if coll is None:
        coll = bpy.data.collections.new(name)
        parent.children.link(coll)
    coll["nmg_helpers_of"] = ob.name
    return coll


def link_helper(ob, helper):
    """Põe o objeto auxiliar na collection de helpers do MoGraph."""
    coll = helpers_collection(ob)
    if helper.name not in coll.objects:
        coll.objects.link(helper)
    return helper


def create_output_object(name, pieces_coll, collection, matrix):
    me = new_data_mesh(f"NMG_{name}_live")
    ob = bpy.data.objects.new(name, me)
    collection.objects.link(ob)
    ob.matrix_world = matrix
    mod = ob.modifiers.new(MOD_NAME, "NODES")
    mod.node_group = get_tree()
    mod.show_in_editmode = False
    mod.show_expanded = False
    set_inputs(ob, pieces=pieces_coll, count=0, frame_start=1, frame_count=1)
    s = ob.nakan_mograph
    s.is_output = True
    s.live_mesh = me
    s.pieces_collection = pieces_coll
    s.push_apart.enabled = False      # o Push Apart agora é um effector da pilha
    s.dynamics.falloff_follow = True  # objetos novos: o falloff da dinâmica mede onde o clone está
    s["nmg_v"] = 10
    return ob
