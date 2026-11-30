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
    bl_label = "Gerar"
    bl_description = ("Cria um objeto MoGraph a partir dos pedaços do objeto ativo ou dos objetos "
                      "de uma collection. O original fica intacto (só é ocultado)")
    bl_options = {"REGISTER", "UNDO"}

    start_live: bpy.props.BoolProperty(default=True, options={"HIDDEN", "SKIP_SAVE"})

    def execute(self, context):
        sc = context.scene.nakan_mograph
        if sc.source_type == "TEXT":
            src = context.object
            if src is None or src.type not in {"FONT", "CURVE", "MESH"} or src.nakan_mograph.is_output:
                self.report({"ERROR"}, "Selecione um objeto de Texto (ou a curva/malha do logo).")
                return {"CANCELLED"}
            from . import textgen
            ob, dt = textgen.create_output(context, src)
            n = len(ob.nakan_mograph.pieces_collection.objects)
            self.report({"INFO"}, f"{ob.nakan_mograph.get('nmg_parts', n)} partes · {n} clones · {dt or 0:.2f} s")
            if self.start_live and context.window is not None and not bpy.app.background:
                try:
                    with context.temp_override(object=ob, active_object=ob):
                        bpy.ops.nakan_mograph.live_edit("INVOKE_DEFAULT")
                except RuntimeError:
                    pass
            return {"FINISHED"}
        if sc.source_type == "FRACTURE":
            # a fratura é só mais um tipo de gerador
            with context.temp_override(object=context.object, active_object=context.object):
                return bpy.ops.nakan_mograph.fracture("EXEC_DEFAULT" if not self.start_live else "INVOKE_DEFAULT")
        t0 = time.perf_counter()
        target_coll = context.collection or context.scene.collection
        if sc.source_type == "OBJECT":
            src = context.object
            if src is None or src.nakan_mograph.is_output:
                self.report({"ERROR"}, "Selecione o objeto com os pedaços (não um objeto MoGraph).")
                return {"CANCELLED"}
            name = f"{src.name}_MoGraph"
            frame = src.matrix_world.copy()
            dg = context.evaluated_depsgraph_get()
            if source.has_instances(src, dg):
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
                self.report({"ERROR"}, "Selecione o objeto com os pontos (GN, malha ou curva).")
                return {"CANCELLED"}
            if not source.clone_targets(sc):
                self.report({"ERROR"}, "Escolha o objeto ou a collection a clonar.")
                return {"CANCELLED"}
            if source.read_points(src, context.evaluated_depsgraph_get()) is None:
                self.report({"ERROR"}, "O objeto não tem pontos.")
                return {"CANCELLED"}
            name = f"{src.name}_Clones"
            frame = src.matrix_world.copy()
            pcoll = bpy.data.collections.new(f"NMG_{name}_pieces")
            if src.users_collection:
                target_coll = src.users_collection[0]
        else:
            src_coll = sc.source_collection
            if src_coll is None or not src_coll.all_objects:
                self.report({"ERROR"}, "Escolha uma collection com objetos.")
                return {"CANCELLED"}
            name = f"{src_coll.name}_MoGraph"
            frame = Matrix.Identity(4)
            pcoll = source.link_collection_objects(name, src_coll)
            if not pcoll.objects:
                bpy.data.collections.remove(pcoll)
                self.report({"ERROR"}, "A collection não tem objetos com geometria.")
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
            for k in s.fracture.bl_rna.properties.keys():
                if k not in {"rna_type", "name"}:
                    setattr(s.fracture, k, getattr(sc, k))
        else:
            s.source_collection = sc.source_collection
        s.bake_start = context.scene.frame_start
        s.bake_end = context.scene.frame_end
        if sc.source_type != "POINTS":       # o emissor de pontos pode continuar visível
            _set_source_hidden(s, True)
        for o in context.selected_objects:
            o.select_set(False)
        context.view_layer.objects.active = ob
        ob.select_set(True)
        runtime.write_live(ob)
        n = len(runtime.rt(ob).pipeline.clones)
        if n == 1 and sc.source_type == "OBJECT":
            self.report({"WARNING"}, "Só 1 clone: o objeto não tem pedaços. Use 'Fraturar' para quebrá-lo.")
        else:
            self.report({"INFO"}, f"{n} clones em {time.perf_counter() - t0:.2f} s")
        if self.start_live and context.window is not None and not bpy.app.background:
            # o contexto ainda aponta para o objeto fonte: apontar para a saída
            try:
                with context.temp_override(object=ob, active_object=ob):
                    bpy.ops.nakan_mograph.live_edit("INVOKE_DEFAULT")
            except RuntimeError as e:
                self.report({"WARNING"}, f"Live Edit não iniciou: {e}")
        return {"FINISHED"}


