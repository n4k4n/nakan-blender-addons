"""Propriedades salvas no .blend (toda a pilha fica no objeto de saída)."""
import bpy
from bpy.props import (BoolProperty, CollectionProperty, EnumProperty, FloatProperty, FloatVectorProperty,
                       IntProperty, PointerProperty, StringProperty)
from bpy.types import PropertyGroup


def _changed(self, context):
    # import tardio para evitar ciclo
    from . import runtime
    ob = self.id_data
    if isinstance(ob, bpy.types.Object):
        runtime.mark_dirty(ob)


def _source_changed(self, context):
    from . import runtime
    ob = self.id_data
    if isinstance(ob, bpy.types.Object):
        r = runtime.peek(ob)
        if r is not None:
            r.source_dirty = True
            r.dirty = True


def _output_changed(self, context):
    from . import output
    ob = self.id_data
    if isinstance(ob, bpy.types.Object) and ob.nakan_mograph.is_output:
        output.set_inputs(ob, output_points=bool(ob.nakan_mograph.output_points))


CLONE_MODE_ITEMS = [
    ("OBJECT", "Objeto", "Clona um objeto em todos os pontos"),
    ("COLLECTION", "Collection", "Clona os objetos de uma collection (variações)"),
]
VARIANT_ITEMS = [
    ("RANDOM", "Random", "Variação aleatória por ponto (com Seed)"),
    ("SEQUENCE", "Sequência", "Variações em ordem: 0, 1, 2, 0, 1, 2…"),
    ("ATTRIBUTE", "Atributo", "Usa o atributo inteiro 'instance_index' (ou 'piece_index') dos pontos"),
]

AXIS_ITEMS = [
    ("BOTH", "Both", "Os dois lados se afastam"),
    ("POSITIVE", "Positive", "Só o lado positivo (Radial) / tudo no sentido + (Linear)"),
    ("NEGATIVE", "Negative", "Só o lado negativo (Radial) / tudo no sentido − (Linear)"),
    ("OFF", "Off", "Este eixo não se move"),
]


class NMG_ExplosionSettings(PropertyGroup):
    enabled: BoolProperty(name="Explosion", default=True, update=_changed,
                          description="Liga/desliga o effector Explosion")
    strength: FloatProperty(name="Strength", default=1.0, min=0.0, soft_max=1.0, update=_changed,
                            description="Peso do effector (multiplica deslocamento e rotação)")
    mode: EnumProperty(name="Mode", update=_changed, items=[
        ("RADIAL", "Radial", "Afasta do centro, proporcional à distância"),
        ("LINEAR", "Linear", "Cada eixo vira uma direção fixa"),
    ])
    explode: FloatProperty(name="Explode", default=0.0, soft_min=0.0, soft_max=2.0,
                           step=1, update=_changed, subtype="DISTANCE",
                           description="Quanto os clones se afastam")
    x_axis: EnumProperty(name="X Axis", items=AXIS_ITEMS, update=_changed)
    y_axis: EnumProperty(name="Y Axis", items=AXIS_ITEMS, update=_changed)
    z_axis: EnumProperty(name="Z Axis", items=AXIS_ITEMS, update=_changed)
    x_influence: FloatProperty(name="X Influence", default=1.0, min=0.0, max=1.0, update=_changed,
                               subtype="FACTOR", description="Peso do eixo X")
    y_influence: FloatProperty(name="Y Influence", default=1.0, min=0.0, max=1.0, update=_changed,
                               subtype="FACTOR", description="Peso do eixo Y")
    z_influence: FloatProperty(name="Z Influence", default=1.0, min=0.0, max=1.0, update=_changed,
                               subtype="FACTOR", description="Peso do eixo Z")
    center_offset: FloatVectorProperty(name="Center Offset", size=3, subtype="TRANSLATION",
                                       update=_changed,
                                       description="Desloca o centro da explosão (a partir do centro do bounding box)")
    randomness: FloatProperty(name="Randomness", default=0.0, min=0.0, max=1.0, update=_changed,
                              subtype="FACTOR",
                              description="Variação aleatória da distância por clone")
    random_seed: IntProperty(name="Random Seed", default=0, update=_changed,
                             description="Semente dos valores aleatórios")
    random_rotation: FloatProperty(name="Random Rotation", default=0.0, min=0.0, soft_max=3.1416,
                                   subtype="ANGLE", update=_changed,
                                   description="Rotação aleatória máxima por eixo")


