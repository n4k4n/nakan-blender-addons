"""Nakan MoGraph Live: fratura, effectors e push apart em tempo real."""
from . import props, runtime, ops, fracture, effector_ops, text_ops, marker, gnfx, ui, overlay, paint, curves_store, materials

_modules = (props, runtime, ops, fracture, effector_ops, text_ops, marker, gnfx, paint, curves_store, materials, ui)


def register():
    for m in _modules:
        m.register()
    overlay.enable()


def unregister():
    overlay.disable()
    for m in reversed(_modules):
        m.unregister()
