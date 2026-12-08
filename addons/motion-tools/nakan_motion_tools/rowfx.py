# SPDX-License-Identifier: GPL-3.0-or-later
"""Clean Rows: in the Dope Sheet, a row that is open (object, action, group...) stops
showing and editing the keys of what it contains, so each key appears only once, on
the deepest open row. Object Gaps: a dark divider above each object."""

import bpy
import gpu
from gpu_extras.batch import batch_for_shader

from . import rows

_handles = []
_keymaps = []
_layouts = {}  # region pointer -> (Layout, masked indices)
_status = {}  # area pointer -> reason it is off (or None)

SPACES = {"DOPESHEET", "ACTION"}


def _prefs():
    try:
        return bpy.context.preferences.addons[__package__].preferences
    except (KeyError, AttributeError):
        return None


def _enabled():
    p = _prefs()
    return p is not None and (p.clean_rows or p.object_gaps)


def _masked(lay, keep_summary):
    out = set()
    for i, r in enumerate(lay.rows):
        if r.is_open_parent and not (keep_summary and r.kind == "SUMMARY"):
            out.add(i)
    return out


def _theme():
    th = bpy.context.preferences.themes[0]
    a = th.common.anim
    ds = th.dopesheet_editor
    return {
        "back": tuple(ds.space.back[:3]),
        "SUMMARY": tuple(ds.summary),
        "OBJECT": tuple(a.channels),
        "SUB": tuple(a.channels_sub),
        "GROUP": tuple(a.channel_group),
        "GROUP_SEL": tuple(a.channel_group_active),
        "CHANNEL": tuple(a.channel),
        "CHANNEL_SEL": tuple(a.channel_selected),
    }


def _row_color(t, r):
    k = r.kind
    if k == "SUMMARY":
        return t["SUMMARY"]
    if k in ("OBJECT", "SCENE", "SLOT"):
        c = t["OBJECT"]
        return c[:3] + ((t["CHANNEL_SEL"][3],) if r.selected else (c[3],))
    if k in ("FILLACT", "DSSKEY", "DSWOR"):
        return t["SUB"]
    if k == "GROUP":
        return t["GROUP_SEL"] if r.selected else t["GROUP"]
    return t["CHANNEL_SEL"] if r.selected else t["CHANNEL"]


def _shade(c, d):
    return tuple(max(0.0, min(1.0, x + d / 255.0)) for x in c[:3])


def _rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def _draw_rects(shader, rects, color):
    if not rects:
        return
    verts, idx = [], []
    for r in rects:
        n = len(verts)
        verts += r
        idx += [(n, n + 1, n + 2), (n, n + 2, n + 3)]
    batch = batch_for_shader(shader, "TRIS", {"pos": verts}, indices=idx)
    shader.uniform_float("color", color if len(color) == 4 else tuple(color) + (1.0,))
    batch.draw(shader)


def _current(context):
    sp = context.space_data
    if sp is None or sp.type != "DOPESHEET_EDITOR" or sp.mode not in SPACES:
        return None
    return sp


def _draw_main():
    context = bpy.context
    region = context.region
    sp = _current(context)
    if sp is None or not _enabled():
        _layouts.pop(region.as_pointer(), None)
        return
    prefs = _prefs()
    lay, why = rows.layout_for(context, context.area, region, sp)
    _status[context.area.as_pointer()] = why
    if lay is None:
        _layouts.pop(region.as_pointer(), None)
        return
    masked = _masked(lay, prefs.keep_summary) if prefs.clean_rows else set()
    _layouts[region.as_pointer()] = (lay, masked)

    v2d = region.view2d
    x0, ylo = v2d.region_to_view(-10, -10)
    x1, yhi = v2d.region_to_view(region.width + 10, region.height + 10)
    t = _theme()
    shader = gpu.shader.from_builtin("UNIFORM_COLOR")
    gpu.state.blend_set("ALPHA")
    if masked:
        scene = context.scene
        s, e = scene.frame_start, scene.frame_end
        rects, by_color = [], {}
        out_rects = []
        lines = []
        hw = 0.5 / max(lay_xscale(v2d), 1e-6)
        for i in masked:
            ymin, ymax = lay.row_y(i)
            if ymax < ylo or ymin > yhi:
                continue
            rects.append(_rect(x0, ymin, x1, ymax))
            if s < e:
                out_rects += [_rect(x0, ymin, s, ymax), _rect(e, ymin, x1, ymax)]
                lines += [_rect(s - hw, ymin, s + hw, ymax), _rect(e - hw, ymin, e + hw, ymax)]
            else:
                out_rects.append(_rect(x0, ymin, x1, ymax))
            by_color.setdefault(_row_color(t, lay.rows[i]), []).append(_rect(x0, ymin, x1, ymax))
        _draw_rects(shader, rects, t["back"] + (1.0,))
        _draw_rects(shader, out_rects, _shade(t["back"], -25) + (155 / 255.0,))
        _draw_rects(shader, lines, _shade(t["back"], -60) + (1.0,))
        for col, rs in by_color.items():
            _draw_rects(shader, rs, col)
    if prefs.object_gaps:
        _draw_rects(shader, _gap_rects(lay, x0, x1, ylo, yhi), _shade(t["back"], -prefs.gap_darkness) + (1.0,))
    gpu.state.blend_set("NONE")


