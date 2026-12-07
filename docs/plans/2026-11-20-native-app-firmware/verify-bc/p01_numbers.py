"""Re-derive spec B's numeric claims from today's driver (loaded the way the suite does)."""
import sys, os, zlib, struct, math
REPO = sys.argv[1]
sys.path.insert(0, os.path.join(REPO, 'robotis_ai_setup', 'tests'))
sys.path.insert(0, os.path.join(REPO, 'robotis_ai_setup', 'docker', 'open_manipulator'))
import test_feetech_bus as t
import feetech_bus as fb
ns = t._load_node_functions()
print('JOINT_LIMITS_RAD', ns['JOINT_LIMITS_RAD'])
wins = [fb.position_limit_window(lo, hi, 1) if 'position_limit_window' in dir(fb) else None for (lo,hi) in ns['JOINT_LIMITS_RAD']]
print('windows sign+1', wins)
try:
    wins_m = [fb.position_limit_window(lo, hi, -1) for (lo,hi) in ns['JOINT_LIMITS_RAD']]
    print('windows sign-1', wins_m)
except Exception as e:
    print('sign -1 err', e)
W = [(max(lo,128), min(hi,3967)) for lo,hi in wins]
print('W_j', W)
# PROBE frame
hdr = struct.pack('<BBHH', 1, 0x01, 0, 4)
body = hdr + b'EDBP'
crc = zlib.crc32(body) & 0xffffffff
body += struct.pack('<I', crc)
def cobs(b):
    out = bytearray(); idx = 0
    code_i = 0; out.append(0); code = 1
    for x in b:
        if x == 0:
            out[code_i] = code; code_i = len(out); out.append(0); code = 1
        else:
            out.append(x); code += 1
            if code == 0xFF:
                out[code_i] = code; code_i = len(out); out.append(0); code = 1
    out[code_i] = code
    return bytes(out)
wire = b'\x00' + cobs(body) + b'\x00'
print('PROBE wire', wire.hex(' '), 'crc %08x' % crc, 'has FF', 0xff in wire)
print('crc32(123456789) %08x' % (zlib.crc32(b'123456789') & 0xffffffff))
# rad_to_command_tick at joint2 3.0 rad
for j, q in ((1, 3.0), (1, 3.1416), (2, 2.938642), (0, 1.5708), (0, -1.5708)):
    try:
        tk = ns['rad_to_command_tick'](q, j) if ns['rad_to_command_tick'].__code__.co_argcount == 2 else None
    except Exception as e:
        tk = 'err %s' % e
    print('rad_to_command_tick joint%d %.6f ->' % (j+1, q), tk, 'rad_to_tick', ns['rad_to_tick'](q, j) if ns['rad_to_tick'].__code__.co_argcount==2 else ns['rad_to_tick'].__code__.co_varnames[:3])
print('rad_to_tick args', ns['rad_to_tick'].__code__.co_varnames[:ns['rad_to_tick'].__code__.co_argcount])
print('rad_to_command_tick args', ns['rad_to_command_tick'].__code__.co_varnames[:ns['rad_to_command_tick'].__code__.co_argcount])
# tracker V in ticks/s
tps = 4096/(2*math.pi)
for name, v in (('j1',2.60),('j2',3.47),('j3',2.57),('j4',1.70),('j5',1.58),('claw',4.36)):
    print(name, 'V ticks/s %.1f' % (v*tps))
# R2 spans
for fps in (1,5,9,10,30,60):
    print('fps', fps, 'span_us', round(1e6/fps), 'R2 ok', 5000 <= round(1e6/fps) <= 100000)
print('---- fixed calls')
for q in (3.0, 3.1416, 2.938642, 1.5708, -1.5708, 0.0, 0.64):
    print('q %.6f rad_to_tick %d rad_to_command_tick(m=128) %d' % (q, ns['rad_to_tick'](q, 1), ns['rad_to_command_tick'](q, 1, 128)))
