# SPDX-License-Identifier: GPL-3.0-or-later
"""Cropped coverage masks.

A mask is kept as the small box around its pixels (Crop), not as a full-frame image, so a
scene with hundreds of objects or instances stays light in memory and fast to combine.
"""

import numpy as np


class Crop:
    """Coverage 0..1 inside the box [y0:y0+h, x0:x0+w] of a (H, W) frame; 0 outside."""
    __slots__ = ("y0", "x0", "a", "shape")

    def __init__(self, y0, x0, a, shape):
        self.y0, self.x0, self.a, self.shape = int(y0), int(x0), a, (int(shape[0]), int(shape[1]))

    @property
    def y1(self):
        return self.y0 + self.a.shape[0]

    @property
    def x1(self):
        return self.x0 + self.a.shape[1]

    @property
    def box(self):
        return self.y0, self.x0, self.y1, self.x1

    def sum(self):
        return float(self.a.sum())

    def max(self):
        return float(self.a.max()) if self.a.size else 0.0

    def dense(self):
        out = np.zeros(self.shape, np.float32)
        out[self.y0:self.y1, self.x0:self.x1] = self.a
        return out

    def window(self, y0, x0, y1, x1):
        """This mask over the box (y0, x0, y1, x1), zeros where it has nothing."""
        out = np.zeros((y1 - y0, x1 - x0), np.float32)
        iy0, ix0 = max(y0, self.y0), max(x0, self.x0)
        iy1, ix1 = min(y1, self.y1), min(x1, self.x1)
        if iy1 > iy0 and ix1 > ix0:
            out[iy0 - y0:iy1 - y0, ix0 - x0:ix1 - x0] = \
                self.a[iy0 - self.y0:iy1 - self.y0, ix0 - self.x0:ix1 - self.x0]
        return out

    def overlaps(self, box):
        y0, x0, y1, x1 = box
        return self.y0 < y1 and y0 < self.y1 and self.x0 < x1 and x0 < self.x1


def from_dense(m, shape=None):
    """Crop around the non-zero pixels of a full image (None when empty)."""
    rows = np.flatnonzero(m.any(axis=1))
    if not len(rows):
        return None
    cols = np.flatnonzero(m.any(axis=0))
    y0, y1, x0, x1 = rows[0], rows[-1] + 1, cols[0], cols[-1] + 1
    return Crop(y0, x0, np.ascontiguousarray(m[y0:y1, x0:x1], np.float32), shape or m.shape)


def from_pixels(flat_index, values, shape):
    """Crop from flat pixel indices (each may repeat: values add up) and their values."""
    h, w = shape
    ys, xs = np.divmod(flat_index, w)
    y0, y1, x0, x1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    bw = x1 - x0
    local = (ys - y0) * bw + (xs - x0)
    a = np.bincount(local, weights=values, minlength=(y1 - y0) * bw).astype(np.float32)
    return Crop(y0, x0, a.reshape(y1 - y0, bw), shape)


def as_crop(m):
    return m if isinstance(m, Crop) else from_dense(np.asarray(m, np.float32))


def union_box(crops):
    return (min(c.y0 for c in crops), min(c.x0 for c in crops),
            max(c.y1 for c in crops), max(c.x1 for c in crops))


def grouped(keys, *arrays):
    """Sort by key once and yield (key, slices of the arrays) per distinct key."""
    if not len(keys):
        return
    order = np.argsort(keys, kind="stable")
    k = keys[order]
    cuts = np.flatnonzero(np.diff(k)) + 1
    starts = np.concatenate([[0], cuts]).astype(np.int64)
    ends = np.concatenate([cuts, [len(k)]]).astype(np.int64)
    arrs = [a[order] for a in arrays]
    for s, e in zip(starts, ends):
        yield k[s], [a[s:e] for a in arrs]
