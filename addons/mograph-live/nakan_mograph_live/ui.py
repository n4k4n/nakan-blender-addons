"""Painel na sidebar (N) → aba MoGraph. Cada seção é um subpainel recolhível."""
import bpy
from . import runtime
from .ops import active_output, _source_hidden

CATEGORY = "MoGraph"


# ------------------------------------------------------------------ partes reutilizadas
def draw_fracture(layout, settings, live_target=False):
    native = settings.engine == "NATIVE"
    row = layout.row(align=True)
    row.prop(settings, "engine", expand=True)
    if not native and live_target:
        row.operator("nakan_mograph.load_fracture_params", text="", icon="IMPORT")
    if native:
        layout.row().prop(settings, "distribution", expand=True)
    c = layout.column(align=True)
    c.prop(settings, "cell_size")
    c.prop(settings, "max_pieces")
    c.prop(settings, "seed")
    c = layout.column(align=True)
    c.prop(settings, "jitter")
    c.prop(settings, "gap")
    c.prop(settings, "inner_material")
    if native:
        layout.prop(settings, "stretch")
        layout.prop(settings, "seeds_object")
        box = layout.box()
        box.label(text="Details", icon="MOD_DISPLACE")
        c = box.column(align=True)
        c.prop(settings, "detail")
        if settings.detail != 0.0:
            c.prop(settings, "detail_scale")
            c.prop(settings, "detail_res")
        box.prop(settings, "clusters")
        box.prop(settings, "density_object")
        if settings.density_object is not None:
            c = box.column(align=True)
            c.prop(settings, "density_radius"); c.prop(settings, "density_min")
    else:
        layout.row().prop(settings, "solver", expand=True)
    row = layout.row(align=True)
    row.prop(settings, "watertight")
    if native and settings.watertight:
        row.prop(settings, "voxel_size", text="Voxel")


def draw_clone_settings(layout, st):
    if hasattr(st, "clone_layout"):
        layout.prop(st, "clone_layout", text="")
        c = layout.column(align=True)
        L = st.clone_layout
        if L == "LINEAR":
            c.prop(st, "lin_count"); c.prop(st, "lin_offset"); c.prop(st, "lin_rotation"); c.prop(st, "lin_scale")
        elif L == "GRID":
            c.prop(st, "grid_count"); c.prop(st, "grid_spacing")
        elif L == "RADIAL":
            c.prop(st, "rad_count"); c.prop(st, "rad_radius")
            c.row(align=True).prop(st, "rad_plane", expand=True)
            r = c.row(align=True); r.prop(st, "rad_start"); r.prop(st, "rad_end")
            c.prop(st, "rad_align")
        elif L == "HONEYCOMB":
            c.prop(st, "hex_count"); c.prop(st, "hex_spacing")
            c.row(align=True).prop(st, "hex_plane", expand=True)
        elif L == "VOLUME":
            c.prop(st, "fill_object", text="")
            c.prop(st, "fill_spacing")
            r = c.row(align=True); r.prop(st, "fill_stagger", toggle=True); r.prop(st, "fill_shell")
            c = layout.column(align=True)
            c.prop(st, "fill_rotation")
            c.prop(st, "fill_scale")
    layout.row().prop(st, "clone_mode", expand=True)
    layout.prop(st, "clone_object" if st.clone_mode == "OBJECT" else "clone_collection", text="")
    if st.clone_mode == "COLLECTION":
        row = layout.row(align=True)
        row.prop(st, "variant", text="")
        if st.variant == "RANDOM":
            row.prop(st, "variant_seed")
        elif st.variant == "SORT" and hasattr(st, "sort_axis"):
            row.prop(st, "sort_axis", text="")
    if getattr(st, "clone_layout", "POINTS") == "POINTS":
        layout.prop(st, "align_normal")


def attribute_names(owner):
    """Atributos do GN que chegaram nos clones do objeto dono deste falloff."""
    ob = owner.id_data if isinstance(getattr(owner, "id_data", None), bpy.types.Object) else None
    r = runtime.peek(ob) if ob is not None else None
    if r is None or r.pipeline is None:
        return []
    return sorted(getattr(r.pipeline.clones, "attrs", {}).keys())


def _clone_count(owner):
    ob = owner.id_data if isinstance(getattr(owner, "id_data", None), bpy.types.Object) else None
    r = runtime.peek(ob) if ob is not None else None
    return len(r.pipeline.clones) if r is not None and r.pipeline is not None else 0


def _image_note(layout, img):
    if img is None:
        return
    if img.source == "MOVIE":
        layout.label(text="Videos: use an image sequence", icon="ERROR")


