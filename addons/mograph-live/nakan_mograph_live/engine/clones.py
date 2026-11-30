"""Estrutura de clones: N elementos com transformação de repouso e forma."""
import numpy as np


class Clones:
    """Dados de repouso dos clones (o que o gerador produz).

    rest_pos   (N,3)  pivot de cada clone (centro do bbox, ou origem do objeto)
    rest_rot   (N,4)  rotação de repouso (w,x,y,z)
    rest_scale (N,3)  escala de repouso
    piece_index (N,)  qual pedaço (filho da collection de pedaços) cada clone usa
    radius     (N,)   raio do convex hull a partir do pivot
    hull_pts   (M,3)  vértices do convex hull em espaço local (opcional)
    hull_off   (N+1,) offsets de cada pedaço dentro de hull_pts
    bbox_min/max      bounding box de toda a geometria em repouso
    version           muda quando o gerador refaz os clones (chave de cache)
    """

    _counter = 0

    def __init__(self, rest_pos, radius, bbox_min=None, bbox_max=None,
                 hull_pts=None, hull_off=None, rest_rot=None, rest_scale=None, piece_index=None, hulls=None):
        self.rest_pos = np.ascontiguousarray(rest_pos, dtype=np.float64).reshape(-1, 3)
        self.radius = np.ascontiguousarray(radius, dtype=np.float64).reshape(-1)
        n = len(self.rest_pos)
        if rest_rot is None:
            rest_rot = np.zeros((n, 4)); rest_rot[:, 0] = 1.0
        if rest_scale is None:
            rest_scale = np.ones((n, 3))
        self.rest_rot = np.ascontiguousarray(rest_rot, dtype=np.float64).reshape(-1, 4)
        self.rest_scale = np.ascontiguousarray(rest_scale, dtype=np.float64).reshape(-1, 3)
        if piece_index is None:
            piece_index = np.arange(n)
        self.piece_index = np.ascontiguousarray(piece_index, dtype=np.int64)
        self.hulls = hulls   # push_hull.Hulls (por pedaço) ou None
        self.attrs = {}      # atributos por clone vindos do GN (ex.: "weight" do node de marcação)
        self.ids = np.arange(n)   # identidade estável (node de marcação / atributo id / índice)
        self.marked = False  # fonte usa o node "NMG Marcar MoGraph"
        self.channels = {}   # alvos marcados sem Principal: {canal: (ids, pos, rot, escala)}
        if len(self.radius) != n:
            raise ValueError("radius e rest_pos com tamanhos diferentes")
        if bbox_min is None or bbox_max is None:
            if n:
                bbox_min = (self.rest_pos - self.radius[:, None]).min(0)
                bbox_max = (self.rest_pos + self.radius[:, None]).max(0)
            else:
                bbox_min = bbox_max = np.zeros(3)
        self.bbox_min = np.asarray(bbox_min, dtype=np.float64)
        self.bbox_max = np.asarray(bbox_max, dtype=np.float64)
        self.hull_pts = hull_pts
        self.hull_off = hull_off
        Clones._counter += 1
        self.version = Clones._counter

    def __len__(self):
        return len(self.rest_pos)

    @property
    def center(self):
        return (self.bbox_min + self.bbox_max) * 0.5
