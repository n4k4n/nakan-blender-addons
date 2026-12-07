# SPDX-License-Identifier: GPL-3.0-or-later
"""The rows of the Dope Sheet channel list, as Blender builds them (anim_filter.cc), so we
know which row sits at which height. Python can't ask Blender for this list, so it is
rebuilt here and then checked against the real height of the list (View2D.tot): if
they don't match, nothing is drawn."""

import re

import bpy

from . import dna

# flags (DNA)
OB_ADS_COLLAPSED = 1 << 10
ADT_UI_EXPANDED = 1 << 18
ADT_CURVES_ALWAYS_VISIBLE = 1 << 17
KEY_DS_EXPAND = 1
MA_DS_EXPAND = 1 << 1
NTREE_DS_EXPAND = 1 << 0
WO_DS_EXPAND = 1 << 0
SCE_DS_COLLAPSED = 1 << 1
DATA_EXPAND = {  # object type: (struct, field, flag, show_* filter)
    "CAMERA": ("Camera", "flag", 1 << 6, "show_cameras"),
    "LIGHT": ("Lamp", "flag", 1 << 0, "show_lights"),
    "CURVE": ("Curve", "flag", 1 << 11, "show_curves"),
    "SURFACE": ("Curve", "flag", 1 << 11, "show_curves"),
    "FONT": ("Curve", "flag", 1 << 11, "show_curves"),
    "META": ("MetaBall", "flag2", 1 << 0, "show_metaballs"),
    "ARMATURE": ("bArmature", "flag", 1 << 13, "show_armatures"),
    "MESH": ("Mesh", "flag", 1 << 9, "show_meshes"),
    "LATTICE": ("Lattice", "flag", 1 << 2, "show_lattices"),
    "SPEAKER": ("Speaker", "flag", 1 << 0, None),
    "CURVES": ("Curves", "flag", 1 << 0, "show_hair_curves"),
    "POINTCLOUD": ("PointCloud", "flag", 1 << 0, "show_pointclouds"),
    "VOLUME": ("Volume", "flag", 1 << 0, "show_volumes"),
    "LIGHT_PROBE": ("LightProbe", "flag", 1 << 6, "show_lightprobes"),
}

# row kinds that open/close and carry the keys of what they contain
PARENT = {"SUMMARY", "SCENE", "OBJECT", "FILLACT", "DSSKEY", "DSMAT", "DSDATA", "DSNTREE", "DSWOR", "SLOT", "GROUP"}
# rows that start a block (object, scene...): a divider is drawn above them
TOP = {"SCENE", "OBJECT"}


class Unsupported(Exception):
    pass


class Row:
    __slots__ = ("kind", "expanded", "selected", "ref")

    def __init__(self, kind, expanded=None, selected=False, ref=None):
        self.kind = kind
        self.expanded = expanded
        self.selected = selected
        self.ref = ref

    @property
    def is_open_parent(self):
        return self.kind in PARENT and bool(self.expanded)


_BONE = re.compile(r'pose\.bones\["((?:[^"\\]|\\.)*)"\]')
_NODE = re.compile(r'nodes\["((?:[^"\\]|\\.)*)"\]')


def _flag(id_or_ptr, struct, field):
    v = dna.read_field(id_or_ptr, struct, field)
    if v is None:
        raise Unsupported("no DNA for %s.%s" % (struct, field))
    return v


def _adt_flag(adt):
    return _flag(adt.as_pointer(), "AnimData", "flag")


class _Ctx:
    def __init__(self, context, space):
        self.context = context
        self.space = space
        self.ads = space.dopesheet
        self.only_sel = self.ads.show_only_selected
        self.incl_hidden = self.ads.show_hidden
        if self.ads.filter_text or self.ads.show_only_errors:
            raise Unsupported("name or error filter")
        self.view_layer = context.view_layer


# ------------------------------------------------------------------ F-Curves
def _bone_skip(c, ob, fc):
    m = _BONE.search(fc.data_path)
    if not m or ob.pose is None:
        return False
    pb = ob.pose.bones.get(m.group(1).replace('\\"', '"'))
    if pb is None:
        return False
    if not c.incl_hidden:
        b = pb.bone
        hidden = pb.hide or b.hide
        if not hidden and len(b.collections):
            hidden = not any(col.is_visible_effectively for col in b.collections)
        if hidden:
            return True
    if c.only_sel and not pb.select:
        return True
    return False


