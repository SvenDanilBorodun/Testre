"""Fold-C probe P-F3 (F-2, F-7): which files PyPI holds for the pins the fold names, for cp313 win_amd64.

Reads only PyPI's JSON API (anonymous GET, generic User-Agent). Prints, per pin, the wheel file names that a
CPython 3.13 on win_amd64 can install (cp313 / abi3 / py3-none-any) and whether only an sdist exists.
"""
import json, sys, urllib.request

PINS = [
    ('opencv-python', '5.0.0.93'), ('opencv-python-headless', '4.13.0.92'), ('numpy', '2.2.6'), ('numpy', '2.4.6'),
    ('pupil-apriltags', '1.0.4'), ('pupil-apriltags', '1.0.4.post11'),
    ('pywebview', '6.2.1'), ('pythonnet', '3.2.1'), ('clr-loader', '0.3.1'), ('cffi', '2.1.1'),
    ('bottle', '0.13.4'), ('proxy-tools', '0.1.0'), ('pycparser', '3.12'), ('typing-extensions', '4.16.0'),
    ('torch', '2.7.0'), ('av', '15.1.0'), ('pyarrow', '25.0.0'), ('huggingface-hub', '1.23.0'),
    ('lerobot', '0.5.1'), ('pynput', None), ('cryptography', '49.0.0'), ('aiohttp', '3.14.1'), ('segno', None),
]

def fits(name):
    n = name.lower()
    if not n.endswith('.whl'):
        return False
    tags = n[:-4].split('-')[-3:]
    py, abi, plat = tags
    plat_ok = plat == 'any' or 'win_amd64' in plat
    py_ok = 'cp313' in py.split('.') or (abi == 'abi3' and any(p.startswith('cp3') for p in py.split('.'))) \
        or any(p in ('py3', 'py2.py3', 'py313') for p in [py]) or 'py3' in py.split('.')
    return plat_ok and py_ok

for name, ver in PINS:
    url = f'https://pypi.org/pypi/{name}/json' if ver is None else f'https://pypi.org/pypi/{name}/{ver}/json'
    try:
        req = urllib.request.Request(url, headers={'User-Agent': 'python-urllib (spec probe)'})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.load(r)
    except Exception as e:  # noqa: BLE001
        print(f'{name}=={ver}: ERROR {type(e).__name__} {e}')
        continue
    ver_seen = data['info']['version']
    files = data['urls']
    ok = sorted(f['filename'] for f in files if fits(f['filename']))
    sdist = [f['filename'] for f in files if f['packagetype'] == 'sdist']
    req_py = data['info'].get('requires_python')
    print(f'{name}=={ver_seen}: {len(files)} files; requires_python={req_py}; usable on cp313 win_amd64: {ok or "NONE"}'
          + (f'; sdist: {sdist}' if not ok else ''))