FALLOFF_SHAPES = [
    ("INFINITE", "Infinito", "Peso 1 em tudo", "WORLD", 0),
    ("SPHERE", "Esfera", "Dentro da esfera do Empty", "SPHERE", 1),
    ("BOX", "Caixa", "Dentro do cubo do Empty", "CUBE", 2),
    ("CYLINDER", "Cilindro", "Dentro do cilindro (eixo Z do Empty)", "MESH_CYLINDER", 3),
    ("CONE", "Cone", "Dentro do cone (abre para +Z do Empty)", "CONE", 4),
    ("LINEAR", "Linear", "Plano: tudo do lado −Z do Empty (mova o Empty para varrer)", "EMPTY_SINGLE_ARROW", 5),
    ("NOISE", "Noise", "Ruído 3D animado", "MOD_NOISE", 6),
    ("RANDOM", "Random", "Valor aleatório fixo por clone", "RNDCURVE", 7),
    ("FORMULA", "Fórmula", "Expressão por clone: id, count, u, t, f, x, y, z, rnd, w (camadas acima)", "SCRIPT", 8),
    ("TEXTURE", "Textura", "Brilho de uma imagem projetada no plano XY do Empty", "TEXTURE", 9),
    ("FREEZE", "Freeze", "Memória: o que as camadas acima atingiram fica (crescer e ficar)", "FREEZE", 10),
    ("DECAY", "Decay", "Memória: o que foi atingido fica e some aos poucos (rastro)", "MOD_TIME", 11),
    ("GEOMETRY", "Geometria", "Distância até a superfície ou o volume de um objeto (malha, inclusive gerada no GN)",
     "MESH_MONKEY", 13),
    ("CASCADE", "Cascata por ID", "Um clone depois do outro, na ordem do ID: Início, Espaçamento e Duração em frames",
     "SORTTIME", 14),
    ("ATTRIBUTE", "Atributo do GN", "Peso por clone vindo de um atributo do GN (qualquer nome)",
     "NODETREE", 12),
]


def _image_changed(self, context):
    """Empty de imagem mostra a textura escolhida no viewport."""
    em = getattr(self, "empty", None) or getattr(self, "target", None)
    img = getattr(self, "image", None)
    if em is not None and em.type == "EMPTY" and em.empty_display_type == "IMAGE":
        em.data = img
    _changed(self, context)


class NMG_Falloff(PropertyGroup):
    enabled: BoolProperty(name="Ligado", default=True, update=_changed)
    shape: EnumProperty(name="Forma", items=FALLOFF_SHAPES, update=_changed)
    empty: PointerProperty(type=bpy.types.Object, name="Empty", update=_changed,
                           description="Empty que posiciona/escala o falloff (mova e anime no viewport)")
    softness: FloatProperty(name="Suavidade", default=0.25, min=0.0, max=1.0, subtype="FACTOR", update=_changed,
                            description="Largura da borda suave (Linear: em unidades do Empty)")
    invert: BoolProperty(name="Inverter", default=False, update=_changed)
    blend: EnumProperty(name="Combinar", update=_changed, items=[
        ("MAX", "Max", "Maior peso entre este e os anteriores"),
        ("ADD", "Add", "Soma"),
        ("SUBTRACT", "Subtract", "Subtrai dos anteriores"),
        ("MULTIPLY", "Multiply", "Multiplica (interseção)"),
        ("MIN", "Min", "Menor peso"),
    ])
    weight: FloatProperty(name="Peso", default=1.0, min=0.0, soft_max=1.0, subtype="FACTOR", update=_changed)
    noise_scale: FloatProperty(name="Escala", default=1.0, min=0.001, soft_max=10.0, update=_changed)
    noise_speed: FloatProperty(name="Velocidade", default=0.0, soft_min=0.0, soft_max=5.0, update=_changed,
                               description="Animação do ruído por frame (0 = parado)")
    noise_seed: IntProperty(name="Seed", default=0, update=_changed)
    # Fields (Fase 11)
    formula: StringProperty(name="Fórmula", default="sin((u + t) * tau) * 0.5 + 0.5", update=_changed,
                            description="Variáveis: id, count, u (0→1), t (s), f (frame), x y z, rnd, w (camadas "
                                        "acima). Funções: sin cos abs clamp frac mod smoothstep mix noise… "
                                        "Resultado 0–1")
    image: PointerProperty(type=bpy.types.Image, name="Imagem", update=_image_changed)
    rate: FloatProperty(name="Taxa", default=0.05, min=0.0, max=1.0, subtype="FACTOR", update=_changed,
                        description="Decay: quanto do peso guardado some por frame")
    contour: EnumProperty(name="Contorno", update=_changed, items=[
        ("NONE", "Linear", "Sem remapear"),
        ("SMOOTH", "Smooth", "Suaviza as pontas"),
        ("EASE_IN", "Ease In", "Começa devagar"),
        ("EASE_OUT", "Ease Out", "Termina devagar"),
        ("STEPS", "Degraus", "Quantiza em degraus"),
        ("WAVE", "Onda", "Repete em ondas (anéis)"),
    ])
    steps: IntProperty(name="Degraus", default=4, min=1, soft_max=20, update=_changed)
    out_min: FloatProperty(name="Mín", default=0.0, soft_min=-1.0, soft_max=1.0, update=_changed,
                           description="Peso de saída onde a camada dá 0")
    out_max: FloatProperty(name="Máx", default=1.0, soft_min=0.0, soft_max=2.0, update=_changed,
                           description="Peso de saída onde a camada dá 1")
    show_remap: BoolProperty(name="Remapear", default=False)
    geo_mode: EnumProperty(name="Modo", update=_changed, items=[
        ("VOLUME", "Volume", "Dentro do objeto = 1; cai até 0 a Distância para fora"),
        ("SURFACE", "Superfície", "Perto da superfície = 1, dos dois lados; cai até 0 a Distância"),
    ])
    distance: FloatProperty(name="Distância", default=0.3, min=0.0001, soft_max=5.0, subtype="DISTANCE",
                            update=_changed, description="Largura da borda suave a partir da superfície")
    cascade_start: FloatProperty(name="Início", default=1.0, step=100, update=_changed,
                                 description="Frame em que o primeiro clone começa")
    cascade_spacing: FloatProperty(name="Espaçamento", default=2.0, soft_min=0.0, soft_max=30.0, step=100,
                                   update=_changed,
                                   description="Frames entre o início de um clone e o do próximo. Menor que a "
                                               "Duração = os movimentos se sobrepõem; igual = um de cada vez")
    cascade_duration: FloatProperty(name="Duração", default=12.0, min=0.01, soft_max=120.0, step=100,
                                    update=_changed, description="Frames que cada clone leva de 0 a 1")
    cascade_reverse: BoolProperty(name="Do último ao primeiro", default=False, update=_changed,
                                  description="Inverte a ordem da cascata (o maior ID começa)")
    attr_name: StringProperty(name="Atributo", default="nmg_weight", update=_changed,
                              description="Nome do atributo do GN (float 0–1; cor usa o brilho, vetor o "
                                          "comprimento). nmg_weight = entrada Peso do node de marcação")


