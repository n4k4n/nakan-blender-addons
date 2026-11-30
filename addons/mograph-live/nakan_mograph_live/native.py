"""Fratura própria (Fase 2): recorte da malha por planos bissetores, sem boolean.

Para cada semente P, os vizinhos Q são visitados em ordem de distância e a
malha é cortada pelo plano bissetor (bmesh.bisect_plane, descartando o lado
de Q) e tampada (triangle_fill, que aceita tampa côncava e com furos).
Regra de parada: com R = maior distância de P a um vértice do pedaço atual,
quando |Q−P|/2 − Gap/2 ≥ R nenhum plano seguinte toca o pedaço.
(Descartar faces antes de cortar foi testado e QUEBRA as tampas: o laço de
corte dos planos seguintes fica aberto. Não refazer essa otimização.)
"""
import time
import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

from .engine import FractureParams, make_seeds, neighbor_order, bisector


def params_from(settings, src=None):
    dc = ()
    dr = 1.0
    dmin = 1.0
    dob = getattr(settings, "density_object", None)
    if dob is not None and src is not None:
        st = np.asarray(settings.stretch, dtype=np.float64)
        inv = src.matrix_world.inverted()
        c = np.array(inv @ dob.matrix_world.translation) / st
        sc = float(np.mean(np.abs(np.array(src.matrix_world.to_scale())))) or 1.0
        dc = tuple(round(float(x), 6) for x in c)
        dr = float(settings.density_radius) / sc
        dmin = float(settings.density_min)
    return FractureParams(
        distribution=settings.distribution, cell_size=float(settings.cell_size),
        jitter=float(settings.jitter), seed=int(settings.seed),
        stretch=tuple(float(v) for v in settings.stretch), gap=float(settings.gap),
        max_pieces=int(settings.max_pieces),
        detail=float(getattr(settings, "detail", 0.0)), detail_scale=float(getattr(settings, "detail_scale", 0.2)),
        detail_res=int(getattr(settings, "detail_res", 3)), clusters=int(getattr(settings, "clusters", 1)),
        density_center=dc, density_radius=dr, density_min=dmin)


class SourceMesh:
    """Malha fonte em arrays (espaço local do objeto, já esticado)."""

    def __init__(self, me, stretch):
        self.stretch = np.asarray(stretch, dtype=np.float64)
        nv, nl, nf = len(me.vertices), len(me.loops), len(me.polygons)
        co = np.empty(nv * 3); me.vertices.foreach_get("co", co)
        self.verts = co.reshape(-1, 3) / self.stretch
        self.loop_vert = np.empty(nl, np.int32); me.loops.foreach_get("vertex_index", self.loop_vert)
        self.poly_start = np.empty(nf, np.int32); me.polygons.foreach_get("loop_start", self.poly_start)
        self.poly_count = np.empty(nf, np.int32); me.polygons.foreach_get("loop_total", self.poly_count)
        self.mat = np.empty(nf, np.int32); me.polygons.foreach_get("material_index", self.mat)
        self.smooth = np.empty(nf, bool); me.polygons.foreach_get("use_smooth", self.smooth)
        self.uv = None
        if me.uv_layers.active is not None:
            uv = np.empty(nl * 2, np.float32); me.uv_layers.active.data.foreach_get("uv", uv)
            self.uv = uv.reshape(-1, 2)
            self.uv_name = me.uv_layers.active.name
        me.calc_loop_triangles()
        lt = np.empty(len(me.loop_triangles) * 3, np.int32)
        me.loop_triangles.foreach_get("vertices", lt)
        self.tris = lt.reshape(-1, 3)
        # malha fechada? (toda aresta com 2 faces)
        e = np.empty(len(me.edges) * 2, np.int32); me.edges.foreach_get("vertices", e)
        ek = np.empty(nl, np.int32); me.loops.foreach_get("edge_index", ek)
        self.closed = bool(len(ek)) and np.all(np.bincount(ek, minlength=len(me.edges)) == 2)
        self.materials = list(me.materials)
        self.hash = hash((nv, nf, round(float(co.sum()), 6), round(float(np.abs(co).sum()), 6), self.stretch.tobytes()))

    def full_bmesh(self):
        if getattr(self, "_full", None) is None:
            me = self.submesh(np.ones(len(self.poly_start), bool))
            self._full = bmesh.new()
            self._full.from_mesh(me)
            bpy.data.meshes.remove(me)
        return self._full.copy()

    def submesh(self, face_mask):
        """Malha temporária só com as faces marcadas (rápido, via foreach_set)."""
        faces = np.nonzero(face_mask)[0]
        counts = self.poly_count[faces]
        loops = np.concatenate([np.arange(s, s + c) for s, c in zip(self.poly_start[faces], counts)]) \
            if len(faces) else np.empty(0, np.int64)
        lv = self.loop_vert[loops]
        used, new_lv = np.unique(lv, return_inverse=True)
        me = bpy.data.meshes.new("NMG_tmp_cell")
        me.vertices.add(len(used))
        me.vertices.foreach_set("co", self.verts[used].astype(np.float32).ravel())
        me.loops.add(len(loops))
        me.loops.foreach_set("vertex_index", new_lv.astype(np.int32))
        me.polygons.add(len(faces))
        starts = np.concatenate([[0], np.cumsum(counts)[:-1]]).astype(np.int32) if len(faces) else np.empty(0, np.int32)
        me.polygons.foreach_set("loop_start", starts)
        me.polygons.foreach_set("material_index", self.mat[faces])
        me.polygons.foreach_set("use_smooth", self.smooth[faces])
        if self.uv is not None:
            layer = me.uv_layers.new(name=self.uv_name)
            layer.data.foreach_set("uv", self.uv[loops].ravel())
        me.update(calc_edges=True)
        return me


