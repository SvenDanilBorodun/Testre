import zlib, struct
def cobs(data):
    out, idx, code = bytearray([0]), 0, 1
    for b in data:
        if b == 0:
            out[idx] = code; idx = len(out); out.append(0); code = 1
        else:
            out.append(b); code += 1
            if code == 0xFF:
                out[idx] = code; idx = len(out); out.append(0); code = 1
    out[idx] = code
    return bytes(out)
def frame(ftype, seq, payload):
    hdr = struct.pack('<BBHH', 1, ftype, seq, len(payload))
    body = hdr + payload
    body += struct.pack('<I', zlib.crc32(body) & 0xFFFFFFFF)
    return body, cobs(body) + b'\x00'
body, wire = frame(0x01, 0, b'EDBP')
w = b'\x00' + wire
print('PROBE wire:', w.hex(' '))
print('equals spec:', w.hex(' ') == '00 03 01 01 01 02 04 09 45 44 42 50 7d a4 df f2 00')
print('contains 0xFF:', 0xFF in w, ' crc32("123456789") = %08X' % zlib.crc32(b'123456789'))
# sizes
def wire_len(payload_len):
    body = 6 + payload_len + 4
    return body + (body + 253) // 254 + 1   # worst-case COBS overhead + delimiter
for name, n in (('STATE', 82), ('HEALTH', 66), ('HEARTBEAT', 4), ('HELLO_ACK', 159), ('TRAJ60', 16 + 16 * 60), ('MAX', 1024)):
    print(f'{name}: payload {n} body {n+10} wire<= {wire_len(n)}')
state = wire_len(82) * 10 * 100; health = wire_len(66) * 10 * 10
print('STATE bit/s', state, 'HEALTH bit/s', health, 'share of 2 Mbaud %.2f %%' % ((state + health) / 2e6 * 100))
print('HEARTBEAT wire B/s at 20 Hz', wire_len(4) * 20)
# struct sizes
print('HELLO_ACK', 1+2+4+1+16+20+4+2+6+1+4+4+1+1+1+2+4+1 + 6*(1+1+2+1+1+1+2+1+2+2))
print('STATE', 8+4+6+4+2+4+12*4+6, 'HEALTH', 8+6*8+10, 'EVENT', 8+2+4+1+1+16, 'PROBE_ACK', 4+1+1+1+1+4+6)
# baud divisors
for baud in (1_000_000, 2_000_000):
    print('APB 80 MHz /', baud, '=', 80e6 / baud)
# partition table
parts = [('nvs', 0x11000, 0x6000), ('otadata', 0x17000, 0x2000), ('phy_init', 0x19000, 0x1000), ('ota_0', 0x20000, 0x1E0000), ('ota_1', 0x200000, 0x1E0000)]
end = 0
for n, off, size in parts:
    print(f'{n:9s} {off:#08x}..{off+size:#08x} aligned64k={off % 0x10000 == 0}')
    end = off + size
print('end of table %#x of 4 MB %#x, free tail %#x; app 262132 B = %.1f %% of slot' % (end, 0x400000, 0x400000 - end, 262132 / 0x1E0000 * 100))
print('bootloader 23472 B fits before partition table at 0x10000 (from 0x1000):', 0x1000 + 23472 < 0x10000, ' and before 0x8000:', 0x1000 + 23472 < 0x8000)