def _uniform_changed(self, context):
    """Ao destravar, Y e Z começam iguais a X (o valor que estava valendo)."""
    if not self.uniform_scale:
        x = self.scale[0]
        if tuple(self.scale) != (x, x, x):
            self.scale = (x, x, x)
    _changed(self, context)


EFFECTOR_KINDS = [
    ("PLAIN", "Plain", "Desloca, gira e escala por um valor fixo", "OBJECT_ORIGIN", 0),
    ("RANDOM", "Random", "Valores aleatórios por clone", "RNDCURVE", 1),
    ("NOISE", "Noise", "Ruído 3D animado", "MOD_NOISE", 2),
    ("STEP", "Step", "Cresce pelo índice do clone", "IPO_LINEAR", 3),
    ("TARGET", "Target", "Aponta para um alvo e/ou puxa para ele", "TRACKER", 4),
    ("DELAY", "Delay", "Persegue o resultado acima com atraso (com memória entre frames)", "TIME", 5),
    ("SPRING", "Spring", "Persegue com mola: overshoot e balanço (com memória entre frames)", "FORCE_HARMONIC", 6),
    ("PUSH_APART", "Push Apart", "Separa os clones pela forma real; Distance abre folgas (explosão)", "FORCE_FORCE", 7),
    ("SHADER", "Shader", "Brilho de uma imagem projetada (Empty) controla Position/Rotation/Scale", "TEXTURE", 8),
    ("FORMULA", "Formula", "Uma fórmula por clone controla Position/Rotation/Scale", "SCRIPT", 9),
    ("TIME", "Time", "Position/Rotation/Scale por segundo (gira sem keyframes)", "TIME", 10),
    ("INHERIT", "Inheritance", "Herda posição/rotação/escala de outro objeto MoGraph, ou vai para os vértices "
     "de uma malha (os clones formam a forma)", "LINKED", 11),
    ("GN", "Geometry Nodes", "Um node group seu age nos clones (um ponto por clone), dentro da pilha",
     "GEOMETRY_NODES", 12),
]


def _poll_gn(self, tree):
    return tree.bl_idname == "GeometryNodeTree"


