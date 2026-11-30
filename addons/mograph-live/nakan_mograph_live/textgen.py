"""Gerador Texto / Logo (Fase 9).

O texto (ou a curva/malha do logo) é convertido em malha (com extrude, bevel e
materiais do objeto) e separado em partes:
  CHAR   letra (pingos e acentos ficam junto da letra deles)
  WORD   palavra
  LINE   linha
  ISLAND cada ilha solta (bom para logos)
  WHOLE  tudo junto
Opcional: cada parte é fraturada (motor compilado). Os clones saem em ordem de
leitura (linha de cima para baixo, esquerda → direita): Step/Delay viram cascata.
O objeto original continua editável; mudar o texto refaz as partes no Live Edit.
"""
import time
import bpy
import numpy as np

from . import native
from .engine import FractureParams

OWNED = "nmg_owned"


# ------------------------------------------------------------------ ilhas
def _islands(me):
    """Rótulo de ilha por face (componentes conectados por vértice)."""
    nv, nf = len(me.vertices), len(me.polygons)
    lv = np.empty(len(me.loops), np.int64); me.loops.foreach_get("vertex_index", lv)
    ps = np.empty(nf, np.int64); me.polygons.foreach_get("loop_start", ps)
    pc = np.empty(nf, np.int64); me.polygons.foreach_get("loop_total", pc)
    face_of_loop = np.repeat(np.arange(nf), pc)
    # soldar vértices na mesma posição: texto convertido deixa frente, fundo e
    # laterais de cada letra desconectados
    co = np.empty(nv * 3); me.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
    size = float(np.linalg.norm(co.max(0) - co.min(0))) if nv else 1.0
    q = np.round(co / max(size * 1e-6, 1e-9)).astype(np.int64)
    _, weld = np.unique(q, axis=0, return_inverse=True)
    weld = weld.ravel()
    lv = weld[lv]
    nv = int(weld.max()) + 1 if nv else 0
    lab = np.arange(nv)
    # ligar os vértices de cada face ao primeiro vértice dela
    first = lv[np.repeat(ps, pc)]
    a, b = first, lv
    for _ in range(200):
        m = np.minimum(lab[a], lab[b])
        old = lab.copy()
        np.minimum.at(lab, a, m)
        np.minimum.at(lab, b, m)
        lab = lab[lab]                                # pular ponteiros
        if np.array_equal(lab, old):
            break
    flab = lab[lv[ps]]
    _, flab = np.unique(flab, return_inverse=True)
    return flab, face_of_loop, lv, ps, pc


def _island_stats(me, flab):
    co = np.empty(len(me.vertices) * 3); me.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
    area = np.empty(len(me.polygons)); me.polygons.foreach_get("area", area)
    cen = np.empty(len(me.polygons) * 3); me.polygons.foreach_get("center", cen); cen = cen.reshape(-1, 3)
    n = flab.max() + 1 if len(flab) else 0
    lo = np.full((n, 3), np.inf); hi = np.full((n, 3), -np.inf)
    np.minimum.at(lo, flab, cen); np.maximum.at(hi, flab, cen)
    A = np.bincount(flab, area, minlength=n)
    return lo, hi, A


def group_characters(me, flab, body=""):
    """Agrupa ilhas em letras, linhas e palavras. Retorna lista de grupos em ordem
    de leitura: [{'islands': [...], 'line': i, 'word': j}]."""
    lo, hi, A = _island_stats(me, flab)
    n = len(A)
    if n == 0:
        return []
    w = np.maximum(hi[:, 0] - lo[:, 0], 1e-9); h = np.maximum(hi[:, 1] - lo[:, 1], 1e-9)
    order = np.argsort(-A)
    owner = np.arange(n)
    majors = []
    for i in order:
        best, bscore = None, 0.0
        for m in majors:
            if A[i] > 0.35 * A[m]:
                continue                               # só peças pequenas (pingo/acento) se juntam
            ov = min(hi[i, 0], hi[m, 0]) - max(lo[i, 0], lo[m, 0])
            if ov <= 0.5 * w[i]:
                continue
            gap = max(lo[i, 1] - hi[m, 1], lo[m, 1] - hi[i, 1], 0.0)
            if gap > 0.8 * h[m]:
                continue
            score = ov / w[i] - gap / h[m]
            if score > bscore:
                best, bscore = m, score
        if best is None:
            majors.append(i)
        else:
            owner[i] = best
    groups = {m: [m] for m in majors}
    for i in range(n):
        if owner[i] != i:
            groups[owner[i]].append(i)
    gl = list(groups.values())
    glo = np.array([lo[g].min(0) for g in gl]); ghi = np.array([hi[g].max(0) for g in gl])
    gcy = (glo[:, 1] + ghi[:, 1]) * 0.5
    gh = np.median(ghi[:, 1] - glo[:, 1])
    # linhas: de cima para baixo
    oy = np.argsort(-gcy)
    line = np.zeros(len(gl), int); cur = 0
    for k in range(1, len(oy)):
        if gcy[oy[k - 1]] - gcy[oy[k]] > 0.6 * gh:
            cur += 1
        line[oy[k]] = cur
    seq = sorted(range(len(gl)), key=lambda g: (line[g], glo[g, 0]))
    # palavras: pelo texto digitado, se a contagem bater; senão, pelos espaços
    chars = [c for c in body if not c.isspace()]
    words = []
    if body and len(chars) == len(seq):
        wid = -1; prev_space = True
        for c in body:
            if c.isspace():
                prev_space = True
                continue
            if prev_space:
                wid += 1
            words.append(wid); prev_space = False
    else:
        wid = 0
        for k, g in enumerate(seq):
            if k > 0:
                pg = seq[k - 1]
                if line[g] != line[pg] or glo[g, 0] - ghi[pg, 0] > 0.35 * gh:
                    wid += 1
            words.append(wid)
    return [{"islands": gl[g], "line": int(line[g]), "word": int(words[k])} for k, g in enumerate(seq)]


