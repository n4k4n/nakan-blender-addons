"""Propriedades salvas no .blend (toda a pilha fica no objeto de saída)."""
import bpy
from bpy.props import (IntVectorProperty, BoolProperty, CollectionProperty, EnumProperty, FloatProperty, FloatVectorProperty,
                       IntProperty, PointerProperty, StringProperty)
from bpy.types import PropertyGroup


def _changed(self, context):
    # import tardio para evitar ciclo
    from . import runtime
    ob = self.id_data
    if isinstance(ob, bpy.types.Object):
        runtime.mark_dirty(ob)


def _live_changed(self, context):
    from . import runtime
    ob = self.id_data
    if isinstance(ob, bpy.types.Object):
        r = runtime.rt(ob)
        r.dirty = True
        runtime.schedule()


def _source_changed(self, context):
    from . import runtime
    ob = self.id_data
    if isinstance(ob, bpy.types.Object):
        r = runtime.peek(ob)
        if r is not None:
            r.source_dirty = True
        runtime.mark_dirty(ob)


def _contour_changed(self, context):
    if self.contour == "CURVE":
        from . import curves_store
        try:
            curves_store.node_for(self)
        except Exception:
            pass
    _changed(self, context)


def trail_length(s, scene):
    """Quantos frames de rastro: Trail Frames, ou o caminho inteiro (Whole Path: do começo da cena)."""
    if s.trail_full:
        return max(int(scene.frame_end - scene.frame_start + 1), 1) if scene is not None else 100000
    return int(s.trail_frames)


def _trail_changed(self, context):
    from . import output, runtime
    ob = self.id_data
    if isinstance(ob, bpy.types.Object) and ob.nakan_mograph.is_output:
        output.set_inputs(ob, trail_frames=trail_length(ob.nakan_mograph, context.scene))
        runtime.mark_dirty(ob, user_edit=False)


DISPLAY_MODES = [
    ("FULL", "Full", "The clones as they are (in Vertices (Deform), the deformed mesh)", "SHADING_SOLID", 0),
    ("BOX", "Box", "A box the size of each clone, lighter for heavy pieces (in Vertices (Deform), the box "
     "of the whole mesh). Viewport only", "MESH_CUBE", 1),
    ("POINTS", "Points", "Only one dot per clone, the lightest (in Vertices (Deform), only the vertices). "
     "Viewport only", "POINTCLOUD_DATA", 2),
]


def _display_changed(self, context):
    from . import output
    ob = self.id_data
    if isinstance(ob, bpy.types.Object) and ob.nakan_mograph.is_output:
        s = ob.nakan_mograph
        output.ensure_tree(ob)
        output.set_inputs(ob, display=DISPLAY_INDEX[s.display_mode], display_percent=float(s.display_percent))
        from . import runtime
        r = runtime.peek(ob)
        if r is not None and not s.is_baked:
            runtime.mark_dirty(ob, user_edit=False)    # Box/Points precisam da caixa de cada pedaço


DISPLAY_INDEX = {k: i for k, _n, _d, _ic, i in DISPLAY_MODES}


def _output_changed(self, context):
    from . import output
    ob = self.id_data
    if isinstance(ob, bpy.types.Object) and ob.nakan_mograph.is_output:
        output.set_inputs(ob, output_points=bool(ob.nakan_mograph.output_points))


CLONE_MODE_ITEMS = [
    ("OBJECT", "Object", "Clones one object on every point"),
    ("COLLECTION", "Collection", "Clones the objects of a collection (variations)"),
]
VARIANT_ITEMS = [
    ("RANDOM", "Random", "Random variation per point (with Seed)"),
    ("SEQUENCE", "Sequence", "Variations in order: 0, 1, 2, 0, 1, 2…"),
    ("ATTRIBUTE", "Attribute", "Uses the integer attribute 'instance_index' (or 'piece_index') of the points"),
    ("SORT", "Sort", "In bands along an axis: the first object of the collection at one end, the last at the "
     "other (a gradient of objects)"),
]

AXIS_ITEMS = [
    ("BOTH", "Both", "Both sides move away"),
    ("POSITIVE", "Positive", "Only the positive side (Radial) / everything towards + (Linear)"),
    ("NEGATIVE", "Negative", "Only the negative side (Radial) / everything towards − (Linear)"),
    ("OFF", "Off", "This axis doesn't move"),
]


class NMG_ExplosionSettings(PropertyGroup):
    enabled: BoolProperty(name="Explosion", default=True, update=_changed,
                          description="Turns the Explosion effector on or off")
    strength: FloatProperty(name="Strength", default=1.0, min=0.0, soft_max=1.0, update=_changed,
                            description="Effector weight (multiplies offset and rotation)")
    mode: EnumProperty(description="Radial: away from the center. Linear: each axis pushes in a fixed direction", name="Mode", update=_changed, items=[
        ("RADIAL", "Radial", "Moves away from the center, proportional to the distance"),
        ("LINEAR", "Linear", "Each axis becomes a fixed direction"),
    ])
    explode: FloatProperty(name="Explode", default=0.0, step=1, update=_changed, subtype="DISTANCE",
                           description="How far the clones move apart")
    x_axis: EnumProperty(description="Direction the X axis pushes", name="X Axis", items=AXIS_ITEMS, update=_changed)
    y_axis: EnumProperty(description="Direction the Y axis pushes", name="Y Axis", items=AXIS_ITEMS, update=_changed)
    z_axis: EnumProperty(description="Direction the Z axis pushes", name="Z Axis", items=AXIS_ITEMS, update=_changed)
    x_influence: FloatProperty(name="X Influence", default=1.0, min=0.0, max=1.0, update=_changed,
                               subtype="FACTOR", description="X axis weight")
    y_influence: FloatProperty(name="Y Influence", default=1.0, min=0.0, max=1.0, update=_changed,
                               subtype="FACTOR", description="Y axis weight")
    z_influence: FloatProperty(name="Z Influence", default=1.0, min=0.0, max=1.0, update=_changed,
                               subtype="FACTOR", description="Z axis weight")
    center_offset: FloatVectorProperty(name="Center Offset", size=3, subtype="TRANSLATION",
                                       update=_changed,
                                       description="Offsets the explosion center (from the center of the bounding box)")
    randomness: FloatProperty(name="Randomness", default=0.0, min=0.0, max=1.0, update=_changed,
                              subtype="FACTOR",
                              description="Random variation of the distance per clone")
    random_seed: IntProperty(name="Random Seed", default=0, update=_changed,
                             description="Seed of the random values")
    random_rotation: FloatProperty(name="Random Rotation", default=0.0, min=0.0, subtype="ANGLE", update=_changed,
                                   description="Maximum random rotation per axis")


