# SPDX-License-Identifier: GPL-3.0-or-later
"""Reads Blender's own SDNA (embedded in the executable) to find where a few flags
live in memory. Used only to read the expanded/collapsed state of Dope Sheet rows
that Python can't see (objects, materials...). Everything is read-only, cached per
Blender build, and the callers check the result before trusting it."""

import ctypes
import os
import struct

import bpy

_cache = None


def _align4(i):
    return (i + 3) & ~3


def _parse(data, start):
    """Parse one SDNA block starting at `start` (the b'SDNA' marker)."""
    i = start + 4
    if data[i:i + 4] != b"NAME":
        return None
    i += 4
    (n,) = struct.unpack_from("<i", data, i)
    i += 4
    if not 0 < n < 100000:
        return None
    names = []
    for _ in range(n):
        j = data.index(b"\0", i)
        names.append(data[i:j].decode("latin-1"))
        i = j + 1
    i = _align4(i)
    if data[i:i + 4] != b"TYPE":
        return None
    i += 4
    (n,) = struct.unpack_from("<i", data, i)
    i += 4
    types = []
    for _ in range(n):
        j = data.index(b"\0", i)
        types.append(data[i:j].decode("latin-1"))
        i = j + 1
    i = _align4(i)
    if data[i:i + 4] != b"TLEN":
        return None
    i += 4
    lens = list(struct.unpack_from("<%dh" % len(types), data, i))
    i = _align4(i + 2 * len(types))
    if data[i:i + 4] != b"STRC":
        return None
    i += 4
    (n,) = struct.unpack_from("<i", data, i)
    i += 4
    structs = {}
    for _ in range(n):
        t, nf = struct.unpack_from("<hh", data, i)
        i += 4
        fields = []
        for _ in range(nf):
            ft, fn = struct.unpack_from("<hh", data, i)
            i += 4
            fields.append((types[ft], names[fn]))
        structs[types[t]] = fields
    return types, lens, structs


def _field_size(tname, name, tlen):
    mult = 1
    base = name
    if "[" in name:
        base = name[:name.index("[")]
        for part in name[name.index("["):].split("[")[1:]:
            mult *= int(part.split("]")[0])
    if base.startswith("*") or base.startswith("(*"):
        return 8 * mult
    return tlen[tname] * mult


def _offsets(parsed):
    types, lens, structs = parsed
    tlen = dict(zip(types, lens))
    out = {}
    for sname, fields in structs.items():
        off = 0
        d = {}
        for tname, name in fields:
            clean = name.lstrip("*(").split("[")[0].split(")")[0]
            d[clean] = (off, tname)
            off += _field_size(tname, name, tlen)
        d["__size__"] = (off, None)
        out[sname] = d
    return out, tlen


def offsets():
    """{struct: {field: (offset, type)}} for this Blender build, or {} if unknown."""
    global _cache
    if _cache is not None:
        return _cache
    _cache = {}
    try:
        data = open(bpy.app.binary_path, "rb").read()
    except OSError:
        return _cache
    pos = 0
    while True:
        k = data.find(b"SDNANAME", pos)
        if k < 0:
            break
        pos = k + 1
        try:
            parsed = _parse(data, k)
        except (ValueError, struct.error, IndexError):
            parsed = None
        if not parsed:
            continue
        offs, tlen = _offsets(parsed)
        if "Object" in offs and "nlaflag" in offs["Object"] and tlen.get("Object") == offs["Object"]["__size__"][0]:
            _cache = offs
            break
    return _cache


def field_ptr(idb, struct_name, field):
    o = offsets().get(struct_name, {}).get(field)
    if not o:
        return None
    return idb.as_pointer() + o[0]


def read_int(addr, ctype):
    return ctype.from_address(addr).value


def read_flag(idb, struct_name, field, ctype=ctypes.c_short):
    addr = field_ptr(idb, struct_name, field)
    if addr is None:
        return None
    return read_int(addr, ctype)


_CT = {"short": ctypes.c_short, "ushort": ctypes.c_ushort, "int": ctypes.c_int, "uint": ctypes.c_uint,
       "char": ctypes.c_ubyte, "uchar": ctypes.c_ubyte, "bool": ctypes.c_ubyte, "int8_t": ctypes.c_int8,
       "int16_t": ctypes.c_int16, "int32_t": ctypes.c_int32, "int64_t": ctypes.c_int64, "uint8_t": ctypes.c_ubyte,
       "uint16_t": ctypes.c_uint16, "uint32_t": ctypes.c_uint32, "uint64_t": ctypes.c_uint64}


def read_field(ptr_or_id, struct_name, field):
    """Read an integer field of a DNA struct from an ID (or a raw pointer)."""
    o = offsets().get(struct_name, {}).get(field)
    if not o:
        return None
    ct = _CT.get(o[1])
    if ct is None:
        return None
    base = ptr_or_id if isinstance(ptr_or_id, int) else ptr_or_id.as_pointer()
    return ct.from_address(base + o[0]).value


def view2d_tot(region):
    """ARegion.v2d.tot (xmin, xmax, ymin, ymax) of a region."""
    offs = offsets()
    ar = offs.get("ARegion", {}).get("v2d")
    v2 = offs.get("View2D", {}).get("tot")
    if not ar or not v2:
        return None
    base = region.as_pointer() + ar[0] + v2[0]
    return tuple(ctypes.c_float.from_address(base + 4 * k).value for k in range(4))


def os_ok():
    return os.path.exists(bpy.app.binary_path)
