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
    layout.row().prop(st, "clone_mode", expand=True)
    layout.prop(st, "clone_object" if st.clone_mode == "OBJECT" else "clone_collection", text="")
    if st.clone_mode == "COLLECTION":
        row = layout.row(align=True)
        row.prop(st, "variant", text="")
        if st.variant == "RANDOM":
            row.prop(st, "variant_seed")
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
        layout.label(text="Videos play as their first frame: use an image sequence", icon="ERROR")
    elif img.source == "SEQUENCE":
        layout.label(text="Image sequence: follows the frame (Empty's frame settings)", icon="SEQUENCE")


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
    row.label(text="Falloff" + ("" if len(owner.falloffs) else " (none: affects everything)"), icon="MOD_WARP")
    row.operator_menu_enum("nakan_mograph.falloff_add", "shape", text="", icon="ADD").target = target
    for i, f in enumerate(owner.falloffs):
        col = box.column(align=True)
        r = col.row(align=True)
        r.prop(f, "enabled", text="")
        r.prop(f, "shape", text="")
        if i > 0:
            r.prop(f, "blend", text="")
        op = r.operator("nakan_mograph.falloff_remove", text="", icon="X")
        op.target = target; op.index = i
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
            rr.prop(f, "noise_scale"); rr.prop(f, "noise_speed")
            col.prop(f, "noise_seed")
        elif f.shape == "RANDOM":
            col.prop(f, "noise_seed")
        elif f.shape == "CASCADE":
            col.row(align=True).prop(f, "cascade_mode", expand=True)
            if f.cascade_mode == "OFFSET":
                col.prop(f, "cascade_offset", slider=True)
                col.prop(f, "cascade_width", slider=True)
                col.prop(f, "cascade_reverse")
                rr = col.row(align=True)
                rr.prop(f, "contour", text="Shape")
                if f.contour == "CURVE":
                    _draw_curve(col, f)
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
        if temporal:
            col.label(text="Acts on the layers above · Bake/Live play from the start", icon="INFO")
        if f.shape == "ATTRIBUTE":
            col.prop(f, "attr_name", text="", icon="NODETREE")
            names = attribute_names(owner)
            if names:
                col.label(text="Available: " + ", ".join(names[:6]) + ("…" if len(names) > 6 else ""))
        if f.shape not in {"INFINITE", "RANDOM", "FORMULA", "FREEZE", "DECAY", "TEXTURE", "ATTRIBUTE", "GEOMETRY",
                           "CASCADE", "VERTEX_MAP", "CURVE"}:
            rr = col.row(align=True)
            rr.prop(f, "softness"); rr.prop(f, "invert", toggle=True)
        elif not temporal:
            col.prop(f, "invert", toggle=True)
        col.prop(f, "weight", text="Mix" if temporal else "Weight")
        if not temporal:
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
        if len(e.falloffs):
            c.label(text="Weight 0 = still; 1 = full Distance (sweep)", icon="INFO")
        return
    c.prop(e, "strength")
    _effs = list(e.id_data.nakan_mograph.effectors)
    _wn = runtime.weight_attr_names(_effs)[_effs.index(e)] if e in _effs else runtime.weight_attr_name(e.name)
    c.label(text=f"In Geometry Nodes: {_wn}"
                 + (" · progress" if e.kind == "INHERIT" else ""), icon="NODETREE")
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
        c.label(text="Follows the result of the effectors above it", icon="INFO")
    elif e.kind == "GN":
        c.template_ID(e, "node_group", new="nakan_mograph.gnfx_new")
        if e.node_group is None:
            c.label(text="Pick a node group or create a new one (a noise example)", icon="INFO")
        else:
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
            c.label(text="Points: position, rotation, scale, color, weight, rest_position, id", icon="INFO")
        row = c.row(align=True)
        row.prop(e, "affect_pos", toggle=True); row.prop(e, "affect_rot", toggle=True)
        row.prop(e, "affect_scale", toggle=True); row.prop(e, "affect_color", toggle=True, text="Color")
    elif e.kind == "INHERIT":
        c.row().prop(e, "inherit_mode", expand=True)
        if e.inherit_mode == "CHANNEL":
            c.prop(e, "inherit_channel")
            from . import runtime as _rtm
            ob_ = active_output(bpy.context)
            r_ = _rtm.peek(ob_) if ob_ is not None else None
            chans = sorted((r_.channels or {}).keys()) if r_ is not None else []
            if not chans:
                c.label(text="No channels: in Geometry Nodes, mark targets with Main off", icon="INFO")
            elif e.inherit_channel not in chans:
                c.label(text="Channels in the source: " + ", ".join(str(x) for x in chans), icon="ERROR")
            else:
                n_ = len(r_.channels[e.inherit_channel][0])
                c.label(text=f"Channel {e.inherit_channel}: {n_} targets · paired by ID", icon="LINKED")
        else:
            c.prop(e, "target", text="Object")
            if e.target is None:
                c.label(text="Another MoGraph object or a mesh (vertices)", icon="INFO")
            elif e.target.nakan_mograph.is_output:
                c.label(text="Clone i gets clone i of the other (repeats if there are fewer)", icon="LINKED")
            elif e.target.type == "MESH":
                c.label(text=f"Clone i goes to vertex i ({len(e.target.data.vertices)} vertices)",
                        icon="VERTEXSEL")
        row = c.row(align=True)
        row.prop(e, "affect_pos", toggle=True); row.prop(e, "affect_rot", toggle=True)
        row.prop(e, "affect_scale", toggle=True)
        c.label(text="Animate Strength or use a falloff for the transition", icon="INFO")
    elif e.kind == "TARGET":
        c.prop(e, "target")
        row = c.row(align=True)
        row.prop(e, "target_axis", expand=True)
        c.prop(e, "attract")
    elif e.kind == "SPLINE":
        c.prop(e, "target", text="Curve", icon="CURVE_DATA")
        if e.target is None:
            c.label(text="Pick a curve (any object with curve or line geometry)", icon="INFO")
        c.row().prop(e, "spline_mode", expand=True)
        if e.spline_mode == "STEP":
            row = c.row(align=True)
            row.prop(e, "spline_start"); row.prop(e, "spline_end")
        c.prop(e, "spline_offset")
        c.label(text="Per clone: a 'spline_offset' attribute in your GN adds to it", icon="INFO")
        row = c.row(align=True)
        row.prop(e, "spline_align")
        sub = row.row(align=True); sub.active = e.spline_align
        sub.prop(e, "target_axis", text="")
        row = c.row(align=True)
        row.prop(e, "affect_pos", toggle=True); row.prop(e, "affect_rot", toggle=True)
    elif e.kind == "GROUP":
        c.prop(e, "group_size")
        c.label(text="Its Strength and falloff multiply the effectors below it", icon="INFO")
    elif e.kind == "REEFFECTOR":
        c.prop(e, "re_range")
        row = c.row(align=True)
        row.prop(e, "affect_pos", toggle=True); row.prop(e, "affect_rot", toggle=True)
        row.prop(e, "affect_scale", toggle=True); row.prop(e, "affect_color", toggle=True, text="Color")
        c.label(text="Where its falloff is, the effectors above are undone", icon="INFO")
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
                c.label(text="One band per clone, low to high in ID order", icon="INFO")
            c.label(text="The level (0–1) multiplies the values below", icon="INFO")
        elif e.kind == "VOLUME":
            c.prop(e, "target", text="Mesh", icon="MESH_DATA")
            c.prop(e, "volume_edge")
            if e.target is not None and e.target.type != "MESH":
                c.label(text="The volume must be a mesh", icon="ERROR")
        if e.kind == "SHADER":
            c.template_ID(e, "image", open="image.open")
            _image_note(c, e.image)
            c.prop(e, "target", text="Projection")
            if e.target is None:
                c.label(text="No Empty: the image covers the clones seen from above", icon="INFO")
        elif e.kind == "FORMULA":
            c.prop(e, "formula", text="")
            from .engine import formula as _fm
            try:
                _fm.compile_formula(e.formula)
            except _fm.FormulaError as ex:
                c.label(text=str(ex), icon="ERROR")
        elif e.kind == "TIME":
            c.label(text="Values per second (from the start of the scene)", icon="TIME")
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
            row.prop(e, "noise_scale"); row.prop(e, "noise_speed")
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
            sc = context.scene.nakan_mograph
            src = context.object
            col = layout.column()
            col.label(text="Generate", icon="MOD_PARTICLE_INSTANCE")
            col.prop(sc, "source_type", text="")
            if sc.source_type == "COLLECTION":
                col.prop(sc, "source_collection", text="")
            else:
                col.label(text=(src.name if src else "Select an object"),
                          icon="OBJECT_DATA" if src else "INFO")
                if sc.source_type == "OBJECT" and src is not None:
                    from . import marker
                    m = marker.gn_modifier(src)
                    if m is not None:
                        if marker.has_marker(m.node_group):
                            col.label(text="Marked Geometry Nodes: only the marked instances become clones", icon="CHECKMARK")
                        else:
                            col.operator("nakan_mograph.add_marker", icon="NODETREE")
                if sc.source_type == "OBJECT" and src is not None and src.type == "CURVE":
                    col.prop(sc, "curve_points")
                    col.label(text="One clone per point along the curve", icon="CURVE_DATA")
                if sc.source_type == "POINTS":
                    draw_clone_settings(col, sc)
                elif sc.source_type == "FRACTURE":
                    draw_fracture(col, sc)
                elif sc.source_type == "TEXT":
                    col.prop(sc, "text_split", text="")
                    col.prop(sc, "text_fracture")
                    if sc.text_fracture:
                        cc = col.column(align=True)
                        cc.prop(sc, "cell_size"); cc.prop(sc, "max_pieces", text="Pieces per Part")
                        cc.prop(sc, "seed"); cc.prop(sc, "inner_material")
            row = col.row()
            row.scale_y = 1.4
            row.operator("nakan_mograph.generate", icon="PLAY")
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
        if not s.live and not runtime.showing_bake(ob):
            layout.label(text="Live is off: changes show after turning it on", icon="INFO")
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
                if push.budget_hit:
                    info2 += (" · " if info2 else "") + "Push cut short (time limit)"
                elif not push.converged:
                    info2 += (" · " if info2 else "") + f"{push.remaining_pairs} overlaps"
            if info2:
                col.label(text=info2)
            if st.get("fracture_seconds", 0) > 1.0:
                col.label(text="Slow: fewer pieces or a bigger Voxel", icon="INFO")


