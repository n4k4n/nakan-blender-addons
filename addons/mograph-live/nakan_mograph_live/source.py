"""Fontes de clones.

* Objeto com instâncias (Geometry Nodes, incluindo o Nakan Voronoi Fracture):
  lidas da geometria avaliada com a API GeometrySet, a cada atualização.
  - Instância de um objeto real (Object Info / Collection Info): o clone
    APONTA para o objeto original (materiais, modificadores, edições valem).
  - Instância de geometria pura (pedaços da fratura, primitivas do GN): vira
    um pedaço próprio (malha copiada com pivot no centro do bbox), refeito só
    quando essa geometria muda.
  Mudou o GN ou os parâmetros da fratura? O Live Edit relê na hora.
* Objeto sem instâncias: malha separada por `piece_id` ou ilhas soltas
  (cópia feita uma vez, no Gerar).
* Collection: os objetos originais são LIGADOS (não copiados).

Ordem dos filhos no Collection Info: natural, sem diferenciar maiúsculas
(verificado no Blender 5.2: "_x" < "a1" < "a2" < "a10" < "b0" < "B1").
"""
import hashlib
import re
import bpy
import numpy as np
from mathutils import Matrix

from .engine import Clones, decompose, Hulls
from . import hulls as _hulls

OWNED = "nmg_owned"        # marca dos objetos-pedaço criados pelo addon
OWNED_KEY = "nmg_key"


def natural_key(name):
    parts = re.split(r"(\d+)", name.lower())
    return [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in parts]


def _blender_natural_cmp(a, b):
    """Igual ao BLI_strcasecmp_natural do Blender (ordem das instâncias do Collection Info): números pelo
    valor, sem caixa, '.' antes dos outros caracteres, menos zeros à esquerda primeiro, por fim strcmp."""
    i = j = 0
    tie = 0
    la, lb = len(a), len(b)
    while True:
        if i < la and j < lb and a[i].isdigit() and b[j].isdigit():
            i0, j0 = i, j
            while i < la and a[i] == "0":
                i += 1
            while j < lb and b[j] == "0":
                j += 1
            zi, zj = i - i0, j - j0
            si = i
            while i < la and a[i].isdigit():
                i += 1
            sj = j
            while j < lb and b[j].isdigit():
                j += 1
            na, nb = a[si:i], b[sj:j]
            if len(na) != len(nb):
                return 1 if len(na) > len(nb) else -1
            if na != nb:
                return 1 if na > nb else -1
            if tie == 0 and zi != zj:
                tie = 1 if zi > zj else -1
            continue
        ca = a[i].lower() if i < la else ""
        cb = b[j].lower() if j < lb else ""
        if ca != cb:
            if ca == "":
                return -1
            if cb == "":
                return 1
            if ca == ".":
                return -1
            if cb == ".":
                return 1
            return -1 if ca.encode() < cb.encode() else 1
        if ca == "":
            break
        i += 1; j += 1
    if tie:
        return tie
    return (a.encode() > b.encode()) - (a.encode() < b.encode())


_natural = __import__("functools").cmp_to_key(_blender_natural_cmp)


def ordered_objects(coll):
    """Na ordem em que o Collection Info do Geometry Nodes põe as instâncias (nome, ordem natural do Blender):
    é ela que diz qual pedaço cada índice instancia."""
    return sorted(coll.objects, key=lambda o: _natural(o.name))


_GEOM_TYPES = {"MESH", "CURVE", "SURFACE", "META", "FONT", "CURVES", "POINTCLOUD", "VOLUME", "GREASEPENCIL"}


def is_clonable(ob):
    if ob.type in _GEOM_TYPES:
        return True
    return ob.type == "EMPTY" and ob.instance_type == "COLLECTION" and ob.instance_collection is not None


def _co(me):
    co = np.empty(len(me.vertices) * 3)
    me.vertices.foreach_get("co", co)
    return co.reshape(-1, 3)


# ------------------------------------------------------------------ instâncias
_PASS_TYPES = {"FLOAT": ("value", 1, np.float32), "INT": ("value", 1, np.int32),
               "BOOLEAN": ("value", 1, bool), "FLOAT_VECTOR": ("vector", 3, np.float32),
               "FLOAT_COLOR": ("color", 4, np.float32), "BYTE_COLOR": ("color", 4, np.float32)}
_RESERVED = {"position", "instance_transform", "rotation", "scale", "nmg_rot", "nmg_scale", "nmg_index",
             "nmg_color", "nmg_mark", "piece_index", "instance_index", "clone_index", "radius",
             "sharp_face", "sharp_edge", "material_index"}


def read_attrs(attributes, n, domain=None):
    """Atributos genéricos (passam para os clones). {nome: array (n,) ou (n,k)}."""
    out = {}
    for a in attributes:
        nm = a.name
        if nm.startswith(".") or nm in _RESERVED or a.data_type not in _PASS_TYPES:
            continue
        if domain is not None and a.domain != domain:
            continue
        if len(a.data) != n:
            continue
        key, k, dt = _PASS_TYPES[a.data_type]
        v = np.empty(n * k, dt)
        try:
            a.data.foreach_get(key, v)
        except Exception:
            continue
        out[nm] = v.reshape(n, k) if k > 1 else v
    return out


MARK = "nmg_mark"          # gravados pelo node group "NMG Marcar MoGraph"
MARK_ID = "nmg_id"
MARK_W = "nmg_weight"
MARK_MAIN = "nmg_main"     # marcadas com Principal viram clones; as outras são alvo de um canal
MARK_CH = "nmg_channel"


def _inst_attr(ip, name, n, dtype):
    a = ip.attributes.get(name)
    if a is None:
        return None
    v = np.empty(n, dtype)
    try:
        a.data.foreach_get("value", v)
    except Exception:
        return None
    return v