def _node_skip(c, ntree, fc):
    if not c.only_sel:
        return False
    m = _NODE.search(fc.data_path)
    if not m:
        return False
    n = ntree.nodes.get(m.group(1).replace('\\"', '"'))
    return n is not None and not n.select


def _fc_ok(c, owner, fc, ignore_onlysel=False):
    if ignore_onlysel or not (c.only_sel or not c.incl_hidden):
        return True
    if isinstance(owner, bpy.types.Object):
        return not _bone_skip(c, owner, fc)
    if isinstance(owner, bpy.types.NodeTree):
        return not _node_skip(c, owner, fc)
    if isinstance(owner, bpy.types.Scene) and c.only_sel and "strips_all[" in fc.data_path:
        raise Unsupported("sequencer strips with Only Show Selected")
    return True


def _channelbag(action, slot):
    for layer in action.layers:
        for strip in layer.strips:
            bag = strip.channelbag(slot) if hasattr(strip, "channelbag") else None
            if bag is not None:
                return bag
    return None


def _slot_rows(c, action, slot, owner, show_slot_row, ignore_onlysel=False):
    out = []
    if show_slot_row:
        out.append(Row("SLOT", slot.show_expanded, slot.select, slot))
        if not slot.show_expanded:
            return out
    bag = _channelbag(action, slot)
    if bag is None:
        return out
    for g in bag.groups:
        fcs = [fc for fc in g.channels if _fc_ok(c, owner, fc, ignore_onlysel)]
        if not fcs:
            continue
        out.append(Row("GROUP", g.show_expanded, g.select, g))
        if g.show_expanded:
            out.extend(Row("FCURVE", None, fc.select, fc) for fc in fcs)
    for fc in bag.fcurves:
        if fc.group is not None:
            continue
        if _fc_ok(c, owner, fc, ignore_onlysel):
            out.append(Row("FCURVE", None, fc.select, fc))
    return out


def _action_rows(c, idb, ignore_onlysel=False):
    """Channels of the Action assigned to `idb` (no expander row: the caller adds it)."""
    adt = getattr(idb, "animation_data", None)
    if adt is None:
        return []
    if len(adt.nla_tracks):
        for t in adt.nla_tracks:
            for s in t.strips:
                if len(s.fcurves):
                    raise Unsupported("animated NLA strip settings")
    act = adt.action
    if act is None or not len(act.layers):
        return []
    slot = adt.action_slot
    if slot is None:
        return []
    return _slot_rows(c, act, slot, idb, False, ignore_onlysel)


def _has_action(idb):
    adt = getattr(idb, "animation_data", None)
    return adt is not None and adt.action is not None


def _block(kind, ref, expanded, selected, children):
    """`expanded` may be a function: it is only read when there is something inside."""
    if not children:
        return []
    if callable(expanded):
        expanded = expanded()
    row = Row(kind, expanded, selected, ref)
    return [row] + (children if expanded else [])


def _ntree_rows(c, owner, ntree, ignore_onlysel=False, depth=0):
    if depth > 16:
        raise Unsupported("node group recursion")
    out = []
    ch = _action_rows(c, ntree, ignore_onlysel)
    if ch:
        out += _block("DSNTREE", ntree, lambda: _flag(ntree, "bNodeTree", "flag") & NTREE_DS_EXPAND, False, ch)
    for n in ntree.nodes:
        if n.type == "GROUP" and getattr(n, "node_tree", None):
            if c.only_sel and not n.select:
                continue
            out += _ntree_rows(c, owner, n.node_tree, True, depth + 1)
    return out


