import random, bisect, collections
from sim_lib import *
FPS=30.0; DUR=13.0
hist=collections.Counter(); worst=[]
for s in range(30):
    rng=random.Random(500+s)
    cams={f'c{i}':gen_camera(random.Random(rng.random()),DUR+1,h) for i,h in enumerate([30.0,29.97])}
    arr={n:[f['arr'] for f in fr] for n,fr in cams.items()}
    T=1/FPS; k=0; r2=random.Random(s+13)
    while True:
        k+=1
        now=2.0+k*T+abs(r2.gauss(0,0.002))
        if now>=DUR: break
        lat={n:bisect.bisect_right(arr[n],now)-1 for n in cams}
        rings=[]
        for n in cams:
            j=lat[n]; lo=max(0,j-7)
            rings.append([(cams[n][q]['stamp'],q) for q in range(lo,j+1)])
        pick=f65_pick(rings)
        if pick is None: hist['fallback']+=1; continue
        back=tuple(lat[n]-pick[i][1] for i,n in enumerate(cams))
        hist[back]+=1
        if max(back)>=3: worst.append((s,round(now,3),back,[round(cams[n][pick[i][1]]['e'],4) for i,n in enumerate(cams)],[round(cams[n][lat[n]]['e'],4) for n in cams]))
print(sorted(hist.items(), key=lambda x:-x[1])[:15])
print(worst[:6])