FALLOFF_SHAPES = [
    ("INFINITE", "Infinite", "Acts on every clone the same way", "WORLD", 0),
    ("SPHERE", "Sphere", "Inside the Empty's sphere", "SPHERE", 1),
    ("BOX", "Box", "Inside the Empty's cube", "CUBE", 2),
    ("CYLINDER", "Cylinder", "Inside the cylinder (the Empty's Z axis)", "MESH_CYLINDER", 3),
    ("CONE", "Cone", "Inside the cone (opens towards the Empty's +Z)", "CONE", 4),
    ("LINEAR", "Linear", "Plane: everything on the Empty's −Z side (move the Empty to sweep)", "EMPTY_SINGLE_ARROW", 5),
    ("NOISE", "Noise", "Organic patches of weight that vary smoothly in space (W changes the pattern)", "MOD_NOISE", 6),
    ("RANDOM", "Random", "Fixed random value per clone", "RNDCURVE", 7),
    ("FORMULA", "Formula", "Expression per clone: id, count, u, t, f, x, y, z, rnd, w (layers above)", "SCRIPT", 8),
    ("TEXTURE", "Texture", "Brightness of an image projected on the Empty's XY plane", "TEXTURE", 9),
    ("FREEZE", "Freeze", "Memory: whatever the layers above reached stays (grow and stay)", "FREEZE", 10),
    ("DECAY", "Decay", "Memory: whatever was reached stays and fades out (trail)", "MOD_TIME", 11),
    ("GEOMETRY", "Geometry", "Distance to the surface or volume of an object (a mesh, including one made in Geometry Nodes)",
     "MESH_MONKEY", 13),
    ("CASCADE", "ID Cascade", "One clone after another, in ID order: drag Offset to run the wave through them",
     "SORTTIME", 14),
    ("ATTRIBUTE", "GN Attribute", "Weight per clone from a Geometry Nodes attribute (any name)",
     "NODETREE", 12),
    ("RADIAL", "Radial", "Clock wipe around the Empty's Z axis: weight 1 from its X axis up to Angle (animate Angle "
                         "0→360°)", "FORCE_VORTEX", 15),
    ("VERTEX_MAP", "Vertex Map", "Weight from a vertex group of a mesh (nearest vertex)", "GROUP_VERTEX", 16),
    ("CURVE", "Curve", "Near a curve (falls to 0 at Distance), or the position along it (0 at the start, 1 at the end)",
     "CURVE_DATA", 17),
    ("TORUS", "Torus", "Inside a ring around the Empty's Z axis (Ring = thickness of the tube)", "MESH_TORUS", 18),
    ("CAPSULE", "Capsule", "Inside a cylinder with round ends along the Empty's Z axis (Length = the straight part)",
     "MESH_CAPSULE", 19),
    ("PAINT", "Paint", "Paint the weight on the clones with a brush in the viewport (stored per clone ID)",
     "BRUSH_DATA", 20),
]


def _image_changed(self, context):
    """Empty de imagem mostra a textura escolhida no viewport."""
    em = getattr(self, "empty", None) or getattr(self, "target", None)
    img = getattr(self, "image", None)
    if em is not None and em.type == "EMPTY" and em.empty_display_type == "IMAGE":
        em.data = img
    _changed(self, context)


class NMG_Falloff(PropertyGroup):
    enabled: BoolProperty(description="Turns this falloff layer on or off", name="Enabled", default=True, update=_changed)
    shape: EnumProperty(description="Where the effector acts: a shape around an Empty, noise, an image, a curve…", name="Shape", items=FALLOFF_SHAPES, update=_changed)
    empty: PointerProperty(type=bpy.types.Object, name="Empty", update=_changed,
                           description="Empty that places and scales the falloff (move and animate it in the viewport)")
    softness: FloatProperty(name="Softness", default=0.25, min=0.0, max=1.0, subtype="FACTOR", update=_changed,
                            description="Width of the soft edge (Linear: in the Empty's units)")
    invert: BoolProperty(description="Swaps inside and outside: acts where it used to do nothing", name="Invert", default=False, update=_changed)
    blend: EnumProperty(description="How this layer combines with the layers above it", name="Blend", update=_changed, items=[
        ("MAX", "Max", "Highest weight between this and the previous ones"),
        ("ADD", "Add", "Adds"),
        ("SUBTRACT", "Subtract", "Subtracts from the previous ones"),
        ("MULTIPLY", "Multiply", "Multiplies (intersection)"),
        ("MIN", "Min", "Lowest weight"),
    ])
    weight: FloatProperty(description="How much this layer counts (0 = off, 1 = full)", name="Weight", default=1.0, min=0.0, subtype="FACTOR", update=_changed)
    noise_scale: FloatProperty(description="Size of the noise blobs (bigger = larger, smoother areas)", name="Scale", default=1.0, min=0.001, update=_changed)
    noise_w: FloatProperty(name="W", default=0.0, update=_changed,
                           description="Fourth dimension of the noise: changes its pattern in place (no sliding). "
                                       "Drag it, or keyframe it to animate")
    noise_speed: FloatProperty(name="Speed", default=0.0, update=_changed,
                               description="Noise animation per frame (0 = still)")
    noise_seed: IntProperty(description="Another random pattern", name="Seed", default=0, update=_changed)
    # Fields (Fase 11)
    formula: StringProperty(name="Formula", default="sin((u + t) * tau) * 0.5 + 0.5", update=_changed,
                            description="Variables: id, count, u (0→1), t (s), f (frame), x y z, rnd, w (layers above). Functions: sin "
                                        "cos abs clamp frac mod smoothstep mix noise… Result 0–1")
    image: PointerProperty(description="Image whose brightness becomes the weight (white = 1, black = 0)", type=bpy.types.Image, name="Image", update=_image_changed)
    rate: FloatProperty(name="Rate", default=0.05, min=0.0, max=1.0, subtype="FACTOR", update=_changed,
                        description="Decay: how much of the stored weight fades per frame")
    contour: EnumProperty(description="Reshapes the weight from 0 to 1: smooth, eased, in steps, in waves or your own curve", name="Contour", update=_contour_changed, items=[
        ("NONE", "Linear", "No remapping"),
        ("SMOOTH", "Smooth", "Smooths the ends"),
        ("EASE_IN", "Ease In", "Starts slow"),
        ("EASE_OUT", "Ease Out", "Ends slow"),
        ("STEPS", "Steps", "Quantizes into steps"),
        ("WAVE", "Wave", "Repeats in waves (rings)"),
        ("CURVE", "Curve", "Your own curve: draw how the weight goes from 0 to 1"),
    ])
    curve_key: StringProperty(options={"HIDDEN"}, description="Where the drawn curve of this layer is stored")
    steps: IntProperty(description="Number of steps or waves", name="Steps", default=4, min=1, update=_changed)
    out_min: FloatProperty(name="Min", default=0.0, update=_changed,
                           description="Output weight where the layer gives 0")
    out_max: FloatProperty(name="Max", default=1.0, update=_changed,
                           description="Output weight where the layer gives 1")
    show_remap: BoolProperty(description="Reshape the weight: contour and output range", name="Remap", default=False)
    show_expanded: BoolProperty(name="Expanded", default=True, description="Show or hide this falloff's settings")
    geo_mode: EnumProperty(description="Volume: inside the object. Surface: close to its skin, on both sides", name="Mode", update=_changed, items=[
        ("VOLUME", "Volume", "Inside the object = 1; falls to 0 at Distance outside"),
        ("SURFACE", "Surface", "Near the surface = 1, on both sides; falls to 0 at Distance"),
    ])
    distance: FloatProperty(name="Distance", default=0.3, min=0.0001, subtype="DISTANCE",
                            update=_changed, description="Width of the soft edge from the surface")
    cascade_start: FloatProperty(name="Start", default=1.0, step=100, update=_changed,
                                 description="Frame where the first clone starts")
    cascade_spacing: FloatProperty(name="Spacing", default=2.0, step=100,
                                   update=_changed,
                                   description="Frames between the start of one clone and the next. Less than Duration = the moves overlap; "
                                               "equal = one at a time")
    cascade_duration: FloatProperty(name="Duration", default=12.0, min=0.01, step=100,
                                    update=_changed, description="Frames each clone takes to go from 0 to 1")
    cascade_mode: EnumProperty(description="Offset: a slider. Frames: on the timeline (older files)", name="Timing", update=_changed, default="FRAMES", items=[
        ("OFFSET", "Offset", "A slider (0–1) moves the cascade: see it while you drag, keyframe it to animate"),
        ("FRAMES", "Frames", "Start, Spacing and Duration in frames on the timeline"),
    ])
    cascade_offset: FloatProperty(name="Offset", default=0.0, min=0.0, max=1.0, subtype="FACTOR", update=_changed,
                                  description="0 = no clone has started, 1 = all of them are done. Drag to see it, "
                                              "keyframe it to animate")
    cascade_width: FloatProperty(name="Overlap", default=0.2, min=0.0, max=1.0, subtype="FACTOR", update=_changed,
                                 description="0 = one clone at a time, 1 = all of them together")
    cascade_shift: IntProperty(name="ID Offset", default=0, update=_changed,
                               description="Starts the cascade at another clone; the ones before it go last")
    cascade_ease: FloatProperty(name="Ease", default=0.5, min=0.0, max=1.0, subtype="FACTOR", update=_changed,
                                description="Smooth start and arrival of each clone (0 = constant speed)")
    cascade_order: EnumProperty(name="Order", default="ID", update=_changed,
                                description="Which clone goes first", items=[
        ("ID", "ID", "In the order of the clone IDs (0, 1, 2…)", "LINENUMBERS_ON", 0),
        ("FALLOFF", "Falloff", "Point by point by the falloff layers above this one: the clones they reach the "
         "most go first. Those layers only set the order; the result of this layer is the cascade",
         "MOD_VERTEX_WEIGHT", 1),
        ("RANDOM", "Random", "In a random order; Seed picks another order", "RNDCURVE", 2),
    ])
    cascade_reverse: BoolProperty(name="Last to First", default=False, update=_changed,
                                  description="Reverses the cascade order (the highest ID starts)")
    angle: FloatProperty(name="Angle", default=3.14159265, min=0.0, max=6.28318531, subtype="ANGLE", update=_changed,
                         description="Radial: how far the wipe goes around, from the Empty's X axis (animate 0→360°)")
    paint_key: StringProperty(name="Paint Map", default="", options={"HIDDEN"},
                              description="Where the painted weights are stored on the MoGraph object")
    ring: FloatProperty(name="Ring", default=0.25, min=0.001, update=_changed,
                        description="Torus: thickness of the tube (radius, in the Empty's size)")
    length: FloatProperty(name="Length", default=1.0, min=0.0, update=_changed,
                          description="Capsule: half the length of the straight part (in the Empty's size)")
    vertex_group: StringProperty(name="Vertex Group", default="", update=_changed,
                                 description="Vertex group of the mesh whose weight the clones take (nearest vertex)")
    curve_mode: EnumProperty(description="Distance: near the curve. Along: how far along the curve (0 at the start, 1 at the end)", name="Mode", update=_changed, items=[
        ("DISTANCE", "Distance", "Near the curve = 1, falls to 0 at Distance"),
        ("ALONG", "Along", "The position of the nearest point along the curve: 0 at the start, 1 at the end "
                           "(use Remap > Steps or a formula to grow it)"),
    ])
    attr_name: StringProperty(name="Attribute", default="nmg_weight", update=_changed,
                              description="Name of the Geometry Nodes attribute (float 0–1; a color uses its brightness, a vector its "
                                          "length). nmg_weight = the Weight input of the Mark node")


