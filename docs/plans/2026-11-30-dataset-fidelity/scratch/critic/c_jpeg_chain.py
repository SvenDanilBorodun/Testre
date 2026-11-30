"""Critic: the Windows bridge JPEG-encodes every frame (quality 80; the Pi's tower node 95) BEFORE
the recorder's h264. What does that stage cost against the same reference, and what does CRF 21
buy when its input is already a q80 JPEG?  (cv2 + PyAV of the shipped image.)"""
import io, sys
import av, cv2, numpy as np
SRC = sys.argv[1]
def frames(start, n):
    c = av.open(SRC); out = []
    for i, f in enumerate(c.decode(video=0)):
        if i < start: continue
        out.append(f.to_ndarray(format='rgb24'))
        if len(out) >= n: break
    c.close(); return out
def y(rgb): return 0.299 * rgb[..., 0].astype(np.float64) + 0.587 * rgb[..., 1] + 0.114 * rgb[..., 2]
def psnr(a, b):
    m = np.mean((y(a) - y(b)) ** 2); return 10 * np.log10(255.0 ** 2 / max(m, 1e-12))
def jpeg(fr, q):
    out, nbytes = [], 0
    for f in fr:
        ok, buf = cv2.imencode('.jpg', cv2.cvtColor(f, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, q])
        nbytes += len(buf)
        out.append(cv2.cvtColor(cv2.imdecode(buf, cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB))
    return out, nbytes
def h264(fr, opts):
    buf = io.BytesIO(); o = av.open(buf, mode='w', format='mp4')
    s = o.add_stream('h264', 30, options=opts); s.pix_fmt = 'yuv420p'; s.width, s.height = fr[0].shape[1], fr[0].shape[0]
    for f in fr:
        for p in s.encode(av.VideoFrame.from_ndarray(f, format='rgb24')): o.mux(p)
    for p in s.encode(): o.mux(p)
    o.close(); data = buf.getvalue()
    c = av.open(io.BytesIO(data)); dec = [f.to_ndarray(format='rgb24') for f in c.decode(video=0)]; c.close()
    return dec, len(data)
ref = frames(3000, 300)
mean = lambda a, b: float(np.mean([psnr(x, z) for x, z in zip(a, b)]))
print('reference: 300 decoded frames of the clip (640x480); cv2', cv2.__version__)
for q in (80, 95):
    j, nb = jpeg(ref, q)
    print(f'JPEG q{q}: PSNR-Y vs reference {mean(ref, j):.2f} dB, {nb / 10 / 1e6:.3f} MB/s on the wire')
    for name, opts in (('crf30', {'g': '2', 'crf': '30'}), ('crf21 tune=psnr', {'g': '2', 'crf': '21', 'tune': 'psnr'})):
        d, nb2 = h264(j, opts)
        print(f'   -> h264 {name:16s}: vs reference {mean(ref, d):.2f} dB (vs its JPEG input {mean(j, d):.2f}), {nb2 / 10 / 1e6:.3f} MB/s')
for name, opts in (('crf30', {'g': '2', 'crf': '30'}), ('crf21 tune=psnr', {'g': '2', 'crf': '21', 'tune': 'psnr'})):
    d, nb2 = h264(ref, opts)
    print(f'no JPEG stage -> h264 {name:16s}: vs reference {mean(ref, d):.2f} dB, {nb2 / 10 / 1e6:.3f} MB/s')