def _draw_curve(layout, f):
    from . import curves_store
    n = curves_store.node_for(f, create=False)
    if n is None:
        layout.operator("nakan_mograph.falloff_curve_init", icon="FCURVE").path = f.path_from_id()
    else:
        layout.template_curve_mapping(n, "mapping")


def draw_falloffs(layout, owner, target):
    box = layout.box()
    row = box.row(align=True)
    row.label(text="Falloff", icon="MOD_WARP")
    if hasattr(owner, "falloff_follow") and target in ("EFFECTOR", "DYN"):
        row.prop(owner, "falloff_follow", text="", icon="TRACKING" if owner.falloff_follow else "TRACKING_BACKWARDS",
                 emboss=False)
    row.operator_menu_enum("nakan_mograph.falloff_add", "shape", text="", icon="ADD").target = target
    for i, f in enumerate(owner.falloffs):
        # cada falloff é um painel recolhível (o estado fica no próprio falloff)
        header, body = box.panel_prop(f, "show_expanded")
        r = header.row(align=True)
        r.prop(f, "enabled", text="")
        r.prop(f, "shape", text="")
        if i > 0:
            r.prop(f, "blend", text="")
        op = r.operator("nakan_mograph.falloff_remove", text="", icon="X")
        op.target = target; op.index = i
        if body is None:
            continue
        col = body.column(align=True)
        temporal = f.shape in {"FREEZE", "DECAY"}
        if f.shape == "GEOMETRY":
            col.prop(f, "empty", text="", icon="MESH_MONKEY")
            r2 = col.row(align=True)
            r2.prop(f, "geo_mode", expand=True)
            col.prop(f, "distance")
        elif f.shape == "VERTEX_MAP":
            col.prop(f, "empty", text="", icon="MESH_DATA")
            if f.empty is not None and f.empty.type == "MESH":
                col.prop_search(f, "vertex_group", f.empty, "vertex_groups", text="")
        elif f.shape == "CURVE":
            col.prop(f, "empty", text="", icon="CURVE_DATA")
            col.row(align=True).prop(f, "curve_mode", expand=True)
            if f.curve_mode == "DISTANCE":
                col.prop(f, "distance")
        elif f.shape not in {"INFINITE", "NOISE", "RANDOM", "FORMULA", "FREEZE", "DECAY", "ATTRIBUTE", "CASCADE"}:
            col.prop(f, "empty", text="")
        if f.shape == "RADIAL":
            col.prop(f, "angle")
        elif f.shape == "PAINT":
            ei = -1
            try:
                import re as _re
                ei = int(_re.search(r"effectors\[(\d+)\]", owner.path_from_id()).group(1))
            except Exception:
                pass
            if target != "EFFECTOR" or ei < 0:
                col.label(text="Paint works on effector falloffs", icon="INFO")
            else:
                rr = col.row(align=True)
                rr.scale_y = 1.2
                op = rr.operator("nakan_mograph.paint_weights", text="Paint", icon="BRUSH_DATA")
                op.effector = ei; op.falloff = i
                for md, ic in (("FILL", "SNAP_FACE"), ("CLEAR", "X"), ("INVERT", "ARROW_LEFTRIGHT")):
                    o2 = rr.operator("nakan_mograph.paint_fill", text="", icon=ic)
                    o2.effector = ei; o2.falloff = i; o2.mode = md
        elif f.shape == "TORUS":
            col.prop(f, "ring")
        elif f.shape == "CAPSULE":
            col.prop(f, "length")
        if f.shape == "NOISE":
            rr = col.row(align=True)
            rr.prop(f, "noise_scale"); rr.prop(f, "noise_w")
            col.prop(f, "noise_seed")
        elif f.shape == "RANDOM":
            col.prop(f, "noise_seed")
        elif f.shape == "CASCADE":
            if f.cascade_mode == "FRAMES":           # arquivos antigos: mostra para poder trocar
                col.row(align=True).prop(f, "cascade_mode", expand=True)
            if f.cascade_mode == "OFFSET":
                col.prop(f, "cascade_offset", slider=True)
                col.prop(f, "cascade_width", slider=True)
                col.prop(f, "cascade_ease", slider=True)
                col.row(align=True).prop(f, "cascade_order", expand=True)
                if f.cascade_order == "RANDOM":
                    col.prop(f, "noise_seed")
                rr = col.row(align=True)
                rr.prop(f, "cascade_shift"); rr.prop(f, "cascade_reverse", toggle=True)
                rr.prop(f, "invert", toggle=True)
            else:
                rr = col.row(align=True)
                rr.prop(f, "cascade_start"); rr.prop(f, "cascade_spacing"); rr.prop(f, "cascade_duration")
                col.prop(f, "cascade_reverse")
                last = f.cascade_start + max(_clone_count(owner) - 1, 0) * f.cascade_spacing + f.cascade_duration
                col.label(text=f"Last clone ends on frame {last:.0f}", icon="TIME")
        elif f.shape == "FORMULA":
            col.prop(f, "formula", text="")
            from .engine import formula as _fm
            try:
                _fm.compile_formula(f.formula)
            except _fm.FormulaError as ex:
                col.label(text=str(ex), icon="ERROR")
        elif f.shape == "TEXTURE":
            col.template_ID(f, "image", open="image.open")
            _image_note(col, f.image)
        elif f.shape == "DECAY":
            col.prop(f, "rate")
        if f.shape == "ATTRIBUTE":
            col.prop(f, "attr_name", text="", icon="NODETREE")
            names = attribute_names(owner)
            if names:
                col.label(text="Available: " + ", ".join(names[:6]) + ("…" if len(names) > 6 else ""))
        if f.shape not in {"INFINITE", "RANDOM", "FORMULA", "FREEZE", "DECAY", "TEXTURE", "ATTRIBUTE", "GEOMETRY",
                           "CASCADE", "VERTEX_MAP", "CURVE"}:
            rr = col.row(align=True)
            rr.prop(f, "softness"); rr.prop(f, "invert", toggle=True)
        elif not temporal and not (f.shape == "CASCADE" and f.cascade_mode == "OFFSET"):
            col.prop(f, "invert", toggle=True)
        if not (f.shape == "CASCADE" and f.cascade_mode == "OFFSET"):
            col.prop(f, "weight", text="Mix" if temporal else "Weight")
        if not temporal and not (f.shape == "CASCADE" and f.cascade_mode == "OFFSET"):
            rr = col.row(align=True)
            rr.prop(f, "show_remap", icon="TRIA_DOWN" if f.show_remap else "TRIA_RIGHT", emboss=False)
            if f.show_remap:
                rc = col.column(align=True)
                rc.prop(f, "contour", text="")
                if f.contour in {"STEPS", "WAVE"}:
                    rc.prop(f, "steps", text="Steps" if f.contour == "STEPS" else "Waves")
                elif f.contour == "CURVE" and not (f.shape == "CASCADE" and f.cascade_mode == "OFFSET"):
                    _draw_curve(rc, f)
                r2 = rc.row(align=True)
                r2.prop(f, "out_min"); r2.prop(f, "out_max")


