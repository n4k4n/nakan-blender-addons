"""Botão "Fraturar" (ponte até o gerador próprio da Fase 2).

Usa o node group `Nakan Voronoi Fracture` do usuário: procura no arquivo e,
se não achar, traz (append) de uma .blend das Asset Libraries. Põe um
modificador "NMG Fracture" no objeto, aplica os parâmetros do painel e gera
o objeto MoGraph. Refraturar mantém os effectors e os keyframes da saída.
"""
import glob
import os
import time
import bpy

GROUP_NAME = "Nakan Voronoi Fracture"
MOD_NAME = "NMG Fracture"
PARAM_MAP = {  # propriedade do painel → socket do node group
    "cell_size": "Cell Size",
    "seed": "Seed",
    "jitter": "Jitter",
    "gap": "Gap",
    "max_pieces": "Max Pieces",
    "solver": "Solver",
    "watertight": "Watertight",
    "inner_material": "Inner Material",
}


def find_group():
    ng = bpy.data.node_groups.get(GROUP_NAME)
    if ng is not None and ng.bl_idname == "GeometryNodeTree":
        return ng
    candidates = []
    for lib in bpy.context.preferences.filepaths.asset_libraries:
        root = bpy.path.abspath(lib.path)
        if not os.path.isdir(root):
            continue
        files = glob.glob(os.path.join(root, "**", "*.blend"), recursive=True)
        # o arquivo do protótipo primeiro, para não abrir a biblioteca inteira
        files.sort(key=lambda p: (0 if "fracture" in os.path.basename(p).lower() else 1, p))
        candidates.extend(files)
    for path in candidates[:40]:
        try:
            with bpy.data.libraries.load(path, link=False) as (df, dt):
                if GROUP_NAME not in df.node_groups:
                    continue
                dt.node_groups = [GROUP_NAME]
        except Exception:
            continue
        ng = bpy.data.node_groups.get(GROUP_NAME)
        if ng is not None:
            return ng
    return None


def _wrapper_tree(group):
    t = bpy.data.node_groups.new("NMG Fracture", "GeometryNodeTree")
    t.is_modifier = True
    t.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    t.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    gi = t.nodes.new("NodeGroupInput"); gi.location = (-300, 0)
    go = t.nodes.new("NodeGroupOutput"); go.location = (300, 0)
    g = t.nodes.new("GeometryNodeGroup"); g.node_tree = group; g.name = "Fracture"
    t.links.new(gi.outputs[0], g.inputs[0])
    t.links.new(g.outputs[0], go.inputs[0])
    return t


def ensure_modifier(ob, group):
    mod = ob.modifiers.get(MOD_NAME)
    if mod is None or mod.type != "NODES" or mod.node_group is None:
        if mod is not None:
            ob.modifiers.remove(mod)
        mod = ob.modifiers.new(MOD_NAME, "NODES")
        mod.node_group = _wrapper_tree(group)
    return mod


def apply_params(mod, sc):
    node = mod.node_group.nodes.get("Fracture")
    if node is None:
        return
    for prop, sock in PARAM_MAP.items():
        s = node.inputs.get(sock)
        if s is None:
            continue
        v = getattr(sc, prop)
        if prop == "solver":
            v = "Exact" if v == "EXACT" else "Manifold"
        try:
            s.default_value = v
        except (TypeError, ValueError):
            pass


def read_params(mod, sc):
    """Mostra no painel os valores que já estão no modificador."""
    node = mod.node_group.nodes.get("Fracture") if mod and mod.node_group else None
    if node is None:
        return
    for prop, sock in PARAM_MAP.items():
        s = node.inputs.get(sock)
        if s is None:
            continue
        v = s.default_value
        if prop == "solver":
            v = "EXACT" if v == "Exact" else "MANIFOLD"
        try:
            setattr(sc, prop, v)
        except (TypeError, ValueError):
            pass


# ------------------------------------------------------------------ saída
def _copy_pg(src, dst):
    for p in src.bl_rna.properties:
        if p.identifier in {"rna_type", "name"}:
            continue
        if p.type == "POINTER" and isinstance(getattr(src, p.identifier), bpy.types.PropertyGroup):
            _copy_pg(getattr(src, p.identifier), getattr(dst, p.identifier))
        elif not p.is_readonly and p.type != "POINTER":
            try:
                setattr(dst, p.identifier, getattr(src, p.identifier))
            except (AttributeError, TypeError):
                pass


def output_for(src):
    for ob in bpy.data.objects:
        s = getattr(ob, "nakan_mograph", None)
        if s is not None and s.is_output and s.source_object == src:
            return ob
    return None


