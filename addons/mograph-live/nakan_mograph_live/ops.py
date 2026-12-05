import time
import bpy
import numpy as np
from mathutils import Matrix, Quaternion, Vector

from . import output, runtime, source, overlay


def active_output(context):
    ob = context.object
    if ob is not None and ob.nakan_mograph.is_output:
        return ob
    return None


def _set_source_hidden(s, hidden):
    if s.source_type in {"OBJECT", "POINTS", "TEXT"} and s.source_object:
        so = s.source_object
        so.hide_render = hidden
        try:
            so.hide_set(hidden)
        except RuntimeError:
            so.hide_viewport = hidden
    elif s.source_type == "COLLECTION" and s.source_collection:
        s.source_collection.hide_viewport = hidden
        s.source_collection.hide_render = hidden


def _move_to_helpers(out_ob, src):
    """Põe o objeto original na collection de helpers do MoGraph (tira das outras collections da cena).
    Não mexe se ele já for helper de outro MoGraph ou estiver numa collection de outra cena."""
    if any(c.get("nmg_helpers_of") for c in src.users_collection):
        return
    scene_colls = {c for c in bpy.context.scene.collection.children_recursive} | {bpy.context.scene.collection}
    if any(c not in scene_colls for c in src.users_collection):
        return
    coll = output.helpers_collection(out_ob)
    if src.name not in coll.objects:
        coll.objects.link(src)
    for c in list(src.users_collection):
        if c != coll:
            c.objects.unlink(src)


def _source_hidden(s):
    if s.source_type in {"OBJECT", "POINTS", "TEXT"} and s.source_object:
        return s.source_object.hide_render
    if s.source_type == "COLLECTION" and s.source_collection:
        return s.source_collection.hide_render
    return False


def _coll_contains(parent, child):
    if parent == child:
        return True
    return any(_coll_contains(c, child) for c in parent.children)