def draw_push(c, e):
    row = c.row()
    row.scale_y = 1.3
    row.prop(e, "distance")
    axes = c.column(align=True)
    for ax in "xyz":
        split = axes.row(align=True).split(factor=0.45, align=True)
        split.prop(e, f"{ax}_axis", text=ax.upper())
        split.prop(e, f"{ax}_influence", text="Influence")
    row = c.row()
    row.prop(e, "show_advanced", icon="TRIA_DOWN" if e.show_advanced else "TRIA_RIGHT", emboss=False)
    if e.show_advanced:
        a = c.column()
        a.row().prop(e, "collision", expand=True)
        a.prop(e, "iterations")
        a.prop(e, "stabilize")
        a.prop(e, "constraint")
        if e.constraint == "OBJECT":
            a.prop(e, "constraint_object")


def draw_effector(layout, e):
    c = layout.column()
    if e.kind == "PUSH_APART":
        draw_push(c, e)
        draw_falloffs(layout, e, "EFFECTOR")
        return
    c.prop(e, "strength")
    if e.kind != "GROUP":
        c.prop(e, "strength_attr", text="", icon="NODETREE", placeholder="Strength from attribute (optional)")
    if e.kind in {"DELAY", "SPRING"}:
        if e.kind == "DELAY":
            c.prop(e, "delay")
        else:
            row = c.row(align=True)
            row.prop(e, "stiffness"); row.prop(e, "damping")
        row = c.row(align=True)
        row.prop(e, "affect_pos", toggle=True); row.prop(e, "affect_rot", toggle=True)
        row.prop(e, "affect_scale", toggle=True)
    elif e.kind == "GN":
        c.template_ID(e, "node_group", new="nakan_mograph.gnfx_new")
        if e.node_group is not None:
            ob = e.id_data
            ei = list(ob.nakan_mograph.effectors).index(e) if e in list(ob.nakan_mograph.effectors) else -1
            helper = bpy.data.objects.get(f"NMG_GNFX_{ob.name}_{ei}")
            mod = helper.modifiers.get("NMG GN") if helper is not None else None
            if mod is not None and mod.node_group == e.node_group:
                box = c.box()
                for it in e.node_group.interface.items_tree:
                    if getattr(it, "item_type", "") == "SOCKET" and it.in_out == "INPUT" \
                            and it.socket_type != "NodeSocketGeometry":
                        try:
                            box.prop(getattr(mod.properties.inputs, it.identifier), "value", text=it.name)
                        except Exception:
                            pass
            from . import gnfx
            if gnfx.run.last_error:
                c.label(text=gnfx.run.last_error, icon="ERROR")
        row = c.row(align=True)
        row.prop(e, "affect_pos", toggle=True); row.prop(e, "affect_rot", toggle=True)
        row.prop(e, "affect_scale", toggle=True); row.prop(e, "affect_color", toggle=True, text="Color")
    elif e.kind == "INHERIT":
        c.row().prop(e, "inherit_mode", expand=True)
        if e.inherit_mode == "OBJECT":
            c.row().prop(e, "inherit_match", expand=True)
        if e.inherit_mode == "CHANNEL":
            c.prop(e, "inherit_channel")
            from . import runtime as _rtm
            ob_ = active_output(bpy.context)
            r_ = _rtm.peek(ob_) if ob_ is not None else None
            chans = sorted((r_.channels or {}).keys()) if r_ is not None else []
            if not chans:
                c.label(text="No channels in the source", icon="ERROR")
            elif e.inherit_channel not in chans:
                c.label(text="Channels in the source: " + ", ".join(str(x) for x in chans), icon="ERROR")
            else:
                n_ = len(r_.channels[e.inherit_channel][0])
                c.label(text=f"{n_} targets", icon="LINKED")
        else:
            c.prop(e, "target", text="Inherit From")
        row = c.row(align=True)
        row.prop(e, "affect_pos", toggle=True); row.prop(e, "affect_rot", toggle=True)
        row.prop(e, "affect_scale", toggle=True)
    elif e.kind == "TARGET":
        c.prop(e, "target")
        row = c.row(align=True)
        row.prop(e, "target_axis", expand=True)
        c.prop(e, "attract")
    elif e.kind == "SPLINE":
        c.prop(e, "target", text="Curve", icon="CURVE_DATA")
        c.row().prop(e, "spline_mode", expand=True)
        if e.spline_mode == "STEP":
            row = c.row(align=True)
            row.prop(e, "spline_start"); row.prop(e, "spline_end")
        c.prop(e, "spline_offset")
        row = c.row(align=True)
        row.prop(e, "spline_align")
        sub = row.row(align=True); sub.active = e.spline_align
        sub.prop(e, "target_axis", text="")
        row = c.row(align=True)
        row.prop(e, "affect_pos", toggle=True); row.prop(e, "affect_rot", toggle=True)
    elif e.kind == "GROUP":
        c.prop(e, "group_size")
    elif e.kind == "REEFFECTOR":
        c.prop(e, "re_range")
        row = c.row(align=True)
        row.prop(e, "affect_pos", toggle=True); row.prop(e, "affect_rot", toggle=True)
        row.prop(e, "affect_scale", toggle=True); row.prop(e, "affect_color", toggle=True, text="Color")
    else:
        if e.kind == "SOUND":
            c.template_ID(e, "sound", open="sound.open")
            c.row().prop(e, "sound_mode", expand=True)
            row = c.row(align=True)
            row.prop(e, "sound_start"); row.prop(e, "sound_gain")
            row = c.row(align=True)
            row.prop(e, "sound_floor"); row.prop(e, "sound_smooth")
            if e.sound_mode == "SPECTRUM":
                row = c.row(align=True)
                row.prop(e, "freq_low"); row.prop(e, "freq_high")
        elif e.kind == "VOLUME":
            c.prop(e, "target", text="Mesh", icon="MESH_DATA")
            c.prop(e, "volume_edge")
            if e.target is not None and e.target.type != "MESH":
                c.label(text="The volume must be a mesh", icon="ERROR")
        if e.kind == "SHADER":
            c.template_ID(e, "image", open="image.open")
            _image_note(c, e.image)
            c.prop(e, "target", text="Projection Empty")
        elif e.kind == "FORMULA":
            c.prop(e, "formula", text="")
            from .engine import formula as _fm
            try:
                _fm.compile_formula(e.formula)
            except _fm.FormulaError as ex:
                c.label(text=str(ex), icon="ERROR")
        c.prop(e, "position")
        c.prop(e, "rotation")
        # escala uniforme: o motor usa só o primeiro valor → um campo só
        uniform = e.uniform_scale or e.kind == "NOISE"
        row = c.row(align=True)
        if uniform:
            row.prop(e, "scale", index=0, text="Scale")
        else:
            row.prop(e, "scale")
        if e.kind != "NOISE":                   # o Noise escala sempre por igual
            row.prop(e, "uniform_scale", text="", icon="LOCKED" if e.uniform_scale else "UNLOCKED")
        if e.kind in {"RANDOM", "NOISE", "FORMULA"}:
            c.prop(e, "seed")
        row = c.row(align=True)
        row.prop(e, "affect_color", toggle=True, icon="COLOR")
        if e.affect_color:
            if e.kind == "SHADER":
                row.label(text="image colors")
            elif e.kind == "RANDOM":
                row.label(text="random colors")
            else:
                row.prop(e, "color", text="")
        if e.kind == "NOISE":
            row = c.row(align=True)
            row.prop(e, "noise_scale"); row.prop(e, "noise_w")
    draw_falloffs(layout, e, "EFFECTOR")