def _flatten(gs, M, path, out, src, depth=0, keep=None, info=None, inh=None):
    """Achata instâncias. Cada item: (kind, key, ref, Ms, pts, ids, pesos).

    No nível de cima, se houver o atributo nmg_mark, só as marcadas entram (info['marked'])."""
    ip = gs.instances_pointcloud()
    if ip is None or len(ip.points) == 0:
        return
    n = len(ip.points)
    refs = gs.instance_references()
    if keep is not None:
        keep.append(refs)   # as malhas dentro de cada referência são temporárias
    ri = np.empty(n, np.int32)
    ip.attributes[".reference_index"].data.foreach_get("value", ri)
    tr = np.empty(n * 16, np.float32)
    ip.attributes["instance_transform"].data.foreach_get("value", tr)
    Ms = M @ tr.reshape(n, 4, 4).astype(np.float64).transpose(0, 2, 1)  # vem column-major
    if depth == 0:
        mark = _inst_attr(ip, MARK, n, bool)
        ids = _inst_attr(ip, MARK_ID, n, np.int64)
        if ids is None:
            ids = _inst_attr(ip, "id", n, np.int64)       # ID do GN (Distribute, Simulation…)
        wts = _inst_attr(ip, MARK_W, n, np.float32)
        main = _inst_attr(ip, MARK_MAIN, n, bool)
        if info is not None:
            info["marked"] = mark is not None
        allowed = mark if mark is not None else np.ones(n, bool)
        ids = ids if ids is not None else np.arange(n)
        if mark is not None and main is not None:
            # alvos (marcadas sem Principal): guardados por canal, no espaço local da fonte
            tgt = mark & ~main
            if info is not None and tgt.any():
                ch = _inst_attr(ip, MARK_CH, n, np.int64)
                ch = ch if ch is not None else np.ones(n, np.int64)
                chans = {}
                for c in np.unique(ch[tgt]):
                    sel = np.nonzero(tgt & (ch == c))[0]
                    chans[int(c)] = (ids[sel].copy(), Ms[sel].copy())
                info["channels"] = chans
            allowed = mark & main
        wts = wts.astype(np.float64) if wts is not None else np.ones(n)
        extra = read_attrs(ip.attributes, n)
        extra.pop(MARK_ID, None)
        if info is not None:
            info["attrs"] = extra
        rows = np.arange(n)
    else:
        allowed = np.ones(n, bool)
        ids = np.full(n, inh[0]); wts = np.full(n, inh[1])
        rows = np.full(n, inh[2] if len(inh) > 2 else 0)
    for k, ref in enumerate(refs):
        sel = np.nonzero((ri == k) & allowed)[0]
        if not len(sel):
            continue
        key = path + (k,)
        if isinstance(ref, bpy.types.Object):
            ob = bpy.data.objects.get(ref.name)
            if ob is not None and ob is not src:
                out.append(("object", key, ob, Ms[sel], None, ids[sel], wts[sel], rows[sel]))
            continue
        if isinstance(ref, bpy.types.Collection):
            col = bpy.data.collections.get(ref.name)
            if col is not None:
                out.append(("collection", key, col, Ms[sel], None, ids[sel], wts[sel], rows[sel]))
            continue
        # GeometrySet: com nome de objeto real → aponta para o original
        ob = bpy.data.objects.get(ref.name) if ref.name else None
        if ob is not None and ob is not src and is_clonable(ob):
            pts = _co(ref.mesh) if ref.mesh is not None and len(ref.mesh.vertices) else None
            out.append(("object", key, ob, Ms[sel], pts, ids[sel], wts[sel], rows[sel]))
            continue
        if ref.mesh is not None and len(ref.mesh.vertices):
            out.append(("mesh", key, ref.mesh, Ms[sel], _co(ref.mesh), ids[sel], wts[sel], rows[sel]))
        if depth < 4 and ref.instances_pointcloud() is not None:
            for s in sel:
                _flatten(ref, Ms[s], key, out, src, depth + 1, keep, None, (ids[s], wts[s], rows[s]))


class InstanceRead(list):
    """Lista de instâncias que mantém o GeometrySet vivo (as malhas dentro dele
    são temporárias e somem quando ele é coletado)."""
    gs = None
    marked = False
    attrs = {}
    channels = {}


def read_instances(src, depsgraph):
    """Instâncias produzidas pelo objeto `src` (espaço local dele)."""
    if src is None:
        return InstanceRead()
    ev = src.evaluated_get(depsgraph)
    try:
        gs = bpy.types.GeometrySet.from_evaluated_object(ev)
    except Exception:
        return InstanceRead()
    out = []
    keep = [gs]
    info = {}
    _flatten(gs, np.eye(4), (), out, src, keep=keep, info=info)
    # agrupar entradas com a mesma chave (instâncias aninhadas)
    merged = {}
    order = []
    for kind, key, ref, Ms, pts, ids, wts, rows in out:
        if key in merged:
            merged[key][3].append(Ms); merged[key][5].append(ids); merged[key][6].append(wts)
            merged[key][7].append(rows)
        else:
            merged[key] = [kind, key, ref, [Ms], pts, [ids], [wts], [rows]]
            order.append(key)
    res = InstanceRead((merged[k][0], k, merged[k][2], np.concatenate(merged[k][3]), merged[k][4],
                        np.concatenate(merged[k][5]), np.concatenate(merged[k][6]), np.concatenate(merged[k][7]))
                       for k in order)
    res.gs = keep
    res.marked = bool(info.get("marked"))
    res.attrs = info.get("attrs", {})
    res.channels = info.get("channels", {})
    return res


def has_instances(src, depsgraph):
    return bool(read_instances(src, depsgraph))


def _signature(items):
    h = hashlib.md5()
    for kind, key, ref, Ms, pts, *_ in items:
        h.update(repr((kind, key)).encode())
        if kind == "mesh":
            h.update(repr((len(pts), len(ref.polygons), round(float(pts.sum()), 6),
                           round(float(np.abs(pts).sum()), 6))).encode())
        elif kind == "collection":
            h.update(ref.name.encode())
    return h.hexdigest()