def split_parts(me, mode, body=""):
    """Partes como listas de ilhas, em ordem de leitura."""
    flab = _islands(me)[0]
    if mode == "ISLAND":
        lo, hi, A = _island_stats(me, flab)
        idx = sorted(range(len(A)), key=lambda i: (-round((lo[i, 1] + hi[i, 1]) * 0.5, 3), lo[i, 0]))
        return flab, [[i] for i in idx]
    if mode == "WHOLE":
        return flab, [list(range(flab.max() + 1))] if len(flab) else []
    groups = group_characters(me, flab, body)
    if mode == "CHAR":
        return flab, [g["islands"] for g in groups]
    key = "word" if mode == "WORD" else "line"
    out = {}
    for g in groups:
        out.setdefault(g[key], []).extend(g["islands"])
    return flab, [out[k] for k in sorted(out)]


# ------------------------------------------------------------------ malhas
def _part_mesh(S, flab, isl):
    mask = np.isin(flab, isl)
    me = S.submesh(mask)
    for m in S.materials:
        me.materials.append(m)
    return me


def _thicken(me, thickness):
    """Texto/logo plano → sólido fino (para poder fraturar)."""
    t = bpy.data.node_groups.new("NMG_tmp_thick", "GeometryNodeTree")
    t.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    t.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    gi = t.nodes.new("NodeGroupInput"); go = t.nodes.new("NodeGroupOutput")
    ex = t.nodes.new("GeometryNodeExtrudeMesh"); ex.mode = "FACES"
    ex.inputs["Offset Scale"].default_value = thickness
    ex.inputs["Individual"].default_value = False
    jn = t.nodes.new("GeometryNodeJoinGeometry")
    fl = t.nodes.new("GeometryNodeFlipFaces")
    mg = t.nodes.new("GeometryNodeMergeByDistance")
    t.links.new(gi.outputs[0], ex.inputs["Mesh"]); t.links.new(gi.outputs[0], fl.inputs["Mesh"])
    t.links.new(ex.outputs["Mesh"], jn.inputs[0]); t.links.new(fl.outputs[0], jn.inputs[0])
    t.links.new(jn.outputs[0], mg.inputs[0]); t.links.new(mg.outputs[0], go.inputs[0])
    tmp = bpy.data.objects.new("NMG_tmp_thick", me)
    bpy.context.scene.collection.objects.link(tmp)
    tmp.modifiers.new("t", "NODES").node_group = t
    try:
        dg = bpy.context.evaluated_depsgraph_get(); dg.update()
        new = bpy.data.meshes.new_from_object(tmp.evaluated_get(dg), depsgraph=dg)
    finally:
        bpy.data.objects.remove(tmp)
        bpy.data.node_groups.remove(t)
    for m in me.materials:
        new.materials.append(m)
    return new


def _center(me):
    co = np.empty(len(me.vertices) * 3); me.vertices.foreach_get("co", co); co = co.reshape(-1, 3)
    c = (co.min(0) + co.max(0)) * 0.5 if len(co) else np.zeros(3)
    from mathutils import Matrix
    me.transform(Matrix.Translation((-c[0], -c[1], -c[2])))
    return c


