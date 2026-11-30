"""When a camera frame is repeated, are state and action repeated too? (sampled at R = the image's t)"""
import random, statistics as st
from sim_lib import *
FPS=30.0; DUR=14.0; TAKE0=2.0
def go(hz_list, seed=3):
    rng=random.Random(seed)
    cams={f'c{i}':gen_camera(random.Random(rng.random()),DUR+1,h) for i,h in enumerate(hz_list)}
    fol=gen_joint(random.Random(rng.random()),DUR+1,stamped=True); lea=gen_joint(random.Random(rng.random()),DUR+1,stamped=False)
    dec,s,_=run_edu(cams,fol,lea,FPS,DUR,random.Random(seed+5))
    dec=[d for d in dec if d['g']>=TAKE0][:300]
    dup_s=sum(1 for a,b in zip(dec,dec[1:]) if b['fol'][0]==a['fol'][0])
    dup_a=sum(1 for a,b in zip(dec,dec[1:]) if b['lea'][0]==a['lea'][0])
    dbl=sum(1 for a,b in zip(dec,dec[1:]) if b['fol'][0]-a['fol'][0]>=5)   # arm sample jumped >=50 ms
    img_rep=[sum(1 for a,b in zip(dec,dec[1:]) if b['cams'][c]['item'][0]==a['cams'][c]['item'][0]) for c in cams]
    print(f'cams {hz_list} @ {FPS:.0f} fps: image repeats per cam={img_rep} of {len(dec)-1}; frames whose STATE sample == previous: {dup_s} ({100*dup_s/(len(dec)-1):.1f}%), ACTION == previous: {dup_a}; arm sample jumps >=50ms: {dbl}')
for h in ([30.0],[29.0],[27.0],[25.0],[20.0],[15.0],[30.0,25.0],[30.0,15.0]): go(h)
