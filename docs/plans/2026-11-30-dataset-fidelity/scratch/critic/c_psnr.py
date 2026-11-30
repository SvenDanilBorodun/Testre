"""Critic: re-measure h264 g=2 crf=30 vs crf=21 tune=psnr (PyAV/libx264 of the shipped image),
on two windows of the clip, with (a) the decoded clip as reference and (b) the same frames plus
synthetic sensor noise (sigma 3) to show how the byte ratio moves with camera noise."""
import io, sys
import av, numpy as np

SRC = sys.argv[1]

def frames(start, n):
    c = av.open(SRC); out = []
    for i, f in enumerate(c.decode(video=0)):
        if i < start: continue
        out.append(f.to_ndarray(format='rgb24'))
        if len(out) >= n: break
    c.close(); return out

def y(rgb):
    return 0.299 * rgb[..., 0].astype(np.float64) + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]

def enc(fr, opts):
    buf = io.BytesIO(); out = av.open(buf, mode='w', format='mp4')
    s = out.add_stream('h264', 30, options=opts); s.pix_fmt = 'yuv420p'
    s.width, s.height = fr[0].shape[1], fr[0].shape[0]
    for f in fr:
        for p in s.encode(av.VideoFrame.from_ndarray(f, format='rgb24')): out.mux(p)
    for p in s.encode(): out.mux(p)
    out.close(); data = buf.getvalue()
    c = av.open(io.BytesIO(data)); dec = [f.to_ndarray(format='rgb24') for f in c.decode(video=0)]; c.close()
    return data, dec

def psnr(a, b):
    m = np.mean((y(a) - y(b)) ** 2); return 10 * np.log10(255.0 ** 2 / max(m, 1e-12))

print('av', av.__version__, 'codecs h264 ->', av.codec.Codec('h264', 'w').name)
rng = np.random.default_rng(0)
for start, n, sigma in ((3000, 450, 0), (800, 300, 0), (3000, 300, 3.0)):
    ref = frames(start, n)
    src = ref if not sigma else [np.clip(f.astype(np.float32) + rng.normal(0, sigma, f.shape), 0, 255).astype(np.uint8) for f in ref]
    res = {}
    for name, opts in (('crf30', {'g': '2', 'crf': '30'}), ('crf21psnr', {'g': '2', 'crf': '21', 'tune': 'psnr'})):
        data, dec = enc(src, opts)
        res[name] = (len(data) / (len(src) / 30) / 1e6, float(np.mean([psnr(a, b) for a, b in zip(src, dec)])),
                     float(np.mean([psnr(a, b) for a, b in zip(ref, dec)])))
    a, b = res['crf30'], res['crf21psnr']
    print(f'frames {start}+{n} noise sigma {sigma}: crf30 {a[0]:.3f} MB/s PSNR-Y {a[1]:.2f} dB (vs clean {a[2]:.2f}) | '
          f'crf21 tune=psnr {b[0]:.3f} MB/s {b[1]:.2f} dB (vs clean {b[2]:.2f}) | bytes x{b[0] / a[0]:.2f}')