def _uniform_changed(self, context):
    """Ao destravar, Y e Z começam iguais a X (o valor que estava valendo)."""
    if not self.uniform_scale:
        x = self.scale[0]
        if tuple(self.scale) != (x, x, x):
            self.scale = (x, x, x)
    _changed(self, context)


EFFECTOR_KINDS = [
    ("PLAIN", "Plain", "Moves, rotates and scales the clones by fixed values. The basic effector: use it with a falloff", "OBJECT_ORIGIN", 0),
    ("RANDOM", "Random", "A different random move, rotation, scale or color for each clone", "RNDCURVE", 1),
    ("NOISE", "Noise", "Organic wobble: neighbouring clones move alike. Floating, waving, trembling", "MOD_NOISE", 2),
    ("STEP", "Step", "Grows from the first clone to the last: each one gets a bit more (stairs, fans, gradients)", "IPO_LINEAR", 3),
    ("TARGET", "Target", "Turns the clones to look at an object and/or pulls them towards it", "TRACKER", 4),
    ("DELAY", "Delay", "The clones follow the effectors above with a lag: smooth, delayed motion", "TIME", 5),
    ("SPRING", "Spring", "The clones follow the effectors above like a spring: overshoot and wobble", "FORCE_HARMONIC", 6),
    ("PUSH_APART", "Push Apart", "Pushes overlapping clones apart by their real shape; Distance opens gaps between them", "FORCE_FORCE", 7),
    ("SHADER", "Shader", "An image projected on the clones: bright areas get the full move, dark areas none", "TEXTURE", 8),
    ("FORMULA", "Formula", "Write a math expression per clone (id, count, x, y, z…) to drive the move", "SCRIPT", 9),
    ("TIME", "Time", "Keeps adding the move every second: endless spin or drift without keyframes", "TIME", 10),
    ("INHERIT", "Inheritance", "Sends the clones to another shape: another MoGraph, the vertices of a mesh, or a curve (morph)", "LINKED", 11),
    ("GN", "Geometry Nodes", "Your own Geometry Nodes group moves the clones, inside the effector stack",
     "GEOMETRY_NODES", 12),
    ("SPLINE", "Spline", "Puts the clones on a curve; animate Offset to make them travel along it", "CURVE_BEZCURVE", 13),
    ("SOUND", "Sound", "Music drives the clones: by volume, or one frequency band per clone (equalizer)",
     "SOUND", 14),
    ("VOLUME", "Volume", "Moves only the clones inside a mesh", "MESH_ICOSPHERE", 15),
    ("GROUP", "Group", "One Strength and falloff that controls the next few effectors together", "GROUP", 16),
    ("REEFFECTOR", "ReEffector", "Undoes the effectors above where its falloff is: a mask for the stack", "MOD_MASK", 17),
]


def _poll_gn(self, tree):
    return tree.bl_idname == "GeometryNodeTree"