# ------------------------------------------------------------------ painel principal
class NMG_PT_main(bpy.types.Panel):
    bl_idname = "NMG_PT_main"
    bl_label = "Nakan MoGraph Live"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = CATEGORY

    def draw(self, context):
        layout = self.layout
        ob = active_output(context)
        if ob is None:
            src = context.object
            col = layout.column()
            from .ops import detect_source
            try:
                kind, why = detect_source(src, context.evaluated_depsgraph_get())
            except Exception:
                kind, why = None, "Select an object or right-click a collection"
            if kind == "OBJECT" and src is not None and src.type == "CURVE":
                col.prop(context.scene.nakan_mograph, "curve_points")
            row = col.row()
            row.scale_y = 1.4
            row.enabled = kind is not None
            row.operator("nakan_mograph.apply", text=(f"{why}: {src.name}" if kind else why),
                         icon="PLAY" if kind else "OUTLINER_COLLECTION")
            return

        s = ob.nakan_mograph
        r = runtime.peek(ob)
        row = layout.row(align=True)
        row.prop(s, "live", text="Live", toggle=True, icon="REC" if s.live else "PAUSE")
        if runtime.showing_bake(ob):
            row.label(text=f"Baked {s.baked_start}–{s.baked_start + s.baked_count - 1}"
                      if s.baked_count > 1 else "Baked (static)", icon="CHECKMARK")
        elif s.is_baked:
            sub = row.row()
            sub.alert = True
            sub.label(text="Bake out of date", icon="ERROR")
        else:
            row.label(text="Not baked", icon="INFO")
        if r and r.stats:
            st = r.stats
            n = len(r.pipeline.clones) if r.pipeline else len(r.names)
            col = layout.column(align=True)
            col.label(text=f"{n} clones · {st.get('write_seconds', st.get('seconds', 0)) * 1000:.0f} ms")
            info2 = f"fracture {st['fracture_seconds']:.2f} s" if "fracture_seconds" in st else ""
            if st.get("preroll"):
                info2 += (" · " if info2 else "") + f"pre-roll {st['preroll']} frames"
            push = st.get("push")
            if push is not None and push.iterations_done:
                if getattr(push, "too_dense", False):
                    info2 += (" · " if info2 else "") + "Push Apart off: Distance too big for these clones"
                elif push.budget_hit:
                    info2 += (" · " if info2 else "") + "Push cut short (time limit)"
                elif not push.converged:
                    info2 += (" · " if info2 else "") + f"{push.remaining_pairs} overlaps"
            if info2:
                col.label(text=info2)
        # cada seção no seu quadro (contorno do tema), todas iguais
        for sec in SECTIONS:
            draw_section(layout.box(), context, sec)