def lay_xscale(v2d):
    a = v2d.region_to_view(0, 0)[0]
    b = v2d.region_to_view(100, 0)[0]
    return 100.0 / (b - a) if b != a else 1.0


def _gap_rects(lay, x0, x1, ylo, yhi):
    """A thin dark line in the gap above each object/scene row, never over its name."""
    out = []
    th = max(2.0, round(0.13 * lay.step)) / lay.px_per_unit
    for i, r in enumerate(lay.rows):
        if r.kind not in rows.TOP or i == 0 or lay.rows[i - 1].kind == "SUMMARY":
            continue
        _, ymax = lay.row_y(i)
        # from the top edge of the row upward: covers the gap and only the bottom
        # edge of the row above, where nothing is drawn
        y0 = ymax + 0.5 / lay.px_per_unit
        y1 = y0 + th
        if y1 < ylo or y0 > yhi:
            continue
        out.append(_rect(x0, y0, x1, y1))
    return out


def _draw_channels():
    context = bpy.context
    sp = _current(context)
    if sp is None:
        return
    prefs = _prefs()
    if prefs is None or not prefs.object_gaps:
        return
    main = next((r for r in context.area.regions if r.type == "WINDOW"), None)
    if main is None:
        return
    got = _layouts.get(main.as_pointer())
    if not got:
        return
    lay = got[0]
    region = context.region
    v2d = region.view2d
    # this region shares the main region's vertical view
    _, y_at0 = v2d.region_to_view(0, 0)
    _, y_at1 = v2d.region_to_view(0, 1000)
    ppu = 1000.0 / (y_at1 - y_at0) if y_at1 != y_at0 else 1.0
    ylo, yhi = y_at0, y_at0 + region.height / ppu
    t = _theme()
    shader = gpu.shader.from_builtin("UNIFORM_COLOR")
    rects = []
    for r in _gap_rects(lay, 0, 0, ylo, yhi):
        (_, a), _, (_, b), _ = r
        pa, pb = (a - y_at0) * ppu, (b - y_at0) * ppu
        rects.append(_rect(0, pa, region.width, pb))
    gpu.state.blend_set("ALPHA")
    _draw_rects(shader, rects, _shade(t["back"], -prefs.gap_darkness) + (1.0,))
    gpu.state.blend_set("NONE")


# ---------------------------------------------------------------- editing guard
def _hit(context, event):
    got = _layouts.get(context.region.as_pointer())
    if not got:
        return False
    lay, masked = got
    if not masked:
        return False
    # the time scrub bar at the top belongs to the playhead
    if event.mouse_region_y > context.region.height - lay.scrub:
        return False
    _, vy = context.region.view2d.region_to_view(event.mouse_region_x, event.mouse_region_y)
    return lay.index_at(vy) in masked


class NMT_OT_row_guard(bpy.types.Operator):
    """Clicks on an open row (its keys are hidden) act like clicks on empty space"""
    bl_idname = "nakan_motion.row_guard"
    bl_label = "Clean Rows Guard"
    bl_options = {"INTERNAL"}

    drag: bpy.props.BoolProperty(default=False, options={"SKIP_SAVE"})

    @classmethod
    def poll(cls, context):
        p = _prefs()
        return p is not None and p.clean_rows and _current(context) is not None

    def invoke(self, context, event):
        if not _hit(context, event):
            return {"PASS_THROUGH"}
        extend = event.shift or event.ctrl
        if self.drag:
            try:
                return bpy.ops.action.select_box("INVOKE_DEFAULT", tweak=False,
                                                 mode="ADD" if event.shift else ("SUB" if event.ctrl else "SET"))
            except RuntimeError:
                return {"FINISHED"}
        if not extend and not event.alt:
            try:
                bpy.ops.action.select_all(action="DESELECT")
            except RuntimeError:
                pass
        return {"FINISHED"}


def status(area):
    return _status.get(area.as_pointer())


def tag_redraw():
    for w in bpy.context.window_manager.windows:
        for a in w.screen.areas:
            if a.type == "DOPESHEET_EDITOR":
                a.tag_redraw()


def register():
    bpy.utils.register_class(NMT_OT_row_guard)
    S = bpy.types.SpaceDopeSheetEditor
    _handles.append((S.draw_handler_add(_draw_main, (), "WINDOW", "POST_VIEW"), "WINDOW"))
    _handles.append((S.draw_handler_add(_draw_channels, (), "CHANNELS", "POST_PIXEL"), "CHANNELS"))
    kc = bpy.context.window_manager.keyconfigs.addon
    if kc:
        km = kc.keymaps.new(name="Dopesheet", space_type="DOPESHEET_EDITOR")
        kmi = km.keymap_items.new(NMT_OT_row_guard.bl_idname, "LEFTMOUSE", "PRESS", any=True)
        _keymaps.append((km, kmi))
        kmi = km.keymap_items.new(NMT_OT_row_guard.bl_idname, "LEFTMOUSE", "CLICK_DRAG", any=True)
        kmi.properties.drag = True
        _keymaps.append((km, kmi))


def unregister():
    for km, kmi in _keymaps:
        try:
            km.keymap_items.remove(kmi)
        except Exception:
            pass
    _keymaps.clear()
    S = bpy.types.SpaceDopeSheetEditor
    for h, reg in _handles:
        try:
            S.draw_handler_remove(h, reg)
        except Exception:
            pass
    _handles.clear()
    _layouts.clear()
    bpy.utils.unregister_class(NMT_OT_row_guard)
