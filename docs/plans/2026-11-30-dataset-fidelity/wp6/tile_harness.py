#!/usr/bin/env python3
"""WP-6 of SPEC-2.41.6: the camera-tile layout harness (headless Chrome, the real stylesheets).

Builds one page of <iframe>s, each holding the DOM skeleton of the Aufnahme stage (RecordPage's
.rec-page > .rec-main > header 71 px > .rec-grid > .rec-left > .rec-stage > .rec-stage-bar +
.rec-tiles.v-<view>[.one-cam] > .rec-tile > .rec-tile-fill > bare cell > img.object-cover, a footer
with an 80 px bar and an optional 80 px .rec-banner, .rec-right) or of the Inferenz grid (.su-inf__grid
> ImageGrid's flex row of three cells 3:7:3, each .su-cell carrying ImageGrid's INLINE aspect-ratio 16/9,
img.su-cell__img.object-cover), with the handful of Tailwind classes those components use written out.
It renders them with ``--headless=new --dump-dom`` and measures every camera tile and cell: its box and
aspect, whether it lies inside its grid area, the computed object-fit, the share of its picture that is
visible (clipped by the tile and the area) and the share of the tile the picture covers; and every 3D
tile's box.

Cases: Aufnahme 7 page sizes (minus an 88 px rail) x views cams/both x one/two cameras x banner off/on
x a 640x480 and a 640x360 picture = 112 cases, 168 tiles, 56 3D tiles; Inferenz 6 grid sizes x one/two
cameras x both pictures = 24 cases, 36 cells.

    python3 docs/plans/2026-11-30-dataset-fidelity/wp6/tile_harness.py [--css-from <sha>] [--base <sha>]

Reads the CHECKOUT's record.css and inference.css, or a commit's with ``--css-from`` (``git show``).
``--base`` (default: the merge base with origin/main) is the commit whose 3D tiles the measured CSS must
leave unchanged. Exit 0 only when every camera tile and cell is 4:3 within 1 px, lies inside its area
(+-0.5 px), has computed ``object-fit: contain``, shows 100.0 % of its picture, a 640x480 picture covers
>= 99.9 % of its tile, and every 3D tile's box equals its box under the base. ``$CHROME`` names the
browser (Chrome >= 105; default the macOS Google Chrome).
"""
import argparse
import base64
import html
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zlib

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..'))
RECORD_CSS = 'physical_ai_tools/physical_ai_manager/src/components/Record/record.css'
INFER_CSS = 'physical_ai_tools/physical_ai_manager/src/components/sucher-pages/inference.css'
CHROME = os.environ.get('CHROME', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome')
RAIL_PX = 88

# The Tailwind classes ImageGridCell, ImageGrid and RecordStage use, written out.
TW = """
.relative{position:relative}.absolute{position:absolute}.inset-0{inset:0}.w-full{width:100%}.h-full{height:100%}
.object-cover{object-fit:cover}.overflow-hidden{overflow:hidden}.flex{display:flex}.flex-row{flex-direction:row}
.items-center{align-items:center}.justify-center{justify-content:center}.min-w-0{min-width:0}.min-h-0{min-height:0}
.max-w-full{max-width:100%}.max-h-full{max-height:100%}.gap-v{gap:.5vw}.f7{flex:7 1 0}.f3{flex:3 1 0}
.rounded-3xl{border-radius:1.5rem}
"""

MEASURE = """
<script>
function m(){const out=[];
 const grid=document.querySelector('[data-area]').getBoundingClientRect();
 for(const t of document.querySelectorAll('[data-cam]')){
  const r=t.getBoundingClientRect(); const img=t.querySelector('img');
  let vis=null, fill=null, fit=null;
  if(img){const ir=img.getBoundingClientRect(); fit=getComputedStyle(img).objectFit;
   const iw=img.naturalWidth, ih=img.naturalHeight;
   const s=(fit==='contain')?Math.min(ir.width/iw,ir.height/ih):Math.max(ir.width/iw,ir.height/ih);
   const dw=iw*s, dh=ih*s;
   const x0=ir.left+(ir.width-dw)/2, y0=ir.top+(ir.height-dh)/2;
   const cx0=Math.max(x0,r.left,grid.left,ir.left), cy0=Math.max(y0,r.top,grid.top,ir.top);
   const cx1=Math.min(x0+dw,r.right,grid.right,ir.right), cy1=Math.min(y0+dh,r.bottom,grid.bottom,ir.bottom);
   const seen=Math.max(0,cx1-cx0)*Math.max(0,cy1-cy0);
   vis=seen/(dw*dh); fill=seen/(r.width*r.height);}
  out.push({id:t.dataset.cam,w:+r.width.toFixed(2),h:+r.height.toFixed(2),
   inside:r.left>=grid.left-0.5&&r.right<=grid.right+0.5&&r.top>=grid.top-0.5&&r.bottom<=grid.bottom+0.5,
   fit, visible:vis===null?null:+(vis*100).toFixed(3), drawnShareOfTile:fill===null?null:+(fill*100).toFixed(3)});}
 const t3=document.querySelector('[data-t3d]');
 if(t3){const r=t3.getBoundingClientRect(); out.push({id:'t3d', x:+r.left.toFixed(2), y:+r.top.toFixed(2),
   w:+r.width.toFixed(2), h:+r.height.toFixed(2)});}
 return out;}
</script>"""


def png(w, h):
    """A w x h solid PNG (stdlib)."""
    raw = b''.join(b'\x00' + b'\x80\x80\x80' * w for _ in range(h))

    def chunk(t, d):
        return struct.pack('>I', len(d)) + t + d + struct.pack('>I', zlib.crc32(t + d) & 0xffffffff)
    return 'data:image/png;base64,' + base64.b64encode(
        b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', w, h, 8, 2, 0, 0, 0))
        + chunk(b'IDAT', zlib.compress(raw, 9)) + chunk(b'IEND', b'')).decode()


PICTURES = (('640x480', png(640, 480)), ('640x360', png(640, 360)))


def record_doc(css, w, h, view, one, banner, img):
    def tile(i):
        return (f'<div class="rec-tile" data-cam="t{i}"><div class="rec-tile-fill">'
                f'<div class="relative w-full h-full overflow-hidden"><div class="absolute inset-0">'
                f'<img class="absolute inset-0 w-full h-full object-cover" src="{img}"></div></div></div></div>')
    tiles = tile(0) + ('' if one else tile(1)) + ('<div class="rec-tile rec-t3d" data-t3d></div>' if view == 'both' else '')
    ban = '<div class="rec-banner" style="height:80px"></div>' if banner else ''
    return (f'<!doctype html><html data-ui="sucher"><head><style>{css}{TW}html,body{{margin:0;height:100%}}</style>'
            f'</head><body><div class="rec-page" style="width:{w}px;height:{h}px"><div class="rec-main">'
            f'<div style="height:71px;flex:none"></div><div class="rec-grid"><section class="rec-left">'
            f'<div class="rec-stage"><div class="rec-stage-bar"></div>'
            f'<div data-area class="rec-tiles v-{view}{" one-cam" if one else ""}">{tiles}</div></div>'
            f'<div class="rec-footer">{ban}<div style="height:80px"></div></div></section>'
            f'<aside class="rec-right"></aside></div></div></div>{MEASURE}</body></html>')


def infer_doc(css, w, h, img, ncam):
    def cell(i, shown):
        inner = f'<img class="su-cell__img w-full h-full object-cover rounded-3xl" src="{img}">' if shown else ''
        return (f'<div class="min-w-0 min-h-0 flex items-center justify-center relative {"f7" if i == 1 else "f3"}">'
                f'<div {"data-cam=c%d" % i if shown else ""} class="su-cell relative w-full" style="aspect-ratio:16/9">'
                f'<div class="w-full h-full flex items-center justify-center">{inner}</div></div></div>')
    shown = {1: True, 0: ncam >= 2, 2: ncam >= 3}
    cells = ''.join(cell(i, shown[i]) for i in range(3))
    return (f'<!doctype html><html data-ui="sucher"><head><style>{css}{TW}html,body{{margin:0;height:100%}}</style>'
            f'</head><body><div class="su-inf__grid" style="width:{w}px;height:{h}px;box-sizing:border-box">'
            f'<div class="w-full h-full overflow-hidden"><div data-area class="flex flex-row justify-center items-center '
            f'gap-v w-full h-full max-w-full max-h-full overflow-hidden">{cells}</div></div></div>{MEASURE}</body></html>')


def cases(rcss, icss):
    out = []
    for (w, h) in ((1920, 1040), (1536, 820), (1366, 700), (1093, 550), (900, 700), (760, 900), (600, 800)):
        for view in ('cams', 'both'):
            for one in (False, True):
                for banner in (False, True):
                    for name, img in PICTURES:
                        out.append(('rec', dict(W=w, H=h, view=view, one=one, banner=banner, img=name),
                                    record_doc(rcss, w - RAIL_PX, h, view, one, banner, img)))
    for (w, h) in ((1400, 700), (1100, 560), (900, 460), (700, 520), (560, 600), (1300, 300)):
        for ncam in (1, 2):
            for name, img in PICTURES:
                out.append(('inf', dict(W=w, H=h, ncam=ncam, img=name), infer_doc(icss, w, h, img, ncam)))
    return out


def css_of(sha):
    if sha is None:
        return (open(os.path.join(REPO, RECORD_CSS), encoding='utf-8').read(),
                open(os.path.join(REPO, INFER_CSS), encoding='utf-8').read())
    show = lambda p: subprocess.run(['git', '-C', REPO, 'show', f'{sha}:{p}'], check=True,  # noqa: E731
                                    capture_output=True, text=True).stdout
    return show(RECORD_CSS), show(INFER_CSS)


def render(rcss, icss):
    cs = cases(rcss, icss)
    frames = []
    for i, (kind, meta, doc) in enumerate(cs):
        w = meta['W'] - (RAIL_PX if kind == 'rec' else 0)
        frames.append(f'<iframe id="f{i}" width="{w}" height="{meta["H"]}" '
                      f'srcdoc="{doc.replace("&", "&amp;").replace(chr(34), "&quot;")}"></iframe>')
    page = ('<!doctype html><html><body>' + ''.join(frames) + '<pre id="out"></pre><script>'
            'window.onload=()=>setTimeout(()=>{const r=[];for(const f of document.querySelectorAll("iframe"))'
            '{r.push(f.contentWindow.m());}document.getElementById("out").textContent=JSON.stringify(r);},300);'
            '</script></body></html>')
    tmp = tempfile.mkdtemp(prefix='wp6_tiles_')
    try:
        path = os.path.join(tmp, 'tiles.html')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(page)
        dom = subprocess.run([CHROME, '--headless=new', '--disable-gpu', '--no-first-run', '--no-default-browser-check',
                              f'--user-data-dir={os.path.join(tmp, "profile")}', '--virtual-time-budget=8000',
                              '--dump-dom', 'file://' + path], capture_output=True, text=True, timeout=240).stdout
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    raw = dom.split('<pre id="out">', 1)[1].split('</pre>', 1)[0]
    res = json.loads(html.unescape(raw))
    return [dict(kind=k, **meta, tiles=r) for (k, meta, _d), r in zip(cs, res)]


def judge(rows, base_rows):
    problems = []
    n_tiles = n_cells = n_3d = 0
    vis = []
    for row, base in zip(rows, base_rows):
        label = {k: row[k] for k in row if k not in ('tiles',)}
        for t in row['tiles']:
            if t['id'] == 't3d':
                n_3d += 1
                b = next(x for x in base['tiles'] if x['id'] == 't3d')
                if any(abs(t[k] - b[k]) > 0.05 for k in ('x', 'y', 'w', 'h')):
                    problems.append(f'3D tile moved {label}: {b} -> {t}')
                continue
            if row['kind'] == 'rec':
                n_tiles += 1
            else:
                n_cells += 1
            if abs(t['w'] / t['h'] - 4 / 3) * t['h'] > 1.0:
                problems.append(f'not 4:3 {label} {t["id"]}: {t["w"]} x {t["h"]}')
            if not t['inside']:
                problems.append(f'outside its area {label} {t["id"]}')
            if t['fit'] != 'contain':
                problems.append(f'object-fit {t["fit"]} {label} {t["id"]}')
            vis.append(t['visible'])
            if t['visible'] is None or t['visible'] < 99.95:
                problems.append(f'shows {t["visible"]} % of its picture {label} {t["id"]}')
            if row['img'] == '640x480' and (t['drawnShareOfTile'] is None or t['drawnShareOfTile'] < 99.9):
                problems.append(f'a 4:3 picture covers {t["drawnShareOfTile"]} % {label} {t["id"]}')
    return problems, n_tiles, n_cells, n_3d, vis


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--css-from', default=None, help='measure this commit\'s stylesheets instead of the checkout\'s')
    ap.add_argument('--base', default=None, help='the commit whose 3D tiles must be unchanged '
                                                 '(default: the merge base with origin/main)')
    args = ap.parse_args()
    base = args.base or subprocess.run(['git', '-C', REPO, 'merge-base', 'HEAD', 'origin/main'], check=True,
                                       capture_output=True, text=True).stdout.strip()
    rows = render(*css_of(args.css_from))
    base_rows = render(*css_of(base))
    problems, n_tiles, n_cells, n_3d, vis = judge(rows, base_rows)
    print(f'measured: {args.css_from or "checkout"}; base for the 3D tiles: {base[:8]}')
    print(f'Aufnahme tiles {n_tiles}, Inferenz cells {n_cells}, 3D tiles {n_3d}; '
          f'visible share min {min(vis):.1f} % max {max(vis):.1f} %; problems {len(problems)}')
    for p in problems[:40]:
        print('  ' + p)
    return 0 if not problems and n_tiles == 168 and n_cells == 36 and n_3d == 56 else 1


if __name__ == '__main__':
    sys.exit(main())