def _sync_pieces(coll, items, src):
    """Garante na collection de pedaços um objeto por chave. Retorna {chave: objeto}."""
    sig = _signature(items)
    owned = {o.get(OWNED_KEY): o for o in coll.objects if o.get(OWNED)}
    by_key = {}
    if coll.get("nmg_sig") != sig:
        # geometria mudou (ex.: fratura refeita): refazer os pedaços próprios
        from .native import _discard
        _discard(list(owned.values()))
        owned = {}
        mats = [sl.material for sl in src.material_slots] if src is not None else []
        tag = coll.name[:-7] if coll.name.endswith("_pieces") else coll.name
        width = max(4, len(str(len(items))))
        for idx, (kind, key, ref, Ms, pts, *_r) in enumerate(items):
            skey = repr(key)
            if kind == "mesh":
                me = ref.copy()
                c = (pts.min(0) + pts.max(0)) * 0.5
                me.transform(Matrix.Translation((-c[0], -c[1], -c[2])))
                for mat in mats[len(me.materials):]:
                    me.materials.append(mat)
                me.name = f"{tag}_{idx:0{width}d}"
                ob = bpy.data.objects.new(me.name, me)
            elif kind == "collection":
                ob = bpy.data.objects.new(f"{tag}_{idx:0{width}d}", None)
                ob.instance_type = "COLLECTION"
                ob.instance_collection = ref
            else:
                continue
            ob[OWNED] = True
            ob[OWNED_KEY] = skey
            coll.objects.link(ob)
            owned[skey] = ob
        coll["nmg_sig"] = sig
    # objetos originais referenciados: ligar os que faltam, soltar os que saíram
    wanted = set()
    for kind, key, ref, Ms, pts, *_r in items:
        if kind == "object":
            wanted.add(ref.name)
            if ref.name not in coll.objects:
                coll.objects.link(ref)
            by_key[key] = ref
        else:
            ob = owned.get(repr(key))
            if ob is not None:
                by_key[key] = ob
    for o in list(coll.objects):
        if not o.get(OWNED) and o.name not in wanted:
            coll.objects.unlink(o)
    return by_key


def _clones_from_instances(out_ob, items, depsgraph):
    s = out_ob.nakan_mograph
    src = s.source_object
    coll = s.pieces_collection
    by_key = _sync_pieces(coll, items, src)
    rank = {o.name: i for i, o in enumerate(ordered_objects(coll))}
    F = np.array(out_ob.matrix_world.inverted() @ src.matrix_world)

    mats, pidx, rloc, corners, idl, wl, rl_ = [], [], [], [], [], [], []
    hull_by_rank = {}
    for kind, key, ref, Ms, pts, ids, wts, rows in items:
        ob = by_key.get(key)
        if ob is None:
            continue
        if kind == "mesh":
            c = (pts.min(0) + pts.max(0)) * 0.5
            T = np.eye(4); T[:3, 3] = c
            Mc = F @ Ms @ T
            local = pts - c
        else:
            Mc = F @ Ms
            if pts is None:
                ev = ob.evaluated_get(depsgraph)
                local = np.array([tuple(v) for v in ev.bound_box], dtype=np.float64)
            else:
                local = pts
        r = float(np.linalg.norm(local, axis=1).max()) if len(local) else 0.0
        rk = rank[ob.name]
        if rk not in hull_by_rank and len(local):
            hull_by_rank[rk] = _hulls.piece_hull(ob.name, local)
        lo, hi = local.min(0), local.max(0)
        box = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        mats.append(Mc); idl.append(ids); wl.append(wts); rl_.append(rows)
        pidx.append(np.full(len(Mc), rank[ob.name], np.int32))
        rloc.append(np.full(len(Mc), r))
        corners.append(np.broadcast_to(box, (len(Mc), 8, 3)))
    if not mats:
        return Clones(np.zeros((0, 3)), np.zeros(0)), []
    M = np.concatenate(mats)
    rl = np.concatenate(rloc); pi_ = np.concatenate(pidx); cn = np.concatenate(corners)
    ids = np.concatenate(idl); wts = np.concatenate(wl); rows = np.concatenate(rl_)
    # ordem dos clones = ID (do node de marcação; senão, ordem das instâncias no GN)
    o = np.argsort(ids, kind="stable")
    M, rl, pi_, cn, wts, rows, ids = M[o], rl[o], pi_[o], cn[o], wts[o], rows[o], ids[o]
    loc, quat, scl = decompose(M)
    radius = rl * np.abs(scl).max(axis=1)
    cw = np.einsum("nij,nkj->nki", M[:, :3, :3], cn) + M[:, None, :3, 3]
    tiny = (Hulls.box([[1e-4, 1e-4, 1e-4]]).pts, Hulls.box([[1, 1, 1]]).nrm)
    hl = _hulls.build([hull_by_rank.get(k, tiny) for k in range(len(rank))])
    clones = Clones(loc, radius, cw.reshape(-1, 3).min(0), cw.reshape(-1, 3).max(0),
                    rest_rot=quat, rest_scale=scl, piece_index=pi_, hulls=hl)
    for nm, arr in getattr(items, "attrs", {}).items():
        clones.attrs[nm] = arr[rows]
    clones.attrs["nmg_weight"] = wts
    clones.ids = ids
    clones.marked = bool(getattr(items, "marked", False))
    clones.channels = _channels_out(items, F)
    names = sorted({o.name for o in coll.objects})
    return clones, names


def _channels_out(items, F):
    """Alvos por canal no espaço da saída: {canal: (ids, pos, rot, escala)}, ordenados por ID."""
    out = {}
    for c, (ids, Ms) in getattr(items, "channels", {}).items():
        if not len(ids):
            continue
        o = np.argsort(ids, kind="stable")
        loc, quat, scl = decompose(F @ Ms[o])
        out[c] = (np.asarray(ids)[o], loc, quat, scl)
    return out