def _fill(bm, cut_edges, normal, inner_mat):
    if not cut_edges:
        return
    try:
        res = bmesh.ops.triangle_fill(bm, use_beauty=True, use_dissolve=True, edges=cut_edges, normal=normal)
    except Exception:
        return
    for f in res.get("geom", []):
        if isinstance(f, bmesh.types.BMFace):
            f.material_index = inner_mat
            f.smooth = False
            if f.normal.dot(normal) < 0:
                f.normal_flip()


def fracture(src_mesh: SourceMesh, p: FractureParams, inner_mat=1, fill=True, extra_points=None,
             time_limit=None):
    """Retorna (lista de (Mesh nova centrada, centro local), segundos, cortado?)."""
    t0 = time.perf_counter()
    S = src_mesh
    seeds = make_seeds(S.verts, S.tris, p, extra_points)
    order, dist = neighbor_order(seeds)
    out = []
    cut_short = False
    for i, P in enumerate(seeds):
        if time_limit is not None and time.perf_counter() - t0 > time_limit:
            cut_short = True
            break
        # NÃO descartar faces antes de cortar: sem elas, o laço de corte de
        # um plano seguinte fica aberto e a tampa não fecha (testado).
        bm = S.full_bmesh()
        for j in range(len(seeds) - 1):
            if not bm.verts:
                break
            vco = np.array([v.co for v in bm.verts])
            R = np.linalg.norm(vco - P, axis=1).max()
            if dist[i, j] * 0.5 - p.gap * 0.5 >= R:
                break                                  # regra de parada
            Q = seeds[order[i, j]]
            co, no = bisector(P, Q, p.gap)
            if np.all((vco - co) @ no <= 0):
                continue                               # plano não toca o pedaço
            res = bmesh.ops.bisect_plane(bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:],
                                         plane_co=Vector(co), plane_no=Vector(no),
                                         clear_outer=True, dist=1e-7)
            if fill:
                cut = [e for e in res["geom_cut"] if isinstance(e, bmesh.types.BMEdge)]
                _fill(bm, cut, Vector(no), inner_mat)
        if not bm.faces:
            bm.free()
            continue
        # de volta ao espaço sem esticar
        bmesh.ops.scale(bm, vec=Vector(S.stretch), verts=bm.verts[:])
        vco = np.array([v.co for v in bm.verts])
        c = (vco.min(0) + vco.max(0)) * 0.5
        bmesh.ops.translate(bm, vec=Vector(-c), verts=bm.verts[:])
        piece = bpy.data.meshes.new("NMG_piece")
        bm.to_mesh(piece)
        bm.free()
        for m in S.materials:
            piece.materials.append(m)
        out.append((piece, c))
    return out, time.perf_counter() - t0, cut_short


# ------------------------------------------------------------------ integração
OWNED = "nmg_owned"