class NMG_Effector(PropertyGroup):
    name: StringProperty(description="Name of the effector (also names its weight attribute in Geometry Nodes: w_<name>)", name="Name", default="Effector")
    kind: EnumProperty(description="What this effector does", name="Type", items=EFFECTOR_KINDS, update=_changed)
    enabled: BoolProperty(description="Turns this effector on or off", name="Enabled", default=True, update=_changed)
    falloff_follow: BoolProperty(name="Follow Clones", default=False, update=_changed,
                                 description="On: the falloff measures each clone where it is now, after the "
                                             "effectors above (like Cinema 4D). Off: where it started, before any "
                                             "effector. Object and Curve fields always use where it started")
    strength: FloatProperty(description="How much of the effector is applied (0 = off, 1 = full). Animate it for a transition", name="Strength", default=1.0, soft_min=0.0, soft_max=1.0, update=_changed)
    position: FloatVectorProperty(description="How far the clones move on each axis", name="Position", size=3, subtype="TRANSLATION", update=_changed)
    rotation: FloatVectorProperty(description="How much the clones rotate on each axis", name="Rotation", size=3, subtype="EULER", update=_changed)
    scale: FloatVectorProperty(name="Scale", size=3, default=(1.0, 1.0, 1.0), update=_changed,
                               description="Scale multiplier (1 = no change)")
    uniform_scale: BoolProperty(name="Uniform Scale", default=True, update=_uniform_changed,
                                description="Locked: one value for X, Y and Z. Unlock to set each axis")
    seed: IntProperty(description="Another random pattern", name="Seed", default=0, update=_changed)
    noise_scale: FloatProperty(description="Size of the noise blobs (bigger = neighbours move together)", name="Noise Scale", default=1.0, min=0.001, update=_changed)
    noise_speed: FloatProperty(name="Speed", default=0.5, update=_changed,
                               description="Moves the noise through space (it slides)")
    noise_w: FloatProperty(name="W", default=0.0, update=_changed,
                           description="Fourth dimension of the noise: changes its pattern in place (no sliding). "
                                       "Drag it, or keyframe it to animate")
    target: PointerProperty(description="The object this effector uses", type=bpy.types.Object, name="Target", update=_changed)
    inherit_mode: EnumProperty(description="Where the clones take their new place from", name="Inherit From", update=_changed, items=[
        ("OBJECT", "Object", "Another MoGraph object (clone i ↔ clone i), the vertices of a mesh, or a curve (the clones "
                             "spread evenly along it, in order)"),
        ("CHANNEL", "Source Channel", "Instances marked without Main in the same Geometry Nodes tree, on the chosen Channel. Each clone"
                                      " goes to the target with the same ID"),
    ])
    inherit_match: EnumProperty(name="Match", default="INDEX", update=_changed,
                                description="Which place of the target each clone takes", items=[
        ("INDEX", "Index", "Clone 1 to place 1, clone 2 to place 2… (clones may cross the whole shape on the way)",
         "LINENUMBERS_ON", 0),
        ("NEAREST", "Nearest", "Each clone goes to the place in the same relative spot of the target (top to top, "
                               "left to left), one clone per place when it can: a smooth morph, even with different "
                               "counts", "SNAP_ON", 1),
    ])
    inherit_channel: IntProperty(name="Channel", default=1, min=0, update=_changed,
                                 description="The Channel of the MoGraph Mark node on the target instances")
    node_group: PointerProperty(type=bpy.types.NodeTree, name="Node group", poll=_poll_gn, update=_changed,
                                description="Geometry Nodes node group: gets one point per clone and returns the same points, changed")
    affect_color: BoolProperty(name="Color", default=False, update=_changed,
                               description="Colors the clones (by the effector weight). To see it in the render, click the "
                                           "material button next to it (or in the material: Attribute node, type Instancer, "
                                           "name 'color'; its Alpha says how much the color acts)")
    color: FloatVectorProperty(description="Color given to the clones where the effector acts", name="Color", size=3, subtype="COLOR", default=(1.0, 0.3, 0.1), min=0.0, max=1.0,
                               update=_changed)
    affect_material: BoolProperty(name="Material", default=False, update=_changed,
                                  description="Clones where the effector acts take another material")
    material: PointerProperty(type=bpy.types.Material, name="Material", update=_changed,
                              description="Material the clones take where the effector acts")
    material_blend: BoolProperty(name="Smooth", default=True, update=_changed,
                                 description="Smooth transition: the two materials mix by the effector weight, like a "
                                             "Mix Shader (off: each clone switches when the weight passes half)")
    formula: StringProperty(name="Formula", default="sin((u + t) * tau)", update=_changed,
                            description="Value per clone that multiplies Position/Rotation/Scale. Variables: id, count, u (0→1), t (s), f"
                                        " (frame), x y z, rnd")
    image: PointerProperty(description="Image whose brightness drives the effector (white = full)", type=bpy.types.Image, name="Image", update=_image_changed)
    target_axis: EnumProperty(description="Which axis of the clone points at the target or along the curve", name="Axis", update=_changed, items=[
        ("Z", "+Z", ""), ("Y", "+Y", ""), ("X", "+X", ""), ("-Z", "−Z", ""), ("-Y", "−Y", ""), ("-X", "−X", "")])
    attract: FloatProperty(name="Attract", default=0.0, update=_changed,
                           description="Pulls the clones towards the target (negative pushes)")
    delay: FloatProperty(name="Delay", default=0.7, min=0.0, max=0.99, subtype="FACTOR", update=_changed,
                         description="How much the clone lags behind each frame (0 = no lag)")
    stiffness: FloatProperty(name="Stiffness", default=0.2, min=0.001, update=_changed,
                             description="Strength of the spring pulling towards the target")
    damping: FloatProperty(name="Damping", default=0.15, min=0.0, max=1.0, subtype="FACTOR",
                           update=_changed, description="Spring brake (high = no wobble)")
    affect_pos: BoolProperty(description="Changes the position of the clones", name="Position", default=True, update=_changed)
    affect_rot: BoolProperty(description="Changes the rotation of the clones", name="Rotation", default=True, update=_changed)
    affect_scale: BoolProperty(description="Changes the scale of the clones", name="Scale", default=True, update=_changed)
    # Push Apart
    distance: FloatProperty(name="Distance", default=0.0, min=0.0, step=1, subtype="DISTANCE",
                            update=_changed,
                            description="Gap between the clones. 0 = as they are; higher pushes them all apart (explosion)")
    x_axis: EnumProperty(description="Push along X", name="X", items=AXIS_ITEMS, update=_changed)
    y_axis: EnumProperty(description="Push along Y", name="Y", items=AXIS_ITEMS, update=_changed)
    z_axis: EnumProperty(description="Push along Z", name="Z", items=AXIS_ITEMS, update=_changed)
    x_influence: FloatProperty(description="How much the clones may move on X", name="X Influence", default=1.0, min=0.0, max=1.0, subtype="FACTOR", update=_changed)
    y_influence: FloatProperty(description="How much the clones may move on Y", name="Y Influence", default=1.0, min=0.0, max=1.0, subtype="FACTOR", update=_changed)
    z_influence: FloatProperty(description="How much the clones may move on Z", name="Z Influence", default=1.0, min=0.0, max=1.0, subtype="FACTOR", update=_changed)
    collision: EnumProperty(description="Shape used to tell when two clones touch", name="Collision", update=_changed, items=[
        ("HULL", "Shape (hull)", "Uses each clone's real shape (convex hull): accurate"),
        ("SPHERE", "Sphere", "Each clone becomes a sphere: faster for thousands of loose objects")])
    iterations: IntProperty(name="Max Iterations", default=300, min=1, update=_changed,
                            description="Maximum iterations (stops on its own when it reaches the Distance)")
    stabilize: FloatProperty(name="Stabilize", default=0.5, min=0.0, max=1.0, subtype="FACTOR", update=_changed,
                             description="Removes jitter between frames (starts from the previous solution, with damping)")
    constraint: EnumProperty(description="Where the clones are allowed to move while being pushed", name="Constraint", update=_changed, items=[
        ("NONE", "Free", "Pushes in any direction (3D)"),
        ("PATH", "Clone Line", "Only slides along the line through the clones, in order"),
        ("OBJECT", "Object", "Stays on a chosen curve or surface")])
    constraint_object: PointerProperty(description="Curve or surface the clones stay on", type=bpy.types.Object, name="Object", update=_changed)
    show_advanced: BoolProperty(description="More Push Apart settings", name="Advanced", default=False)
    # Spline
    spline_mode: EnumProperty(description="In Order: spread along the curve by ID. Nearest: each clone jumps to the closest point", name="Mode", update=_changed, items=[
        ("STEP", "In Order", "The clones are spread along the curve in ID order, from Start to End"),
        ("NEAREST", "Nearest", "Each clone goes to the nearest point of the curve"),
    ])
    spline_start: FloatProperty(name="Start", default=0.0, min=0.0, max=1.0, subtype="FACTOR", update=_changed,
                                description="Where the first clone sits on the curve (0–1)")
    spline_end: FloatProperty(name="End", default=1.0, min=0.0, max=1.0, subtype="FACTOR", update=_changed,
                              description="Where the last clone sits on the curve (0–1)")
    spline_offset: FloatProperty(name="Offset", default=0.0, update=_changed,
                                 description="Slides every clone along the curve (1 = the whole length). Animate it to "
                                             "make them travel; on a closed curve they loop")
    spline_align: BoolProperty(name="Follow Curve", default=True, update=_changed,
                               description="Turns the chosen axis of each clone along the curve")
    # Sound
    sound: PointerProperty(description="Audio file that drives the clones", type=bpy.types.Sound, name="Sound", update=_changed)
    sound_mode: EnumProperty(description="Volume: everything moves with the loudness. Spectrum: one frequency band per clone", name="Mode", update=_changed, items=[
        ("AMPLITUDE", "Volume", "Every clone moves with the volume of the sound"),
        ("SPECTRUM", "Spectrum", "Each clone listens to one frequency band, low to high in ID order (an equalizer)"),
    ])
    sound_start: IntProperty(name="Start Frame", default=1, update=_changed,
                             description="Frame where the sound starts (like a strip in the Sequencer)")
    sound_gain: FloatProperty(name="Gain", default=1.0, min=0.0, update=_changed,
                              description="Multiplies the level before it is clipped to 0–1")
    sound_floor: FloatProperty(name="Floor (dB)", default=-50.0, max=-1.0, update=_changed,
                               description="Sounds quieter than this give 0")
    freq_low: FloatProperty(name="Low", default=40.0, min=1.0, update=_changed,
                            description="Lowest frequency (Hz) of the spectrum")
    freq_high: FloatProperty(name="High", default=8000.0, min=10.0, update=_changed,
                             description="Highest frequency (Hz) of the spectrum")
    sound_smooth: FloatProperty(name="Smooth", default=0.3, min=0.0, max=0.95, subtype="FACTOR", update=_changed,
                                description="Averages with the previous frames so the clones don't flicker")
    # Volume
    volume_edge: FloatProperty(name="Edge", default=0.1, min=0.0001, subtype="DISTANCE", update=_changed,
                               description="Soft edge outside the mesh: the weight falls to 0 at this distance")
    strength_attr: StringProperty(name="Strength Attribute", default="", update=_changed,
                                  description="A float attribute (0–1) from your Geometry Nodes that multiplies this "
                                              "effector on each clone. Empty = off")
    # Group
    group_size: IntProperty(name="Effectors Below", default=2, min=1, update=_changed,
                            description="How many effectors right below this one it controls")
    # ReEffector
    re_range: IntProperty(name="Effectors Above", default=0, min=0, update=_changed,
                          description="How many effectors right above it it undoes (0 = all of them)")
    falloffs: CollectionProperty(type=NMG_Falloff)
    falloff_index: IntProperty()


