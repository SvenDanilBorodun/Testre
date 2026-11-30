"""Native plan residual: the arm-link PROCESS stalls (its decode time bunches, board_us stays regular) while cameras are fine.
Does the recorder notice? (follower stamped through the unchanged ClockMap, leader as stamped times)"""
import random
from sim_lib import *
FPS=30.0; DUR=14.0; TAKE0=2.0
for stall in (0.3,0.6,1.0,2.0):
    rng=random.Random(3)
    cams={'c0':gen_camera(random.Random(rng.random()),DUR+1,30.0)}
    fol=gen_joint(random.Random(rng.random()),DUR+1,stamped=True); lea=gen_joint(random.Random(rng.random()),DUR+1,stamped=False)
    apply_stall(fol,7.0,7.0+stall)            # only the follower reader stalls (the samples exist, they arrive late and bunched)
    dec,s,_=run_edu(cams,fol,lea,FPS,DUR,random.Random(8))
    ti=ct.TakeIntegrity(['c0'],FPS); ti.reset(start_mono=TAKE0); n=0
    for d in dec:
        if d['g']<TAKE0: continue
        ti.add(d); n+=1
        if n>=300: break
    fr=edu_frames(dec,cams,fol,lea,TAKE0)[:300]
    sk=[f['ts']-f['cams']['c0'][1] for f in fr]; med=sorted(sk)[len(sk)//2]
    bad=sum(1 for x in sk if abs(x-med)>0.04)
    w=ti.warning_de(1)
    print(f'follower reader stall {stall:.1f}s: frames with state >40ms off={bad:3d}  max_state_age={1000*ti.max_state_age:5.0f}ms gap_source={ti.gap_source()} warning={"YES "+w[:60] if w else "none"}')
