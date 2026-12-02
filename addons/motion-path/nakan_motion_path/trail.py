"""Trail: a copy of the motion path as a curve object with a Geometry Nodes trim, keyed like Progress.

The copy is a plain curve (not a motion path). Its "NKPath Trail" modifier trims the curve from the start
up to Progress (by length, the same measure Path Progress uses), so the end of the trail rides with the
object. Trail Length keeps only the last part; Thickness turns it into a tube, thinner toward the tail
with Taper.
"""
import bpy
from . import progress, path

GROUP = "NKPath Trail"
MOD = "Trail"


def _socket(ng, name, kind, default=None, lo=None, hi=None, subtype=None, desc=""):
    s = ng.interface.new_socket(name, in_out="INPUT", socket_type=kind)
    if subtype:
        try:
            s.subtype = subtype
        except (TypeError, AttributeError):
            pass
    if default is not None:
        s.default_value = default
    if lo is not None:
        s.min_value = lo
    if hi is not None:
        s.max_value = hi
    s.description = desc
    return s


def node_group():
    ng = bpy.data.node_groups.get(GROUP)
    if ng is not None and ng.bl_idname == "GeometryNodeTree":
        return ng
    ng = bpy.data.node_groups.new(GROUP, "GeometryNodeTree")
    ng.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    _socket(ng, "Progress", "NodeSocketFloat", 100.0, subtype="PERCENTAGE",
            desc="How far along the path the trail reaches (keyed like the object's Path Progress)")
    _socket(ng, "Trail Length", "NodeSocketFloat", 100.0, 0.0, 100.0, "PERCENTAGE",
            desc="How much of the path stays behind the end, in % of the whole path. 100 = all the way from the start")
    _socket(ng, "Thickness", "NodeSocketFloat", 0.0, 0.0, None, "DISTANCE",
            desc="Radius of a tube along the trail. 0 = keep it a curve")
    _socket(ng, "Taper", "NodeSocketFloat", 1.0, 0.0, 1.0, "FACTOR",
            desc="How much the tube thins toward the tail (1 = to a point)")
    _socket(ng, "Profile Resolution", "NodeSocketInt", 8, 3, 256, desc="Sides of the tube")
    ng.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")

    N, L = ng.nodes, ng.links
    gi = N.new("NodeGroupInput"); gi.location = (-900, 0)
    go = N.new("NodeGroupOutput"); go.location = (700, 0)

    def math(op, a=None, b=None, x=0, y=0, clamp=False):
        n = N.new("ShaderNodeMath"); n.operation = op; n.location = (x, y); n.use_clamp = clamp
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            else:
                L.new(v, n.inputs[i])
        return n

    end = math("DIVIDE", gi.outputs["Progress"], 100.0, -650, 120, clamp=True)
    length = math("DIVIDE", gi.outputs["Trail Length"], 100.0, -650, -40)
    start = math("SUBTRACT", end.outputs[0], length.outputs[0], -450, 40, clamp=True)

    trim = N.new("GeometryNodeTrimCurve"); trim.location = (-250, 200); trim.mode = "FACTOR"
    L.new(gi.outputs["Geometry"], trim.inputs["Curve"])
    L.new(start.outputs[0], trim.inputs["Start"])
    L.new(end.outputs[0], trim.inputs["End"])

    # tube: thinner toward the tail
    sp = N.new("GeometryNodeSplineParameter"); sp.location = (-250, -150)
    inv = math("SUBTRACT", 1.0, sp.outputs["Factor"], -50, -150)
    tap = math("MULTIPLY", inv.outputs[0], gi.outputs["Taper"], 100, -150)
    scale = math("SUBTRACT", 1.0, tap.outputs[0], 250, -150)
    circ = N.new("GeometryNodeCurvePrimitiveCircle"); circ.location = (-50, -350)
    L.new(gi.outputs["Thickness"], circ.inputs["Radius"])
    L.new(gi.outputs["Profile Resolution"], circ.inputs["Resolution"])
    c2m = N.new("GeometryNodeCurveToMesh"); c2m.location = (400, 0)
    L.new(trim.outputs["Curve"], c2m.inputs["Curve"])
    L.new(circ.outputs["Curve"], c2m.inputs["Profile Curve"])
    if "Scale" in c2m.inputs:
        L.new(scale.outputs[0], c2m.inputs["Scale"])
    if "Fill Caps" in c2m.inputs:
        c2m.inputs["Fill Caps"].default_value = True

    tube = math("GREATER_THAN", gi.outputs["Thickness"], 0.0, 250, 300)
    sw = N.new("GeometryNodeSwitch"); sw.location = (550, 150); sw.input_type = "GEOMETRY"
    L.new(tube.outputs[0], sw.inputs["Switch"])
    L.new(trim.outputs["Curve"], sw.inputs["False"])
    L.new(c2m.outputs["Mesh"], sw.inputs["True"])
    L.new(sw.outputs["Output"], go.inputs["Geometry"])
    return ng