# ------------------------------------------------------------------ Live Edit
class NMG_OT_live_edit(bpy.types.Operator):
    bl_idname = "nakan_mograph.live_edit"
    bl_label = "Live Edit"
    bl_description = ("Liga/desliga o modo ao vivo: qualquer mudança nos parâmetros atualiza na hora. "
                      "Esc sai do modo")

    _timer = None
    _ob_name = ""

    @classmethod
    def poll(cls, context):
        return active_output(context) is not None and not runtime.baking

    def invoke(self, context, event):
        ob = active_output(context)
        r = runtime.rt(ob)
        if r.live:
            r.stop = True          # o modal que já está rodando encerra
            return {"FINISHED"}
        r.live = True
        r.stop = False
        r.dirty = True
        r.source_dirty = True
        self._ob_name = ob.name
        self._ob = ob
        self._timer = context.window_manager.event_timer_add(1 / 60, window=context.window)
        context.window_manager.modal_handler_add(self)
        overlay.enable()
        self._tick(context)
        return {"RUNNING_MODAL"}

    def _finish(self, context):
        if self._timer is not None:
            context.window_manager.event_timer_remove(self._timer)
            self._timer = None
        ob = bpy.data.objects.get(self._ob_name)
        if ob is not None:
            r = runtime.peek(ob)
            if r:
                r.live = False
                r.stop = False
            if ob.nakan_mograph.is_baked:
                runtime.show_bake(ob)
        if not runtime.any_live():
            overlay.disable()
        overlay.redraw_all()

    def _tick(self, context):
        ob = bpy.data.objects.get(self._ob_name)
        if ob is None or not ob.nakan_mograph.is_output:
            return False
        r = runtime.rt(ob)
        # fratura rápida (< 50 ms): refaz a cada passo do slider; lenta: espera o slider parar
        wait = runtime.FRACTURE_DEBOUNCE if r.stats.get("fracture_seconds", 0.0) > 0.05 else 0.0
        if r.fracture_dirty and time.perf_counter() - r.fracture_t < wait:
            return True
        if r.preroll_pending and time.perf_counter() - r.edit_t >= runtime.PREROLL_DEFER:
            r.dirty = True                     # slider parou: agora refaz o histórico inteiro
        if r.dirty or r.fracture_dirty:
            runtime.write_live(ob)
            overlay.redraw_all()
        return True

    def modal(self, context, event):
        try:
            return self._modal(context, event)
        except Exception as e:
            self.report({"ERROR"}, f"Live Edit encerrado: {e}")
            self._finish(context)
            return {"CANCELLED"}

    def _modal(self, context, event):
        ob = bpy.data.objects.get(self._ob_name)
        r = runtime.peek(ob) if ob else None
        if ob is None or r is None or r.stop or not r.live:
            self._finish(context)
            return {"FINISHED"}
        if event.type == "ESC" and event.value == "PRESS":
            self._finish(context)
            return {"FINISHED"}
        if event.type == "TIMER":
            try:
                if not self._tick(context):
                    self._finish(context)
                    return {"FINISHED"}
            except Exception as e:  # nunca deixar o modal preso
                self.report({"ERROR"}, f"Live Edit: {e}")
                self._finish(context)
                return {"CANCELLED"}
        return {"PASS_THROUGH"}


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
        if e.kind == "NOISE" and e.noise_speed != 0:
            return True
        if e.kind == "TIME" or (e.kind == "FORMULA" and uses_time(e.formula)):
            return True
        if e.kind == "INHERIT" and e.target is not None and e.target.nakan_mograph.is_output \
                and e.target.name not in _seen and needs_per_frame(e.target, _seen):
            return True
        for f in e.falloffs:
            if not f.enabled:
                continue
            if f.shape == "NOISE" and f.noise_speed != 0:
                return True
            if f.shape in {"FREEZE", "DECAY", "CASCADE"} or (f.shape == "FORMULA" and uses_time(f.formula)):
                return True
    if any(f.enabled and f.shape == "NOISE" and f.noise_speed != 0 for f in s.push_apart.falloffs):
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
    I = np.zeros((F, nU), np.int32); C = np.ones((F, nU, 3))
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
    bl_description = ("Avalia a pilha frame a frame e guarda o resultado dentro do .blend. "
                      "A timeline fica leve e o farm renderiza sem o addon. Esc cancela")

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
        if r.live:
            r.stop = True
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
            self.A.append({k: np.asarray(v).copy() for k, v in runtime.passthrough(r).items()})
            self.I.append(runtime.piece_index(ob).copy())
            lc = r.pipeline.last_color
            self.C.append(np.ones((len(pos), 3)) if lc is None else lc.copy())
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
            self.report({"WARNING"}, "Bake cancelado")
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
                            " (nada animado: 1 frame vale para toda a timeline)"))
                return {"FINISHED"}
            return {"RUNNING_MODAL"}
        return {"RUNNING_MODAL"}


class NMG_OT_clear_bake(bpy.types.Operator):
    bl_idname = "nakan_mograph.clear_bake"
    bl_label = "Limpar bake"
    bl_description = "Apaga o bake e volta a mostrar o último resultado ao vivo"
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
        s.baked_count = 0
        s.bake_mesh = None
        runtime.write_live(ob)
        if me is not None and me.users <= 1:
            bpy.data.meshes.remove(me)
        return {"FINISHED"}


# ------------------------------------------------------------------ outros
class NMG_OT_refresh_source(bpy.types.Operator):
    bl_idname = "nakan_mograph.refresh_source"
    bl_label = "Atualizar fonte"
    bl_description = "Relê os objetos/pedaços da fonte (posições, tamanhos e objetos novos na collection)"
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
    bl_label = "Mostrar/ocultar original"
    bl_description = "Mostra ou oculta o objeto/collection original"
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
    bl_label = "Realizar"
    bl_description = ("Converte o frame atual em objetos reais, numa collection nova "
                      "(as malhas são compartilhadas com os pedaços)")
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
            self.report({"ERROR"}, "Nada para realizar.")
            return {"CANCELLED"}
        pos, rot, scl, ind = data
        objs = source.ordered_objects(s.pieces_collection)
        coll = bpy.data.collections.new(f"{ob.name}_Realizado")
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
        self.report({"INFO"}, f"{len(pos)} objetos em '{coll.name}'")
        return {"FINISHED"}


classes = (NMG_OT_generate, NMG_OT_live_edit, NMG_OT_bake, NMG_OT_clear_bake,
           NMG_OT_refresh_source, NMG_OT_toggle_original, NMG_OT_realize)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