class NMG_Effector(PropertyGroup):
    name: StringProperty(name="Nome", default="Effector")
    kind: EnumProperty(name="Tipo", items=EFFECTOR_KINDS, update=_changed)
    enabled: BoolProperty(name="Ligado", default=True, update=_changed)
    strength: FloatProperty(name="Strength", default=1.0, soft_min=0.0, soft_max=1.0, update=_changed)
    position: FloatVectorProperty(name="Position", size=3, subtype="TRANSLATION", update=_changed)
    rotation: FloatVectorProperty(name="Rotation", size=3, subtype="EULER", update=_changed)
    scale: FloatVectorProperty(name="Scale", size=3, default=(1.0, 1.0, 1.0), update=_changed,
                               description="Multiplicador de escala (1 = sem mudança)")
    uniform_scale: BoolProperty(name="Escala uniforme", default=True, update=_uniform_changed,
                                description="Trava: um valor só para X, Y e Z. Destravar libera os três eixos")
    seed: IntProperty(name="Seed", default=0, update=_changed)
    noise_scale: FloatProperty(name="Escala do ruído", default=1.0, min=0.001, soft_max=10.0, update=_changed)
    noise_speed: FloatProperty(name="Velocidade", default=0.5, soft_min=0.0, soft_max=5.0, update=_changed)
    target: PointerProperty(type=bpy.types.Object, name="Alvo", update=_changed)
    inherit_mode: EnumProperty(name="Herdar de", update=_changed, items=[
        ("OBJECT", "Objeto", "Outro objeto MoGraph (clone i ↔ clone i) ou os vértices de uma malha"),
        ("CHANNEL", "Canal da fonte", "Instâncias marcadas sem Principal no mesmo Geometry Nodes, "
                                      "no Canal escolhido. Cada clone vai para o alvo com o mesmo ID"),
    ])
    inherit_channel: IntProperty(name="Canal", default=1, min=0, update=_changed,
                                 description="O Canal do node NMG Marcar MoGraph das instâncias alvo")
    node_group: PointerProperty(type=bpy.types.NodeTree, name="Node group", poll=_poll_gn, update=_changed,
                                description="Node group de Geometry Nodes: recebe um ponto por clone e devolve os "
                                            "mesmos pontos alterados")
    affect_color: BoolProperty(name="Cor", default=False, update=_changed,
                               description="Pinta os clones (pelo peso do effector). No material: Attribute, "
                                           "tipo Instancer, nome 'color'")
    color: FloatVectorProperty(name="Cor", size=3, subtype="COLOR", default=(1.0, 0.3, 0.1), min=0.0, max=1.0,
                               update=_changed)
    formula: StringProperty(name="Fórmula", default="sin((u + t) * tau)", update=_changed,
                            description="Valor por clone que multiplica Position/Rotation/Scale. Variáveis: id, "
                                        "count, u (0→1), t (s), f (frame), x y z, rnd")
    image: PointerProperty(type=bpy.types.Image, name="Imagem", update=_image_changed)
    target_axis: EnumProperty(name="Eixo", update=_changed, items=[
        ("Z", "+Z", ""), ("Y", "+Y", ""), ("X", "+X", ""), ("-Z", "−Z", ""), ("-Y", "−Y", ""), ("-X", "−X", "")])
    attract: FloatProperty(name="Atrair", default=0.0, soft_min=-1.0, soft_max=1.0, update=_changed,
                           description="Puxa os clones para o alvo (negativo empurra)")
    delay: FloatProperty(name="Atraso", default=0.7, min=0.0, max=0.99, subtype="FACTOR", update=_changed,
                         description="Quanto o clone fica para trás a cada frame (0 = sem atraso)")
    stiffness: FloatProperty(name="Rigidez", default=0.2, min=0.001, soft_max=1.0, update=_changed,
                             description="Força da mola puxando para o alvo")
    damping: FloatProperty(name="Amortecimento", default=0.15, min=0.0, max=1.0, subtype="FACTOR",
                           update=_changed, description="Freio da mola (alto = sem balanço)")
    affect_pos: BoolProperty(name="Posição", default=True, update=_changed)
    affect_rot: BoolProperty(name="Rotação", default=True, update=_changed)
    affect_scale: BoolProperty(name="Escala", default=True, update=_changed)
    # Push Apart
    distance: FloatProperty(name="Distance", default=0.0, min=0.0, soft_max=1.0, step=1, subtype="DISTANCE",
                            update=_changed,
                            description="Folga entre os clones. 0 = como estão; aumentar afasta todos (explosão)")
    x_axis: EnumProperty(name="X", items=AXIS_ITEMS, update=_changed)
    y_axis: EnumProperty(name="Y", items=AXIS_ITEMS, update=_changed)
    z_axis: EnumProperty(name="Z", items=AXIS_ITEMS, update=_changed)
    x_influence: FloatProperty(name="X Influence", default=1.0, min=0.0, max=1.0, subtype="FACTOR", update=_changed)
    y_influence: FloatProperty(name="Y Influence", default=1.0, min=0.0, max=1.0, subtype="FACTOR", update=_changed)
    z_influence: FloatProperty(name="Z Influence", default=1.0, min=0.0, max=1.0, subtype="FACTOR", update=_changed)
    collision: EnumProperty(name="Colisão", update=_changed, items=[
        ("HULL", "Forma (hull)", "Usa a forma real de cada clone (convex hull): preciso"),
        ("SPHERE", "Esfera", "Cada clone vira uma esfera: mais rápido para milhares de objetos soltos")])
    iterations: IntProperty(name="Max Iterations", default=300, min=1, soft_max=2000, update=_changed,
                            description="Teto de iterações (para sozinho ao chegar na Distance)")
    stabilize: FloatProperty(name="Estabilizar", default=0.5, min=0.0, max=1.0, subtype="FACTOR", update=_changed,
                             description="Tira o tremor entre frames (parte da solução anterior + amortecimento)")
    constraint: EnumProperty(name="Restrição", update=_changed, items=[
        ("NONE", "Livre", "Empurra em qualquer direção (3D)"),
        ("PATH", "Linha dos clones", "Só desliza ao longo da linha que passa pelos clones, na ordem"),
        ("OBJECT", "Objeto", "Fica sobre uma curva ou superfície escolhida")])
    constraint_object: PointerProperty(type=bpy.types.Object, name="Objeto", update=_changed)
    show_advanced: BoolProperty(name="Avançado", default=False)
    falloffs: CollectionProperty(type=NMG_Falloff)
    falloff_index: IntProperty()