def remove_output(ob):
    """Apaga a saída, seus pedaços próprios e malhas de dados."""
    from . import runtime
    s = ob.nakan_mograph
    r = runtime.peek(ob)
    if r:
        r.stop = True
        r.live = False
    meshes = [s.live_mesh, s.bake_mesh]
    pc = s.pieces_collection
    from . import gnfx
    gnfx.remove_helpers(ob)
    owns_pieces = s.source_type == "OBJECT"
    bpy.data.objects.remove(ob)
    if pc is not None:
        if owns_pieces:
            from .native import _discard
            _discard(list(pc.objects))
        bpy.data.collections.remove(pc)
    for me in meshes:
        if me is not None and me.users <= 1:
            bpy.data.meshes.remove(me)


class NMG_OT_fracture(bpy.types.Operator):
    bl_idname = "nakan_mograph.fracture"
    bl_label = "Fraturar"
    bl_description = ("Fratura o objeto ativo com o Nakan Voronoi Fracture e gera o MoGraph em Live Edit. "
                      "Depois, os parâmetros de fratura do painel atualizam ao vivo")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        ob = context.object
        return ob is not None and ob.type == "MESH" and not ob.nakan_mograph.is_output

    def execute(self, context):
        sc = context.scene.nakan_mograph
        src = context.object
        existing = output_for(src)
        if existing is not None:
            # já fraturado: só seleciona o MoGraph e leva os parâmetros para ele
            for o in context.selected_objects:
                o.select_set(False)
            context.view_layer.objects.active = existing
            existing.select_set(True)
            for k in existing.nakan_mograph.fracture.bl_rna.properties.keys():
                if k not in {"rna_type", "name"}:
                    setattr(existing.nakan_mograph.fracture, k, getattr(sc, k))
            from . import runtime
            if not runtime.is_live(existing) and context.window is not None and not bpy.app.background:
                with context.temp_override(object=existing, active_object=existing):
                    bpy.ops.nakan_mograph.live_edit("INVOKE_DEFAULT")
            elif not runtime.is_live(existing):
                runtime.rt(existing).fracture_dirty = True
                runtime.write_live(existing)
            return {"FINISHED"}

        if sc.engine == "NATIVE":
            from . import native
            new, dt = native.create_output(context, src)
            n = len(new.nakan_mograph.pieces_collection.objects)
            msg = f"{n} pedaços · fratura {dt:.2f} s"
            if new.nakan_mograph.get("nmg_open_mesh"):
                msg += " · malha aberta: ligue Watertight para fechar os pedaços"
            self.report({"INFO"}, msg)
            if context.window is not None and not bpy.app.background:
                try:
                    with context.temp_override(object=new, active_object=new):
                        bpy.ops.nakan_mograph.live_edit("INVOKE_DEFAULT")
                except RuntimeError:
                    pass
            return {"FINISHED"}

        group = find_group()
        if group is None:
            self.report({"ERROR"}, f"Não achei o node group '{GROUP_NAME}' no arquivo nem nas Asset Libraries.")
            return {"CANCELLED"}
        t0 = time.perf_counter()
        mod = ensure_modifier(src, group)
        apply_params(mod, sc)
        context.evaluated_depsgraph_get().update()
        t_frac = time.perf_counter() - t0
        old_type = sc.source_type
        sc.source_type = "OBJECT"
        try:
            with context.temp_override(object=src, active_object=src):
                res = bpy.ops.nakan_mograph.generate("EXEC_DEFAULT", start_live=False)
        finally:
            sc.source_type = old_type
        if res != {"FINISHED"}:
            return {"CANCELLED"}
        new = context.view_layer.objects.active
        from . import runtime
        if not any(e.kind == "PUSH_APART" for e in new.nakan_mograph.effectors):
            runtime.add_push_effector(new.nakan_mograph)
        n = len(runtime.rt(new).pipeline.clones)
        self.report({"INFO"}, f"{n} pedaços · fratura {t_frac:.2f} s")
        if context.window is not None and not bpy.app.background:
            try:
                with context.temp_override(object=new, active_object=new):
                    bpy.ops.nakan_mograph.live_edit("INVOKE_DEFAULT")
            except RuntimeError:
                pass
        return {"FINISHED"}


class NMG_OT_load_fracture_params(bpy.types.Operator):
    bl_idname = "nakan_mograph.load_fracture_params"
    bl_label = "Ler parâmetros do objeto"
    bl_description = "Copia para o painel os parâmetros de fratura que estão no modificador do objeto"
    bl_options = {"INTERNAL"}

    def execute(self, context):
        ob = context.object
        target = context.scene.nakan_mograph
        if ob is not None and ob.nakan_mograph.is_output:
            target = ob.nakan_mograph.fracture
            ob = ob.nakan_mograph.source_object
        if ob is not None:
            read_params(ob.modifiers.get(MOD_NAME), target)
        return {"FINISHED"}


classes = (NMG_OT_fracture, NMG_OT_load_fracture_params)


def register():
    for c in classes:
        bpy.utils.register_class(c)


def unregister():
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