# ------------------------------------------------------------------ objects
def _object_children(c, ob):
    ads = c.ads
    out = []
    if ob.animation_data and ads.show_transforms:
        adt = ob.animation_data
        ch = _action_rows(c, ob)
        if ch:
            if adt.action is not None:
                out += _block("FILLACT", adt, lambda: _adt_flag(adt) & ADT_UI_EXPANDED, False, ch)
            else:
                out += ch
    data = ob.data
    key = getattr(data, "shape_keys", None) if data is not None else None
    if key is not None and key.animation_data and ads.show_shapekeys:
        ch = _action_rows(c, key)
        out += _block("DSSKEY", key, lambda: _flag(key, "Key", "flag") & KEY_DS_EXPAND, False, ch)
    if ads.show_modifiers and ads.show_nodes:
        for md in ob.modifiers:
            if md.type == "NODES" and md.node_group:
                out += _ntree_rows(c, ob, md.node_group)
    if ads.show_materials:
        for ms in ob.material_slots:
            ma = ms.material
            if ma is None:
                continue
            ch = _action_rows(c, ma)
            if ma.node_tree is not None and ads.show_nodes:
                ch += _ntree_rows(c, ma, ma.node_tree)
            out += _block("DSMAT", ma, lambda: _flag(ma, "Material", "flag") & MA_DS_EXPAND, False, ch)
    if data is not None:
        spec = DATA_EXPAND.get(ob.type)
        if spec is not None and (spec[3] is None or getattr(ads, spec[3])):
            ch = _action_rows(c, data)
            if ob.type == "LIGHT" and getattr(data, "node_tree", None) is not None and ads.show_nodes:
                ch += _ntree_rows(c, data, data.node_tree)
            out += _block("DSDATA", data, lambda: _flag(data, spec[0], spec[1]) & spec[2], False, ch)
        elif ob.type == "GREASEPENCIL" and ads.show_gpencil:
            if _has_action(data) or len(getattr(data, "layers", ())):
                raise Unsupported("Grease Pencil")
    if ads.show_particles:
        for ps in ob.particle_systems:
            if _has_action(ps.settings):
                raise Unsupported("particles")
    return out


def _base_ok(c, ob, mode):
    ads = c.ads
    if not c.incl_hidden:
        if not ob.visible_get(view_layer=c.view_layer) or ob.hide_viewport:
            return False
    adt = ob.animation_data
    if adt is not None and _adt_flag(adt) & ADT_CURVES_ALWAYS_VISIBLE:
        return True
    dadt = getattr(ob.data, "animation_data", None) if ob.data is not None else None
    if dadt is not None and _adt_flag(dadt) & ADT_CURVES_ALWAYS_VISIBLE:
        return True
    if c.only_sel:
        if mode == "POSE":
            if ob.mode != "POSE":
                return False
        elif not ob.select_get(view_layer=c.view_layer):
            return False
    if ads.filter_collection is not None and ob.name not in ads.filter_collection.all_objects:
        return False
    return True


def _natural(s):
    return [(0, int(t), "") if t.isdigit() else (1, 0, t) for t in re.split(r"(\d+)", s.lower()) if t]


def _objects(c):
    vl = c.view_layer
    obs = list(vl.objects)
    if c.ads.use_datablock_sort and len(obs) > 1:
        good = [ob for ob in obs if _base_ok(c, ob, ob.mode)]
        good.sort(key=lambda o: _natural(o.name))
        return good
    act = vl.objects.active
    mode = act.mode if act is not None else "OBJECT"
    return [ob for ob in obs if _base_ok(c, ob, mode)]


def _scene_rows(c, scene):
    ads = c.ads
    ch = []
    if ads.show_scenes and scene.animation_data:
        sub = _action_rows(c, scene)
        if sub and scene.animation_data.action is not None:
            adt = scene.animation_data
            ch += _block("FILLACT", adt, lambda: _adt_flag(adt) & ADT_UI_EXPANDED, False, sub)
    wo = scene.world
    if wo is not None and ads.show_worlds:
        sub = _action_rows(c, wo)
        if wo.node_tree is not None and ads.show_nodes:
            sub += _ntree_rows(c, wo, wo.node_tree)
        ch += _block("DSWOR", wo, lambda: _flag(wo, "World", "flag") & WO_DS_EXPAND, False, sub)
    if ads.show_nodes:
        cng = getattr(scene, "compositing_node_group", None)
        if cng is not None and _action_rows(c, cng):
            raise Unsupported("compositor animation")
    if not ch:
        return []
    return [Row("SCENE", not (_flag(scene, "Scene", "flag") & SCE_DS_COLLAPSED), False, scene)] + (
        ch if not (_flag(scene, "Scene", "flag") & SCE_DS_COLLAPSED) else [])


def _summary(c, rows):
    if c.space.mode == "TIMELINE" or c.ads.show_summary:
        rows.append(Row("SUMMARY", c.ads.show_expanded_summary, False, None))
        return c.ads.show_expanded_summary
    return True


