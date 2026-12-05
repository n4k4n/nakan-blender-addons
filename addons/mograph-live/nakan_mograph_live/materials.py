"""Effectors que mexem no material dos clones.

Cada pedaço ganha uma cópia ("variante") que compartilha a malha e troca só o material (slot no objeto); o
clone passa a instanciar a variante. As variantes têm nome começando com "~" para ficarem depois de todos os
pedaços na ordem da collection: o índice dos pedaços originais nunca muda.

Smooth (transição suave): o material da variante é uma cópia do material original com os nodes do material
do effector dentro e um Mix Shader entre os dois; o fator é o peso do effector em cada clone (atributo
de instância w_<effector>, lido por um Attribute node do tipo Instancer). Clone com peso 0 fica com o
original. Sem Smooth, o clone troca quando o peso passa da metade.
"""
import bpy
import numpy as np

VAR_PREFIX = "~NMG "
VAR_KEY = "nmg_variant"          # (no objeto variante) nome do pedaço de origem
BLEND_KEY = "nmg_blend"          # (no material misturado) assinatura dos dois materiais
COLOR_LABEL = "MoGraph Color"


def material_effectors(ob):
    """[(índice na lista de pesos, material, smooth, atributo do peso)] dos effectors com Material ligado."""
    from . import runtime
    s = ob.nakan_mograph
    r = runtime.peek(ob)
    if r is None:
        return []
    out = []
    names = list(getattr(r, "weight_names", []) or [])
    for j, ei in enumerate(r.spec_map or []):
        if ei >= len(s.effectors):
            continue
        e = s.effectors[ei]
        if e.enabled and getattr(e, "affect_material", False) and getattr(e, "material", None) is not None:
            blend = bool(getattr(e, "material_blend", False)) and j < len(names)
            out.append((j, e.material, blend, names[j] if blend else ""))
    return out


# ------------------------------------------------------------------ cópia de nodes entre materiais
_SKIP = {"rna_type", "name", "label", "location", "width", "height", "parent", "select", "dimensions", "type",
         "inputs", "outputs", "internal_links", "bl_idname", "bl_label", "bl_description", "bl_icon",
         "bl_static_type", "bl_width_default", "bl_width_min", "bl_width_max", "bl_height_default",
         "bl_height_min", "bl_height_max", "show_options", "show_preview", "hide", "mute", "show_texture",
         "is_active_output", "location_absolute", "warning_propagation", "use_custom_color", "color"}


def _copy_color_ramp(a, b):
    for k in ("interpolation", "color_mode", "hue_interpolation"):
        try:
            setattr(b, k, getattr(a, k))
        except Exception:
            pass
    while len(b.elements) > len(a.elements):
        b.elements.remove(b.elements[-1])
    while len(b.elements) < len(a.elements):
        b.elements.new(0.5)
    for ea, eb in zip(a.elements, b.elements):
        eb.position = ea.position
        eb.color = tuple(ea.color)


def _copy_curve_mapping(a, b):
    for k in ("use_clip", "clip_min_x", "clip_min_y", "clip_max_x", "clip_max_y", "extend", "tone"):
        try:
            setattr(b, k, getattr(a, k))
        except Exception:
            pass
    for ca, cb in zip(a.curves, b.curves):
        while len(cb.points) > len(ca.points):
            cb.points.remove(cb.points[-1])
        while len(cb.points) < len(ca.points):
            cb.points.new(0.5, 0.5)
        for pa, pb in zip(ca.points, cb.points):
            pb.location = tuple(pa.location)
            pb.handle_type = pa.handle_type
    try:
        b.update()
    except Exception:
        pass


