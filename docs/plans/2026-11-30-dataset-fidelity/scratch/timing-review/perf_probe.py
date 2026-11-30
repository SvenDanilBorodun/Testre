import random, time, statistics as st
from sim_lib import *
FPS=30.0; DUR=40.0
rng=random.Random(1)
cams={f'c{i}':gen_camera(random.Random(rng.random()),DUR+1,h) for i,h in enumerate([30.0,29.97])}
fol=gen_joint(random.Random(2),DUR+1,stamped=True); lea=gen_joint(random.Random(3),DUR+1,stamped=False)
names=list(cams)
hist={n:ct.SourceHistory(64) for n in names}; hf=ct.SourceHistory(256); hl=ct.SourceHistory(256)
ev=[]
for n in names: ev+=[(f['arr'],'c',n,f['stamp'],f['i']) for f in cams[n]]
ev+=[(f['arr'],'f',None,f['stamp'],f['i']) for f in fol]; ev+=[(f['arr'],'l',None,0.0,f['i']) for f in lea]
ev.sort(key=lambda e:e[0])
s=ct.SlotSampler(FPS,names); ei=0; k=0; times=[]; snap_times=[]
while True:
    k+=1; now=k/FPS
    if now>=DUR: break
    while ei<len(ev) and ev[ei][0]<=now:
        a,kind,n,st_,i=ev[ei]; ei+=1
        (hf if kind=='f' else hl if kind=='l' else hist[n]).append(a,0.0 if kind=='l' else st_,i)
    t0=time.perf_counter()
    snaps={n:h.snapshot() for n,h in hist.items()}; f=hf.snapshot(); l=hl.snapshot()
    t1=time.perf_counter()
    s.decide_due(now,snaps,f,l)
    t2=time.perf_counter()
    snap_times.append(t1-t0); times.append(t2-t1)
q=lambda x,p:sorted(x)[int(p*(len(x)-1))]*1000
print('snapshot ms mean %.3f p99 %.3f | decide_due ms mean %.3f p99 %.3f max %.3f (n=%d)'%(st.mean(snap_times)*1000,q(snap_times,.99),st.mean(times)*1000,q(times,.99),max(times)*1000,len(times)))
