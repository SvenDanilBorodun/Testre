import glob, os, sys
import av, numpy as np, pyarrow.parquet as pq
root = os.path.expanduser(sys.argv[1]); N = int(sys.argv[2]); cam = sys.argv[3]
t = pq.read_table(sorted(glob.glob(root + '/data/chunk-*/*.parquet'))[0]).to_pandas().sort_values('index').reset_index(drop=True)
st = np.stack(t['observation.state'].values[:N + 1]).astype(np.float64); ep = t['episode_index'].values[:N + 1]
spd = np.max(np.abs(np.diff(st[:, :5], axis=0)), axis=1)
c = av.open(sorted(glob.glob(root + f'/videos/{cam}/chunk-*/*.mp4'))[0]); s = c.streams.video[0]
prev = None; d = []
for i, f in enumerate(c.decode(s)):
    y = f.to_ndarray(format='gray').astype(np.int16)
    if prev is not None: d.append(float(np.mean(np.abs(y - prev))))
    prev = y
    if i >= N: break
d = np.array(d); n = min(len(d), len(spd)); d, spd = d[:n], spd[:n]
mov = (spd >= np.percentile(spd, 75)) & (ep[1:n + 1] == ep[:n]); mov &= np.roll(mov, 1) & np.roll(mov, -1)
idx = np.where(mov)[0]
r = d[idx] / np.median(d[idx])
h, e = np.histogram(r, bins=[0, .05, .1, .15, .2, .25, .3, .4, .5, .75, 1, 1.5, 2, 3, 10])
print(cam, 'ratio-to-median histogram over', len(r), 'moving frames')
for a, b, k in zip(e, e[1:], h): print(f'   {a:4.2f}-{b:4.2f}: {k:5d} {"#" * int(60 * k / max(h))}')
# after a low-diff frame, is the next diff about double (a repeat then a skip)?
low = idx[(d[idx] < 0.15 * np.median(d[idx]))]
nxt = [d[i + 1] / np.median(d[idx]) for i in low if i + 1 < n]
print('   frames with ratio < 0.15:', len(low), '-> next frame ratio median', round(float(np.median(nxt)), 2) if nxt else None)