# ------------------------------------------------------------------ Gerar
class NMG_OT_generate(bpy.types.Operator):
    bl_idname = "nakan_mograph.generate"
    bl_label = "Generate"
    bl_description = ("Creates a MoGraph object from the pieces of the active object or the objects of a collection. "
                      "The original stays untouched (it is only hidden)")
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        sc = context.scene.nakan_mograph
        if sc.source_type == "TEXT":
            src = context.object
            if src is None or src.type not in {"FONT", "CURVE", "MESH"} or src.nakan_mograph.is_output:
                self.report({"ERROR"}, "Select a Text object (or the curve or mesh of the logo).")
                return {"CANCELLED"}
            from . import textgen
            ob, dt = textgen.create_output(context, src)
            n = len(ob.nakan_mograph.pieces_collection.objects)
            self.report({"INFO"}, f"{ob.nakan_mograph.get('nmg_parts', n)} parts · {n} clones · {dt or 0:.2f} s")
            runtime.mark_dirty(ob, user_edit=False)
            return {"FINISHED"}
        if sc.source_type == "FRACTURE":
            # a fratura é só mais um tipo de gerador
            with context.temp_override(object=context.object, active_object=context.object):
                return bpy.ops.nakan_mograph.fracture("EXEC_DEFAULT")
        t0 = time.perf_counter()
        target_coll = context.collection or context.scene.collection
        if sc.source_type == "OBJECT":
            src = context.object
            if src is None or src.nakan_mograph.is_output:
                self.report({"ERROR"}, "Select the object with the pieces (not a MoGraph object).")
                return {"CANCELLED"}
            name = f"{src.name}_MoGraph"
            frame = src.matrix_world.copy()
            dg = context.evaluated_depsgraph_get()
            curve_src = src.type == "CURVE" and not source.has_instances(src, dg)
            vert_src = False
            if src.type == "MESH" and not curve_src and not source.has_instances(src, dg):
                ev = src.evaluated_get(dg)
                me_ = ev.to_mesh()
                try:
                    vert_src = me_ is not None and len(me_.vertices) > 0
                finally:
                    ev.to_mesh_clear()
                # Geometry Nodes que saem só com pontos (nuvem de pontos): cada ponto é um clone
                vert_src = vert_src or source.read_points(src, dg) is not None
            if vert_src:
                # mesh: cada vértice é um clone e os effectors deformam a malha (partes soltas: Generators > Parts)
                pcoll = bpy.data.collections.new(f"NMG_{name}_pieces")
                pcoll["nmg_vertices"] = True
                pcoll.objects.link(source.curve_dot_object())
            elif curve_src:
                # curva: cada clone é um ponto ao longo dela (para Tracer, Inheritance, MoSpline…)
                pcoll = bpy.data.collections.new(f"NMG_{name}_pieces")
                pcoll["nmg_curve"] = True
                pcoll.objects.link(source.curve_dot_object())
            elif source.has_instances(src, dg):
                # instâncias (GN / Fracture): lidas ao vivo, pedaços criados sob demanda
                pcoll = bpy.data.collections.new(f"NMG_{name}_pieces")
            else:
                try:
                    pieces = source.extract_island_pieces(context, src)
                except RuntimeError as e:
                    self.report({"ERROR"}, str(e))
                    return {"CANCELLED"}
                pcoll = source.build_piece_collection(name, pieces, frame)
            if src.users_collection:
                target_coll = src.users_collection[0]
        elif sc.source_type == "POINTS":
            src = context.object
            if src is None or src.nakan_mograph.is_output:
                self.report({"ERROR"}, "Select the object with the points (Geometry Nodes, mesh or curve).")
                return {"CANCELLED"}
            if not source.clone_targets(sc):
                self.report({"ERROR"}, "Choose the object or collection to clone.")
                return {"CANCELLED"}
            if source.read_points(src, context.evaluated_depsgraph_get()) is None:
                self.report({"ERROR"}, "The object has no points.")
                return {"CANCELLED"}
            name = f"{src.name}_Clones"
            frame = src.matrix_world.copy()
            pcoll = bpy.data.collections.new(f"NMG_{name}_pieces")
            if src.users_collection:
                target_coll = src.users_collection[0]
        else:
            src_coll = sc.source_collection
            if src_coll is None or not src_coll.all_objects:
                self.report({"ERROR"}, "Choose a collection with objects.")
                return {"CANCELLED"}
            name = f"{src_coll.name}_MoGraph"
            frame = Matrix.Identity(4)
            pcoll = source.link_collection_objects(name, src_coll)
            if not pcoll.objects:
                bpy.data.collections.remove(pcoll)
                self.report({"ERROR"}, "The collection has no objects with geometry.")
                return {"CANCELLED"}
            # a saída não pode ficar dentro da collection que vai ser ocultada
            if _coll_contains(src_coll, target_coll):
                target_coll = context.scene.collection

        ob = output.create_output_object(name, pcoll, target_coll, frame)
        s = ob.nakan_mograph
        s.source_type = sc.source_type
        if sc.source_type == "POINTS":
            s.source_object = src
            for k in ("clone_mode", "clone_object", "clone_collection", "variant", "variant_seed", "align_normal"):
                setattr(s, k, getattr(sc, k))
        elif sc.source_type == "OBJECT":
            s.source_object = src
            s.curve_points = sc.curve_points
            for k in s.fracture.bl_rna.properties.keys():
                if k not in {"rna_type", "name"}:
                    setattr(s.fracture, k, getattr(sc, k))
        else:
            s.source_collection = sc.source_collection
        s.bake_start = context.scene.frame_start
        s.bake_end = context.scene.frame_end
        if sc.source_type in {"OBJECT", "POINTS", "TEXT"} and src is not None:
            _move_to_helpers(ob, src)          # o original fica junto, em "<MoGraph> Helpers"
        nulls = s.pieces_collection is not None and s.pieces_collection.get("nmg_nulls")
        if sc.source_type != "POINTS" and not nulls:   # o emissor de pontos e os nulls continuam visíveis
            _set_source_hidden(s, True)
        if s.pieces_collection is not None and (
                (sc.source_type == "OBJECT" and s.pieces_collection.get("nmg_curve"))
                or (sc.source_type == "COLLECTION" and s.pieces_collection.get("nmg_nulls"))):
            # curva: os clones são pontos invisíveis; a linha é o Tracer, criado junto
            try:
                runtime.mark_dirty(ob, user_edit=False)
                runtime.write_live(ob)
                with context.temp_override(object=ob, active_object=ob):
                    bpy.ops.nakan_mograph.add_tracer()
            except Exception as e:
                print("Nakan MoGraph Live: tracer for curve", e)
        for o in context.selected_objects:
            o.select_set(False)
        context.view_layer.objects.active = ob
        ob.select_set(True)
        runtime.write_live(ob)
        n = len(runtime.rt(ob).pipeline.clones)
        if n == 1 and sc.source_type == "OBJECT" and not source.is_vertex_source(s):
            self.report({"WARNING"}, "Only 1 clone: the object has no pieces. Use 'Fracture' to break it.")
        else:
            self.report({"INFO"}, f"{n} clones in {time.perf_counter() - t0:.2f} s")
        return {"FINISHED"}