class NMG_PushApartSettings(PropertyGroup):
    enabled: BoolProperty(name="Push Apart", default=True, update=_changed,
                          description="Turns Push Apart on or off")
    distance: FloatProperty(name="Distance", default=0.0, min=0.0, step=1,
                            subtype="DISTANCE", update=_changed,
                            description="Gap between the clones. 0 = as they are; higher pushes them all apart (works as an explosion)")
    x_axis: EnumProperty(name="X", items=AXIS_ITEMS, update=_changed,
                         description="Where the clones can move on X")
    y_axis: EnumProperty(name="Y", items=AXIS_ITEMS, update=_changed,
                         description="Where the clones can move on Y")
    z_axis: EnumProperty(name="Z", items=AXIS_ITEMS, update=_changed,
                         description="Where the clones can move on Z")
    x_influence: FloatProperty(name="X Influence", default=1.0, min=0.0, max=1.0, subtype="FACTOR",
                               update=_changed, description="Weight of the movement on X")
    y_influence: FloatProperty(name="Y Influence", default=1.0, min=0.0, max=1.0, subtype="FACTOR",
                               update=_changed, description="Weight of the movement on Y")
    z_influence: FloatProperty(name="Z Influence", default=1.0, min=0.0, max=1.0, subtype="FACTOR",
                               update=_changed, description="Weight of the movement on Z")
    random_rotation: FloatProperty(name="Random Rotation", default=0.0, min=0.0, subtype="ANGLE", update=_changed,
                                   description="Random rotation per clone (Push Apart pulls them loose)")
    random_seed: IntProperty(name="Seed", default=0, update=_changed,
                             description="Seed of the random rotation")
    show_advanced: BoolProperty(description="More Push Apart settings", name="Advanced", default=False)
    mode: EnumProperty(description="Shape used to tell when two clones touch", name="Collision", update=_changed, items=[
        ("HULL", "Shape (hull)", "Uses each clone's real shape (convex hull): accurate"),
        ("SPHERE", "Sphere", "Each clone becomes a sphere: faster for thousands of loose objects"),
    ])
    iterations: IntProperty(name="Max Iterations", default=300, min=1, update=_changed,
                            description="Maximum iterations (Push Apart stops on its own when it reaches the Distance)")
    stabilize: FloatProperty(name="Stabilize", default=0.5, min=0.0, max=1.0, subtype="FACTOR",
                             update=_changed,
                             description="Removes jitter between frames: each frame starts from the previous solution and the change is "
                                         "damped. 0 = each frame from scratch")
    constraint: EnumProperty(description="Where the clones are allowed to move while being pushed", name="Constraint", update=_changed, items=[
        ("NONE", "Free", "Pushes in any direction (3D)"),
        ("PATH", "Clone Line", "Only slides along the line through the clones, in order (e.g. instances on a curve in Geometry "
                               "Nodes)"),
        ("OBJECT", "Object", "Stays on a chosen curve or surface"),
    ])
    constraint_object: PointerProperty(type=bpy.types.Object, name="Object", update=_changed,
                                       description="Curve or mesh the clones must stay on")
    falloffs: CollectionProperty(type=NMG_Falloff)
    falloff_index: IntProperty()
    # legado (0.1–0.3): mantidos para arquivos antigos abrirem sem erro
    strength: FloatProperty(description="How much of the push is applied", name="Strength", default=1.0, options={"HIDDEN"})