def _copy_node(n, dst):
    m = dst.nodes.new(n.bl_idname)
    m.name = n.name
    m.label = n.label
    m.location = n.location
    m.width = n.width
    m.hide = n.hide
    m.mute = n.mute
    for p in n.bl_rna.properties:
        k = p.identifier
        if k in _SKIP:
            continue
        try:
            v = getattr(n, k)
        except Exception:
            continue
        if p.type == "POINTER" and p.is_readonly:
            try:
                if k == "color_ramp":
                    _copy_color_ramp(v, m.color_ramp)
                elif k == "mapping":
                    _copy_curve_mapping(v, m.mapping)
                elif k == "image_user":
                    for q in ("frame_duration", "frame_start", "frame_offset", "use_cyclic", "use_auto_refresh"):
                        setattr(m.image_user, q, getattr(v, q))
                elif k == "texture_mapping":
                    for q in ("translation", "rotation", "scale", "mapping", "vector_type"):
                        try:
                            setattr(m.texture_mapping, q, getattr(v, q))
                        except Exception:
                            pass
            except Exception:
                pass
            continue
        if p.is_readonly:
            continue
        try:
            setattr(m, k, v)
        except Exception:
            pass
    for side in ("inputs", "outputs"):
        sa, sb = getattr(n, side), getattr(m, side)
        for i, s in enumerate(sa):
            t = sb.get(s.identifier) if hasattr(sb, "get") else None
            t = next((x for x in sb if x.identifier == s.identifier), None) if t is None else t
            if t is None and i < len(sb):
                t = sb[i]
            if t is None:
                continue
            if hasattr(s, "default_value") and hasattr(t, "default_value"):
                try:
                    v = s.default_value
                    t.default_value = tuple(v) if hasattr(v, "__len__") and not isinstance(v, str) else v
                except Exception:
                    pass
            try:
                t.hide = s.hide
            except Exception:
                pass
    return m


def _sock(node, side, s):
    lst = getattr(node, side)
    return next((x for x in lst if x.identifier == s.identifier), None) or (
        lst[list(getattr(s.node, side)).index(s)] if list(getattr(s.node, side)).index(s) < len(lst) else None)


def copy_nodes(src, dst, offset=(0.0, 0.0), skip_outputs=True):
    """Copia os nodes (e links) de uma árvore para outra. Devolve {node de origem: node novo}."""
    mp = {}
    for n in src.nodes:
        if skip_outputs and n.type == "OUTPUT_MATERIAL":
            continue
        mp[n] = _copy_node(n, dst)
    for n, m in mp.items():
        if n.parent is not None and n.parent in mp:
            m.parent = mp[n.parent]
        m.location = (n.location.x + offset[0], n.location.y + offset[1])
    for lk in src.links:
        a, b = mp.get(lk.from_node), mp.get(lk.to_node)
        if a is None or b is None:
            continue
        fa, tb = _sock(a, "outputs", lk.from_socket), _sock(b, "inputs", lk.to_socket)
        if fa is not None and tb is not None:
            dst.links.new(fa, tb)
    return mp


def _active_output(nt):
    outs = [n for n in nt.nodes if n.type == "OUTPUT_MATERIAL"]
    for n in outs:
        if n.is_active_output:
            return n
    return outs[0] if outs else None


def _tree_sig(mat):
    if mat is None:
        return 0
    if not mat.use_nodes or mat.node_tree is None:
        return hash((mat.name, tuple(mat.diffuse_color)))
    nt = mat.node_tree
    h = [mat.name, len(nt.nodes), len(nt.links)]
    for n in nt.nodes:
        h.append(n.bl_idname)
        for s in n.inputs:
            if not s.is_linked and hasattr(s, "default_value"):
                v = s.default_value
                h.append(tuple(round(x, 5) for x in v) if hasattr(v, "__len__") and not isinstance(v, str)
                         else (round(v, 5) if isinstance(v, float) else v))
        img = getattr(n, "image", None)
        if img is not None:
            h.append(img.name)
    return hash(tuple(h))


