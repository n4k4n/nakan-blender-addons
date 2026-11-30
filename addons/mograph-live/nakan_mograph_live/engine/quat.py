"""Quaternions em lote, ordem (w, x, y, z) como no Blender."""
import numpy as np


def quat_identity(n):
    q = np.zeros((n, 4), dtype=np.float64)
    q[:, 0] = 1.0
    return q


def euler_xyz_to_quat(e):
    """Euler XYZ (convenção do Blender: aplica X, depois Y, depois Z)."""
    e = np.asarray(e, dtype=np.float64)
    hx, hy, hz = e[:, 0] * 0.5, e[:, 1] * 0.5, e[:, 2] * 0.5
    cx, sx = np.cos(hx), np.sin(hx)
    cy, sy = np.cos(hy), np.sin(hy)
    cz, sz = np.cos(hz), np.sin(hz)
    # q = qz * qy * qx
    w = cz * cy * cx + sz * sy * sx
    x = cz * cy * sx - sz * sy * cx
    y = cz * sy * cx + sz * cy * sx
    z = sz * cy * cx - cz * sy * sx
    return np.stack([w, x, y, z], axis=1)


def quat_mul(a, b):
    """Produto de Hamilton a*b (aplica b primeiro, depois a)."""
    aw, ax, ay, az = a[:, 0], a[:, 1], a[:, 2], a[:, 3]
    bw, bx, by, bz = b[:, 0], b[:, 1], b[:, 2], b[:, 3]
    return np.stack([
        aw * bw - ax * bx - ay * by - az * bz,
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
    ], axis=1)


def quat_to_matrix(q):
    w, x, y, z = q[:, 0], q[:, 1], q[:, 2], q[:, 3]
    m = np.empty((len(q), 3, 3))
    m[:, 0, 0] = 1 - 2 * (y * y + z * z)
    m[:, 0, 1] = 2 * (x * y - z * w)
    m[:, 0, 2] = 2 * (x * z + y * w)
    m[:, 1, 0] = 2 * (x * y + z * w)
    m[:, 1, 1] = 1 - 2 * (x * x + z * z)
    m[:, 1, 2] = 2 * (y * z - x * w)
    m[:, 2, 0] = 2 * (x * z - y * w)
    m[:, 2, 1] = 2 * (y * z + x * w)
    m[:, 2, 2] = 1 - 2 * (x * x + y * y)
    return m


def matrix_to_quat(m):
    """Matrizes de rotação (N,3,3) → quaternions (N,4), w ≥ 0."""
    m = np.asarray(m, dtype=np.float64)
    n = len(m)
    q = np.empty((n, 4))
    tr = m[:, 0, 0] + m[:, 1, 1] + m[:, 2, 2]
    c0 = tr > 0
    c1 = ~c0 & (m[:, 0, 0] >= m[:, 1, 1]) & (m[:, 0, 0] >= m[:, 2, 2])
    c2 = ~c0 & ~c1 & (m[:, 1, 1] >= m[:, 2, 2])
    c3 = ~c0 & ~c1 & ~c2
    s = np.sqrt(np.maximum(tr[c0] + 1.0, 1e-12)) * 2
    q[c0] = np.stack([0.25 * s, (m[c0, 2, 1] - m[c0, 1, 2]) / s,
                      (m[c0, 0, 2] - m[c0, 2, 0]) / s, (m[c0, 1, 0] - m[c0, 0, 1]) / s], 1)
    s = np.sqrt(np.maximum(1.0 + m[c1, 0, 0] - m[c1, 1, 1] - m[c1, 2, 2], 1e-12)) * 2
    q[c1] = np.stack([(m[c1, 2, 1] - m[c1, 1, 2]) / s, 0.25 * s,
                      (m[c1, 0, 1] + m[c1, 1, 0]) / s, (m[c1, 0, 2] + m[c1, 2, 0]) / s], 1)
    s = np.sqrt(np.maximum(1.0 + m[c2, 1, 1] - m[c2, 0, 0] - m[c2, 2, 2], 1e-12)) * 2
    q[c2] = np.stack([(m[c2, 0, 2] - m[c2, 2, 0]) / s, (m[c2, 0, 1] + m[c2, 1, 0]) / s,
                      0.25 * s, (m[c2, 1, 2] + m[c2, 2, 1]) / s], 1)
    s = np.sqrt(np.maximum(1.0 + m[c3, 2, 2] - m[c3, 0, 0] - m[c3, 1, 1], 1e-12)) * 2
    q[c3] = np.stack([(m[c3, 1, 0] - m[c3, 0, 1]) / s, (m[c3, 0, 2] + m[c3, 2, 0]) / s,
                      (m[c3, 1, 2] + m[c3, 2, 1]) / s, 0.25 * s], 1)
    q *= np.where(q[:, :1] < 0, -1.0, 1.0)
    return q / np.linalg.norm(q, axis=1, keepdims=True)


def decompose(mats):
    """Matrizes 4x4 (N,4,4) → (loc (N,3), quat (N,4), scale (N,3))."""
    mats = np.asarray(mats, dtype=np.float64)
    loc = mats[:, :3, 3].copy()
    m3 = mats[:, :3, :3]
    scale = np.linalg.norm(m3, axis=1)              # norma de cada coluna
    neg = np.linalg.det(m3) < 0
    scale[neg, 0] *= -1
    rot = m3 / np.where(scale == 0, 1.0, scale)[:, None, :]
    return loc, matrix_to_quat(rot), scale
