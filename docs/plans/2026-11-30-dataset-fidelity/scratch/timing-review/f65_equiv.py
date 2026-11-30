"""Run the REAL communicator._pick_synced_camera_msgs (extracted by ast) against my f65_pick on random rings."""
import ast, random, collections, textwrap
from typing import Any, Dict, List, Optional, Tuple
from sim_lib import *
src=open(REPO+'/physical_ai_tools/physical_ai_server/physical_ai_server/communication/communicator.py').read()
tree=ast.parse(src)
fn=None
for node in ast.walk(tree):
    if isinstance(node, ast.FunctionDef) and node.name=='_pick_synced_camera_msgs':
        fn=node
code=ast.get_source_segment(src, fn)
ns={'Dict':Dict,'Any':Any,'List':List,'Tuple':Tuple,'Optional':Optional}
exec(textwrap.dedent(code), ns)
real=ns['_pick_synced_camera_msgs']
class Stub: pass
agree=0; tot=0; none_cnt=0
rng=random.Random(5)
for trial in range(3000):
    S=Stub(); S._CAMERA_SYNC_SLOP_NS=15_000_000
    n=rng.choice([2,3])
    names=[f'c{i}' for i in range(n)]
    S.camera_topic_msgs={nm:('latest',nm) for nm in names}
    S._camera_recent_msgs={}
    rings=[]
    for nm in names:
        base=rng.random()*0.03
        per=1/30*(1+rng.uniform(-0.01,0.01))
        ents=[]
        for q in range(8):
            ents.append((int((base+q*per+rng.gauss(0,0.004))*1e9)+1,(nm,q)))
        S._camera_recent_msgs[nm]=__import__('collections').deque(ents,maxlen=8)
        rings.append([(s/1e9,m) for s,m in ents])
    out=real(S)
    mine=f65_pick([[ (s,m) for s,m in r] for r in rings])
    tot+=1
    if mine is None:
        ok = all(v==('latest',nm) for nm,v in out.items()); none_cnt+=1
    else:
        ok = all(out[nm]==mine[i][1] for i,nm in enumerate(names))
    agree+=ok
print('trials',tot,'agree',agree,'fallbacks',none_cnt)