def draw_section(layout, context, sec, idname=None):
    """Uma seção recolhível (layout panel) com o cabeçalho do jeito dos antigos sub-painéis."""
    header, body = layout.panel(idname or sec.idname, default_closed=sec.default_closed)
    row = header.row(align=True)
    inst = sec(row)
    if hasattr(sec, "draw_header"):
        inst.draw_header(context)
    else:
        row.label(text=sec.label)
    if hasattr(sec, "draw_header_preset"):
        sub = header.row(align=True)
        sub.alignment = "RIGHT"
        inst.layout = sub
        inst.draw_header_preset(context)
    if body is not None:
        inst.layout = body
        inst.draw(context)


# Seções dentro do painel principal (layout panels): a ordem é a do código, sempre.
# Sub-painéis de verdade guardam a ordem no .blend e voltavam embaralhados a cada arquivo.
class _Sub:
    default_closed = False

    def __init__(self, layout):
        self.layout = layout


class Sec_generator(_Sub):
    idname = "nmg_sec_generator"
    label = "Generator"

    def draw_header_preset(self, context):
        s = active_output(context).nakan_mograph
        names = {"OBJECT": "Object / GN", "COLLECTION": "Collection", "POINTS": "Cloner",
                 "TEXT": "Text / Logo"}
        kind = names.get(s.source_type, "")
        if s.source_type == "OBJECT" and s.pieces_collection is not None and s.pieces_collection.get("nmg_curve"):
            kind = "Curve"
        elif s.source_type == "OBJECT" and s.pieces_collection is not None and s.pieces_collection.get("nmg_vertices"):
            kind = "Vertices (Deform)"
        elif s.source_type == "OBJECT" and s.pieces_collection is not None and s.pieces_collection.get("nmg_parts"):
            kind = "Parts"
        elif s.source_type == "OBJECT" and s.pieces_collection is not None and "nmg_native_key" in s.pieces_collection:
            kind = "Fracture"
        elif s.source_type == "OBJECT" and s.source_object is not None and s.source_object.modifiers.get("NMG Fracture"):
            kind = "Fracture (node group)"
        row = self.layout.row(align=True)
        row.label(text=kind)
        row.operator_menu_enum("nakan_mograph.add_generator", "kind", text="", icon="ADD")

    def draw(self, context):
        layout = self.layout
        ob = active_output(context)
        s = ob.nakan_mograph
        if s.source_type == "COLLECTION":
            layout.label(text=s.source_collection.name if s.source_collection else "?", icon="OUTLINER_COLLECTION")
        elif s.source_object is not None:
            layout.label(text=s.source_object.name, icon="OBJECT_DATA")
        if s.source_type == "OBJECT" and s.source_object is not None and "nmg_native_key" not in (s.pieces_collection or {}):
            from . import marker
            m = marker.gn_modifier(s.source_object)
            if m is not None:
                if marker.has_marker(m.node_group):
                    r = runtime.peek(ob)
                    n = len(r.pipeline.clones) if r is not None and r.pipeline is not None else 0
                    layout.label(text=f"{n} marked instances", icon="CHECKMARK")
                else:
                    layout.operator("nakan_mograph.add_marker", icon="NODETREE")
        if s.source_type == "POINTS":
            draw_clone_settings(layout, s)
            back_coll = s.source_object is None and s.source_collection is not None
            layout.operator("nakan_mograph.add_generator",
                            text="Back to Collection" if back_coll else "Back to Vertices (Deform)",
                            icon="OUTLINER_COLLECTION" if back_coll else "VERTEXSEL").kind = "VERTICES"
        from . import source as _src
        if _src.is_curve_source(s):
            layout.prop(s, "curve_points")
        if s.source_type == "TEXT":
            t = s.text
            layout.prop(t, "split")
            layout.prop(t, "fracture_parts")
            if t.fracture_parts:
                cc = layout.column(align=True)
                cc.prop(s.fracture, "cell_size"); cc.prop(s.fracture, "max_pieces", text="Pieces per Part")
                cc.prop(s.fracture, "seed"); cc.prop(s.fracture, "gap"); cc.prop(s.fracture, "inner_material")
            layout.label(text=f"{s.get('nmg_parts', 0)} parts", icon="FONT_DATA")
            box = layout.box()
            box.label(text="Transition Presets", icon="PRESET")
            row = box.row(align=True)
            row.prop(t, "preset_start"); row.prop(t, "preset_duration")
            col = box.column(align=True)
            for key, label in (("ASSEMBLE", "Assemble from Pieces"), ("SHATTER", "Shatter and Rebuild"),
                               ("DISSOLVE", "Dissolve into Pieces")):
                col.operator("nakan_mograph.text_preset", text=label).preset = key
        is_native = s.source_type == "OBJECT" and s.pieces_collection is not None \
            and "nmg_native_key" in s.pieces_collection
        is_nodes = s.source_type == "OBJECT" and s.source_object is not None \
            and s.source_object.modifiers.get("NMG Fracture") is not None
        if (is_native and s.fracture.engine == "NATIVE") or (is_nodes and s.fracture.engine == "NODES"):
            draw_fracture(layout, s.fracture, live_target=True)
            if s.get("nmg_open_mesh") and s.fracture.engine == "NATIVE" and not s.fracture.watertight:
                layout.label(text="Open mesh: needs Watertight", icon="ERROR")
        # curvas geradas a partir dos clones (objetos à parte, mas fazem parte do Generator)
        draw_section(layout, context, Sec_generators)


