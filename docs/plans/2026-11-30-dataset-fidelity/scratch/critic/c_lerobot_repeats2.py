"""As c_lerobot_repeats.py, but only frames where the ARM IS MOVING (so a static scene encoded
as skip blocks cannot be mistaken for a repeated camera frame). Wrist camera only: its picture
changes whenever the arm moves."""
import glob, os, sys, json
import av, numpy as np, pyarrow.parquet as pq

root = os.path.expanduser(sys.argv[1])
N = int(sys.argv[2])
cam = sys.argv[3]
t = pq.read_table(sorted(glob.glob(root + '/data/chunk-*/*.parquet'))[0]).to_pandas()
t = t.sort_values('index').reset_index(drop=True)
st = np.stack(t['observation.state'].values[:N + 1]).astype(np.float64)
ep = t['episode_index'].values[:N + 1]
spd = np.max(np.abs(np.diff(st[:, :5], axis=0)), axis=1)      # per-frame max joint step (dataset units)
print('state units: range', st[:, :5].min().round(1), st[:, :5].max().round(1), '| per-frame step p50', np.percentile(spd, 50).round(3), 'p90', np.percentile(spd, 90).round(3))
files = sorted(glob.glob(root + f'/videos/{cam}/chunk-*/*.mp4'))
c = av.open(files[0]); s = c.streams.video[0]
prev = None; d = []
for i, f in enumerate(c.decode(s)):
    y = f.to_ndarray(format='gray').astype(np.int16)
    if prev is not None:
        d.append(float(np.mean(np.abs(y - prev))))
    prev = y
    if i >= N: break
c.close()
d = np.array(d); n = min(len(d), len(spd))
d, spd = d[:n], spd[:n]
same_ep = ep[1:n + 1] == ep[:n]
for q in (50, 75, 90):
    thr_s = np.percentile(spd, q)
    mov = (spd >= thr_s) & same_ep
    # also require the neighbours to move (well inside a motion)
    mov2 = mov & np.roll(mov, 1) & np.roll(mov, -1)
    dm = d[mov2]
    med = np.median(dm)
    rep = dm < 0.25 * med
    print(f'  {cam}: frames with joint step >= p{q} ({thr_s:.3f}) and moving neighbours: {len(dm)}; median diff {med:.3f}; '
          f'repeated frames {100*rep.mean():5.2f} %  (diff==0 exactly: {100*np.mean(dm == 0):5.2f} %)')