class NMG_PushApartSettings(PropertyGroup):
    enabled: BoolProperty(name="Push Apart", default=True, update=_changed,
                          description="Liga/desliga o Push Apart")
    distance: FloatProperty(name="Distance", default=0.0, min=0.0, soft_max=1.0, step=1,
                            subtype="DISTANCE", update=_changed,
                            description="Folga entre os clones. 0 = como estão; aumentar afasta todos "
                                        "(funciona como explosão)")
    x_axis: EnumProperty(name="X", items=AXIS_ITEMS, update=_changed,
                         description="Para onde os clones podem andar em X")
    y_axis: EnumProperty(name="Y", items=AXIS_ITEMS, update=_changed,
                         description="Para onde os clones podem andar em Y")
    z_axis: EnumProperty(name="Z", items=AXIS_ITEMS, update=_changed,
                         description="Para onde os clones podem andar em Z")
    x_influence: FloatProperty(name="X Influence", default=1.0, min=0.0, max=1.0, subtype="FACTOR",
                               update=_changed, description="Peso do movimento em X")
    y_influence: FloatProperty(name="Y Influence", default=1.0, min=0.0, max=1.0, subtype="FACTOR",
                               update=_changed, description="Peso do movimento em Y")
    z_influence: FloatProperty(name="Z Influence", default=1.0, min=0.0, max=1.0, subtype="FACTOR",
                               update=_changed, description="Peso do movimento em Z")
    random_rotation: FloatProperty(name="Random Rotation", default=0.0, min=0.0, soft_max=3.1416,
                                   subtype="ANGLE", update=_changed,
                                   description="Rotação aleatória por clone (o Push Apart desencaixa)")
    random_seed: IntProperty(name="Seed", default=0, update=_changed,
                             description="Semente da rotação aleatória")
    show_advanced: BoolProperty(name="Avançado", default=False)
    mode: EnumProperty(name="Colisão", update=_changed, items=[
        ("HULL", "Forma (hull)", "Usa a forma real de cada clone (convex hull): preciso"),
        ("SPHERE", "Esfera", "Cada clone vira uma esfera: mais rápido para milhares de objetos soltos"),
    ])
    iterations: IntProperty(name="Max Iterations", default=300, min=1, soft_max=2000, update=_changed,
                            description="Teto de iterações (o Push Apart para sozinho ao chegar na Distance)")
    stabilize: FloatProperty(name="Estabilizar", default=0.5, min=0.0, max=1.0, subtype="FACTOR",
                             update=_changed,
                             description="Tira o tremor entre frames: cada frame parte da solução do "
                                         "anterior e a mudança é amortecida. 0 = cada frame do zero")
    constraint: EnumProperty(name="Restrição", update=_changed, items=[
        ("NONE", "Livre", "Empurra em qualquer direção (3D)"),
        ("PATH", "Linha dos clones", "Só desliza ao longo da linha que passa pelos clones, na ordem "
                                     "(ex.: instâncias numa curva do GN)"),
        ("OBJECT", "Objeto", "Fica sobre uma curva ou superfície escolhida"),
    ])
    constraint_object: PointerProperty(type=bpy.types.Object, name="Objeto", update=_changed,
                                       description="Curva ou malha onde os clones devem ficar")
    falloffs: CollectionProperty(type=NMG_Falloff)
    falloff_index: IntProperty()
    # legado (0.1–0.3): mantidos para arquivos antigos abrirem sem erro
    strength: FloatProperty(name="Strength", default=1.0, options={"HIDDEN"})