def watertight(me, voxel):
    """Remesh por voxel (malhas abertas/sujas) via GN temporário. Retorna malha nova."""
    t = bpy.data.node_groups.new("NMG_tmp_remesh", "GeometryNodeTree")
    t.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    t.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    gi = t.nodes.new("NodeGroupInput"); go = t.nodes.new("NodeGroupOutput")
    m2v = t.nodes.new("GeometryNodeMeshToVolume"); v2m = t.nodes.new("GeometryNodeVolumeToMesh")
    for n in (m2v, v2m):
        n.inputs["Resolution Mode"].default_value = "Size"
        n.inputs["Voxel Size"].default_value = max(float(voxel), 1e-4)
    t.links.new(gi.outputs[0], m2v.inputs["Mesh"]); t.links.new(m2v.outputs[0], v2m.inputs["Volume"])
    t.links.new(v2m.outputs[0], go.inputs[0])
    tmp = bpy.data.objects.new("NMG_tmp_remesh", me)
    bpy.context.scene.collection.objects.link(tmp)
    tmp.modifiers.new("r", "NODES").node_group = t
    try:
        dg = bpy.context.evaluated_depsgraph_get(); dg.update()
        new = bpy.data.meshes.new_from_object(tmp.evaluated_get(dg), depsgraph=dg)
    finally:
        bpy.data.objects.remove(tmp)
        bpy.data.node_groups.remove(t)
    for m in me.materials:
        new.materials.append(m)
    return new


def _source_mesh(src, settings, depsgraph):
    ev = src.evaluated_get(depsgraph)
    me = bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=depsgraph)
    if settings.watertight:
        w = watertight(me, settings.voxel_size)
        bpy.data.meshes.remove(me)
        me = w
    S = SourceMesh(me, settings.stretch)
    bpy.data.meshes.remove(me)
    return S


def _guide_points(src, settings, depsgraph):
    g = settings.seeds_object
    if g is None:
        return None
    ev = g.evaluated_get(depsgraph)
    try:
        me = ev.to_mesh()
    except RuntimeError:
        return None
    try:
        co = np.empty(len(me.vertices) * 3); me.vertices.foreach_get("co", co)
    finally:
        ev.to_mesh_clear()
    M = np.array(src.matrix_world.inverted() @ g.matrix_world)
    co = co.reshape(-1, 3) @ M[:3, :3].T + M[:3, 3]
    return co / np.asarray(settings.stretch, dtype=np.float64)


def regenerate(out_ob, depsgraph=None, force=False):
    """Refaz os pedaços do objeto MoGraph com o motor próprio. Retorna segundos ou None."""
    s = out_ob.nakan_mograph
    src = s.source_object
    coll = s.pieces_collection
    if src is None or coll is None:
        return None
    t0 = time.perf_counter()
    dg = depsgraph or bpy.context.evaluated_depsgraph_get()
    f = s.fracture
    guide = _guide_points(src, f, dg)
    fast = _clip.HAVE_NUMBA
    if fast:
        data = source_arrays(src, f, dg)
        if data is None:
            return None
        arrays, closed, mats, shash = data
    else:
        S = _source_mesh(src, f, dg)
        closed, mats, shash = S.closed, S.materials, S.hash
    key = repr((params_from(f, src).key(), shash, int(f.inner_material),
                None if guide is None else round(float(guide.sum()), 6)))
    if not force and coll.get("nmg_native_key") == key and len(coll.objects):
        return None
    if fast:
        res, _ = fracture_arrays(arrays, params_from(f, src), int(f.inner_material), guide, closed)
    else:
        pieces, _, _ = fracture(S, params_from(f), inner_mat=int(f.inner_material), fill=S.closed,
                                extra_points=guide)
    # reaproveitar objetos E malhas existentes (reescreve a geometria no lugar); nomes estáveis
    owned = sorted((o for o in coll.objects if o.get(OWNED)), key=lambda o: o.name)
    tag = coll.name[:-7] if coll.name.endswith("_pieces") else coll.name
    width = 5
    count = len(res) if fast else len(pieces)
    detailed = fast and float(getattr(f, "detail", 0.0)) != 0.0
    st = np.asarray(f.stretch, dtype=np.float64)
    from . import hulls as _hulls
    trash = []
    for k in range(count):
        nm = f"{tag}_{k:0{width}d}"
        ob = owned[k] if k < len(owned) else None
        reuse = ob is not None and isinstance(ob.data, bpy.types.Mesh) and ob.data.users == 1
        if fast:
            V, T, UV, M, S_, FG, hl = res[k]
            me, c = _tri_to_mesh(V, T, UV, M, S_, mats, f.stretch, nm, ob.data if reuse else None,
                                 FG if detailed else None)
        else:
            me, c = pieces[k]
        if ob is None:
            ob = bpy.data.objects.new(nm, me)
            ob[OWNED] = True
            coll.objects.link(ob)
        elif ob.data is not me:
            old = ob.data
            ob.data = me
            if old is not None and old.users == 0:
                trash.append(old)
        if me.name != nm:
            me.name = nm
        if ob.name != nm:
            ob.name = nm
        ob.location = c
        if fast:
            hp, hn = hl
            if isinstance(hp, str):                       # cluster: hull dos pontos das células
                hp, hn = _hulls.hull_of_points(hn)
            hp = hp * st - c                              # mesmo espaço local da malha do pedaço
            hn = hn / st; hn = hn / np.linalg.norm(hn, axis=1, keepdims=True)
            co = np.empty(len(me.vertices) * 3); me.vertices.foreach_get("co", co)
            _hulls._cache[(ob.name, len(me.vertices), round(float(co.sum()), 6))] = \
                (hp, np.unique(np.round(hn, 6), axis=0))
    _discard(owned[count:], trash)
    coll["nmg_native_key"] = key
    s["nmg_open_mesh"] = not closed
    return time.perf_counter() - t0