class Sec_effectors(_Sub):
    idname = "nmg_sec_effectors"
    label = "Effectors"

    def draw_header_preset(self, context):
        s = active_output(context).nakan_mograph
        row = self.layout.row(align=True)
        row.prop(s, "show_weights", text="", icon="HIDE_OFF" if s.show_weights else "HIDE_ON", emboss=False)
        row.operator_menu_enum("nakan_mograph.effector_add", "kind", text="", icon="ADD")

    def draw(self, context):
        layout = self.layout
        ob = active_output(context)
        s = ob.nakan_mograph
        if not len(s.effectors):
            layout.operator_menu_enum("nakan_mograph.effector_add", "kind", text="Add Effector", icon="ADD")
            return
        row = layout.row()
        row.template_list("NMG_UL_effectors", "", s, "effectors", s, "effector_index", rows=3)
        col = row.column(align=True)
        col.operator("nakan_mograph.effector_move", text="", icon="TRIA_UP").direction = "UP"
        col.operator("nakan_mograph.effector_move", text="", icon="TRIA_DOWN").direction = "DOWN"
        col.separator()
        col.operator("nakan_mograph.effector_remove", text="", icon="X")
        if 0 <= s.effector_index < len(s.effectors):
            draw_effector(layout, s.effectors[s.effector_index])