def blended_material(orig, mat, attr):
    """Material = original com o do effector misturado pelo atributo de peso (Mix Shader). Refaz se mudar."""
    if orig is None or orig == mat:
        return mat
    sig = str(hash((_tree_sig(orig), _tree_sig(mat), attr)))
    name = f"{orig.name} ~ {mat.name} [{attr}]"
    b = bpy.data.materials.get(name)
    if b is not None and b.get(BLEND_KEY) == sig:
        return b
    if b is not None:
        bpy.data.materials.remove(b)
    b = orig.copy()
    b.name = name
    b[BLEND_KEY] = sig
    if not b.use_nodes:
        b.use_nodes = True
    nt = b.node_tree
    out = _active_output(nt)
    if out is None:
        out = nt.nodes.new("ShaderNodeOutputMaterial")
    src_surface = out.inputs["Surface"].links[0].from_socket if out.inputs["Surface"].is_linked else None
    src_disp = out.inputs["Displacement"].links[0].from_socket if out.inputs["Displacement"].is_linked else None
    if src_surface is None:                         # material sem nodes: usa a cor dele num Principled
        pb = nt.nodes.new("ShaderNodeBsdfPrincipled"); pb.location = (out.location.x - 600, out.location.y)
        pb.inputs["Base Color"].default_value = tuple(orig.diffuse_color)
        src_surface = pb.outputs[0]
    ymin = min((n.location.y for n in nt.nodes), default=0.0)
    if mat.use_nodes and mat.node_tree is not None:
        mt = mat.node_tree
        ytop = max((n.location.y for n in mt.nodes), default=0.0)
        mp = copy_nodes(mt, nt, offset=(0.0, ymin - 400.0 - ytop))
        mout = _active_output(mt)
        m_surface = m_disp = None
        if mout is not None and mout.inputs["Surface"].is_linked:
            lk = mout.inputs["Surface"].links[0]
            m_surface = _sock(mp[lk.from_node], "outputs", lk.from_socket) if lk.from_node in mp else None
        if mout is not None and mout.inputs["Displacement"].is_linked:
            lk = mout.inputs["Displacement"].links[0]
            m_disp = _sock(mp[lk.from_node], "outputs", lk.from_socket) if lk.from_node in mp else None
    else:
        pb = nt.nodes.new("ShaderNodeBsdfPrincipled"); pb.location = (out.location.x - 600, ymin - 400)
        pb.inputs["Base Color"].default_value = tuple(mat.diffuse_color)
        m_surface, m_disp = pb.outputs[0], None
    at = nt.nodes.new("ShaderNodeAttribute"); at.attribute_type = "INSTANCER"; at.attribute_name = attr
    at.label = "MoGraph Weight"; at.location = (out.location.x - 400, out.location.y + 250)
    mix = nt.nodes.new("ShaderNodeMixShader"); mix.label = "MoGraph Material"
    mix.location = (out.location.x - 200, out.location.y)
    nt.links.new(at.outputs["Fac"], mix.inputs[0])
    nt.links.new(src_surface, mix.inputs[1])
    if m_surface is not None:
        nt.links.new(m_surface, mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"])
    if src_disp is not None or m_disp is not None:
        dm = nt.nodes.new("ShaderNodeMix"); dm.data_type = "VECTOR"; dm.label = "MoGraph Displacement"
        dm.location = (out.location.x - 200, out.location.y - 250)
        ins = [s for s in dm.inputs if s.enabled]
        nt.links.new(at.outputs["Fac"], ins[0])
        if src_disp is not None:
            nt.links.new(src_disp, ins[1])
        else:
            ins[1].default_value = (0.0, 0.0, 0.0)
        if m_disp is not None:
            nt.links.new(m_disp, ins[2])
        else:
            ins[2].default_value = (0.0, 0.0, 0.0)
        nt.links.new([o for o in dm.outputs if o.enabled][0], out.inputs["Displacement"])
    return b


# ------------------------------------------------------------------ variantes
def _variant_name(out_ob, mat_idx, piece):
    return f"{VAR_PREFIX}{out_ob.name} M{mat_idx} {piece.name}"


def _make_variant(out_ob, piece, spec, mat_idx, coll):
    mat, blend, attr = spec
    nm = _variant_name(out_ob, mat_idx, piece)
    v = bpy.data.objects.get(nm)
    if v is None or v.type != piece.type:
        v = piece.copy()
        v.name = nm
        v[VAR_KEY] = piece.name
        for k in ("nmg_owned", "nmg_key"):
            if k in v:
                del v[k]
    if v.data is not piece.data:
        v.data = piece.data
    if getattr(v.data, "materials", None) is not None and len(v.data.materials) == 0:
        v.data.materials.append(None)          # sem slot nenhum não dá para trocar no objeto
    for i, sl in enumerate(v.material_slots):
        if sl.link != "OBJECT":
            sl.link = "OBJECT"
        orig = piece.material_slots[i].material if i < len(piece.material_slots) else None
        want = blended_material(orig, mat, attr) if blend else mat
        if sl.material is not want:
            sl.material = want
    if v.name not in coll.objects:
        coll.objects.link(v)
    return v


_cache = {}   # session_uid do MoGraph → (chave, tabela, posição de cada índice original)


def piece_override(ob, r):
    """Índice de pedaço por clone já com a troca de material (ou None se nenhum effector troca)."""
    from . import source
    s = ob.nakan_mograph
    coll = s.pieces_collection
    effs = material_effectors(ob)
    c = r.pipeline.clones if r.pipeline is not None else None
    if coll is None or c is None:
        return None
    uid = ob.session_uid
    if not effs:
        if uid in _cache:                      # tinha variantes: tira (sem custo quando nunca teve)
            _drop_variants(ob, coll, keep=())
            del _cache[uid]
        return None
    pidx = np.asarray(c.piece_index)
    specs = []
    for _j, m, blend, attr in effs:
        sp = (m, blend, attr)
        if sp not in specs:
            specs.append(sp)
    mats_sig = tuple((m.name, b, a, _tree_sig(m) if b else 0) for m, b, a in specs)
    pieces_now = [o for o in coll.objects if not o.name.startswith(VAR_PREFIX)]
    orig_sig = tuple(_tree_sig(sl.material) for o in pieces_now for sl in o.material_slots) \
        if any(b for _m, b, _a in specs) else ()
    linked = tuple(sorted(o.name for o in coll.objects if o.name.startswith(VAR_PREFIX)))   # variantes ainda lá?
    key = (tuple(o.name for o in pieces_now), mats_sig, tuple(o.data.name if o.data else "" for o in pieces_now),
           orig_sig, linked)
    hit = _cache.get(uid)
    if hit is None or hit[0] != key:
        pieces = [o for o in source.ordered_objects(coll) if not o.name.startswith(VAR_PREFIX)]
        want = set()
        for k, sp in enumerate(specs, 1):
            for p in pieces:
                want.add(_make_variant(ob, p, sp, k, coll).name)
        _drop_variants(ob, coll, keep=want)
        # variantes sempre depois de todos os pedaços (o índice dos pedaços não pode mudar)
        tail = [o for o in coll.objects if o.name.startswith(VAR_PREFIX)]
        if any(not o.name.startswith(VAR_PREFIX) for o in list(coll.objects)[len(coll.objects) - len(tail):]):
            for o in tail:
                coll.objects.unlink(o)
            for o in tail:
                coll.objects.link(o)
        rank = {o.name: i for i, o in enumerate(source.ordered_objects(coll))}
        # tabela (material k, pedaço p) → índice da variante
        table = np.zeros((len(specs) + 1, max(len(pieces), 1)), np.int64)
        for p_i, p in enumerate(pieces):
            table[0, p_i] = rank[p.name]
            for k in range(1, len(specs) + 1):
                table[k, p_i] = rank[_variant_name(ob, k, p)]
        lut = np.zeros(max(rank.values(), default=0) + 1, np.int64)
        for p_i, p in enumerate(pieces):
            lut[rank[p.name]] = p_i
        linked = tuple(sorted(o.name for o in coll.objects if o.name.startswith(VAR_PREFIX)))
        key = key[:4] + (linked,)
        _cache[uid] = hit = (key, table, lut)
    _key, table, lut = hit
    p_of = lut[np.clip(pidx, 0, len(lut) - 1)] if len(pidx) else np.zeros(0, np.int64)
    k_of = np.zeros(len(pidx), np.int64)
    w = r.last_weights or []
    for j, m, blend, attr in effs:
        if j < len(w) and w[j] is not None and len(w[j]) == len(pidx):
            ww = np.asarray(w[j])
            k_of[(ww > 1e-4) if blend else (ww >= 0.5)] = specs.index((m, blend, attr)) + 1
    if not k_of.any():
        return None
    return table[k_of, p_of].astype(np.int32)


def _drop_variants(ob, coll, keep):
    pre = f"{VAR_PREFIX}{ob.name} M"
    for o in list(coll.objects):
        if o.name.startswith(pre) and o.name not in keep:
            coll.objects.unlink(o)
            if o.users == 0:
                bpy.data.objects.remove(o)


classes = ()


def register():
    pass


def unregister():
    pass