# ------------------------------------------------------------------ Bake
def _anim_paths(idd):
    """data_paths animados de um ID (Blender 5.x: actions com slots/camadas)."""
    ad = getattr(idd, "animation_data", None)
    paths = set()
    if not ad:
        return paths
    for d in ad.drivers:
        paths.add(d.data_path)
    act = ad.action
    if act is None:
        return paths
    fcs = []
    try:
        slot = ad.action_slot
        for layer in act.layers:
            for strip in layer.strips:
                cb = strip.channelbag(slot) if slot else None
                if cb:
                    fcs.extend(cb.fcurves)
    except AttributeError:
        fcs = list(getattr(act, "fcurves", []))
    for fc in fcs:
        paths.add(fc.data_path)
    return paths


def _gn_or_anim(o):
    """Objeto que pode mudar sozinho no tempo (animado, com GN/modificadores animados, parent)."""
    return bool(o.animation_data or o.constraints or o.parent is not None or
                any(m.type == "NODES" for m in getattr(o, "modifiers", [])) or
                (getattr(o, "data", None) is not None and getattr(o.data, "animation_data", None)))


def needs_per_frame(ob, _seen=None):
    s = ob.nakan_mograph
    _seen = set() if _seen is None else _seen
    _seen.add(ob.name)
    if s.bake_force_per_frame or s.dynamics.enabled:
        return True
    if any(p.startswith("nakan_mograph") for p in _anim_paths(ob)):
        return True
    if s.source_type == "COLLECTION" and s.pieces_collection:
        for o in s.pieces_collection.objects:
            p = o
            while p is not None:
                if p.animation_data or p.constraints:
                    return True
                p = p.parent
    # Empties de falloff / alvos animados, ou ruído animado
    from . import runtime as _rt
    for nm in _rt.watched_names(ob):
        o = bpy.data.objects.get(nm)
        while o is not None:
            if o.animation_data or o.constraints:
                return True
            o = o.parent
    from .engine.formula import uses_time
    for e in s.effectors:
        if not e.enabled:
            continue
        if e.kind == "TIME" or (e.kind == "FORMULA" and uses_time(e.formula)):
            return True
        if e.kind == "SOUND" and e.sound is not None:
            return True
        if e.kind == "SHADER" and e.image is not None and e.image.source in {"SEQUENCE", "MOVIE"}:
            return True
        if e.kind in {"SPLINE", "VOLUME"} and e.target is not None and _gn_or_anim(e.target):
            return True
        if e.kind == "INHERIT" and e.target is not None and e.target.nakan_mograph.is_output \
                and e.target.name not in _seen and needs_per_frame(e.target, _seen):
            return True
        for f in e.falloffs:
            if not f.enabled:
                continue
            if f.shape in {"FREEZE", "DECAY"} or (f.shape == "CASCADE" and f.cascade_mode == "FRAMES") \
                    or (f.shape == "FORMULA" and uses_time(f.formula)):
                return True
            if f.shape == "TEXTURE" and f.image is not None and f.image.source in {"SEQUENCE", "MOVIE"}:
                return True
            if f.shape in {"VERTEX_MAP", "CURVE", "GEOMETRY"} and f.empty is not None and _gn_or_anim(f.empty):
                return True
    return False


def has_stateful(ob):
    return any(e.enabled and (e.kind in {"DELAY", "SPRING"} or
                              any(f.enabled and f.shape in {"FREEZE", "DECAY"} for f in e.falloffs))
               for e in ob.nakan_mograph.effectors)


def _slots(Ps, Rs, Ss, Is, Cs, IDs, As):
    """Junta frames com quantidades diferentes: cada ID ganha um lugar fixo (slot).
    Frames em que o clone não existe ficam 'mortos' e copiam o valor vivo mais próximo
    (o motion blur não puxa lixo). Retorna arrays (F, U, …), alive (F, U) e extras."""
    F = len(Ps)
    same = all(len(p) == len(Ps[0]) for p in Ps) and all(np.array_equal(i, IDs[0]) for i in IDs)
    if same:
        n = len(Ps[0])
        extra = {}
        for k in As[0]:
            if all(k in a and len(a[k]) == n for a in As):
                extra[k] = np.stack([a[k] for a in As])
        return (np.stack(Ps), np.stack(Rs), np.stack(Ss), np.stack(Is), np.stack(Cs), np.ones((F, n), bool), extra)
    U = np.unique(np.concatenate(IDs))
    nU = len(U)
    alive = np.zeros((F, nU), bool)
    P = np.zeros((F, nU, 3)); R = np.zeros((F, nU, 4)); R[..., 0] = 1.0; S = np.ones((F, nU, 3))
    I = np.zeros((F, nU), np.int32); C = np.ones((F, nU, Cs[0].shape[-1] if F else 4))
    keys = set().union(*[a.keys() for a in As]) if As else set()
    E = {}
    for f in range(F):
        slot = np.searchsorted(U, IDs[f])
        alive[f, slot] = True
        P[f, slot] = Ps[f]; R[f, slot] = Rs[f]; S[f, slot] = Ss[f]; I[f, slot] = Is[f]; C[f, slot] = Cs[f]
        for k in keys:
            v = As[f].get(k)
            if v is None or len(v) != len(slot):
                continue
            if k not in E:
                E[k] = np.zeros((F, nU) + v.shape[1:], v.dtype)
            E[k][f, slot] = v
    # preencher frames mortos com o vivo mais próximo (antes, senão depois)
    for arr in [P, R, S, I, C] + list(E.values()):
        last = None
        for f in range(F):
            if last is not None:
                m = ~alive[f]
                arr[f][m] = arr[last][m]
            last = f
        for f in range(F - 2, -1, -1):
            m = ~alive[f] & alive[f + 1]
            arr[f][m] = arr[f + 1][m]
    return P, R, S, I, C, alive, E


