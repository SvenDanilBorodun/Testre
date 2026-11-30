"""Where does stamp-driven selection stop beating arrival-driven selection?
x = SD of noise that is in the STAMP only (arrival at the capture thread stays clean, 1 ms SD)
y = excess repeats+skips (percent of frames, beyond the camera's honest rate), 40 random takes."""
import random, statistics as st
from sim_lib import *
import compare
FPS=30.0
def one(extra, arr_sd, seed):
    rng=random.Random(2000+seed)
    cams={'c0':gen_camera(random.Random(rng.random()),13.0,30.0,arr_sd=arr_sd,stamp_extra_sd=extra)}
    fol=gen_joint(random.Random(rng.random()),13.0,stamped=True); lea=gen_joint(random.Random(rng.random()),13.0,stamped=False)
    dec,s,_=run_edu(cams,fol,lea,FPS,12.0,random.Random(seed))
    fe=edu_frames(dec,cams,fol,lea,2.0)[:300]
    fl=run_lerobot(cams,FPS,12.0,random.Random(seed+7),t_start=2.0)[:300]
    me=metrics(fe,FPS,{'c0':30.0}); ml=metrics(fl,FPS,{'c0':30.0})
    return me['c0_excess%'], ml['c0_excess%'], me['state_dt_sd_ms'], ml['state_dt_sd_ms']
print('stamp-only noise SD ms | edu excess% mean (p90) | lerobot excess% mean (p90) | edu arm-dt SD | lerobot arm-dt SD')
for extra in (0,0.002,0.004,0.005,0.006,0.008,0.010,0.015):
    r=[one(extra,0.001,s) for s in range(40)]
    e=[x[0] for x in r]; l=[x[1] for x in r]
    p90=lambda v: sorted(v)[int(0.9*(len(v)-1))]
    print(f'{extra*1000:5.0f} | {st.mean(e):6.2f} ({p90(e):5.2f}) | {st.mean(l):6.2f} ({p90(l):5.2f}) | {st.mean(x[2] for x in r):5.1f} | {st.mean(x[3] for x in r):5.1f}')
print()
print('arrival noise (shared by both recorders) SD ms | edu excess% mean (p90) | lerobot excess% mean (p90)')
for arr in (0.001,0.002,0.004,0.006,0.008,0.012):
    r=[one(0.0,arr,s) for s in range(40)]
    e=[x[0] for x in r]; l=[x[1] for x in r]
    p90=lambda v: sorted(v)[int(0.9*(len(v)-1))]
    print(f'{arr*1000:5.0f} | {st.mean(e):6.2f} ({p90(e):5.2f}) | {st.mean(l):6.2f} ({p90(l):5.2f})')