# ------------------------------------------------------------------ ilhas (sem instâncias)
def _split_tree(group_attr):
    """GN temporário: Split to Instances por piece_id ou por ilha."""
    t = bpy.data.node_groups.new("NMG_tmp_split", "GeometryNodeTree")
    t.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    t.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    gi = t.nodes.new("NodeGroupInput"); go = t.nodes.new("NodeGroupOutput")
    sp = t.nodes.new("GeometryNodeSplitToInstances"); sp.domain = "FACE"
    if group_attr:
        na = t.nodes.new("GeometryNodeInputNamedAttribute"); na.data_type = "INT"
        na.inputs["Name"].default_value = group_attr
        t.links.new(na.outputs["Attribute"], sp.inputs["Group ID"])
    else:
        isl = t.nodes.new("GeometryNodeInputMeshIsland")
        t.links.new(isl.outputs["Island Index"], sp.inputs["Group ID"])
    t.links.new(gi.outputs[0], sp.inputs["Geometry"])
    t.links.new(sp.outputs["Instances"], go.inputs[0])
    return t


def extract_island_pieces(context, src):
    """Malha sem instâncias → [(malha nova, matriz no mundo)] por ilha/piece_id."""
    if src.type != "MESH":
        raise RuntimeError("The object doesn't make instances and isn't a mesh.")
    dg = context.evaluated_depsgraph_get()
    me_eval = bpy.data.meshes.new_from_object(src.evaluated_get(dg), preserve_all_data_layers=True,
                                              depsgraph=dg)
    group_attr = "piece_id" if "piece_id" in me_eval.attributes else None
    tmp_ob = bpy.data.objects.new("NMG_tmp_split", me_eval)
    context.scene.collection.objects.link(tmp_ob)
    tmp_ob.matrix_world = src.matrix_world
    tree = _split_tree(group_attr)
    tmp_ob.modifiers.new("split", "NODES").node_group = tree
    pieces = []
    try:
        dg = context.evaluated_depsgraph_get()
        dg.update()
        mats = [sl.material for sl in src.material_slots]
        mw = np.array(tmp_ob.matrix_world)
        for kind, key, ref, Ms, pts, *_r in read_instances(tmp_ob, dg):
            if kind != "mesh":
                continue
            for Mi in Ms:
                me = ref.copy()
                for mat in mats[len(me.materials):]:
                    me.materials.append(mat)
                pieces.append((me, Matrix((mw @ Mi).tolist())))
    finally:
        bpy.data.objects.remove(tmp_ob)
        bpy.data.meshes.remove(me_eval)
        bpy.data.node_groups.remove(tree)
    if not pieces:
        raise RuntimeError("No pieces found in the object.")
    return pieces


def build_piece_collection(name, pieces, frame_matrix, coll=None):
    """Pedaços estáticos (ilhas) com pivot no centro do bbox, no espaço da saída."""
    coll = coll or bpy.data.collections.new(f"NMG_{name}_pieces")
    inv = frame_matrix.inverted()
    width = max(4, len(str(len(pieces))))
    for k, (me, mw) in enumerate(pieces):
        me.transform(inv @ mw)
        co = _co(me)
        c = (co.min(0) + co.max(0)) * 0.5 if len(co) else np.zeros(3)
        me.transform(Matrix.Translation((-c[0], -c[1], -c[2])))
        me.name = f"NMG_{name}_{k:0{width}d}"
        ob = bpy.data.objects.new(me.name, me)
        ob.location = c
        ob[OWNED] = True
        coll.objects.link(ob)
    return coll


def _collection_members(src_coll):
    """Objetos da collection que viram clones: os com geometria; sem nenhum, os Empties (nulls)."""
    objs = [ob for ob in src_coll.all_objects if is_clonable(ob)]
    if objs:
        return objs, False
    return [ob for ob in src_coll.all_objects if ob.type == "EMPTY" and not ob.get("nmg_helper")], True


def sync_collection(s):
    """Fonte collection ao vivo: objetos novos na collection entram, os tirados/apagados saem.
    Devolve True se mudou (aí a fonte precisa ser relida)."""
    src, pc = s.source_collection, s.pieces_collection
    if s.source_type != "COLLECTION" or src is None or pc is None:
        return False
    want, nulls = _collection_members(src)
    have = [o for o in pc.objects if not o.name.startswith("~NMG ")]
    if [o.name for o in want] == [o.name for o in have] and bool(pc.get("nmg_nulls")) == nulls:
        return False
    # mesma ordem da collection de origem (a do Outliner): é a ordem dos clones (IDs, Tracer)
    tail = [o for o in pc.objects if o.name.startswith("~NMG ")]
    for o in list(pc.objects):
        pc.objects.unlink(o)
    for o in want + tail:
        pc.objects.link(o)
    if nulls:
        pc["nmg_nulls"] = True
    elif "nmg_nulls" in pc:
        del pc["nmg_nulls"]
    return True


def link_collection_objects(name, src_coll):
    """Collection própria com os MESMOS objetos (ligados, não copiados)."""
    coll = bpy.data.collections.new(f"NMG_{name}_pieces")
    # sem objetos com geometria, os Empties (nulls): cada um vira um clone (bom para o Tracer ligar todos)
    objs, nulls = _collection_members(src_coll)
    if nulls:
        coll["nmg_nulls"] = True
    for ob in objs:
        coll.objects.link(ob)
    return coll


# ------------------------------------------------------------------ collection / estáticos
def _object_points(ob, depsgraph):
    """Pontos (espaço local do objeto) para medir raio e bounding box."""
    me = None
    if ob.type == "MESH":
        me = ob.data if not ob.users_scene else ob.evaluated_get(depsgraph).data
    if me is not None and len(me.vertices):
        return _co(me)
    ev = ob.evaluated_get(depsgraph)
    return np.array([tuple(c) for c in ev.bound_box], dtype=np.float64)


def _basis(ob):
    """Matriz no mundo. Pedaços fora da cena não são avaliados: usa matrix_basis."""
    return ob.matrix_world if ob.users_scene else ob.matrix_basis