class NMG_DynamicsSettings(PropertyGroup):
    enabled: BoolProperty(name="Dynamics", default=False, update=_changed,
                          description="Pieces fall with gravity, bounce on the floor and collide with each other")
    falloff_follow: BoolProperty(name="Follow Clones", default=False, update=_changed,
                                 description="On: the falloff measures each clone where the effectors left it. "
                                             "Off: where it started, before any effector")
    gravity: FloatProperty(name="Gravity", default=9.81, update=_changed,
                           description="Acceleration towards world −Z (m/s²)")
    floor: BoolProperty(description="Clones land on a floor", name="Floor", default=True, update=_changed)
    floor_height: FloatProperty(name="Floor Height", default=0.0, subtype="DISTANCE", update=_changed,
                                description="World Z of the floor (when there is no floor object)")
    floor_object: PointerProperty(type=bpy.types.Object, name="Floor Object", update=_changed,
                                  description="Floor plane: uses the object's position and local Z axis")
    bounce: FloatProperty(description="How much they bounce off the floor and each other", name="Bounce", default=0.3, min=0.0, max=1.0, subtype="FACTOR", update=_changed)
    friction: FloatProperty(description="How quickly they stop sliding", name="Friction", default=0.4, min=0.0, max=1.0, subtype="FACTOR", update=_changed)
    drag: FloatProperty(name="Drag", default=0.1, min=0.0, update=_changed,
                        description="Air resistance")
    inherit: FloatProperty(name="Inherit Velocity", default=1.0, min=0.0, update=_changed,
                           description="Initial velocity from the motion of the effectors/Push Apart")
    explode_speed: FloatProperty(name="Explosion", default=0.0, update=_changed,
                                 description="Initial velocity away from the center (m/s)")
    random_speed: FloatProperty(description="Random extra speed per clone when it is released", name="Random Velocity", default=0.0, min=0.0, update=_changed)
    spin: FloatProperty(name="Spin", default=0.0, min=0.0, update=_changed,
                        description="Initial random spin (rad/s)")
    seed: IntProperty(description="Another random pattern", name="Seed", default=0, update=_changed)
    collide: BoolProperty(description="Clones bump into each other (slower)", name="Collision Between Pieces", default=True, update=_changed)
    collide_iterations: IntProperty(description="Collision accuracy (higher = fewer overlaps, slower)", name="Collision Iterations", default=6, min=1, update=_changed)
    substeps: IntProperty(name="Substeps", default=2, min=1, update=_changed,
                          description="Steps per frame (more = more stable, slower)")
    sleep_speed: FloatProperty(name="Sleep Below", default=0.05, min=0.0, update=_changed,
                               description="Speed below which a piece stops and freezes")
    falloffs: CollectionProperty(type=NMG_Falloff)
    falloff_index: IntProperty()


def _fracture_changed(self, context):
    from . import runtime
    ob = self.id_data
    if isinstance(ob, bpy.types.Object):
        runtime.mark_fracture_dirty(ob)


def _fracture_props(update):
    return {
        "engine": EnumProperty(name="Engine", update=update, items=[
            ("NATIVE", "Nakan", "Built-in fracture: fast, no booleans, live"),
            ("NODES", "Node group", "Uses the Nakan Voronoi Fracture node group (a modifier on the original)")]),
        "distribution": EnumProperty(name="Distribution", update=update, items=[
            ("RANDOM", "Random", "Random seeds in the volume"),
            ("GRID", "Grid", "Seeds on a grid (use Jitter to vary them)")]),
        "stretch": FloatVectorProperty(name="Stretch", size=3, default=(1.0, 1.0, 1.0), min=0.01,
                                       update=update,
                                       description="Stretches the cells per axis (elongated pieces)"),
        "voxel_size": FloatProperty(name="Remesh Voxel", default=0.05, min=0.0005, subtype="DISTANCE", update=update,
                                    description="Voxel size for Watertight"),
        "seeds_object": PointerProperty(type=bpy.types.Object, name="Seeds From", update=update,
                                        description="Guided fracture: uses this object's vertices as seeds (e.g. impact points)"),
        "cell_size": FloatProperty(name="Cell Size", default=0.4, min=0.001, subtype="DISTANCE", update=update, description="Average size of the pieces"),
        "seed": IntProperty(name="Seed", default=0, update=update, description="Seed of the piece distribution"),
        "jitter": FloatProperty(name="Jitter", default=0.0, min=0.0, max=1.0, subtype="FACTOR", update=update,
                                description="Irregularity of the distribution"),
        "gap": FloatProperty(name="Gap", default=0.0, min=0.0, subtype="DISTANCE", update=update,
                             description="Space between the pieces"),
        "max_pieces": IntProperty(name="Max Pieces", default=150, min=1, update=update,
                                  description="Piece limit (protects against long calculations)"),
        "solver": EnumProperty(name="Solver", update=update, items=[
            ("EXACT", "Exact", "Accurate; slow on dense or open meshes"),
            ("MANIFOLD", "Manifold", "Fast; needs a closed mesh (use Watertight if it isn't)")]),
        "watertight": BoolProperty(name="Watertight", default=False, update=update,
                                   description="Voxel remesh before fracturing (open or messy meshes)"),
        "inner_material": IntProperty(name="Inner Material", default=1, min=0, update=update,
                                      description="Material slot of the cut faces (0 = first)"),
        # detalhes da fratura
        "detail": FloatProperty(name="Cut Noise", default=0.0, subtype="DISTANCE", update=update,
                                description="Makes the inner faces wavy (0 = flat cuts). A bump on one piece fits the dent in its neighbor"),
        "detail_scale": FloatProperty(name="Noise Scale", default=0.2, min=0.001, subtype="DISTANCE", update=update,
                                      description="Size of the cut waves"),
        "detail_res": IntProperty(name="Resolution", default=2, min=0, max=6, update=update,
                                  description="Subdivision of the inner faces (each level ×4 polygons on the cut)"),
        "clusters": IntProperty(name="Cluster Cells", default=1, min=1, update=update,
                                description="Joins neighboring cells into larger, irregular pieces (average cells per piece; 1 = off)"),
        "density_object": PointerProperty(type=bpy.types.Object, name="Concentrate At", update=update,
                                          description="Smaller pieces near this object (impact point). Cell Size applies at the center"),
        "density_radius": FloatProperty(name="Radius", default=1.0, min=0.001, subtype="DISTANCE",
                                        update=update, description="How far the concentration reaches"),
        "density_min": FloatProperty(name="Far Density", default=0.1, min=0.001, max=1.0, subtype="FACTOR",
                                     update=update,
                                     description="Amount of pieces far from the center, relative to the center"),
    }