class _Sub:
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = CATEGORY
    bl_parent_id = "NMG_PT_main"

    @classmethod
    def poll(cls, context):
        return active_output(context) is not None


class NMG_PT_generator(_Sub, bpy.types.Panel):
    bl_idname = "NMG_PT_generator"
    bl_label = "Generator"
    bl_options = {"DEFAULT_CLOSED"}

    def draw_header_preset(self, context):
        s = active_output(context).nakan_mograph
        names = {"OBJECT": "Object / GN", "COLLECTION": "Collection", "POINTS": "Points (Cloner)",
                 "TEXT": "Text / Logo"}
        kind = names.get(s.source_type, "")
        if s.source_type == "OBJECT" and s.pieces_collection is not None and s.pieces_collection.get("nmg_curve"):
            kind = "Curve"
        elif s.source_type == "OBJECT" and s.pieces_collection is not None and "nmg_native_key" in s.pieces_collection:
            kind = "Fracture"
        elif s.source_type == "OBJECT" and s.source_object is not None and s.source_object.modifiers.get("NMG Fracture"):
            kind = "Fracture (node group)"
        self.layout.label(text=kind)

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
                    layout.label(text=f"Mark node in Geometry Nodes · {n} marked instances", icon="CHECKMARK")
                else:
                    layout.operator("nakan_mograph.add_marker", icon="NODETREE")
        if s.source_type == "POINTS":
            draw_clone_settings(layout, s)
        from . import source as _src
        if _src.is_curve_source(s):
            layout.prop(s, "curve_points")
            layout.label(text="The line is the Tracer object · Inheritance to a curve morphs it", icon="INFO")
        if s.source_type == "TEXT":
            t = s.text
            layout.prop(t, "split")
            layout.prop(t, "fracture_parts")
            if t.fracture_parts:
                cc = layout.column(align=True)
                cc.prop(s.fracture, "cell_size"); cc.prop(s.fracture, "max_pieces", text="Pieces per Part")
                cc.prop(s.fracture, "seed"); cc.prop(s.fracture, "gap"); cc.prop(s.fracture, "inner_material")
            layout.label(text=f"{s.get('nmg_parts', 0)} parts · edit the original text",
                         icon="FONT_DATA")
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
                layout.label(text="Open mesh: turn on Watertight", icon="INFO")