def _clones_from_collection(out_ob, depsgraph):
    s = out_ob.nakan_mograph
    coll = s.pieces_collection
    # clones na ordem da collection (a do Outliner): é a ordem dos IDs e do Tracer;
    # o pedaço instanciado vem da ordem por nome (a do Collection Info)
    rank = {o.name: i for i, o in enumerate(ordered_objects(coll))}
    objs = [o for o in coll.objects if not o.name.startswith("~NMG ")]
    n = len(objs)
    inv = out_ob.matrix_world.inverted()
    pos = np.zeros((n, 3)); rot = np.zeros((n, 4)); scl = np.ones((n, 3)); rad = np.zeros(n)
    bmin = np.full(3, np.inf); bmax = np.full(3, -np.inf)
    hl = []
    for k, ob in enumerate(objs):
        # objetos da cena: mundo → espaço da saída. Pedaços próprios (fora da cena)
        # já guardam a transformação NO espaço da saída.
        m = (inv @ ob.matrix_world) if ob.users_scene else ob.matrix_basis.copy()
        loc, q, sc = m.decompose()
        pos[k] = loc; rot[k] = (q.w, q.x, q.y, q.z); scl[k] = sc
        pts = _object_points(ob, depsgraph)
        hl.append(_hulls.piece_hull(ob.name, pts) if len(pts) else
                  (Hulls.box([[1e-4] * 3]).pts, Hulls.box([[1] * 3]).nrm))
        M = np.array(m)
        w = pts @ M[:3, :3].T + M[:3, 3]
        rad[k] = np.linalg.norm(w - pos[k], axis=1).max() if len(w) else 0.0
        if len(w):
            bmin = np.minimum(bmin, w.min(0)); bmax = np.maximum(bmax, w.max(0))
    if n == 0:
        bmin = bmax = np.zeros(3)
    return Clones(pos, rad, bmin, bmax, rest_rot=rot, rest_scale=scl,
                  piece_index=np.array([rank[o.name] for o in objs], np.int64),
                  hulls=_hulls.build(hl) if hl else None), [o.name for o in objs]


# ------------------------------------------------------------------ pontos (Cloner)
def _attr(geo, name, kind):
    a = geo.attributes.get(name) if geo is not None else None
    if a is None or a.domain != "POINT":
        return None
    n = len(a.data)
    if kind == "QUAT" and a.data_type == "QUATERNION":
        out = np.empty(n * 4, np.float32); a.data.foreach_get("value", out); return out.reshape(-1, 4).astype(np.float64)
    if kind == "VEC" and a.data_type == "FLOAT_VECTOR":
        out = np.empty(n * 3, np.float32); a.data.foreach_get("vector", out); return out.reshape(-1, 3).astype(np.float64)
    if kind == "VEC" and a.data_type == "FLOAT":
        out = np.empty(n, np.float32); a.data.foreach_get("value", out); return np.repeat(out[:, None], 3, 1).astype(np.float64)
    if kind == "INT" and a.data_type in {"INT", "INT8"}:
        out = np.empty(n, np.int32); a.data.foreach_get("value", out); return out.astype(np.int64)
    return None


def read_points(src, depsgraph):
    """Pontos do objeto avaliado: (pos (N,3), rot (N,4) ou None, scale (N,3) ou None,
    índice (N,) ou None, normais (N,3) ou None), no espaço local do objeto."""
    ev = src.evaluated_get(depsgraph)
    try:
        gs = bpy.types.GeometrySet.from_evaluated_object(ev)
    except Exception:
        gs = None
    geo = None
    if gs is not None and gs.pointcloud is not None and len(gs.pointcloud.points):
        geo = gs.pointcloud
        pos = _attr(geo, "position", "VEC")
        nrm = None
    else:
        me = gs.mesh if gs is not None else None
        if me is None and ev.type == "MESH":
            me = ev.data
        if me is not None and len(me.vertices):
            geo = me
            pos = _co(me)
            nrm = np.empty(len(me.vertices) * 3, np.float32)
            me.vertex_normals.foreach_get("vector", nrm)
            nrm = nrm.reshape(-1, 3).astype(np.float64)
        elif gs is not None and gs.curves is not None and len(gs.curves.points):
            geo = gs.curves
            pos = _attr(geo, "position", "VEC")
            nrm = None
        else:
            return None
    idx = _attr(geo, "instance_index", "INT")
    if idx is None:
        idx = _attr(geo, "piece_index", "INT")
    read_points.last_attrs = read_attrs(geo.attributes, len(pos), "POINT")
    return pos, _attr(geo, "rotation", "QUAT"), _attr(geo, "scale", "VEC"), idx, nrm, gs


read_points.last_attrs = {}


def _z_to(nrm):
    """Quaternions que levam +Z até cada normal."""
    n = nrm / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
    z = np.array([0.0, 0.0, 1.0])
    axis = np.cross(np.broadcast_to(z, n.shape), n)
    w = 1.0 + n[:, 2]
    q = np.concatenate([w[:, None], axis], axis=1)
    flip = w < 1e-8                                    # normal = −Z
    q[flip] = [0.0, 1.0, 0.0, 0.0]
    return q / np.linalg.norm(q, axis=1, keepdims=True)


def clone_targets(s):
    if s.clone_mode == "OBJECT":
        return [s.clone_object] if s.clone_object is not None else []
    if s.clone_collection is None:
        return []
    return [o for o in ordered_objects(s.clone_collection) if is_clonable(o)]


_PLANE = {"XY": (0, 1, 2), "XZ": (0, 2, 1), "YZ": (1, 2, 0)}


def _axis_quat(axis, ang):
    """Quaternions de rotação `ang` (N,) em torno do eixo 0/1/2."""
    q = np.zeros((len(ang), 4)); q[:, 0] = np.cos(ang * 0.5); q[:, 1 + axis] = np.sin(ang * 0.5)
    return q