_GEN_CONTROLS = {
    "TRACER": (("End", "Start"), ("Smooth", "Closed")),
    "MOSPLINE": (("End", "Start"), ("Length", "Curl"), ("Weight Attribute",)),
    "TRAIL": (),
}
_GEN_OPTIONAL = {"TRACER": (("Round Corners", "Resolution"),), "MOSPLINE": (), "TRAIL": ()}
_GEN_ICONS = {"TRACER": "CURVE_BEZCURVE", "MOSPLINE": "CURVE_PATH", "TRAIL": "MOD_DYNAMICPAINT"}

# Tube: os painéis do teu 'Curve to hair shape', como no modificador. Cada painel com um liga/desliga do mesmo
# nome mostra o liga/desliga no cabeçalho; entradas que só valem num modo aparecem só nesse modo.
_TUBE_ONLY_IF = {
    "Profile Input": ("Profile Mode", "Custom"),
    "Profile Object": ("Profile Mode", "Custom"),
    "Caps Input": ("Caps Type", "Custom"),
    "Caps Start": ("Caps Type", "Custom"),
    "Caps End": ("Caps Type", "Custom"),
    "Caps Resolution": ("Caps Type", "Round"),
    "Caps Merge Distance": ("Caps Merge", True),
    "Resample Count": ("Resample Mode", "Count"),
    "Resample Length": ("Resample Mode", "Length"),
    "UV Map Name": ("UV Map", True),
    "UV Map Parameter U": ("UV Map", True),
    "UV Map Parameter V": ("UV Map", True),
    "Consider Curve Radius": ("UV Map", True),
}


def _tube_inputs(m):
    """Entradas do tubo no modificador: (solto, [(painel, [(nome, valor)])]), na ordem do node group."""
    loose, panels = [], []
    for it in m.node_group.interface.items_tree:
        if getattr(it, "item_type", "") != "SOCKET" or it.in_out != "INPUT":
            continue
        par = getattr(it, "parent", None)
        pname = par.name if par is not None and getattr(par, "item_type", "") == "PANEL" else ""
        if not pname.startswith("Tube"):
            continue
        try:
            v = getattr(m.properties.inputs, it.identifier)
        except Exception:
            continue
        if pname == "Tube":
            loose.append((it.name, v))
            continue
        pname = pname[len("Tube: "):]
        if not panels or panels[-1][0] != pname:
            panels.append((pname, []))
        panels[-1][1].append((it.name, v))
    return loose, panels


def draw_tube(layout, gob, m):
    loose, panels = _tube_inputs(m)
    vals = {nm: v.value for _, items in panels for nm, v in items}
    col = layout.column(align=True)
    for nm, v in loose:
        col.prop(v, "value", text=nm)
    for pname, items in panels:
        header, body = layout.panel(f"nmg_tube_{gob.name}_{pname}", default_closed=True)
        toggle = next((v for nm, v in items if nm == pname and isinstance(v.value, bool)), None)
        if toggle is not None:
            header.prop(toggle, "value", text="")
        header.label(text=pname)
        if body is None or (toggle is not None and not toggle.value):
            continue
        c = body.column(align=True)
        for nm, v in items:
            if toggle is not None and nm == pname:
                continue
            cond = _TUBE_ONLY_IF.get(nm)
            if cond is not None and cond[0] in vals and vals[cond[0]] != cond[1]:
                continue
            c.prop(v, "value", text=nm)