def _discard(objects, meshes=()):
    """Apaga objetos-pedaço e malhas órfãs de uma vez (remover 1 a 1 é O(n²) no Blender)."""
    ids = list(objects)
    for o in objects:
        if isinstance(o.data, bpy.types.Mesh) and o.data.users == 1:
            ids.append(o.data)
    ids.extend(m for m in meshes if m is not None and m.users == 0)
    if ids:
        bpy.data.batch_remove(list({id(i): i for i in ids}.values()))


def create_output(context, src):
    """Gera o objeto MoGraph com a fratura própria a partir do objeto `src`."""
    from . import output, runtime
    from .ops import _set_source_hidden
    sc = context.scene.nakan_mograph
    name = f"{src.name}_MoGraph"
    target = src.users_collection[0] if src.users_collection else context.scene.collection
    pcoll = bpy.data.collections.new(f"NMG_{name}_pieces")
    ob = output.create_output_object(name, pcoll, target, src.matrix_world.copy())
    s = ob.nakan_mograph
    s.source_type = "OBJECT"
    s.source_object = src
    for k in s.fracture.bl_rna.properties.keys():
        if k not in {"rna_type", "name"} and hasattr(sc, k):
            try:
                setattr(s.fracture, k, getattr(sc, k))
            except (AttributeError, TypeError):
                pass
    s.fracture.engine = "NATIVE"
    runtime.add_push_effector(s)          # fratura: Push Apart pronto (Distance 0)
    s.bake_start = context.scene.frame_start
    s.bake_end = context.scene.frame_end
    dt = regenerate(ob, force=True)
    runtime.rt(ob).fracture_dirty = False
    _set_source_hidden(s, True)
    for o in context.selected_objects:
        o.select_set(False)
    context.view_layer.objects.active = ob
    ob.select_set(True)
    runtime.write_live(ob)
    return ob, dt


# ------------------------------------------------------------------ motor compilado (Fase 2.1)
from .engine import clip as _clip


def _triangulate_source(me, stretch):
    me.calc_loop_triangles()
    nt = len(me.loop_triangles)
    co = np.empty(len(me.vertices) * 3); me.vertices.foreach_get("co", co)
    V = co.reshape(-1, 3) / np.asarray(stretch, dtype=np.float64)
    T = np.empty(nt * 3, np.int32); me.loop_triangles.foreach_get("vertices", T)
    L = np.empty(nt * 3, np.int32); me.loop_triangles.foreach_get("loops", L)
    M = np.empty(nt, np.int32); me.loop_triangles.foreach_get("material_index", M)
    S = np.empty(nt, bool); me.loop_triangles.foreach_get("use_smooth", S)
    if me.uv_layers.active is not None:
        uv = np.empty(len(me.loops) * 2, np.float32); me.uv_layers.active.data.foreach_get("uv", uv)
        UV = uv.reshape(-1, 2)[L].reshape(nt, 3, 2).astype(np.float64)
    else:
        UV = np.zeros((nt, 3, 2))
    return (np.ascontiguousarray(V), T.reshape(-1, 3).astype(np.int64), np.ascontiguousarray(UV),
            M.astype(np.int64), S.astype(np.bool_))


def _cap(V, segs, no, inner_mat):
    """Tampa(s) a partir das arestas de borda no plano. Retorna (T, UV, M, S) novos."""
    loops = _clip.chain_loops(segs)
    if not loops:
        return None
    T, u, v = _clip.triangulate_loops(V, loops, no)
    if not len(T):
        return None
    e1 = V[T[:, 1]] - V[T[:, 0]]; e2 = V[T[:, 2]] - V[T[:, 0]]
    if float(np.cross(e1, e2).sum(axis=0) @ np.asarray(no)) < 0:
        T = T[:, ::-1].copy()
    P = V[T]
    UV = np.stack([P @ u, P @ v], axis=-1)
    return T, UV, np.full(len(T), inner_mat, np.int64), np.zeros(len(T), np.bool_)