def layout_points(s):
    """Cloner: posições/rotações/escalas no espaço do objeto MoGraph (Linear, Grid, Radial, Honeycomb)."""
    from .engine.quat import euler_xyz_to_quat
    L = s.clone_layout
    if L == "LINEAR":
        n = int(s.lin_count); i = np.arange(n, dtype=np.float64)
        pos = i[:, None] * np.asarray(s.lin_offset, float)[None]
        rot = euler_xyz_to_quat(i[:, None] * np.asarray(s.lin_rotation, float)[None])
        scl = np.repeat((float(s.lin_scale) ** i)[:, None], 3, 1)
        return pos, rot, scl
    if L == "GRID":
        c = [max(int(v), 1) for v in s.grid_count]; sp = np.asarray(s.grid_spacing, float)
        ax = [(np.arange(k) - (k - 1) * 0.5) * sp[j] for j, k in enumerate(c)]
        gz, gy, gx = np.meshgrid(ax[2], ax[1], ax[0], indexing="ij")
        pos = np.stack([gx.ravel(), gy.ravel(), gz.ravel()], 1)
        return pos, None, None
    if L == "RADIAL":
        n = int(s.rad_count)
        a0, a1 = float(s.rad_start), float(s.rad_end)
        full = abs(abs(a1 - a0) - 2 * np.pi) < 1e-4
        ang = a0 + (a1 - a0) * (np.arange(n) / (n if full else max(n - 1, 1)))
        u, v, w = _PLANE[s.rad_plane]
        pos = np.zeros((n, 3)); pos[:, u] = np.cos(ang) * s.rad_radius; pos[:, v] = np.sin(ang) * s.rad_radius
        if s.rad_plane == "XZ":
            ang = -ang
        rot = _axis_quat(w, ang) if s.rad_align else None
        return pos, rot, None
    if L == "HONEYCOMB":
        cx, cy = (max(int(v), 1) for v in s.hex_count); d = float(s.hex_spacing)
        j, i = np.meshgrid(np.arange(cy), np.arange(cx), indexing="ij")
        x = (i + 0.5 * (j % 2)) * d; y = j * d * np.sqrt(3) / 2
        x = x - x.mean(); y = y - y.mean()
        u, v, _w = _PLANE[s.hex_plane]
        pos = np.zeros((cx * cy, 3)); pos[:, u] = x.ravel(); pos[:, v] = y.ravel()
        return pos, None, None
    return None


_fill_cache = {}


def _fill_key(s, fo, me_sig, scale):
    """Só o que muda QUAIS pontos ficam dentro: malha, escala, Spacing, Stagger, Shell. Mover ou girar
    o Fill Object só transforma os pontos guardados (animar o objeto não refaz o volume)."""
    return (fo.name, me_sig, tuple(round(v, 7) for v in scale),
            tuple(round(v, 7) for v in fill_step(s)), bool(s.fill_stagger), round(float(s.fill_shell), 7))


def fill_step(s):
    """Passo real da grade: Spacing × Scale (clone menor → mais clones, sempre encostados)."""
    return tuple(float(a) * float(b) for a, b in zip(s.fill_spacing, s.fill_scale))


def fill_layout(out_ob, depsgraph):
    """Cloner > Volume: posições (espaço do MoGraph) dos clones que preenchem o volume do Fill Object.
    A grade segue os eixos do Fill Object (sem a escala dele: o Spacing é em metros)."""
    from .engine import fill as _fill
    from mathutils.bvhtree import BVHTree
    s = out_ob.nakan_mograph
    fo = s.fill_object
    if fo is None or fo == out_ob:
        return np.zeros((0, 3)), None, None
    ev = fo.evaluated_get(depsgraph)
    try:
        me = ev.to_mesh()
    except RuntimeError:
        return np.zeros((0, 3)), None, None
    try:
        me.calc_loop_triangles()
        nv = len(me.vertices); nt = len(me.loop_triangles)
        V = np.empty(nv * 3); me.vertices.foreach_get("co", V); V = V.reshape(-1, 3)
        T = np.empty(nt * 3, np.int64); me.loop_triangles.foreach_get("vertices", T); T = T.reshape(-1, 3)
    finally:
        ev.to_mesh_clear()
    sig = (nv, nt, float(V.sum()) if nv else 0.0, float((V * V).sum()) if nv else 0.0)
    loc, rotm, sc = fo.matrix_world.decompose()
    R = np.array(rotm.to_matrix())
    t = np.asarray(loc)
    key = _fill_key(s, fo, sig, sc)
    hit = _fill_cache.get(out_ob.name)
    if hit is not None and hit[0] == key:
        P = hit[1]
    else:
        W = np.array(fo.matrix_world)
        Vw = V @ W[:3, :3].T + W[:3, 3]
        Vf = (Vw - t) @ R                       # no referencial do Fill Object, em metros
        P, _sp = _fill.fill_points(Vf, T, fill_step(s), s.fill_stagger)
        if len(P) and s.fill_shell > 0.0:
            bvh = BVHTree.FromPolygons([tuple(v) for v in Vf], [tuple(tr) for tr in T], all_triangles=True)
            keep = np.zeros(len(P), bool)
            sh = float(s.fill_shell)
            for i, p in enumerate(P):
                hitp = bvh.find_nearest(p, sh)
                keep[i] = hitp[0] is not None
            P = P[keep]
        _fill_cache[out_ob.name] = (key, P)
    Pw = P @ R.T + t
    Oi = np.array(out_ob.matrix_world.inverted())
    pos = Pw @ Oi[:3, :3].T + Oi[:3, 3]
    from mathutils import Euler
    own = Euler(tuple(s.fill_rotation), "XYZ").to_matrix()          # rotação de cada clone (Rotation)
    q = (out_ob.matrix_world.inverted().to_3x3() @ rotm.to_matrix() @ own).to_quaternion().normalized()
    rot = np.tile(np.array([q.w, q.x, q.y, q.z]), (len(pos), 1))
    scl = np.tile(np.asarray(s.fill_scale, dtype=np.float64), (len(pos), 1))
    return pos, rot, scl