class Sec_generators(_Sub):
    idname = "nmg_sec_generators"
    label = "Curves"

    def draw(self, context):
        from . import marker
        layout = self.layout
        ob = active_output(context)
        gens = marker.generators_of(ob)
        if not gens:
            row = layout.row(align=True)
            row.operator("nakan_mograph.add_tracer", text="Tracer", icon="CURVE_BEZCURVE")
            row.operator("nakan_mograph.add_mospline", text="MoSpline", icon="CURVE_PATH")
            row.operator("nakan_mograph.add_trail", text="Trail", icon="MOD_DYNAMICPAINT")
            return
        for gob, kind, m in gens:
            box = layout.box()
            row = box.row(align=True)
            row.prop(m, "show_viewport", text="", emboss=False)
            row.prop(m, "show_render", text="", emboss=False)
            row.label(text=gob.name, icon=_GEN_ICONS[kind])
            row.operator("nakan_mograph.generator_select", text="", icon="RESTRICT_SELECT_OFF", emboss=False).name = gob.name
            row.operator("nakan_mograph.generator_remove", text="", icon="X", emboss=False).name = gob.name
            col = box.column(align=True)
            missing = False
            if kind == "TRAIL":
                r = col.row(align=True)
                if not ob.nakan_mograph.trail_full:
                    r.prop(ob.nakan_mograph, "trail_frames", text="Trail Frames")
                r.prop(ob.nakan_mograph, "trail_full", toggle=True)
            for names in _GEN_CONTROLS[kind]:
                r = col.row(align=True)
                for nm in names:
                    v = marker.mod_input(m, nm)
                    if v is None:
                        missing = True
                        continue
                    r.prop(v, "value", text=nm)
            for names in _GEN_OPTIONAL[kind]:
                vs = [(nm, marker.mod_input(m, nm)) for nm in names]
                if any(v is not None for _, v in vs):
                    r = col.row(align=True)
                    for nm, v in vs:
                        if v is not None:
                            r.prop(v, "value", text=nm)
            if missing:
                box.label(text="Old version: recreate it", icon="ERROR")
            tube = marker.mod_input(m, "Tube")
            if tube is not None:
                box.prop(tube, "value", text="Tube")
                if tube.value:
                    draw_tube(box, gob, m)


class Sec_dynamics(_Sub):
    idname = "nmg_sec_dynamics"
    label = "Dynamics"
    default_closed = True

    def draw_header(self, context):
        self.layout.prop(active_output(context).nakan_mograph.dynamics, "enabled", text=self.label)

    def draw(self, context):
        ob = active_output(context)
        d = ob.nakan_mograph.dynamics
        layout = self.layout
        layout.active = d.enabled
        c = layout.column()
        c.prop(d, "gravity")
        row = c.row(align=True)
        row.prop(d, "floor", text="")
        sub = row.row(align=True); sub.active = d.floor
        sub.prop(d, "floor_object", text="")
        if d.floor and d.floor_object is None:
            c.prop(d, "floor_height")
        row = c.row(align=True)
        row.prop(d, "bounce"); row.prop(d, "friction")
        c.label(text="On Release")
        col = c.column(align=True)
        col.prop(d, "explode_speed"); col.prop(d, "random_speed"); col.prop(d, "spin")
        col.prop(d, "inherit")
        row = c.row(align=True)
        row.prop(d, "collide"); row.prop(d, "seed")
        draw_falloffs(c, d, "DYN")
        adv = c.column(align=True)
        adv.prop(d, "drag"); adv.prop(d, "substeps"); adv.prop(d, "collide_iterations"); adv.prop(d, "sleep_speed")


class Sec_bake(_Sub):
    idname = "nmg_sec_bake"
    label = "Bake"

    def draw(self, context):
        s = active_output(context).nakan_mograph
        layout = self.layout
        row = layout.row(align=True)
        row.prop(s, "bake_start")
        row.prop(s, "bake_end")
        layout.prop(s, "bake_force_per_frame")
        row = layout.row(align=True)
        row.scale_y = 1.3
        row.operator("nakan_mograph.bake", icon="REC")
        row.operator("nakan_mograph.clear_bake", icon="TRASH")


class Sec_output(_Sub):
    idname = "nmg_sec_output"
    label = "Output and Utilities"
    default_closed = True

    def draw(self, context):
        s = active_output(context).nakan_mograph
        layout = self.layout
        row = layout.row()
        row.label(text="Output to Geometry Nodes", icon="NODETREE")
        row.prop(s, "output_points", text="Points Only")
        layout.operator("nakan_mograph.add_reader", icon="GEOMETRY_NODES")
        layout.prop(s, "trail_frames", icon="CON_FOLLOWPATH")
        col = layout.column(align=True)
        col.label(text="Viewport Display", icon="RESTRICT_VIEW_OFF")
        col.row(align=True).prop(s, "display_mode", expand=True)
        col.prop(s, "display_percent", slider=True)
        col.prop(s, "show_weights", text="Weight Dots", toggle=True,
                 icon="HIDE_OFF" if s.show_weights else "HIDE_ON")
        col = layout.column(align=True)
        col.operator("nakan_mograph.refresh_source", icon="FILE_REFRESH")
        col.operator("nakan_mograph.toggle_original",
                     text="Show Original" if _source_hidden(s) else "Hide Original",
                     icon="HIDE_ON" if _source_hidden(s) else "HIDE_OFF")
        col.operator("nakan_mograph.realize", icon="OUTLINER_OB_GROUP_INSTANCE")


SECTIONS = (Sec_generator, Sec_effectors, Sec_dynamics, Sec_bake, Sec_output)

classes = (NMG_PT_main,)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
