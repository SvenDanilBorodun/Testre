import random
from sim_lib import *
from adversarial import check
FPS=15.0; T=1/FPS; DUR=14.0
cams={'c0':gen_camera(random.Random(5),DUR+1,30.0)}
fol=gen_joint(random.Random(6),DUR+1,stamped=True)
lea=gen_joint(random.Random(7),DUR+1,stamped=False)
dec,samp,_=run_edu(cams,fol,lea,FPS,DUR,random.Random(8))
bad=check(dec,cams,fol,lea,'x')
print(len(bad), bad[:5])
for d in dec[:12]:
    v=d['cams']['c0']
    print(d['k'], round(d['g'],4), 'chosen t-g=%.1fms'%(1000*(v['item'][2]-d['g'])), 'locked',v['locked'],'rate',v['rate'] and round(v['rate'],2),'step',v['step'],'rep',v['repeat'],'skip',v['skip'])