def _tri_to_mesh(V, T, UV, M, S, materials, stretch, name="NMG_piece", me=None, FG=None):
    """Malha do pedaço. Com `me`, reescreve a malha existente no lugar (criar e apagar
    milhares de datablocks é o que mais pesa no Blender)."""
    V = V * np.asarray(stretch)
    c = (V.min(0) + V.max(0)) * 0.5
    V = V - c
    if me is None:
        me = bpy.data.meshes.new(name)
    else:
        me.clear_geometry()
        for a in [a.name for a in me.attributes if not a.is_internal and not a.is_required]:
            if a in me.attributes:
                me.attributes.remove(me.attributes[a])
        if list(me.materials) != list(materials):
            me.materials.clear()
            for m in materials:
                me.materials.append(m)
        materials = ()
    me.vertices.add(len(V))
    me.vertices.foreach_set("co", V.astype(np.float32).ravel())
    nl = len(T) * 3
    me.loops.add(nl)
    me.loops.foreach_set("vertex_index", T.astype(np.int32).ravel())
    me.polygons.add(len(T))
    me.polygons.foreach_set("loop_start", np.arange(0, nl, 3, dtype=np.int32))
    me.polygons.foreach_set("material_index", M.astype(np.int32))
    me.polygons.foreach_set("use_smooth", S.astype(bool))
    uvl = me.uv_layers.new(name="UVMap")
    uvl.data.foreach_set("uv", UV.astype(np.float32).ravel())
    me.update(calc_edges=True)
    if FG is not None and len(FG):
        # arestas vivas entre grupos (superfície × tampa × tampa): o detalhe fica liso por dentro
        ek = np.empty(nl, np.int32); me.loops.foreach_get("edge_index", ek)
        fg = np.repeat(np.asarray(FG, dtype=np.int64), 3)
        ne = len(me.edges)
        mn = np.full(ne, np.iinfo(np.int64).max); mx = np.full(ne, np.iinfo(np.int64).min)
        np.minimum.at(mn, ek, fg); np.maximum.at(mx, ek, fg)
        cnt = np.bincount(ek, minlength=ne)
        sharp = (mn != mx) | (cnt == 1)
        at = me.attributes.new("sharp_edge", "BOOLEAN", "EDGE")
        at.data.foreach_set("value", sharp)
    for m in materials:
        me.materials.append(m)
    return me, c


_src_cache = {}


def source_arrays(src, settings, depsgraph):
    """Malha fonte triangulada (com cache entre atualizações ao vivo)."""
    ev = src.evaluated_get(depsgraph)
    me = ev.data if ev.type == "MESH" else None
    if me is None:
        return None
    co = np.empty(len(me.vertices) * 3); me.vertices.foreach_get("co", co)
    key = (src.name, len(me.vertices), len(me.polygons), round(float(co.sum()), 6),
           round(float(np.abs(co).sum()), 6), bool(settings.watertight), round(float(settings.voxel_size), 6),
           tuple(round(float(x), 6) for x in settings.stretch))
    hit = _src_cache.get(src.name)
    if hit is not None and hit[0] == key:
        return hit[1]
    tmp = bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=depsgraph)
    if settings.watertight:
        w = watertight(tmp, settings.voxel_size)
        bpy.data.meshes.remove(tmp)
        tmp = w
    arrays = _triangulate_source(tmp, settings.stretch)
    ek = np.empty(len(tmp.loops), np.int32); tmp.loops.foreach_get("edge_index", ek)
    closed = bool(len(ek)) and bool(np.all(np.bincount(ek, minlength=len(tmp.edges)) == 2))
    mats = list(tmp.materials)
    bpy.data.meshes.remove(tmp)
    data = (arrays, closed, mats, hash(key))
    _src_cache[src.name] = (key, data)
    return data