NMG_FractureSettings = type("NMG_FractureSettings", (PropertyGroup,),
                            {"__annotations__": _fracture_props(_fracture_changed)})


TEXT_SPLIT = [
    ("CHAR", "Letter", "One part per letter (dots and accents included)"),
    ("WORD", "Word", "One part per word"),
    ("LINE", "Line", "One part per line"),
    ("ISLAND", "Island", "Each loose piece becomes a part (good for logos)"),
    ("WHOLE", "Whole", "Everything as a single part"),
]


class NMG_TextSettings(PropertyGroup):
    split: EnumProperty(description="What each clone is: a letter, a word or a line", name="Split By", items=TEXT_SPLIT, update=_fracture_changed)
    fracture_parts: BoolProperty(name="Fracture Each Part", default=False, update=_fracture_changed,
                                 description="Breaks each letter/word into Voronoi pieces (uses the fracture Cell Size and Max Pieces, per "
                                             "part)")
    preset_duration: IntProperty(name="Duration", default=40, min=2, description="Transition Frames")
    preset_start: IntProperty(name="Start", default=1, description="Frame where the transition starts")


def _fill_scale_changed(self, context):
    """Cloner > Volume: o Scale muda o tamanho dos clones e o espaçamento juntos; o Distance dos Push
    Apart acompanha na mesma proporção (senão um Distance pensado para clones grandes explode a forma)."""
    new = sum(float(v) for v in self.fill_scale) / 3.0
    old = float(self.get("nmg_prev_fill_scale", 1.0))
    if old > 1e-4 and new > 1e-4 and abs(new - old) > 1e-9:
        f = new / old
        for e in self.effectors:
            if e.kind == "PUSH_APART" and e.distance > 0.0:
                e.distance = e.distance * f
    if new > 1e-4:
        self["nmg_prev_fill_scale"] = new
    _source_changed(self, context)