def build(context, space):
    """List of Row for a Dope Sheet / Action Editor space, or raises Unsupported."""
    c = _Ctx(context, space)
    rows = []
    mode = space.mode
    if mode == "DOPESHEET":
        if not _summary(c, rows):
            return rows
        ads = c.ads
        if not c.only_sel:
            if ads.show_cache_files and any(_has_action(cf) for cf in bpy.data.cache_files):
                raise Unsupported("cache files")
            if ads.show_gpencil and len(getattr(bpy.data, "annotations", ())):
                for gpd in bpy.data.annotations:
                    if len(gpd.layers) or _has_action(gpd):
                        raise Unsupported("annotations")
            if ads.show_movieclips and any(_has_action(mc) for mc in bpy.data.movieclips):
                raise Unsupported("movie clips")
        rows += _scene_rows(c, context.scene)
        for ob in _objects(c):
            ch = _object_children(c, ob)
            if not ch:
                continue
            expanded = not (_flag(ob, "Object", "nlaflag") & OB_ADS_COLLAPSED)
            rows.append(Row("OBJECT", expanded, ob.select_get(view_layer=c.view_layer), ob))
            if expanded:
                rows += ch
        return rows
    if mode == "ACTION":
        ob = context.view_layer.objects.active
        act = ob.animation_data.action if ob is not None and ob.animation_data else None
        if act is None:
            return rows
        if not _summary(c, rows):
            return rows
        if ads_only_active(c):
            slot = ob.animation_data.action_slot
            if slot is not None:
                rows += _slot_rows(c, act, slot, ob, True)
        else:
            for slot in act.slots:
                rows += _slot_rows(c, act, slot, ob, True)
        return rows
    raise Unsupported("mode %s" % mode)


def ads_only_active(c):
    return getattr(c.ads, "show_only_slot_of_active_object", False)


# ------------------------------------------------------------------ geometry
class Layout:
    """Where each row is drawn, in View2D space (y grows up, rows go down from 0)."""

    def __init__(self, region, rows, floor_mode):
        P = bpy.context.preferences
        u = P.as_pointer()
        wu = dna.read_field(u, "UserDef", "widget_unit")
        if not wu:
            raise Unsupported("widget unit")
        sf = P.system.ui_scale
        kf = P.themes[0].dopesheet_editor.keyframe_scale_factor if hasattr(
            P.themes[0].dopesheet_editor, "keyframe_scale_factor") else 1.0
        if kf < 0.1:
            kf = 1.0
        v2d = region.view2d
        x0, y0 = v2d.region_to_view(0, 0)
        x1, y1 = v2d.region_to_view(0, 1000)
        self.px_per_unit = 1000.0 / (y1 - y0) if y1 != y0 else 1.0
        scale_y = self.px_per_unit
        h = 0.8 * kf * wu
        skip = 0.1 * wu
        first = scale_y * -(23 * sf) - skip
        if floor_mode:
            import math
            h, skip = math.floor(h), math.floor(skip)
            first = math.floor(first)
        self.height = h
        self.skip = skip
        self.step = h + skip
        self.first = first
        self.rows = rows
        self.scrub = 23 * sf  # px

    def total(self):
        return -self.first + self.step * (len(self.rows) + 1)

    def row_y(self, i):
        ymax = self.first - i * self.step
        return ymax - self.height, ymax

    def index_at(self, view_y):
        i = int((self.first - view_y) // self.step)
        if 0 <= i < len(self.rows):
            ymin, ymax = self.row_y(i)
            if ymin <= view_y <= ymax:
                return i
        return -1


def layout_for(context, area, region, space):
    """Build and verify the layout; returns (Layout, None) or (None, reason)."""
    try:
        rows = build(context, space)
    except Unsupported as e:
        return None, str(e)
    except (AttributeError, KeyError, TypeError, ValueError) as e:
        return None, "error: %s" % e
    tot = dna.view2d_tot(region)
    if tot is None:
        return None, "no View2D"
    real = -tot[2]
    sf = context.preferences.system.ui_scale
    # HEADERY (26) at the bottom, plus UI_MARKER_MARGIN_Y (34 * scale) when the scene has markers
    pads = (26.0, 26.0 + 34.0 * sf, 26.0 * sf, (26.0 + 34.0) * sf)
    for floor_mode in (False, True):
        try:
            lay = Layout(region, rows, floor_mode)
        except Unsupported as e:
            return None, str(e)
        expect = int(lay.total())
        for p in pads:
            if abs(expect + p - real) <= 1.5:
                return lay, None
    return None, "row count mismatch (%d rows, %.0f vs %.0f)" % (len(rows), lay.total(), real)