class NMG_DynamicsSettings(PropertyGroup):
    enabled: BoolProperty(name="Dinâmica", default=False, update=_changed,
                          description="Pedaços caem com gravidade, quicam no chão e colidem entre si")
    gravity: FloatProperty(name="Gravidade", default=9.81, soft_min=0.0, soft_max=30.0, update=_changed,
                           description="Aceleração para −Z do mundo (m/s²)")
    floor: BoolProperty(name="Chão", default=True, update=_changed)
    floor_height: FloatProperty(name="Altura do chão", default=0.0, subtype="DISTANCE", update=_changed,
                                description="Z do chão no mundo (se não houver objeto de chão)")
    floor_object: PointerProperty(type=bpy.types.Object, name="Objeto chão", update=_changed,
                                  description="Plano de chão: usa a posição e o eixo Z local do objeto")
    bounce: FloatProperty(name="Quique", default=0.3, min=0.0, max=1.0, subtype="FACTOR", update=_changed)
    friction: FloatProperty(name="Atrito", default=0.4, min=0.0, max=1.0, subtype="FACTOR", update=_changed)
    drag: FloatProperty(name="Arrasto", default=0.1, min=0.0, soft_max=2.0, update=_changed,
                        description="Resistência do ar")
    inherit: FloatProperty(name="Herdar velocidade", default=1.0, min=0.0, soft_max=2.0, update=_changed,
                           description="Velocidade inicial vinda do movimento dos effectors/Push Apart")
    explode_speed: FloatProperty(name="Explosão", default=0.0, soft_min=0.0, soft_max=10.0, update=_changed,
                                 description="Velocidade inicial para fora do centro (m/s)")
    random_speed: FloatProperty(name="Velocidade aleatória", default=0.0, min=0.0, soft_max=10.0,
                                update=_changed)
    spin: FloatProperty(name="Giro", default=0.0, min=0.0, soft_max=20.0, update=_changed,
                        description="Giro aleatório inicial (rad/s)")
    seed: IntProperty(name="Seed", default=0, update=_changed)
    collide: BoolProperty(name="Colisão entre pedaços", default=True, update=_changed)
    collide_iterations: IntProperty(name="Iterações de colisão", default=6, min=1, soft_max=30, update=_changed)
    substeps: IntProperty(name="Substeps", default=2, min=1, soft_max=10, update=_changed,
                          description="Passos por frame (mais = mais estável, mais lento)")
    sleep_speed: FloatProperty(name="Dormir abaixo de", default=0.05, min=0.0, soft_max=1.0, update=_changed,
                               description="Velocidade abaixo da qual o pedaço para e congela")
    falloffs: CollectionProperty(type=NMG_Falloff)
    falloff_index: IntProperty()


def _fracture_changed(self, context):
    from . import runtime
    ob = self.id_data
    if isinstance(ob, bpy.types.Object):
        runtime.mark_fracture_dirty(ob)