def fill_watched(s):
    return {s.fill_object.name} if (s.source_type == "POINTS" and getattr(s, "clone_layout", "") == "VOLUME"
                                    and s.fill_object is not None) else set()


def _clones_from_points(out_ob, depsgraph):
    from .engine.quat import quat_to_matrix
    s = out_ob.nakan_mograph
    src = s.source_object
    coll = s.pieces_collection
    targets = clone_targets(s)
    if s.clone_layout == "VOLUME":
        lay = fill_layout(out_ob, depsgraph)
    else:
        lay = layout_points(s) if s.clone_layout != "POINTS" else None
    if lay is not None:
        data = (lay[0], lay[1], lay[2], None, None, None)
        read_points.last_attrs = {}
    else:
        data = read_points(src, depsgraph) if src is not None else None
    if not targets or data is None or len(data[0]) == 0:
        return Clones(np.zeros((0, 3)), np.zeros(0)), []
    pos, rot, scl, idx, nrm, _gs = data
    n = len(pos)
    # collection de pedaços = os alvos (ligados, não copiados)
    names = {o.name for o in targets}
    for o in list(coll.objects):
        if o.name not in names:
            coll.objects.unlink(o)
    for o in targets:
        if o.name not in coll.objects:
            coll.objects.link(o)
    rank = {o.name: i for i, o in enumerate(ordered_objects(coll))}
    nt = len(targets)
    if s.variant == "SEQUENCE":
        choice = np.arange(n) % nt
    elif s.variant == "ATTRIBUTE" and idx is not None:
        choice = np.mod(idx, nt)
    elif s.variant == "SORT":
        # faixas ao longo do eixo: o 1º objeto numa ponta, o último na outra
        ax = getattr(s, "sort_axis", "Z")
        v = np.asarray(pos, dtype=np.float64)[:, "XYZ".index(ax[-1])] * (-1.0 if ax.startswith("-") else 1.0)
        lo, hi = (float(v.min()), float(v.max())) if n else (0.0, 0.0)
        t = (v - lo) / (hi - lo) if hi > lo + 1e-12 else np.zeros(n)
        choice = np.minimum((t * nt).astype(np.int64), nt - 1)
    else:
        choice = np.random.default_rng([int(s.variant_seed) & 0xFFFFFFFF, 7]).integers(0, nt, n)
    trank = np.array([rank[o.name] for o in targets])
    pidx = trank[choice]
    if rot is None:
        rot = _z_to(nrm) if (s.align_normal and nrm is not None) else np.tile([1.0, 0.0, 0.0, 0.0], (n, 1))
    if scl is None:
        scl = np.ones((n, 3))
    F = np.eye(4) if lay is not None else np.array(out_ob.matrix_world.inverted() @ src.matrix_world)
    M = np.zeros((n, 4, 4)); M[:, 3, 3] = 1
    M[:, :3, :3] = quat_to_matrix(rot) * scl[:, None, :]
    M[:, :3, 3] = pos
    M = F[None] @ M
    loc, quat, sc = decompose(M)
    # forma de cada alvo (pontos locais do objeto)
    hl = []; rloc = np.zeros(len(rank)); boxes = np.zeros((len(rank), 8, 3))
    by_rank = {rank[o.name]: o for o in targets}
    for k in range(len(rank)):
        o = by_rank.get(k)
        pts = _object_points(o, depsgraph) if o is not None else np.zeros((1, 3))
        hl.append(_hulls.piece_hull(o.name, pts) if o is not None and len(pts) else
                  (Hulls.box([[1e-4] * 3]).pts, Hulls.box([[1] * 3]).nrm))
        rloc[k] = float(np.linalg.norm(pts, axis=1).max()) if len(pts) else 0.0
        lo, hi = pts.min(0), pts.max(0)
        boxes[k] = [[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])]
    radius = rloc[pidx] * np.abs(sc).max(axis=1)
    cw = np.einsum("nij,nkj->nki", M[:, :3, :3], boxes[pidx]) + M[:, None, :3, 3]
    c = Clones(loc, radius, cw.reshape(-1, 3).min(0), cw.reshape(-1, 3).max(0),
               rest_rot=quat, rest_scale=sc, piece_index=pidx, hulls=_hulls.build(hl))
    c.attrs.update(read_points.last_attrs)
    if "id" in c.attrs and np.asarray(c.attrs["id"]).ndim == 1:
        c.ids = np.asarray(c.attrs["id"]).astype(np.int64)
    return c, sorted(names)


# ------------------------------------------------------------------ curva como fonte
CURVE_DOT = "NMG Curve Point"


def curve_dot_object():
    """O 'pedaço' de um clone de curva: um vértice solto (não aparece nem no render)."""
    ob = bpy.data.objects.get(CURVE_DOT)
    if ob is None or ob.type != "MESH":
        me = bpy.data.meshes.new(CURVE_DOT)
        me.from_pydata([(0.0, 0.0, 0.0)], [], [])
        ob = bpy.data.objects.new(CURVE_DOT, me)
        ob.hide_render = True
    return ob


def is_curve_source(s):
    return (s.source_type == "OBJECT" and s.pieces_collection is not None
            and bool(s.pieces_collection.get("nmg_curve")) and s.source_object is not None)


def curve_samples(pl, n, closed_ends=False):
    """n pontos espaçados por igual na curva, na ordem dela. Numa curva fechada, closed_ends=False
    reparte a volta (i/n); True põe o último em cima do primeiro (a linha do Tracer fecha)."""
    if n <= 1:
        return pl.point(np.zeros(max(n, 0)))
    if pl.closed and not closed_ends:
        t = np.arange(n) / n
    else:
        t = np.linspace(0.0, 1.0, n)
    return pl.point(t)


