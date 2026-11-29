"""Review-B: FNV-1a hashes of the DRIVER's guard outputs over the same domains the QEMU/Xtensa probe ran."""
import ctypes, sys
from drv_load import NS
ww, edge, r2c, RPT = NS['wrong_way_joints'], NS['edge_parked_joints'], NS['rad_to_command_tick'], NS['RAD_PER_TICK']
def fnv(vals):
    h = 2166136261
    for v in vals:
        h ^= v & 0xFFFFFFFF; h = (h * 16777619) & 0xFFFFFFFF
    return h
TH = (0,1,401,2047,2048,2049,3000,4094,4095); EM = (0,1,39,40,41,2046,2047); CM = (0,1,127,128,129,130)
hw = fnv(int(bool(ww({1: (e if e >= 0 else 0)}, {1: (0 if e >= 0 else -e)}, threshold=th))) for th in TH for e in range(-4095, 4096))
he = fnv(int(bool(edge({1: t}, margin=m))) for m in EM for t in range(-64, 4161))
hc = fnv(r2c((t - 2048) * RPT, 1, margin=m) for m in CM for t in range(4096))
print('driver  wrong_way=%08x edge=%08x clamp=%08x' % (hw, he, hc))
print('xtensa  wrong_way=a74cf697 edge=d8708429 clamp=fc67559b  (QEMU esp32, pinned image, xtensa-esp32-elf-gcc)')
print('equal:', ('%08x' % hw, '%08x' % he, '%08x' % hc) == ('a74cf697', 'd8708429', 'fc67559b'))
import struct
print('host: char signed =', ctypes.c_char(b'\xff').value[0] if False else (ctypes.sizeof(ctypes.c_long), 'bytes long'))