class NMG_OT_bake(bpy.types.Operator):
    bl_idname = "nakan_mograph.bake"
    bl_label = "Bake"
    bl_description = ("Evaluates the stack frame by frame and stores the result in the .blend. The timeline plays light"
                      " and render farms render without the add-on. Esc cancels")

    _timer = None

    @classmethod
    def poll(cls, context):
        return active_output(context) is not None and not runtime.baking

    def invoke(self, context, event):
        return self.execute(context) if context.window is None else self._start_modal(context)

    def _setup(self, context):
        ob = active_output(context)
        s = ob.nakan_mograph
        r = runtime.rt(ob)
        if r.fracture_dirty:
            runtime.apply_fracture(ob)
            r.fracture_dirty = False
        self.ob_name = ob.name
        self.scene = context.scene
        self.orig_frame = context.scene.frame_current
        self.start = s.bake_start
        self.end = max(s.bake_end, s.bake_start)
        runtime.baking = True
        self.source_animated = self._probe_source(ob)
        self.per_frame = needs_per_frame(ob) or self.source_animated
        self.frames = list(range(self.start, self.end + 1)) if self.per_frame else [self.start]
        self.k = 0
        self.P, self.R, self.S, self.I, self.C, self.ID, self.A = [], [], [], [], [], [], []
        self.scene.frame_set(self.start)
        runtime.ensure_pipeline(ob, force=True)
        r.pipeline.reset_temporal()
        r.pipeline.reset_history()
        r.hist_invalid = False
        r.pos_hist = {}

    def _probe_source(self, ob):
        """A fonte muda no tempo? Compara os clones no início, meio e fim."""
        s = ob.nakan_mograph
        snaps = []
        for f in sorted({self.start, (self.start + self.end) // 2, self.end}):
            self.scene.frame_set(f)
            c, _ = source.build_clones(ob, bpy.context.evaluated_depsgraph_get())
            snaps.append(c)
        a = snaps[0]
        for b in snaps[1:]:
            if len(a) != len(b):
                return True                    # quantidade muda: animado (slots por ID no bake)
            if not (np.allclose(a.rest_pos, b.rest_pos) and np.allclose(a.rest_rot, b.rest_rot)
                    and np.allclose(a.rest_scale, b.rest_scale)):
                return True
            # alvos dos canais (Inheritance → Canal da fonte) animados no GN
            ca, cb = getattr(a, "channels", {}) or {}, getattr(b, "channels", {}) or {}
            if ca.keys() != cb.keys():
                return True
            for k in ca:
                if len(ca[k][1]) != len(cb[k][1]) or not (np.allclose(ca[k][1], cb[k][1])
                                                          and np.allclose(ca[k][2], cb[k][2])
                                                          and np.allclose(ca[k][3], cb[k][3])):
                    return True
        return False

    def _step(self, budget):
        t0 = time.perf_counter()
        ob = bpy.data.objects[self.ob_name]
        r = runtime.rt(ob)
        while self.k < len(self.frames):
            f = self.frames[self.k]
            if self.per_frame:
                self.scene.frame_set(f)
                if self.source_animated:
                    r.source_dirty = True
            n_before = len(r.pipeline.clones) if r.pipeline else None
            pos, rot, scl = runtime.evaluate(ob, warm=True)
            self.P.append(pos); self.R.append(rot); self.S.append(scl)
            self.ID.append(np.asarray(getattr(r.pipeline.clones, "ids", np.arange(len(pos)))).copy())
            self.A.append({k: np.asarray(v).copy() for k, v in runtime.passthrough(r, ob).items()})
            self.I.append(runtime.piece_index(ob).copy())
            lc = runtime.color_rgba(r, len(pos))
            self.C.append(np.tile([1.0, 1.0, 1.0, 0.0], (len(pos), 1)) if lc is None else lc.copy())
            self.k += 1
            if budget is not None and time.perf_counter() - t0 > budget:
                break
        return self.k >= len(self.frames)

    def _commit(self, context):
        ob = bpy.data.objects[self.ob_name]
        s = ob.nakan_mograph
        if s.bake_mesh is None:
            s.bake_mesh = output.new_data_mesh(f"NMG_{ob.name}_bake")
        P, R, S, I, C, alive, extra = _slots(self.P, self.R, self.S, self.I, self.C, self.ID, self.A)
        extra = {k: v.reshape((-1,) + v.shape[2:]) for k, v in extra.items()}
        output.write_frames(s.bake_mesh, P, R, S, I, C, extra, alive)
        s.is_baked = True
        s.bake_stale = False
        s.baked_start = self.start
        s.baked_count = len(self.frames)
        runtime.show_bake(ob)
        self._cleanup(context)
        return len(self.frames)

    def _cleanup(self, context):
        runtime.baking = False
        if getattr(self, "scene", None) is not None:
            self.scene.frame_set(self.orig_frame)
        if self._timer is not None:
            context.window_manager.event_timer_remove(self._timer)
            self._timer = None
        try:
            context.window_manager.progress_end()
        except Exception:
            pass
        overlay.redraw_all()

    def execute(self, context):
        try:
            self._setup(context)
            self._step(None)
        except Exception as e:
            self._cleanup(context)
            self.report({"ERROR"}, f"Bake: {e}")
            return {"CANCELLED"}
        n = self._commit(context)
        self.report({"INFO"}, f"Bake: {n} frame(s)")
        return {"FINISHED"}

    def _start_modal(self, context):
        try:
            self._setup(context)
        except Exception as e:
            self._cleanup(context)
            self.report({"ERROR"}, f"Bake: {e}")
            return {"CANCELLED"}
        context.window_manager.progress_begin(0, len(self.frames))
        self._timer = context.window_manager.event_timer_add(0.001, window=context.window)
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if event.type == "ESC" and event.value == "PRESS":
            self._cleanup(context)
            ob = bpy.data.objects.get(self.ob_name)
            if ob is not None and ob.nakan_mograph.is_baked:
                runtime.show_bake(ob)
            self.report({"WARNING"}, "Bake canceled")
            return {"CANCELLED"}
        if event.type == "TIMER":
            try:
                done = self._step(0.05)
            except Exception as e:
                self._cleanup(context)
                self.report({"ERROR"}, f"Bake: {e}")
                return {"CANCELLED"}
            context.window_manager.progress_update(self.k)
            if done:
                n = self._commit(context)
                self.report({"INFO"}, f"Bake: {n} frame(s)" + ("" if self.per_frame else
                            " (nothing animated: 1 frame covers the whole timeline)"))
                return {"FINISHED"}
            return {"RUNNING_MODAL"}
        return {"RUNNING_MODAL"}


class NMG_OT_clear_bake(bpy.types.Operator):
    bl_idname = "nakan_mograph.clear_bake"
    bl_label = "Clear Bake"
    bl_description = "Deletes the bake and goes back to the live result"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        ob = active_output(context)
        return ob is not None and ob.nakan_mograph.is_baked

    def execute(self, context):
        ob = active_output(context)
        s = ob.nakan_mograph
        me = s.bake_mesh
        s.is_baked = False
        s.bake_stale = False
        s.baked_count = 0
        s.bake_mesh = None
        runtime.write_live(ob)
        if me is not None and me.users <= 1:
            bpy.data.meshes.remove(me)
        return {"FINISHED"}


# ------------------------------------------------------------------ outros
class NMG_OT_refresh_source(bpy.types.Operator):
    bl_idname = "nakan_mograph.refresh_source"
    bl_label = "Refresh Source"
    bl_description = "Re-reads the source objects or pieces (positions, sizes and new objects in the collection)"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return active_output(context) is not None

    def execute(self, context):
        ob = active_output(context)
        s = ob.nakan_mograph
        if s.source_type == "COLLECTION" and s.source_collection and s.pieces_collection:
            pc = s.pieces_collection
            for o in list(pc.objects):
                if o.name not in s.source_collection.all_objects:
                    pc.objects.unlink(o)
            for o in s.source_collection.all_objects:
                if o.name not in pc.objects and source.is_clonable(o):
                    pc.objects.link(o)
        if s.pieces_collection is not None and "nmg_sig" in s.pieces_collection:
            del s.pieces_collection["nmg_sig"]
        if s.source_type == "TEXT":
            from . import textgen
            textgen.regenerate(ob, force=True)
        runtime.ensure_pipeline(ob, force=True)
        if not s.is_baked or runtime.is_live(ob):
            runtime.write_live(ob)
        self.report({"INFO"}, f"{len(runtime.rt(ob).pipeline.clones)} clones")
        return {"FINISHED"}


class NMG_OT_toggle_original(bpy.types.Operator):
    bl_idname = "nakan_mograph.toggle_original"
    bl_label = "Show/Hide Original"
    bl_description = "Shows or hides the original object or collection"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return active_output(context) is not None

    def execute(self, context):
        s = active_output(context).nakan_mograph
        _set_source_hidden(s, not _source_hidden(s))
        return {"FINISHED"}


class NMG_OT_realize(bpy.types.Operator):
    bl_idname = "nakan_mograph.realize"
    bl_label = "Realize"
    bl_description = ("Turns the current frame into real objects in a new collection (the meshes are shared with the "
                      "pieces)")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return active_output(context) is not None

    def execute(self, context):
        ob = active_output(context)
        s = ob.nakan_mograph
        if s.is_baked and not runtime.is_live(ob):
            n = len(s.bake_mesh.vertices) // max(s.baked_count, 1)
            data = output.read_frame(s.bake_mesh, n, context.scene.frame_current - s.baked_start)
        else:
            data = output.read_frame(s.live_mesh, len(s.live_mesh.vertices), 0)
        if data is None:
            self.report({"ERROR"}, "Nothing to realize.")
            return {"CANCELLED"}
        pos, rot, scl, ind = data
        objs = source.ordered_objects(s.pieces_collection)
        coll = bpy.data.collections.new(f"{ob.name}_Realized")
        (ob.users_collection[0] if ob.users_collection else context.scene.collection).children.link(coll)
        mw = ob.matrix_world
        for k in range(len(pos)):
            src = objs[int(ind[k]) % len(objs)]
            new = src.copy()
            new.parent = None
            local = Matrix.LocRotScale(Vector(pos[k]), Quaternion(rot[k]), Vector(scl[k]))
            new.matrix_world = mw @ local
            new.name = f"{ob.name}_{k:04d}"
            coll.objects.link(new)
        ob.hide_set(True)
        self.report({"INFO"}, f"{len(pos)} objects in '{coll.name}'")
        return {"FINISHED"}


# ------------------------------------------------------------------ Apply (entende a fonte sozinho)
def detect_source(ob, depsgraph):
    """O que o Apply vai fazer com este objeto: (tipo do Generate, texto para o painel)."""
    if ob is None:
        return None, "Select an object or right-click a collection"
    if ob.nakan_mograph.is_output:
        return None, "Already a MoGraph"
    if ob.type == "FONT":
        return "TEXT", "Clone Each Letter"
    if source.has_instances(ob, depsgraph):
        from . import marker
        m = marker.gn_modifier(ob)
        if m is not None and marker.has_marker(m.node_group):
            return "OBJECT", "Clone Marked Instances"
        return "OBJECT", "Clone Each Instance"
    if ob.type == "CURVE":
        return "OBJECT", "Clone Along Curve"
    if ob.type == "MESH":
        ev = ob.evaluated_get(depsgraph)
        try:
            gs = bpy.types.GeometrySet.from_evaluated_object(ev)
            only_points = (gs.mesh is None or not len(gs.mesh.vertices)) and gs.pointcloud is not None \
                and len(gs.pointcloud.points) > 0
        except Exception:
            only_points = False
        return "OBJECT", "Clone Each Point" if only_points else "Deform Vertices"
    return "OBJECT", "Clone Object"


class NMG_OT_apply(bpy.types.Operator):
    bl_idname = "nakan_mograph.apply"
    bl_label = "Apply"
    bl_description = ("Turns the active object into a MoGraph, choosing the source by itself: Geometry Nodes instances, "
                      "a text (letters), a curve (points along it) or a mesh (its vertices: the effectors deform it). "
                      "Fracture, Cloner, Parts, Tracer, MoSpline and Trail are added after, in Generators")
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        ob = context.object
        from .fracture import output_for
        if ob is not None and not ob.nakan_mograph.is_output:
            existing = output_for(ob)
            if existing is not None:
                for o in context.selected_objects:
                    o.select_set(False)
                context.view_layer.objects.active = existing
                existing.select_set(True)
                self.report({"INFO"}, f"'{ob.name}' already has a MoGraph: {existing.name}")
                return {"FINISHED"}
        kind, why = detect_source(ob, context.evaluated_depsgraph_get())
        if kind is None:
            self.report({"ERROR"}, why)
            return {"CANCELLED"}
        sc = context.scene.nakan_mograph
        old = sc.source_type
        sc.source_type = kind
        try:
            return bpy.ops.nakan_mograph.generate("EXEC_DEFAULT")
        finally:
            sc.source_type = old


class NMG_OT_apply_collection(bpy.types.Operator):
    bl_idname = "nakan_mograph.apply_collection"
    bl_label = "MoGraph Apply"
    bl_description = "Turns the objects of this collection into a MoGraph (one clone per object)"
    bl_options = {"REGISTER", "UNDO"}

    def execute(self, context):
        coll = getattr(context, "collection", None)
        if coll is None or coll == context.scene.collection:
            alc = context.view_layer.active_layer_collection
            coll = alc.collection if alc is not None else None
        if coll is None or coll == context.scene.collection:
            self.report({"ERROR"}, "Right-click a collection in the Outliner")
            return {"CANCELLED"}
        sc = context.scene.nakan_mograph
        old_t, old_c = sc.source_type, sc.source_collection
        sc.source_type = "COLLECTION"
        sc.source_collection = coll
        try:
            for o in context.selected_objects:
                o.select_set(False)
            return bpy.ops.nakan_mograph.generate("EXEC_DEFAULT")
        finally:
            sc.source_type = old_t
            sc.source_collection = old_c


def _outliner_menu(self, context):
    self.layout.separator()
    self.layout.operator("nakan_mograph.apply_collection", icon="MOD_PARTICLE_INSTANCE")


# ------------------------------------------------------------------ Generators (depois do Apply)
GENERATORS = [
    ("FRACTURE", "Fracture", "Breaks the source mesh into Voronoi pieces; the pieces become the clones", "MOD_EXPLODE", 0),
    ("CLONER", "Cloner", "Copies of the object in a row, grid, circle or honeycomb (like an Array / Matrix)", "MOD_PARTICLE_INSTANCE", 1),
    ("VERTICES", "Vertices (Deform)", "Back to the vertices of the source mesh: the effectors deform it",
     "VERTEXSEL", 2),
    ("PARTS", "Parts", "One clone per loose part of the source mesh", "MESH_ICOSPHERE", 5),
    ("TRACER", "Tracer", "A line through the clones (separate object)", "CURVE_BEZCURVE", 3),
    ("MOSPLINE", "MoSpline", "Curves growing out of each clone (separate object)", "CURVE_PATH", 4),
    ("TRAIL", "Trail", "A motion trail behind each clone: every move leaves a curve (separate object)",
     "MOD_DYNAMICPAINT", 6),
]


def _set_pieces(ob, flag):
    """Troca a collection de pedaços do MoGraph por uma nova (com a marca `flag`)."""
    from . import output
    s = ob.nakan_mograph
    old = s.pieces_collection
    nm = old.name if old is not None else f"NMG_{ob.name}_pieces"
    if old is not None:
        old.name = nm + ".old"
    pc = bpy.data.collections.new(nm)
    if flag:
        pc[flag] = True
    s.pieces_collection = pc
    output.set_inputs(ob, pieces=pc)
    if old is not None:
        from .native import OWNED
        for o in list(old.objects):
            if o.get(OWNED) and o.users <= 1:
                me = o.data
                bpy.data.objects.remove(o)
                if me is not None and me.users == 0:
                    bpy.data.meshes.remove(me)
        if old.users == 0:
            bpy.data.collections.remove(old)
    return pc


class NMG_OT_add_generator(bpy.types.Operator):
    bl_idname = "nakan_mograph.add_generator"
    bl_label = "Add Generator"
    bl_description = "Fracture, Cloner, Vertices, Parts, Tracer or MoSpline for this MoGraph"
    bl_options = {"REGISTER", "UNDO"}
    kind: bpy.props.EnumProperty(items=GENERATORS)

    @classmethod
    def description(cls, context, properties):
        if properties.is_property_set("kind"):
            return dict((k, d) for k, _n, d, *_ in GENERATORS).get(properties.kind, cls.bl_description)
        return cls.bl_description

    @classmethod
    def poll(cls, context):
        ob = context.object
        return ob is not None and ob.nakan_mograph.is_output

    def execute(self, context):
        ob = context.object
        s = ob.nakan_mograph
        r = runtime.rt(ob)
        if self.kind == "TRACER":
            return bpy.ops.nakan_mograph.add_tracer()
        if self.kind == "MOSPLINE":
            return bpy.ops.nakan_mograph.add_mospline()
        if self.kind == "TRAIL":
            return bpy.ops.nakan_mograph.add_trail()
        src = s.source_object
        if self.kind == "FRACTURE":
            if src is None or src.type != "MESH":
                self.report({"ERROR"}, "Fracture works on a mesh source")
                return {"CANCELLED"}
            from . import native
            s.source_type = "OBJECT"
            pc = _set_pieces(ob, None)
            pc["nmg_native_key"] = ""
            s.fracture.engine = "NATIVE"
            try:
                dt = native.regenerate(ob, force=True)
            except Exception as e:
                self.report({"ERROR"}, f"Fracture failed: {e}")
                return {"CANCELLED"}
            if not any(e.kind == "PUSH_APART" for e in s.effectors):
                runtime.add_push_effector(s)
            source.clear_cache(ob)
            r.source_dirty = True; r.fracture_dirty = False
            runtime.mark_dirty(ob)
            runtime.write_live(ob)
            if len(pc.objects) <= 1:
                self.report({"WARNING"}, "1 piece: a flat or open mesh has no volume. Turn on Watertight in Generator")
            else:
                self.report({"INFO"}, f"{len(pc.objects)} pieces · {dt or 0:.2f} s · settings in Generator")
            return {"FINISHED"}
        if self.kind == "CLONER":
            # MoGraph de uma collection: o Cloner clona os objetos dela (Random, Sequence…)
            coll = s.source_collection if (src is None and s.source_type == "COLLECTION") else None
            if src is None and coll is None:
                self.report({"ERROR"}, "Needs a source object or collection")
                return {"CANCELLED"}
            _set_pieces(ob, None)
            s.source_type = "POINTS"
            if coll is not None:
                s.clone_mode = "COLLECTION"
                s.clone_collection = coll
                objs = [o for o in coll.all_objects if source.is_clonable(o)]
                dims = (tuple(max(o.dimensions[i] for o in objs) for i in range(3)) if objs else (1.0, 1.0, 1.0))
            else:
                s.clone_mode = "OBJECT"
                s.clone_object = src
                dims = tuple(src.dimensions)
            s.clone_layout = "LINEAR"
            d = max(dims) if max(dims) > 1e-6 else 1.0
            s.lin_offset = (d * 1.2, 0.0, 0.0)
            s.grid_spacing = (d * 1.2,) * 3
            s.hex_spacing = d * 1.2
            s.rad_radius = d * 2.0
            s.fill_spacing = tuple(max(v, 1e-3) for v in dims)   # Volume: clones encostados (o maior objeto)
        elif self.kind == "PARTS":
            if src is None or src.type != "MESH":
                self.report({"ERROR"}, "Needs a mesh source")
                return {"CANCELLED"}
            try:
                pieces = source.extract_island_pieces(context, src)
            except RuntimeError as e:
                self.report({"ERROR"}, str(e))
                return {"CANCELLED"}
            s.source_type = "OBJECT"
            pc = _set_pieces(ob, "nmg_parts")
            source.build_piece_collection(ob.name, pieces, ob.matrix_world.copy(), coll=pc)
            self.report({"INFO"}, f"{len(pieces)} parts")
        elif self.kind == "VERTICES" and src is None and s.source_collection is not None:
            # veio de uma collection: volta a ser um clone por objeto da collection
            old = s.pieces_collection
            if old is not None:
                old.name = old.name + ".old"
            pc = source.link_collection_objects(ob.name, s.source_collection)
            s.pieces_collection = pc
            from . import output
            output.set_inputs(ob, pieces=pc)
            if old is not None and old != pc:
                bpy.data.collections.remove(old)
            s.source_type = "COLLECTION"
        elif self.kind == "VERTICES":
            if src is None or src.type != "MESH":
                self.report({"ERROR"}, "Needs a mesh source")
                return {"CANCELLED"}
            s.source_type = "OBJECT"
            pc = _set_pieces(ob, "nmg_vertices")
            pc.objects.link(source.curve_dot_object())
        source.clear_cache(ob)
        r.source_dirty = True
        runtime.mark_dirty(ob)
        runtime.write_live(ob)
        return {"FINISHED"}


classes = (NMG_OT_generate, NMG_OT_bake, NMG_OT_clear_bake,
           NMG_OT_refresh_source, NMG_OT_toggle_original, NMG_OT_realize, NMG_OT_apply, NMG_OT_apply_collection,
           NMG_OT_add_generator)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.OUTLINER_MT_collection.append(_outliner_menu)


def unregister():
    try:
        bpy.types.OUTLINER_MT_collection.remove(_outliner_menu)
    except Exception:
        pass
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