class NMG_ObjectSettings(PropertyGroup):
    is_output: BoolProperty(default=False, options={"HIDDEN"})
    source_type: EnumProperty(description="Where the clones come from", name="Source", items=[
        ("OBJECT", "Object", "Pieces of an object (Geometry Nodes/Fracture instances, loose islands or piece_id)"),
        ("COLLECTION", "Collection", "Objects of a collection (keeps materials, textures and modifiers)"),
        ("POINTS", "Points", "Clones objects on the points of another object (Geometry Nodes points, vertices, curves)"),
        ("TEXT", "Text / Logo", "A text or logo split into letters, words, lines or islands"),
    ])
    text: PointerProperty(type=NMG_TextSettings)
    curve_points: IntProperty(name="Clones on Curve", default=64, min=2, update=_source_changed,
                              description="Curve source: how many clones, evenly spaced along the curve in its order")
    clone_mode: EnumProperty(description="Clone one object or the objects of a collection", name="Clone", items=CLONE_MODE_ITEMS, update=_source_changed)
    clone_object: PointerProperty(type=bpy.types.Object, name="Object", update=_source_changed,
                                  description="Object cloned on every point")
    clone_collection: PointerProperty(type=bpy.types.Collection, name="Collection", update=_source_changed,
                                      description="Cloned objects (one per point, by the variation)")
    variant: EnumProperty(description="Which object of the collection goes on each point", name="Variation", items=VARIANT_ITEMS, update=_source_changed)
    variant_seed: IntProperty(name="Seed", default=0, update=_source_changed,
                              description="Seed of the random variation")
    sort_axis: EnumProperty(name="Axis", default="Z", update=_source_changed,
                            description="Sort: the axis the objects of the collection follow, from the first to the last",
                            items=[("X", "X", "First object at −X, last at +X"),
                                   ("Y", "Y", "First object at −Y, last at +Y"),
                                   ("Z", "Z", "First object at the bottom, last at the top"),
                                   ("-X", "−X", "First object at +X, last at −X"),
                                   ("-Y", "−Y", "First object at +Y, last at −Y"),
                                   ("-Z", "−Z", "First object at the top, last at the bottom")])
    clone_layout: EnumProperty(name="Layout", default="POINTS", update=_source_changed,
                               description="Where the clones go", items=[
        ("LINEAR", "Linear", "In a row: each clone moves by Offset from the previous one", "IPO_LINEAR", 0),
        ("GRID", "Grid", "A 3D grid of clones (Count on X, Y, Z; Spacing between them)", "MESH_GRID", 1),
        ("RADIAL", "Radial", "In a circle around the center", "MESH_CIRCLE", 2),
        ("HONEYCOMB", "Honeycomb", "A grid with every other row shifted by half (a hexagon pattern)", "MESH_ICOSPHERE", 3),
        ("POINTS", "On Points", "On the points of the source object (mesh vertices, point cloud, curve points)",
         "VERTEXSEL", 4),
        ("VOLUME", "Volume", "Fills the volume of another object with clones, like bricks. Any mesh works: open, "
         "non-manifold or in many parts is read as solid", "MESH_MONKEY", 5),
    ])
    fill_object: PointerProperty(type=bpy.types.Object, name="Fill Object", update=_source_changed,
                                 poll=lambda self, o: o.type in {"MESH", "CURVE", "FONT", "SURFACE", "META"},
                                 description="The object whose volume is filled with clones")
    fill_spacing: FloatVectorProperty(name="Spacing", size=3, default=(1.0, 1.0, 1.0), min=0.0, subtype="TRANSLATION",
                                      update=_source_changed,
                                      description="Distance between clones on X, Y and Z at Scale 1, in the axes of "
                                                  "the fill object (the size of the clone = touching)")
    fill_rotation: FloatVectorProperty(name="Rotation", size=3, subtype="EULER", update=_source_changed,
                                       description="Turns every clone by this much (on top of the fill object's "
                                                   "rotation). Does not move the clones")
    fill_scale: FloatVectorProperty(name="Scale", size=3, default=(1.0, 1.0, 1.0), min=0.0, update=_fill_scale_changed,
                                    description="Size of every clone. The spacing follows it: smaller clones = "
                                                "more of them filling the volume, always touching")
    fill_stagger: BoolProperty(name="Stagger", default=False, update=_source_changed,
                               description="Shifts every other layer by half a step, like a brick wall")
    fill_shell: FloatProperty(name="Shell", default=0.0, min=0.0, subtype="DISTANCE", update=_source_changed,
                              description="Only clones within this distance of the surface (a hollow fill). 0 = solid")
    lin_count: IntProperty(name="Count", default=5, min=0, update=_source_changed, description="How many clones")
    lin_offset: FloatVectorProperty(name="Offset", size=3, default=(0.0, 0.0, 1.0), subtype="TRANSLATION",
                                    update=_source_changed, description="Distance from one clone to the next")
    lin_rotation: FloatVectorProperty(name="Rotation Step", size=3, subtype="EULER", update=_source_changed,
                                      description="Each clone turns this much more than the previous one")
    lin_scale: FloatProperty(name="Scale Step", default=1.0, min=0.0, update=_source_changed,
                             description="Each clone is this times the size of the previous one (1 = all equal)")
    grid_count: IntVectorProperty(name="Count", size=3, default=(3, 3, 3), min=1, update=_source_changed,
                                  description="Clones on X, Y and Z")
    grid_spacing: FloatVectorProperty(name="Spacing", size=3, default=(1.0, 1.0, 1.0), subtype="TRANSLATION",
                                      update=_source_changed, description="Distance between neighbours on X, Y and Z")
    rad_count: IntProperty(name="Count", default=8, min=0, update=_source_changed, description="How many clones")
    rad_radius: FloatProperty(name="Radius", default=2.0, subtype="DISTANCE", update=_source_changed,
                              description="Size of the circle")
    rad_plane: EnumProperty(name="Plane", default="XY", update=_source_changed, items=[
        ("XY", "XY", "Circle lying flat (around Z)"), ("XZ", "XZ", "Standing circle (around Y)"),
        ("YZ", "YZ", "Standing circle (around X)")], description="Which plane the circle lies on")
    rad_start: FloatProperty(name="Start Angle", default=0.0, subtype="ANGLE", update=_source_changed,
                             description="Where the first clone sits on the circle")
    rad_end: FloatProperty(name="End Angle", default=6.28318531, subtype="ANGLE", update=_source_changed,
                           description="Where the circle ends (360° = full circle)")
    rad_align: BoolProperty(name="Align", default=True, update=_source_changed,
                            description="Turns each clone to follow the circle")
    hex_count: IntVectorProperty(name="Count", size=2, default=(5, 5), min=1, update=_source_changed,
                                 description="Clones across and down")
    hex_spacing: FloatProperty(name="Spacing", default=1.0, subtype="DISTANCE", update=_source_changed,
                               description="Distance between neighbours")
    hex_plane: EnumProperty(name="Plane", default="XY", update=_source_changed, items=[
        ("XY", "XY", "Flat on the ground"), ("XZ", "XZ", "Standing, facing Y"), ("YZ", "YZ", "Standing, facing X")],
        description="Which plane the pattern lies on")
    align_normal: BoolProperty(name="Align to Normal", default=False, update=_source_changed,
                               description="Turns each clone's Z to the normal (mesh vertices). Ignored when the points have a 'rotation' "
                                           "attribute")
    output_points: BoolProperty(name="Output Points Only", default=False, update=_output_changed,
                                description="Instead of instances, the MoGraph object outputs points with the rotation, scale and piece_index"
                                            " attributes, for another Geometry Nodes tree to instance")
    trail_frames: IntProperty(name="Trail Frames", default=0, min=0, update=_trail_changed,
                              description="Adds one curve per clone through its last positions (a motion trail). "
                                          "Read them in Geometry Nodes with Read Clones > Trails. 0 = off")
    trail_full: BoolProperty(name="Whole Path", default=False, update=_trail_changed,
                             description="The trail keeps the whole path from the start of the scene: its tail stays "
                                         "where the clone started and only the head moves (Trail Frames is ignored)")
    display_mode: EnumProperty(name="Display", items=DISPLAY_MODES, default="FULL", update=_display_changed,
                               description="How the clones look in the viewport. The render always shows the full "
                                           "pieces, and Read Clones / Clone Info keep reading the real clones")
    display_percent: FloatProperty(name="Show %", default=100.0, min=0.0, max=100.0, subtype="PERCENTAGE",
                                   update=_display_changed,
                                   description="Shows only this share of the clones in the viewport (random, "
                                               "always the same ones). The render shows all of them")
    source_object: PointerProperty(description="The object the clones come from", type=bpy.types.Object, name="Original Object")
    source_collection: PointerProperty(description="The collection the clones come from", type=bpy.types.Collection, name="Original Collection")
    pieces_collection: PointerProperty(description="Collection holding the pieces used as clones", type=bpy.types.Collection, name="Pieces")
    live_mesh: PointerProperty(type=bpy.types.Mesh)
    bake_mesh: PointerProperty(type=bpy.types.Mesh)

    explosion: PointerProperty(type=NMG_ExplosionSettings)
    effectors: CollectionProperty(type=NMG_Effector)
    effector_index: IntProperty()
    show_weights: BoolProperty(name="Weight Dots", default=True,
                               description="A dot on each clone with the weight of the selected effector's falloff "
                                           "(blue = 0, yellow = 1). Viewport only")
    push_apart: PointerProperty(type=NMG_PushApartSettings)
    dynamics: PointerProperty(type=NMG_DynamicsSettings)
    fracture: PointerProperty(type=NMG_FractureSettings)

    bake_start: IntProperty(name="Start", default=1, description="First frame of the bake")
    bake_end: IntProperty(name="End", default=250, description="Last frame of the bake")
    bake_force_per_frame: BoolProperty(
        name="Force Per Frame", default=False,
        description="Evaluates every frame even when no animation is detected (use it when something is driven by a "
                    "driver or constraint)")
    is_baked: BoolProperty(default=False, options={"HIDDEN"})
    baked_start: IntProperty(default=1, options={"HIDDEN"})
    baked_count: IntProperty(default=0, options={"HIDDEN"})
    bake_stale: BoolProperty(default=False, options={"HIDDEN"},
                             description="Something changed after the bake: the viewport shows the live result")
    live: BoolProperty(name="Live", default=True, update=_live_changed,
                       description="Recalculate this MoGraph automatically when something changes or the frame "
                                   "changes. Turn off to freeze a heavy setup (it keeps showing the last result "
                                   "or the bake)")


class NMG_SceneSettings(PropertyGroup):
    """Opções do botão Gerar (antes de existir um objeto de saída)."""
    source_type: EnumProperty(name="Source", items=[
        ("OBJECT", "Active Object", "Uses the pieces or instances of the active object"),
        ("COLLECTION", "Collection", "Uses the objects of a collection"),
        ("POINTS", "Points", "Clones objects on the points of the active object (Cloner)"),
        ("FRACTURE", "Fracture", "Breaks the active object into Voronoi pieces"),
        ("TEXT", "Text / Logo", "Splits the active text (or logo) into letters, words, lines or islands"),
    ])
    text_split: EnumProperty(description="What each clone is: a letter, a word or a line", name="Split By", items=TEXT_SPLIT)
    text_fracture: BoolProperty(description="Breaks each letter into pieces", name="Fracture Each Part", default=False)
    curve_points: IntProperty(name="Clones on Curve", default=64, min=2, description="Curve: how many clones, evenly spaced along the curve in its order")
    clone_mode: EnumProperty(description="Clone one object or the objects of a collection", name="Clone", items=CLONE_MODE_ITEMS)
    clone_object: PointerProperty(description="Object put on every point", type=bpy.types.Object, name="Object")
    clone_collection: PointerProperty(description="Collection whose objects go on the points", type=bpy.types.Collection, name="Collection")
    variant: EnumProperty(description="Which object of the collection goes on each point", name="Variation", items=VARIANT_ITEMS)
    variant_seed: IntProperty(description="Another random pattern", name="Seed", default=0)
    align_normal: BoolProperty(description="Turns each clone to face along the surface normal", name="Align to Normal", default=False)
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
