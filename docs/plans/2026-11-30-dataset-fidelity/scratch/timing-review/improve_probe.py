"""Proof sketch for two cheap improvements, on the REAL sampler's decisions, truth from the sim:
 A  interpolate state/action at R (the bracketing sample after R already exists: _complete waits for it)
 B  sample state/action on the uniform slot grid (R_k := median(R-g) + g_k, interpolated) instead of at R
Metrics: arm-time increment SD (ms; LeRobot ~0.3), duplicated arm samples (%), image-vs-state skew SD (ms)."""
import random, statistics as st
from sim_lib import *
FPS=30.0; T=1/FPS
def run(label, hz, **kw):
    rows=[]
    for seed in range(20):
        rng=random.Random(700+seed)
        cams={'c0':gen_camera(random.Random(rng.random()),13.0,hz,**kw)}
        fol=gen_joint(random.Random(rng.random()),13.0,stamped=True); lea=gen_joint(random.Random(rng.random()),13.0,stamped=False)
        dec,s,_=run_edu(cams,fol,lea,FPS,12.0,random.Random(seed))
        fr=edu_frames(dec,cams,fol,lea,2.0)[:300]
        ds=[d for d in dec if d['g']>=2.0][:300]
        e=[f['cams']['c0'][1] for f in fr]
        cur=[f['ts'] for f in fr]                               # today: newest sample <= R
        # A: truth at R (interpolation error ~0): the arm instant is the image's t mapped (we use r) -> time axis r
        # we need the TRUE time of R: R is image t (stamp+min_off); true arm instant = R (same clock model)
        A=[d['r'] for d in ds]
        off=st.median([d['r']-d['g'] for d in ds])
        B=[d['g']+off for d in ds]
        def row(times):
            inc=[1000*(b-a) for a,b in zip(times,times[1:])]
            return st.pstdev(inc)
        # skew vs image (state time minus image content time + image latency constant removed by median)
        def skew(times):
            x=[1000*(t-ee) for t,ee in zip(times,e)]; return st.pstdev(x)
        dup=100*sum(1 for a,b in zip(cur,cur[1:]) if b==a)/(len(cur)-1)
        rows.append((row(cur),row(A),row(B),dup,skew(cur),skew(A),skew(B)))
    m=[st.mean(c) for c in zip(*rows)]
    print(f'{label:34s} arm-dt SD ms: today {m[0]:5.1f} | A interp@R {m[1]:5.1f} | B uniform grid {m[2]:5.1f}   dup% today {m[3]:4.1f}   img-state skew SD: today {m[4]:5.1f} | A {m[5]:5.1f} | B {m[6]:5.1f}')
run('30 Hz clean',30.0)
run('30 Hz, 4 ms arrival jitter',30.0,arr_sd=0.004)
run('30 Hz, 6 ms stamp+arrival jitter',30.0,arr_sd=0.006)
run('25 Hz camera (slow, honest repeats)',25.0)
run('15 Hz camera',15.0)
