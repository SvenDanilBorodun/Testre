import zlib, struct
def cobs(data):
    out = bytearray(); block = bytearray()
    for b in data:
        if b == 0:
            out.append(len(block) + 1); out += block; block = bytearray()
        else:
            block.append(b)
            if len(block) == 254:
                out.append(255); out += block; block = bytearray()
    out.append(len(block) + 1); out += block
    return bytes(out)
def frame(t, seq, payload):
    hdr = struct.pack('<BBHH', 1, t, seq, len(payload))
    crc = zlib.crc32(hdr + payload) & 0xffffffff
    return cobs(hdr + payload + struct.pack('<I', crc)) + b'\x00'
w = b'\x00' + frame(0x01, 0, b'EDBP')
print(w.hex(' '), 'FF in it:', 0xff in w)
print('crc32(123456789)=%08x' % zlib.crc32(b'123456789'))
# HEARTBEAT size on the wire
hb = frame(0x03, 7, struct.pack('<I', 0x12345678))
print('heartbeat wire bytes', len(hb))
st = frame(0x43, 1, bytes(range(1, 83)))
print('state wire bytes (82 B payload, no zeros)', len(st))
st0 = frame(0x43, 1, bytes(82))
print('state wire bytes (82 B payload, all zeros)', len(st0))
# TRAJ max
print('traj n=60 payload', 16 + 16*60)
# encoding of a 254-byte run boundary: does a 254-non-zero block followed by end produce an extra 0x01 code?
print(cobs(bytes([1]*254)).hex()[:6], len(cobs(bytes([1]*254))))
