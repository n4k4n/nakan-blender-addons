"""Motor do Nakan MoGraph Live (numpy puro, sem bpy).

Mantido independente do Blender para poder ser testado fora dele e, na
Fase 10, ter os hot paths trocados por um módulo compilado com a mesma API.
"""
from .clones import Clones
from .quat import euler_xyz_to_quat, quat_mul, quat_identity, quat_to_matrix, matrix_to_quat, decompose
from .explosion import ExplosionParams, explosion
from .push_apart import PushApartParams, push_apart_sphere, PushApartStats, segments_projector
from .spatial import candidate_pairs, overlapping_pairs
from .pipeline import Pipeline
from .voronoi import FractureParams, make_seeds, neighbor_order, bisector, cull_faces, winding_number
from .push_hull import PushParams, PushStats, Hulls, push_apart, sat_pairs, HAVE_NUMBA, min_hull_gaps
from .falloff import FalloffSpec, combine as falloff_weights
from .effectors import EffectorSpec, apply_stack
from .noise import noise3
from .dynamics import DynParams, step as dyn_step, energy as dyn_energy