def _assign_clusters(seeds, p):
    """Cada célula → um cluster (centros sorteados entre as sementes)."""
    n = len(seeds)
    if p.clusters <= 1 or n < 2:
        return np.arange(n)
    m = max(1, int(round(n / float(p.clusters))))
    rng = np.random.default_rng([int(p.seed) & 0xFFFFFFFF, 31])
    centers = seeds[rng.choice(n, m, replace=False)]
    cl = np.empty(n, np.int64)
    blk = max(1, 4_000_000 // max(m, 1))
    for s0 in range(0, n, blk):
        d = ((seeds[s0:s0 + blk, None] - centers[None]) ** 2).sum(-1)
        cl[s0:s0 + blk] = d.argmin(1)
    return cl


def _weld(V, T, tol):
    key = np.round(V / tol).astype(np.int64)
    _, first, inv = np.unique(key, axis=0, return_index=True, return_inverse=True)
    return V[first], inv.ravel()[T]


def fracture_arrays(arrays, p: FractureParams, inner_mat=1, extra_points=None, closed=True, threads=None):
    """Fratura compilada a partir dos arrays.

    Retorna [(V, T, UV, M, S, FG, (hull_pts, hull_normals))] e tempos. FG = grupo da
    face (−1 superfície, ≥0 tampas), usado para as arestas vivas do detalhe."""
    import os
    from concurrent.futures import ThreadPoolExecutor
    from .engine import detail as _detail
    t0 = time.perf_counter()
    V0, T0, UV0, M0, S0 = arrays
    seeds = make_seeds(V0, T0, p, extra_points, closed=bool(closed))
    K = 96
    order, dist = neighbor_order(seeds, K)
    full = order.shape[1] == len(seeds) - 1
    size = float(np.linalg.norm(V0.max(0) - V0.min(0)))
    eps = 1e-7 * max(size, 1e-6)
    lo = V0.min(0) - size * 0.05 - 1e-3; hi = V0.max(0) + size * 0.05 + 1e-3
    gap = float(p.gap)
    cl = _assign_clusters(seeds, p)
    use_detail = p.detail != 0.0 and _detail.HAVE_NUMBA
    perm = _detail.perm_table(p.seed) if use_detail else None
    t_seeds = time.perf_counter() - t0

    def neighbors(i):
        P = np.ascontiguousarray(seeds[i])
        gid = order[i]; nd = dist[i]
        if not full:
            # garantir que os K vizinhos bastam: a célula não pode alcançar além do K-ésimo
            nb = np.ascontiguousarray(seeds[gid])
            pts = _clip.convex_cell_nb(P, nb, np.ascontiguousarray(nd), lo, hi, gap, eps)[0]
            R = float(np.sqrt(((pts - P) ** 2).sum(1)).max()) if len(pts) else np.inf
            if nd[-1] * 0.5 - gap * 0.5 < R:
                dd = np.sqrt(((seeds - P) ** 2).sum(1)); dd[i] = np.inf
                gid = np.argsort(dd, kind="stable")[:-1]; nd = dd[gid]
        Q = seeds[gid]
        same = cl[gid] == cl[i]
        if gap > 0 and same.any():
            # dentro do cluster o corte é sem gap (os pedaços vão se juntar): desloca o vizinho
            # para o bissetor com gap cair no lugar do bissetor sem gap
            Q = Q.copy(); nd = nd.copy()
            u = (Q[same] - P) / np.maximum(nd[same], 1e-30)[:, None]
            Q[same] += u * gap; nd[same] += gap
            o = np.argsort(nd, kind="stable")
            Q, nd, gid, same = Q[o], nd[o], gid[o], same[o]
        nsign = np.where(gid > i, 1.0, -1.0)
        return P, np.ascontiguousarray(Q), np.ascontiguousarray(nd), nsign, same.astype(np.bool_)

    def cell(i):
        P, nb, nd, nsign, skip = neighbors(i)
        V, T, UV, M, S, CG, CN = _clip.cell_piece_nb(V0, T0, UV0, M0, S0, P, nb, nd, lo, hi, gap, eps,
                                                     int(inner_mat), bool(closed), nsign, skip)
        if not len(T):
            return None
        used = np.unique(T)
        Vp = V[used]
        blo = Vp.min(0); bhi = Vp.max(0)
        if use_detail:
            V, T, UV, M, S, FG = _detail.detail_piece(V, T, UV, M, S, CG, CN, p.detail, p.detail_scale,
                                                      maxlev=int(p.detail_res), perm=perm)
        else:
            FG = CG
        # hull de colisão: a própria célula cortada pela caixa do pedaço (convexo, justo)
        pts, offs, fid, fco, fno = _clip.convex_cell_nb(P, nb, nd, blo, bhi, gap, eps)
        hp = np.unique(np.round(pts, 9), axis=0)
        if use_detail:
            # o ruído pode passar da célula: hull inflado pela força
            c = hp.mean(0); d = hp - c
            hp = hp + d / np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-12) * abs(p.detail)
        return (V, T, UV, M, S, FG, (hp, fno), i)
    n = len(seeds)
    workers = threads or max(1, (os.cpu_count() or 1))
    if workers > 1 and n > 4:
        with ThreadPoolExecutor(workers) as ex:
            res = list(ex.map(cell, range(n)))
    else:
        res = [cell(i) for i in range(n)]
    res = [r for r in res if r is not None]
    if p.clusters > 1:
        res = _merge_clusters(res, cl, max(size * 1e-6, eps * 100), int(inner_mat))
    else:
        res = [r[:7] for r in res]
    return res, {"seeds": t_seeds, "cells": time.perf_counter() - t0 - t_seeds}


