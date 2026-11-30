"""Critic: how many exactly-repeated camera frames does a dataset recorded with ORIGINAL LeRobot
(robot_type omx_follower, the owner's own cache, read-only) contain? A repeated source frame
decodes to a frame almost identical to its predecessor; a new frame of a live camera never does
(sensor noise). Mean absolute luma difference between consecutive decoded frames, per camera."""
import glob, os, sys, json
import av, numpy as np

root = os.path.expanduser(sys.argv[1])
N = int(sys.argv[2]) if len(sys.argv) > 2 else 4000
info = json.load(open(root + '/meta/info.json'))
print('dataset', os.path.basename(root), 'robot', info.get('robot_type'), 'fps', info.get('fps'), 'frames', info.get('total_frames'))
for vdir in sorted(glob.glob(root + '/videos/*')):
    files = sorted(glob.glob(vdir + '/chunk-*/*.mp4'))
    if not files:
        continue
    c = av.open(files[0])
    s = c.streams.video[0]
    prev = None
    d = []
    for i, f in enumerate(c.decode(s)):
        y = f.to_ndarray(format='gray').astype(np.int16)
        if prev is not None:
            d.append(float(np.mean(np.abs(y - prev))))
        prev = y
        if i >= N:
            break
    c.close()
    d = np.array(d)
    med = float(np.median(d))
    thr = 0.25 * med
    rep = d < thr
    runs = int(np.sum(rep[1:] & rep[:-1]))
    # windows of 30 frames with >= 20 % repeats
    w = 30
    bad = sum(1 for i in range(0, len(rep) - w, w) if rep[i:i + w].mean() >= 0.2)
    nwin = max(1, (len(rep) - w) // w)
    print(f'  {os.path.basename(vdir):32s} codec {s.codec_context.name} frames {len(d)+1}: median diff {med:.3f}, p1 {np.percentile(d,1):.3f}, '
          f'repeats (<{thr:.3f}) {100*rep.mean():5.2f} %, back-to-back {runs}, 1 s windows >=20% repeats {100*bad/nwin:4.1f} %')
