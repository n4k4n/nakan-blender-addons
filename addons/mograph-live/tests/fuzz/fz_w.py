import os, tempfile; os.environ["NUMBA_CACHE_DIR"] = tempfile.mkdtemp()   # carrega noise.py com outro nome: cache próprio
import sys; sys.path.insert(0,(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/../.." + '/nakan_mograph_live'))
import numpy as np, importlib.util, time
spec=importlib.util.spec_from_file_location("nz",(__import__("os").path.dirname(__import__("os").path.abspath(__file__)) + "/../.." + '/nakan_mograph_live/engine/noise.py'))
nz=importlib.util.module_from_spec(spec); spec.loader.exec_module(nz)
pts=np.random.default_rng(1).uniform(-5,5,(2000,3))
a=nz.noise4_multi(pts,1.3,[3,4],0.37,use_numba=True); b=nz.noise4_multi(pts,1.3,[3,4],0.37,use_numba=False)
print("parity", np.abs(a-b).max(), "range", a.min(), a.max(), a.std())
# speed of change across W: should be roughly uniform, not stopping at integers
ws=np.linspace(0,4,401); prev=None; sp=[]
for w in ws:
    v=nz.noise4_multi(pts,1.3,[3],w)[:,0]
    if prev is not None: sp.append(np.abs(v-prev).mean())
    prev=v
sp=np.array(sp); print("speed min/mean/max", sp.min(), sp.mean(), sp.max())
print("speed at integers", [round(sp[i],4) for i in (99,199,299)], "at halves", [round(sp[i],4) for i in (49,149,249)])
t=time.time(); nz.noise4_multi(np.random.rand(10000,3),1,list(range(7)),0.5); print("10k x7 ms",(time.time()-t)*1000)
t=time.time(); nz.noise4_multi(np.random.rand(10000,3),1,list(range(7)),0.6); print("10k x7 ms",(time.time()-t)*1000)