def _fix_tjunctions(V, T, UV, M, S, FG, tol, passes=6):
    """Costura T-junctions (vértice no meio da aresta do vizinho) dividindo o triângulo
    em leque. Acontece nas emendas das células que viram um pedaço só."""
    for _ in range(passes):
        e = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
        tri = np.tile(np.arange(len(T)), 3); cor = np.repeat(np.arange(3), len(T))
        key = np.sort(e, axis=1)
        _, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
        op = cnt[inv.ravel()] == 1
        if not op.any():
            break
        oe, ot, oc = e[op], tri[op], cor[op]
        ov = np.unique(oe)
        A = V[oe[:, 0]]; B = V[oe[:, 1]]; P = V[ov]
        AB = B - A; L2 = np.maximum((AB ** 2).sum(1), 1e-30)
        sp = np.einsum("eik,ek->ei", P[None] - A[:, None], AB) / L2[:, None]          # (E, P)
        Q = A[:, None] + sp[..., None] * AB[:, None]
        d = np.sqrt(((Q - P[None]) ** 2).sum(-1))
        L = np.sqrt(L2)[:, None]
        hit = (d < tol) & (sp * L > tol) & ((1 - sp) * L > tol)
        if not hit.any():
            break
        done = set(); newT, newUV, newM, newS, newG = [], [], [], [], []
        drop = np.zeros(len(T), bool)
        for k in np.nonzero(hit.any(1))[0]:
            t = int(ot[k])
            if t in done:
                continue
            done.add(t); drop[t] = True
            c0 = int(oc[k]); a, b, c = T[t, c0], T[t, (c0 + 1) % 3], T[t, (c0 + 2) % 3]
            ua, ub, uc = UV[t, c0], UV[t, (c0 + 1) % 3], UV[t, (c0 + 2) % 3]
            idx = np.nonzero(hit[k])[0]
            o = np.argsort(sp[k, idx])
            chain = [a] + list(ov[idx[o]]) + [b]
            ss = [0.0] + list(sp[k, idx[o]]) + [1.0]
            for i in range(len(chain) - 1):
                newT.append((chain[i], chain[i + 1], c))
                newUV.append((ua + (ub - ua) * ss[i], ua + (ub - ua) * ss[i + 1], uc))
                newM.append(M[t]); newS.append(S[t]); newG.append(FG[t])
        keep = ~drop
        T = np.concatenate([T[keep], np.array(newT, np.int64)])
        UV = np.concatenate([UV[keep], np.array(newUV)])
        M = np.concatenate([M[keep], np.array(newM, M.dtype)])
        S = np.concatenate([S[keep], np.array(newS, S.dtype)])
        FG = np.concatenate([FG[keep], np.array(newG, FG.dtype)])
    return T, UV, M, S, FG


def _open_loops(T):
    """Laços das bordas abertas, no sentido do buraco; separa laços que se tocam num vértice."""
    e = np.concatenate([T[:, [0, 1]], T[:, [1, 2]], T[:, [2, 0]]])
    key = np.sort(e, axis=1)
    _, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    op = e[cnt[inv.ravel()] == 1]
    out = {}
    for a, b in op:
        out.setdefault(int(b), []).append(int(a))
    loops = []
    for start in list(out):
        while out.get(start):
            path = [start]; pos = {start: 0}; cur = start
            while True:
                nx = out.get(cur)
                if not nx:
                    path = None
                    break
                nxt = nx.pop()
                if nxt in pos:
                    i = pos[nxt]
                    cyc = path[i:]
                    if len(cyc) >= 3:
                        loops.append(np.array(cyc, np.int64))
                    for v in path[i + 1:]:
                        pos.pop(v, None)
                    path = path[:i + 1]
                    cur = nxt
                    if nxt == start and not out.get(start):
                        break
                    continue
                pos[nxt] = len(path); path.append(nxt); cur = nxt
            if path is None:
                break
    return loops


