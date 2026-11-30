"""Do the per-take checks (TakeIntegrity warning / gap re-record) SEE each defect?"""
import random, math
from sim_lib import *
FPS=30.0; T=1/FPS; DUR=14.0; TAKE0=2.0

def run(name, hz=[30.0], seed=3, cam_kw=None, cam_hook=None, fol_hook=None, lea_hook=None, stall=None):
    rng=random.Random(seed)
    cams={f'c{i}':gen_camera(random.Random(rng.random()),DUR+1,h,**((cam_kw or {}) if i==0 else {})) for i,h in enumerate(hz)}
    fol=gen_joint(random.Random(rng.random()),DUR+1,stamped=True)
    lea=gen_joint(random.Random(rng.random()),DUR+1,stamped=False)
    if cam_hook: cams=cam_hook(cams)
    if fol_hook: fol=fol_hook(fol)
    if lea_hook: lea=lea_hook(lea)
    if stall:
        for n in cams: apply_stall(cams[n],*stall)
        apply_stall(fol,*stall); apply_stall(lea,*stall)
    dec,samp,_=run_edu(cams,fol,lea,FPS,DUR,random.Random(seed+5),stall=stall)
    ti=ct.TakeIntegrity(list(cams),FPS); ti.reset(start_mono=TAKE0)
    n=0
    for d in dec:
        if d['g']<TAKE0: continue
        ti.add(d); n+=1
        if n>=300: break
    fr=edu_frames(dec,cams,fol,lea,TAKE0)[:300]
    sk=[f['ts']-f['cams']['c0'][1] for f in fr]
    med=sorted(sk)[len(sk)//2]
    mis=sum(1 for x in sk if abs(x-med)>0.040)
    warn=ti.warning_de(1)
    print(f'{name:44s} misaligned_frames(>40ms)={mis:3d}  gap_source={ti.gap_source()}  warning={"YES: "+warn[:70] if warn else "none"}')

def step(d): return dict(stamp_steps=[(7.0,d)])
run('clean')
for d in (-0.05,-0.2,-1.0): run(f'stamp step {d}s', cam_kw=step(d))
def dark(gap):
    def f(cams):
        cams['c0']=[x for x in cams['c0'] if not (7.0<=x['arr']<7.0+gap)]; return cams
    return f
for g in (0.2,0.3): run(f'camera dark {g}s', cam_hook=dark(g))
def silent(gap):
    return lambda items:[x for x in items if not (7.0<=x['arr']<7.0+gap)]
for g in (0.12,0.3): run(f'follower silent {g}s', fol_hook=silent(g))
for g in (0.12,0.3): run(f'leader silent {g}s', lea_hook=silent(g))
for dur in (0.3,0.6,1.0): run(f'process stall {dur}s', hz=[30.0,29.97], stall=(7.0,7.0+dur))