def _input_path(mod, name):
    """Data path (from the object) of a Geometry Nodes modifier input, Blender 4.x and 5.x."""
    ident = next(s.identifier for s in mod.node_group.interface.items_tree
                 if getattr(s, "in_out", "") == "INPUT" and s.name == name)
    if hasattr(mod, "properties") and hasattr(mod.properties, "inputs"):
        return getattr(mod.properties.inputs, ident).path_from_id("value"), (getattr(mod.properties.inputs, ident), "value")
    return f'modifiers["{mod.name}"]["{ident}"]', (mod, f'["{ident}"]')


def _copy_keys(src, dst):
    kp = dst.keyframe_points
    kp.clear()
    kp.add(len(src.keyframe_points))
    for a, b in zip(src.keyframe_points, kp):
        b.co = a.co
        b.interpolation = a.interpolation
        b.easing = a.easing
        b.handle_left_type, b.handle_right_type = "FREE", "FREE"
        b.handle_left, b.handle_right = a.handle_left, a.handle_right
        b.handle_left_type, b.handle_right_type = a.handle_left_type, a.handle_right_type
    dst.extrapolation = src.extrapolation
    dst.update()


def make(cob, context):
    """The trail object for this path. Returns (object, message)."""
    s = cob.nkpath
    ob, bone = s.target, s.bone
    src = progress.fcurve(ob, bone) if ob is not None else None
    was_frozen = bool(s.freeze_parent)
    if was_frozen:
        path.freeze(cob, False)          # the trail hangs where the curve really is
    try:
        new = cob.copy()
        new.data = cob.data.copy()
        new.animation_data_clear()
    finally:
        if was_frozen:
            path.freeze(cob, True)
    for k in (path.DREF_KEY, progress.SHAPE_KEY):
        if k in new.keys():
            del new[k]
    ns = new.nkpath
    ns.is_path = False
    ns.linked = False
    ns.target = None
    ns.follow_helper = None
    ns.rough_action = None
    label = (bone or (ob.name if ob else cob.name))
    new.name = f"{label} Trail"
    new.data.name = new.name
    new.data.resolution_u = max(new.data.resolution_u, 24)
    for coll in (cob.users_collection or [context.scene.collection]):
        coll.objects.link(new)
    new.hide_select = False
    try:
        new.hide_set(False)
    except RuntimeError:
        pass
    new.hide_viewport = False
    new.hide_render = False
    for m in list(new.modifiers):
        new.modifiers.remove(m)
    mod = new.modifiers.new(MOD, "NODES")
    mod.node_group = node_group()
    dp, (owner, prop) = _input_path(mod, "Progress")
    msg = "Trail made."
    if src is not None and len(src.keyframe_points):
        new.animation_data_create()
        act = bpy.data.actions.new(f"{new.name}Action")
        new.animation_data.action = act
        try:
            fc = act.fcurve_ensure_for_datablock(new, dp)
        except AttributeError:
            fc = act.fcurves.new(dp)
        _copy_keys(src, fc)
        try:
            fc.color_mode = "CUSTOM"
            fc.color = progress.COLOR
        except (TypeError, AttributeError):
            pass
        msg = f"Trail made, with the {len(src.keyframe_points)} Progress keys."
    else:
        val = 100.0
        o = progress.owner(ob, bone) if ob is not None else None
        if o is not None and progress.PROP in o:
            val = float(o[progress.PROP])
        if prop.startswith("["):
            owner[prop[2:-2]] = val
        else:
            setattr(owner, prop, val)
    return new, msg