def _fracture_props(update):
    return {
        "engine": EnumProperty(name="Motor", update=update, items=[
            ("NATIVE", "Nakan", "Fratura própria: rápida, sem boolean, ao vivo"),
            ("NODES", "Node group", "Usa o node group Nakan Voronoi Fracture (modificador no original)")]),
        "distribution": EnumProperty(name="Distribution", update=update, items=[
            ("RANDOM", "Random", "Sementes aleatórias no volume"),
            ("GRID", "Grid", "Sementes em grade (use Jitter para variar)")]),
        "stretch": FloatVectorProperty(name="Stretch", size=3, default=(1.0, 1.0, 1.0), min=0.01,
                                       soft_max=5.0, update=update,
                                       description="Estica as células por eixo (pedaços alongados)"),
        "voxel_size": FloatProperty(name="Remesh Voxel", default=0.05, min=0.0005, soft_max=0.2,
                                    subtype="DISTANCE", update=update,
                                    description="Tamanho do voxel do Watertight"),
        "seeds_object": PointerProperty(type=bpy.types.Object, name="Sementes de", update=update,
                                        description="Fratura guiada: usa os vértices deste objeto como "
                                                    "sementes (ex.: pontos de impacto)"),
        "cell_size": FloatProperty(name="Cell Size", default=0.4, min=0.001, soft_min=0.05, soft_max=2.0,
                                   subtype="DISTANCE", update=update, description="Tamanho médio dos pedaços"),
        "seed": IntProperty(name="Seed", default=0, update=update, description="Semente da distribuição dos pedaços"),
        "jitter": FloatProperty(name="Jitter", default=0.0, min=0.0, max=1.0, subtype="FACTOR", update=update,
                                description="Irregularidade da distribuição"),
        "gap": FloatProperty(name="Gap", default=0.0, min=0.0, soft_max=0.1, subtype="DISTANCE", update=update,
                             description="Espaço entre os pedaços"),
        "max_pieces": IntProperty(name="Max Pieces", default=150, min=1, soft_max=2000, update=update,
                                  description="Limite de pedaços (proteção contra cálculos longos)"),
        "solver": EnumProperty(name="Solver", update=update, items=[
            ("EXACT", "Exact", "Preciso; lento em malhas densas ou abertas"),
            ("MANIFOLD", "Manifold", "Rápido; pede malha fechada (use Watertight se não for)")]),
        "watertight": BoolProperty(name="Watertight", default=False, update=update,
                                   description="Remesh por voxel antes de fraturar (malhas abertas/sujas)"),
        "inner_material": IntProperty(name="Inner Material", default=1, min=0, update=update,
                                      description="Slot de material das faces de corte (0 = primeiro)"),
        # detalhes da fratura
        "detail": FloatProperty(name="Ruído no corte", default=0.0, soft_min=-0.2, soft_max=0.2,
                                subtype="DISTANCE", update=update,
                                description="Ondula as faces internas (0 = cortes retos). O calombo de um pedaço "
                                            "encaixa na cavidade do vizinho"),
        "detail_scale": FloatProperty(name="Escala do ruído", default=0.2, min=0.001, soft_max=2.0,
                                      subtype="DISTANCE", update=update,
                                      description="Tamanho das ondulações do corte"),
        "detail_res": IntProperty(name="Resolução", default=2, min=0, max=6, update=update,
                                  description="Subdivisão das faces internas (cada nível ×4 polígonos no corte)"),
        "clusters": IntProperty(name="Agrupar células", default=1, min=1, soft_max=20, update=update,
                                description="Junta células vizinhas em pedaços maiores e irregulares "
                                            "(média de células por pedaço; 1 = desligado)"),
        "density_object": PointerProperty(type=bpy.types.Object, name="Concentrar em", update=update,
                                          description="Pedaços menores perto deste objeto (ponto de impacto). "
                                                      "Cell Size vale no centro"),
        "density_radius": FloatProperty(name="Raio", default=1.0, min=0.001, soft_max=10.0, subtype="DISTANCE",
                                        update=update, description="Até onde vai a concentração"),
        "density_min": FloatProperty(name="Densidade longe", default=0.1, min=0.001, max=1.0, subtype="FACTOR",
                                     update=update,
                                     description="Quantidade de pedaços longe do centro, relativa ao centro"),
    }


NMG_FractureSettings = type("NMG_FractureSettings", (PropertyGroup,),
                            {"__annotations__": _fracture_props(_fracture_changed)})


TEXT_SPLIT = [
    ("CHAR", "Letra", "Uma parte por letra (pingos e acentos junto)"),
    ("WORD", "Palavra", "Uma parte por palavra"),
    ("LINE", "Linha", "Uma parte por linha"),
    ("ISLAND", "Ilha", "Cada pedaço solto vira uma parte (bom para logos)"),
    ("WHOLE", "Inteiro", "Tudo como uma parte só"),
]


class NMG_TextSettings(PropertyGroup):
    split: EnumProperty(name="Separar por", items=TEXT_SPLIT, update=_fracture_changed)
    fracture_parts: BoolProperty(name="Fraturar cada parte", default=False, update=_fracture_changed,
                                 description="Quebra cada letra/palavra em pedaços Voronoi (usa Cell Size e "
                                             "Max Pieces da fratura, por parte)")
    preset_duration: IntProperty(name="Duração", default=40, min=2, soft_max=300,
                                 description="Frames da transição")
    preset_start: IntProperty(name="Início", default=1, description="Frame em que a transição começa")


