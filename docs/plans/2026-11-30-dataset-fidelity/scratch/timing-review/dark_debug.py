import random
from sim_lib import *
FPS=30.0; T=1/FPS; DUR=14.0
rng=random.Random(3)
cams={'c0':gen_camera(random.Random(rng.random()),DUR+1,30.0)}
fol=gen_joint(random.Random(rng.random()),DUR+1,stamped=True)
lea=gen_joint(random.Random(rng.random()),DUR+1,stamped=False)
gap=0.2
cams['c0']=[x for x in cams['c0'] if not (7.0<=x['arr']<7.0+gap)]
dec,samp,_=run_edu(cams,fol,lea,FPS,DUR,random.Random(8))
fr=edu_frames(dec,cams,fol,lea,2.0)
print('lost',samp.lost)
prev=None
for d,f in zip([d for d in dec if d['g']>=2.0],fr):
    if 6.7<=d['g']<=8.3:
        v=d['cams']['c0']
        print(f"k={d['k']:4d} g={d['g']:.3f} frame={f['cams']['c0'][0]:4d} e={f['cams']['c0'][1]:.3f} age_vs_g={1000*(d['g']-f['cams']['c0'][1]):7.1f}ms rep={v['repeat']} skip={v['skip']} locked={v['locked']} rate={v['rate'] and round(v['rate'],2)} timed_out={d['timed_out']} late={d['late']}")
