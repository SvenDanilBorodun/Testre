import io, struct, sys, urllib.request, zipfile
url = sys.argv[1]
def rng(a, b):
    r = urllib.request.Request(url, headers={'Range': f'bytes={a}-{b}'})
    return urllib.request.urlopen(r, timeout=60).read()
h = urllib.request.urlopen(urllib.request.Request(url, method='HEAD'), timeout=60)
size = int(h.headers['Content-Length'])
tail = rng(size - 65536, size - 1)
i = tail.rfind(b'PK\x05\x06')
cd_size, cd_off = struct.unpack('<II', tail[i+12:i+20])
cd = rng(cd_off, cd_off + cd_size - 1)
pos = 0; names = []
while pos < len(cd) and cd[pos:pos+4] == b'PK\x01\x02':
    n, m, k = struct.unpack('<HHH', cd[pos+28:pos+34])
    names.append(cd[pos+46:pos+46+n].decode()); pos += 46 + n + m + k
print(size, len(names))
for nm in names:
    if nm.lower().endswith('.dll') and any(s in nm.lower() for s in ('msvcp', 'vcruntime', 'concrt', 'vcomp', 'libiomp')):
        print(nm)