class NMG_ObjectSettings(PropertyGroup):
    is_output: BoolProperty(default=False, options={"HIDDEN"})
    source_type: EnumProperty(name="Fonte", items=[
        ("OBJECT", "Objeto", "Pedaços de um objeto (instâncias do GN/Fracture, ilhas soltas ou piece_id)"),
        ("COLLECTION", "Collection", "Objetos de uma collection (mantém materiais, texturas e modificadores)"),
        ("POINTS", "Pontos", "Clona objetos nos pontos de outro objeto (pontos do GN, vértices, curvas)"),
        ("TEXT", "Texto / Logo", "Texto ou logo separado em letras, palavras, linhas ou ilhas"),
    ])
    text: PointerProperty(type=NMG_TextSettings)
    clone_mode: EnumProperty(name="Clonar", items=CLONE_MODE_ITEMS, update=_source_changed)
    clone_object: PointerProperty(type=bpy.types.Object, name="Objeto", update=_source_changed,
                                  description="Objeto clonado em cada ponto")
    clone_collection: PointerProperty(type=bpy.types.Collection, name="Collection", update=_source_changed,
                                      description="Objetos clonados (um por ponto, conforme a variação)")
    variant: EnumProperty(name="Variação", items=VARIANT_ITEMS, update=_source_changed)
    variant_seed: IntProperty(name="Seed", default=0, update=_source_changed,
                              description="Semente da variação aleatória")
    align_normal: BoolProperty(name="Alinhar à normal", default=False, update=_source_changed,
                               description="Gira o Z de cada clone para a normal (vértices de malha). "
                                           "Ignorado se os pontos têm o atributo 'rotation'")
    output_points: BoolProperty(name="Saída só pontos", default=False, update=_output_changed,
                                description="Em vez de instâncias, o objeto MoGraph sai como pontos com os "
                                            "atributos rotation, scale e piece_index, para outro GN instanciar")
    source_object: PointerProperty(type=bpy.types.Object, name="Objeto original")
    source_collection: PointerProperty(type=bpy.types.Collection, name="Collection original")
    pieces_collection: PointerProperty(type=bpy.types.Collection, name="Pedaços")
    live_mesh: PointerProperty(type=bpy.types.Mesh)
    bake_mesh: PointerProperty(type=bpy.types.Mesh)

    explosion: PointerProperty(type=NMG_ExplosionSettings)
    effectors: CollectionProperty(type=NMG_Effector)
    effector_index: IntProperty()
    show_weights: BoolProperty(name="Mostrar peso", default=True,
                               description="Colore os clones pelo peso do falloff selecionado (no Live Edit)")
    push_apart: PointerProperty(type=NMG_PushApartSettings)
    dynamics: PointerProperty(type=NMG_DynamicsSettings)
    fracture: PointerProperty(type=NMG_FractureSettings)

    bake_start: IntProperty(name="Início", default=1, description="Primeiro frame do bake")
    bake_end: IntProperty(name="Fim", default=250, description="Último frame do bake")
    bake_force_per_frame: BoolProperty(
        name="Forçar por frame", default=False,
        description="Avalia todos os frames mesmo sem animação detectada "
                    "(use se algo é animado por driver/constraint)")
    is_baked: BoolProperty(default=False, options={"HIDDEN"})
    baked_start: IntProperty(default=1, options={"HIDDEN"})
    baked_count: IntProperty(default=0, options={"HIDDEN"})


class NMG_SceneSettings(PropertyGroup):
    """Opções do botão Gerar (antes de existir um objeto de saída)."""
    source_type: EnumProperty(name="Fonte", items=[
        ("OBJECT", "Objeto ativo", "Usa os pedaços/instâncias do objeto ativo"),
        ("COLLECTION", "Collection", "Usa os objetos de uma collection"),
        ("POINTS", "Pontos", "Clona objetos nos pontos do objeto ativo (Cloner)"),
        ("FRACTURE", "Fratura", "Quebra o objeto ativo em pedaços Voronoi"),
        ("TEXT", "Texto / Logo", "Separa o texto (ou logo) ativo em letras, palavras, linhas ou ilhas"),
    ])
    text_split: EnumProperty(name="Separar por", items=TEXT_SPLIT)
    text_fracture: BoolProperty(name="Fraturar cada parte", default=False)
    clone_mode: EnumProperty(name="Clonar", items=CLONE_MODE_ITEMS)
    clone_object: PointerProperty(type=bpy.types.Object, name="Objeto")
    clone_collection: PointerProperty(type=bpy.types.Collection, name="Collection")
    variant: EnumProperty(name="Variação", items=VARIANT_ITEMS)
    variant_seed: IntProperty(name="Seed", default=0)
    align_normal: BoolProperty(name="Alinhar à normal", default=False)
    source_collection: PointerProperty(type=bpy.types.Collection, name="Collection")
    show_settings: BoolProperty(default=True)



NMG_SceneSettings.__annotations__.update(_fracture_props(None))


classes = (NMG_ExplosionSettings, NMG_Falloff, NMG_Effector, NMG_PushApartSettings, NMG_DynamicsSettings, NMG_FractureSettings, NMG_TextSettings, NMG_ObjectSettings,
           NMG_SceneSettings)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Object.nakan_mograph = PointerProperty(type=NMG_ObjectSettings)
    bpy.types.Scene.nakan_mograph = PointerProperty(type=NMG_SceneSettings)


def unregister():
    del bpy.types.Scene.nakan_mograph
    del bpy.types.Object.nakan_mograph
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