def _clones_from_curve(out_ob, depsgraph):
    from . import extras
    s = out_ob.nakan_mograph
    dot = curve_dot_object()
    coll = s.pieces_collection
    for o in list(coll.objects):
        if o != dot:
            coll.objects.unlink(o)
    if dot.name not in coll.objects:
        coll.objects.link(dot)
    res = extras.curve_polyline(out_ob, s.source_object, depsgraph)
    if res is None:
        return Clones(np.zeros((0, 3)), np.zeros(0)), [dot.name]
    _key, pl = res
    n = int(s.curve_points)
    P = curve_samples(pl, n)
    tiny = Hulls.box([[1e-4] * 3])
    c = Clones(P, np.zeros(n), P.min(0) if n else None, P.max(0) if n else None,
               piece_index=np.zeros(n, np.int64), hulls=_hulls.build([(tiny.pts, tiny.nrm)]))
    c.ids = np.arange(n, dtype=np.int64)
    return c, [dot.name]


# ------------------------------------------------------------------ vértices (modo deformador)
def is_vertex_source(s):
    return (s.source_type == "OBJECT" and s.pieces_collection is not None
            and bool(s.pieces_collection.get("nmg_vertices")) and s.source_object is not None)


def island_count(me, limit=2):
    """Quantas partes soltas a malha tem (para no `limit`)."""
    nv = len(me.vertices)
    if nv == 0:
        return 0
    ed = np.empty(len(me.edges) * 2, np.int64); me.edges.foreach_get("vertices", ed)
    ed = ed.reshape(-1, 2)
    parent = np.arange(nv)

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a
    if len(ed) > 200000:                          # malha enorme: trata como uma peça só (sem custo)
        return 1
    for a, b in ed:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[ra] = rb
    roots = {find(i) for i in range(nv)}
    return len(roots)


def _clones_from_vertices(out_ob, depsgraph):
    s = out_ob.nakan_mograph
    src = s.source_object
    dot = curve_dot_object()
    coll = s.pieces_collection
    for o in list(coll.objects):
        if o != dot:
            coll.objects.unlink(o)
    if dot.name not in coll.objects:
        coll.objects.link(dot)
    ev = src.evaluated_get(depsgraph)
    try:
        me = ev.to_mesh()
    except RuntimeError:
        me = None
    try:
        if me is not None and len(me.vertices):
            co = _co(me)
            attrs = read_attrs(me.attributes, len(co), domain="POINT")
        else:
            co = None
    finally:
        ev.to_mesh_clear()
    if co is None:
        # sem malha: os pontos de uma nuvem de pontos (Geometry Nodes) ou de curvas
        data = read_points(src, depsgraph)
        if data is None:
            return Clones(np.zeros((0, 3)), np.zeros(0)), [dot.name]
        co = data[0]
        attrs = dict(read_points.last_attrs)
    M = np.array(out_ob.matrix_world.inverted() @ src.matrix_world)
    P = co @ M[:3, :3].T + M[:3, 3]
    n = len(P)
    tiny = Hulls.box([[1e-4] * 3])
    c = Clones(P, np.zeros(n), P.min(0), P.max(0), piece_index=np.zeros(n, np.int64),
               hulls=_hulls.build([(tiny.pts, tiny.nrm)]))
    c.ids = np.arange(n, dtype=np.int64)
    c.attrs.update(attrs)
    return c, [dot.name]


_built = {}


def _fingerprint(out_ob, items):
    """Resumo barato do que foi lido (matrizes, IDs, pesos, atributos, canais, geometria)."""
    import zlib
    c = 0
    parts = [np.asarray(out_ob.matrix_world.inverted() @ out_ob.nakan_mograph.source_object.matrix_world,
                        dtype=np.float64), _signature(items).encode(), str(bool(getattr(items, "marked", False)))]
    for kind, key, ref, Ms, pts, ids, wts, rows in items:
        parts += [Ms, ids, wts]
    for nm, arr in sorted(getattr(items, "attrs", {}).items()):
        parts += [nm, arr]
    for ch, (ids, Ms) in sorted(getattr(items, "channels", {}).items()):
        parts += [str(ch), ids, Ms]
    for p in parts:
        if isinstance(p, str):
            p = p.encode()
        elif isinstance(p, np.ndarray):
            p = np.ascontiguousarray(p).view(np.uint8) if p.dtype != object else repr(p.tolist()).encode()
        c = zlib.crc32(p, c)
    return (c, sum(len(it[3]) for it in items))


def clear_cache(out_ob=None):
    if out_ob is None:
        _built.clear()
    else:
        _built.pop(out_ob.session_uid, None)


def build_clones(out_ob, depsgraph):
    """Monta os Clones no espaço do objeto de saída."""
    s = out_ob.nakan_mograph
    if s.pieces_collection is None:
        return Clones(np.zeros((0, 3)), np.zeros(0)), []
    if s.source_type == "POINTS":
        return _clones_from_points(out_ob, depsgraph)
    if is_curve_source(s):
        return _clones_from_curve(out_ob, depsgraph)
    if is_vertex_source(s):
        if not read_instances(s.source_object, depsgraph):
            return _clones_from_vertices(out_ob, depsgraph)
        # a fonte passou a sair com instâncias (ex.: Instance on Points no GN): vira clone por instância
        pc = s.pieces_collection
        del pc["nmg_vertices"]
        dot = curve_dot_object()
        if dot.name in pc.objects:
            pc.objects.unlink(dot)
    if s.source_type == "OBJECT" and s.source_object is not None:
        items = read_instances(s.source_object, depsgraph)
        if items:
            # fonte com GN/animação relida a cada frame: se nada mudou, reaproveita os clones
            fp = _fingerprint(out_ob, items) if all(it[0] == "mesh" for it in items) else None
            hit = _built.get(out_ob.session_uid)
            if fp is not None and hit is not None and hit[0] == fp and s.pieces_collection.get("nmg_sig") == hit[3]:
                return hit[1], hit[2]
            clones, names = _clones_from_instances(out_ob, items, depsgraph)
            _built[out_ob.session_uid] = (fp, clones, names, s.pieces_collection.get("nmg_sig"))
            return clones, names
    return _clones_from_collection(out_ob, depsgraph)