class NMG_PT_effectors(_Sub, bpy.types.Panel):
    bl_idname = "NMG_PT_effectors"
    bl_label = "Effectors"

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
            layout.label(text="+ Push Apart, Plain, Random, Noise, Step, Target, Delay, Spring", icon="INFO")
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
}
_TUBE_CONTROLS = (("Scale", "Profile Resolution"), ("Tip Radius", "Taper Shape"), ("Twist", "Rotation"),
                  ("Caps", "Shade Smooth"))


class NMG_PT_generators(_Sub, bpy.types.Panel):
    bl_idname = "NMG_PT_generators"
    bl_label = "Tracer and MoSpline"

    def draw_header_preset(self, context):
        row = self.layout.row(align=True)
        row.operator("nakan_mograph.add_tracer", text="", icon="CURVE_BEZCURVE")
        row.operator("nakan_mograph.add_mospline", text="", icon="CURVE_PATH")

    def draw(self, context):
        from . import marker
        layout = self.layout
        ob = active_output(context)
        gens = marker.generators_of(ob)
        if not gens:
            row = layout.row(align=True)
            row.operator("nakan_mograph.add_tracer", text="Tracer", icon="CURVE_BEZCURVE")
            row.operator("nakan_mograph.add_mospline", text="MoSpline", icon="CURVE_PATH")
            layout.label(text="Lines drawn from the clones (separate objects)", icon="INFO")
            return
        for gob, kind, m in gens:
            box = layout.box()
            row = box.row(align=True)
            row.prop(m, "show_viewport", text="", emboss=False)
            row.prop(m, "show_render", text="", emboss=False)
            row.label(text=gob.name, icon="CURVE_BEZCURVE" if kind == "TRACER" else "CURVE_PATH")
            row.operator("nakan_mograph.generator_select", text="", icon="RESTRICT_SELECT_OFF", emboss=False).name = gob.name
            row.operator("nakan_mograph.generator_remove", text="", icon="X", emboss=False).name = gob.name
            col = box.column(align=True)
            missing = False
            rows = list(_GEN_CONTROLS[kind])
            tube = marker.mod_input(m, "Tube")
            if tube is not None:
                rows.append(("Tube",))
                if tube.value:
                    rows += list(_TUBE_CONTROLS)
            for names in rows:
                r = col.row(align=True)
                for nm in names:
                    v = marker.mod_input(m, nm)
                    if v is None:
                        missing = True
                        continue
                    r.prop(v, "value", text=nm)
            if tube is not None and tube.value:
                box.label(text="More tube settings (profile, caps, UV) on its modifier", icon="MODIFIER")
            if missing:
                box.label(text="Older object: its settings are inside the node (recreate it to get them here)",
                          icon="INFO")


