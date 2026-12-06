# SPDX-License-Identifier: GPL-3.0-or-later
"""Decode Cryptomatte layers from an EXRFile into antialiased coverage masks."""

import json
import re

import numpy as np

from . import cover


def hash_to_id_bits(h):
    """Manifest hash (uint32) -> the bits stored in the float ID channel.
    Cryptomatte avoids denormals, inf and NaN by flipping bit 23 when the
    exponent would be all zeros or all ones."""
    exp = (h >> 23) & 0xFF
    if exp == 0 or exp == 255:
        h ^= 1 << 23
    return h


def find_layers(exr):
    """[(layer_name, {object_name: id_bits})] for every Cryptomatte in the file,
    e.g. ('ViewLayer.CryptoObject', {...})."""
    meta = exr.strings()
    keys = {}
    for k, v in meta.items():
        m = re.match(r"cryptomatte/([0-9a-fA-F]+)/(name|manifest)$", k)
        if m:
            keys.setdefault(m.group(1), {})[m.group(2)] = v
    out = []
    for _key, info in sorted(keys.items(), key=lambda kv: kv[1].get("name", "")):
        name = info.get("name")
        if not name:
            continue
        try:
            manifest = json.loads(info.get("manifest", "{}"))
        except ValueError:
            manifest = {}
        ids = {}
        for obj, hx in manifest.items():
            try:
                ids[obj] = hash_to_id_bits(int(hx, 16))
            except ValueError:
                pass
        out.append((name, ids))
    return out


def rank_channels(exr, layer):
    """[(id_channel, coverage_channel)] for every rank of a Cryptomatte layer."""
    names = set(exr.channel_names())
    pairs = []
    i = 0
    while True:
        base = "%s%02d" % (layer, i)
        found = False
        for lo, up in (("r", "g"), ("b", "a")):
            for case in (str.lower, str.upper):
                idc, cov = "%s.%s" % (base, case(lo)), "%s.%s" % (base, case(up))
                if idc in names and cov in names:
                    pairs.append((idc, cov))
                    found = True
                    break
        if not found:
            break
        i += 1
    return pairs


def decode_masks(exr, layer, ids, progress=None):
    """{name: Crop coverage} for every entry of the manifest that shows up in the image.
    Names that cover no pixel are skipped. One pass over the ranks, whatever the number of
    names."""
    pairs = rank_channels(exr, layer)
    if not pairs or not ids:
        return {}
    h, w = exr.size[1], exr.size[0]
    names = list(ids)
    bits = np.array([ids[n] for n in names], np.uint32)
    order = np.argsort(bits)
    sbits = bits[order]
    all_k, all_p, all_c = [], [], []
    for idc, cc in pairs:
        idp = exr.raw_channel(idc).view(np.uint32).reshape(-1)
        cov = exr.channel(cc).reshape(-1)
        sel = np.flatnonzero(cov > 0)
        if not len(sel):
            continue
        v = idp[sel]
        pos = np.searchsorted(sbits, v)
        pos[pos >= len(sbits)] = 0
        ok = sbits[pos] == v
        all_k.append(order[pos[ok]])
        all_p.append(sel[ok])
        all_c.append(cov[sel[ok]])
    masks = {}
    if not all_k:
        return masks
    k = np.concatenate(all_k); p = np.concatenate(all_p); c = np.concatenate(all_c)
    groups = list(cover.grouped(k, p, c))
    for gi, (key, (px, cv)) in enumerate(groups):
        m = cover.from_pixels(px, cv.astype(np.float64), (h, w))
        np.clip(m.a, 0.0, 1.0, out=m.a)
        if m.max() > 1.0 / 512:
            masks[names[int(key)]] = m
        if progress and gi % 64 == 0:
            progress((gi + 1) / len(groups))
    if progress:
        progress(1.0)
    return masks
