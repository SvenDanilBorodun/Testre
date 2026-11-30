"""Probe: PSNR-Y and bytes of LeRobot 0.5.1's streaming-encoder settings (h264, g=2, crf=30,
yuv420p) versus CRF 21 tune=psnr and CRF 23, on real SO-101 footage.

Run inside the shipped server image (its PyAV / libx264), source clip mounted read-only.
The reference is the decoded source clip (itself AV1-compressed), as in the 0.6.1 plan.
"""
import io
import sys
import time

import av
import numpy as np

SRC = sys.argv[1]
START = int(sys.argv[2]) if len(sys.argv) > 2 else 3000
N = int(sys.argv[3]) if len(sys.argv) > 3 else 600


def frames_rgb(path, start, n):
    c = av.open(path)
    out = []
    for i, f in enumerate(c.decode(video=0)):
        if i < start:
            continue
        out.append(f.to_ndarray(format='rgb24'))
        if len(out) >= n:
            break
    c.close()
    return out


def y_of(rgb):
    r, g, b = [rgb[..., i].astype(np.float64) for i in range(3)]
    return 0.299 * r + 0.587 * g + 0.114 * b


def encode(frames, opts):
    buf = io.BytesIO()
    out = av.open(buf, mode='w', format='mp4')
    s = out.add_stream('h264', 30, options=opts)
    s.pix_fmt = 'yuv420p'
    s.width, s.height = frames[0].shape[1], frames[0].shape[0]
    t0 = time.process_time()
    for fr in frames:
        for p in s.encode(av.VideoFrame.from_ndarray(fr, format='rgb24')):
            out.mux(p)
    for p in s.encode():
        out.mux(p)
    cpu = time.process_time() - t0
    out.close()
    data = buf.getvalue()
    dec = []
    c = av.open(io.BytesIO(data))
    for f in c.decode(video=0):
        dec.append(f.to_ndarray(format='rgb24'))
    c.close()
    return data, dec, cpu


def psnr_y(a, b):
    mse = np.mean((y_of(a) - y_of(b)) ** 2)
    return 10 * np.log10(255.0 ** 2 / max(mse, 1e-12))


ref = frames_rgb(SRC, START, N)
print(f'source frames {len(ref)} {ref[0].shape} av {av.__version__}')
for name, opts in [
    ("lerobot-0.5.1 streaming: g=2 crf=30", {'g': '2', 'crf': '30'}),
    ("g=2 crf=23", {'g': '2', 'crf': '23'}),
    ("g=2 crf=21 tune=psnr", {'g': '2', 'crf': '21', 'tune': 'psnr'}),
    ("g=2 crf=23 tune=psnr", {'g': '2', 'crf': '23', 'tune': 'psnr'}),
]:
    data, dec, cpu = encode(ref, opts)
    ps = [psnr_y(a, b) for a, b in zip(ref, dec)]
    print(f'{name:40s} bytes/s {len(data) / (len(ref) / 30) / 1e6:6.3f} MB/s  '
          f'PSNR-Y mean {np.mean(ps):5.2f} dB  p5 {np.percentile(ps, 5):5.2f}  '
          f'cpu {1000 * cpu / len(ref):5.2f} ms/frame  decoded {len(dec)}')