def _fill_planar_holes(V, T, UV, M, S, FG, inner_mat):
    """Fecha bordas abertas (frestas do Gap nas emendas do cluster). Retorna V também."""
    loops = _open_loops(T)
    if not loops:
        return V, T, UV, M, S, FG
    g0 = int(FG.max()) + 1 if len(FG) else 0
    addT, addUV, addV = [], [], []
    nv = len(V)
    for lp in loops:
        P = V[lp]
        no = np.zeros(3)
        for i in range(len(lp)):                          # normal de Newell
            a, b = P[i], P[(i + 1) % len(lp)]
            no += np.array([(a[1] - b[1]) * (a[2] + b[2]), (a[2] - b[2]) * (a[0] + b[0]), (a[0] - b[0]) * (a[1] + b[1])])
        L = np.linalg.norm(no)
        if L < 1e-20:
            no = np.cross(P[1] - P[0], P[2] - P[0]); L = np.linalg.norm(no)
            if L < 1e-20:
                continue
        no /= L
        # (pode dobrar a quina entre duas emendas: projeta no plano médio)
        tr, u, v = _clip.triangulate_loops(V, [lp], no)
        if len(tr) != len(lp) - 2:
            # leque a partir do centro (frestas finas e tortas)
            c = P.mean(0); ci = nv + len(addV); addV.append(c)
            tr = np.array([(lp[i], lp[(i + 1) % len(lp)], ci) for i in range(len(lp))], np.int64)
            Vx = np.concatenate([V, np.array(addV)])
            e1 = Vx[tr[:, 1]] - Vx[tr[:, 0]]; e2 = Vx[tr[:, 2]] - Vx[tr[:, 0]]
        else:
            Vx = V
            e1 = V[tr[:, 1]] - V[tr[:, 0]]; e2 = V[tr[:, 2]] - V[tr[:, 0]]
        if float(np.cross(e1, e2).sum(0) @ no) < 0:
            tr = tr[:, ::-1].copy()
        Vx = np.concatenate([V, np.array(addV)]) if addV else V
        Pt = Vx[tr]
        addT.append(tr); addUV.append(np.stack([Pt @ u, Pt @ v], axis=-1))
    if not addT:
        return V, T, UV, M, S, FG
    if addV:
        V = np.concatenate([V, np.array(addV)])
    nT = np.concatenate(addT); nUV = np.concatenate(addUV)
    return (V, np.concatenate([T, nT]), np.concatenate([UV, nUV]),
            np.concatenate([M, np.full(len(nT), inner_mat, M.dtype)]),
            np.concatenate([S, np.zeros(len(nT), S.dtype)]),
            np.concatenate([FG, np.full(len(nT), g0, FG.dtype)]))


def _merge_clusters(res, cl, tol, inner_mat=1):
    groups = {}
    for r in res:
        groups.setdefault(int(cl[r[7]]), []).append(r)
    out = []
    for k in sorted(groups):
        g = groups[k]
        if len(g) == 1:
            out.append(g[0][:7]); continue
        Vs, Ts, UVs, Ms, Ss, FGs, HP = [], [], [], [], [], [], []
        off = 0; goff = 0
        for V, T, UV, M, S, FG, (hp, hn), _i in g:
            Vs.append(V); Ts.append(T + off); UVs.append(UV); Ms.append(M); Ss.append(S)
            FGs.append(np.where(FG >= 0, FG + goff, -1)); HP.append(hp)
            off += len(V); goff += int(FG.max()) + 1 if len(FG) else 0
        V = np.concatenate(Vs); T = np.concatenate(Ts)
        V, T = _weld(V, T, tol)
        bad = (T[:, 0] == T[:, 1]) | (T[:, 1] == T[:, 2]) | (T[:, 0] == T[:, 2])
        keep = ~bad
        T, UV, M, S, FG = _fix_tjunctions(V, T[keep], np.concatenate(UVs)[keep], np.concatenate(Ms)[keep],
                                          np.concatenate(Ss)[keep], np.concatenate(FGs)[keep], tol * 10)
        V, T, UV, M, S, FG = _fill_planar_holes(V, T, UV, M, S, FG, inner_mat)
        out.append((V, T, UV, M, S, FG, ("cluster", np.concatenate(HP))))
    return out


def fracture_fast(me_src, p: FractureParams, inner_mat=1, extra_points=None, closed=True, materials=(),
                  threads=None):
    """Mesma saída de fracture(), com a célula inteira compilada e células em paralelo."""
    t0 = time.perf_counter()
    arrays = _triangulate_source(me_src, p.stretch)
    res, tm = fracture_arrays(arrays, p, inner_mat, extra_points, closed, threads)
    t1 = time.perf_counter()
    out = [_tri_to_mesh(V, T, UV, M, S, materials, p.stretch) for V, T, UV, M, S, _g, _h in res]
    tm["meshes"] = time.perf_counter() - t1
    fracture_fast.last_timing = tm
    return out, time.perf_counter() - t0, False