def regenerate(out_ob, depsgraph=None, force=False):
    """Refaz as partes do texto/logo. Retorna segundos ou None (nada mudou)."""
    s = out_ob.nakan_mograph
    src = s.source_object
    coll = s.pieces_collection
    if src is None or coll is None:
        return None
    t0 = time.perf_counter()
    dg = depsgraph or bpy.context.evaluated_depsgraph_get()
    ts = s.text
    body = src.data.body if src.type == "FONT" else ""
    ev = src.evaluated_get(dg)
    me = bpy.data.meshes.new_from_object(ev, preserve_all_data_layers=True, depsgraph=dg)
    if not len(me.polygons):
        bpy.data.meshes.remove(me)
        return None
    co = np.empty(len(me.vertices) * 3); me.vertices.foreach_get("co", co)
    f = s.fracture
    key = repr((len(me.vertices), len(me.polygons), round(float(co.sum()), 6), body, ts.split, ts.fracture_parts,
                round(float(f.cell_size), 6), int(f.max_pieces), int(f.seed), round(float(f.gap), 6),
                int(f.inner_material), round(float(f.jitter), 4)))
    if not force and coll.get("nmg_text_key") == key and len(coll.objects):
        bpy.data.meshes.remove(me)
        return None
    if not me.materials and src.type == "FONT":
        for m in src.data.materials:
            me.materials.append(m)
    S = native.SourceMesh(me, (1, 1, 1))
    flab, parts = split_parts(me, ts.split, body)
    size = float(np.linalg.norm(S.verts.max(0) - S.verts.min(0)))
    flat = float(np.ptp(S.verts[:, 2])) < 1e-6 * max(size, 1e-6)
    pieces = []      # (malha, centro, parte)
    for pi, isl in enumerate(parts):
        pm = _part_mesh(S, flab, isl)
        if ts.fracture_parts and native._clip.HAVE_NUMBA:
            src_me = pm
            if flat:
                thick = max(float(np.ptp(S.verts[:, 1])) * 0.03, size * 0.004)
                src_me = _thicken(pm, thick)
                bpy.data.meshes.remove(pm)
            arrays = native._triangulate_source(src_me, (1, 1, 1))
            p = FractureParams(distribution=f.distribution, cell_size=float(f.cell_size), jitter=float(f.jitter),
                               seed=int(f.seed) + pi, gap=float(f.gap), max_pieces=int(f.max_pieces))
            res, _ = native.fracture_arrays(arrays, p, int(f.inner_material), None, True)
            mats = list(src_me.materials)
            for V, T, UV, M, S_, _g, _h in res:
                pmesh, c = native._tri_to_mesh(V, T, UV, M, S_, mats, (1, 1, 1))
                pieces.append((pmesh, c, pi))
            bpy.data.meshes.remove(src_me)
        else:
            c = _center(pm)
            pieces.append((pm, c, pi))
    bpy.data.meshes.remove(me)
    # objetos-pedaço (reaproveita os existentes; nomes em ordem de leitura)
    owned = sorted((o for o in coll.objects if o.get(OWNED)), key=lambda o: o.name)
    tag = coll.name[:-7] if coll.name.endswith("_pieces") else coll.name
    trash = []
    for k, (pm, c, pi) in enumerate(pieces):
        nm = f"{tag}_{k:05d}"
        if k < len(owned):
            ob = owned[k]
            old = ob.data
            ob.data = pm
            if old is not None and old.users == 0:
                trash.append(old)
        else:
            ob = bpy.data.objects.new(nm, pm)
            ob[OWNED] = True
            coll.objects.link(ob)
        pm.name = nm
        if ob.name != nm:
            ob.name = nm
        ob.location = c
        ob["nmg_part"] = pi
    native._discard(owned[len(pieces):], trash)
    coll["nmg_text_key"] = key
    s["nmg_parts"] = len(parts)
    return time.perf_counter() - t0


def create_output(context, src):
    from . import output, runtime
    sc = context.scene.nakan_mograph
    name = f"{src.name}_MoGraph"
    target = src.users_collection[0] if src.users_collection else context.scene.collection
    pcoll = bpy.data.collections.new(f"NMG_{name}_pieces")
    ob = output.create_output_object(name, pcoll, target, src.matrix_world.copy())
    s = ob.nakan_mograph
    s.source_type = "TEXT"
    s.source_object = src
    s.text.split = sc.text_split
    s.text.fracture_parts = sc.text_fracture
    for k in ("cell_size", "max_pieces", "seed", "gap", "inner_material", "jitter"):
        setattr(s.fracture, k, getattr(sc, k))
    s.bake_start = context.scene.frame_start
    s.bake_end = context.scene.frame_end
    dt = regenerate(ob, force=True)
    runtime.rt(ob).fracture_dirty = False
    src.hide_render = True
    try:
        src.hide_set(True)
    except RuntimeError:
        src.hide_viewport = True
    for o in context.selected_objects:
        o.select_set(False)
    context.view_layer.objects.active = ob
    ob.select_set(True)
    runtime.write_live(ob)
    return ob, dt
