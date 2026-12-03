exec(open(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/common.py").read())
from nakan_mograph_live import effector_ops, ops
class P:
    def __init__(s,**k): s.k=k; s.__dict__.update(k)
    def is_property_set(s,n): return n in s.k
print(effector_ops.NMG_OT_effector_add.description(None, P(kind="STEP")))
print(effector_ops.NMG_OT_effector_add.description(None, P()))
print(effector_ops.NMG_OT_falloff_add.description(None, P(shape="TORUS")))
print(ops.NMG_OT_add_generator.description(None, P(kind="PARTS")))