class NMG_PT_dynamics(_Sub, bpy.types.Panel):
    bl_idname = "NMG_PT_dynamics"
    bl_label = "Dynamics"
    bl_options = {"DEFAULT_CLOSED"}

    def draw_header(self, context):
        self.layout.prop(active_output(context).nakan_mograph.dynamics, "enabled", text="")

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
        c.label(text=("Falls when the falloff passes (weight ≥ 0.5)" if len(d.falloffs)
                      else "No falloff: everything falls from the first frame"), icon="INFO")
        adv = c.column(align=True)
        adv.prop(d, "drag"); adv.prop(d, "substeps"); adv.prop(d, "collide_iterations"); adv.prop(d, "sleep_speed")


class NMG_PT_bake(_Sub, bpy.types.Panel):
    bl_idname = "NMG_PT_bake"
    bl_label = "Bake"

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


class NMG_PT_output(_Sub, bpy.types.Panel):
    bl_idname = "NMG_PT_output"
    bl_label = "Output and Utilities"
    bl_options = {"DEFAULT_CLOSED"}

    def draw(self, context):
        s = active_output(context).nakan_mograph
        layout = self.layout
        row = layout.row()
        row.label(text="Output to Geometry Nodes", icon="NODETREE")
        row.prop(s, "output_points", text="Points Only")
        layout.operator("nakan_mograph.add_reader", icon="GEOMETRY_NODES")
        layout.prop(s, "trail_frames", icon="CON_FOLLOWPATH")
        col = layout.column(align=True)
        col.label(text="Viewport Display (render is always full)", icon="RESTRICT_VIEW_OFF")
        col.row(align=True).prop(s, "display_mode", expand=True)
        col.prop(s, "display_percent", slider=True)
        col = layout.column(align=True)
        col.label(text="Or in Geometry Nodes: Shift+A > MoGraph > Read Clones / Clone Info", icon="INFO")
        col.label(text="Per clone: color, clone_index, clone_id, piece_index, rest_position,")
        col.label(text="offset, velocity, speed, progress, w_<effector> + your GN attributes")
        col = layout.column(align=True)
        col.operator("nakan_mograph.refresh_source", icon="FILE_REFRESH")
        col.operator("nakan_mograph.toggle_original",
                     text="Show Original" if _source_hidden(s) else "Hide Original",
                     icon="HIDE_ON" if _source_hidden(s) else "HIDE_OFF")
        col.operator("nakan_mograph.realize", icon="OUTLINER_OB_GROUP_INSTANCE")
        col = layout.column(align=True)
        col.label(text="The 'MoGraph Output (automatic)' modifier is", icon="MODIFIER")
        col.label(text="managed by the add-on: no need to edit it")
        col.label(text="Empties, tracers and MoSplines go to the Helpers collection")


classes = (NMG_PT_main, NMG_PT_generator, NMG_PT_effectors, NMG_PT_generators, NMG_PT_dynamics, NMG_PT_bake,
           NMG_PT_output)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
