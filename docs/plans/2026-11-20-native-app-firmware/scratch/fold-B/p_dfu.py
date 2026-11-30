"""fold-B probe (spec B rev 4, FX-A1/FX-A3/FX-C13): DFU resume arithmetic and the update time budget.

rev 3: DATA len <= 960, refusal detail = expected offset / 1024 (u16)  -> resume point not expressible.
rev 4: DATA chunks exactly 512 B (the last one shorter), detail = expected offset / 512 (u16, exact).
Also: frame sizes, the longest image a u16 detail can address, and a stop-and-wait time budget for a
262 KB image with per-sector erases (W25Q32FV datasheet: 4 KB sector erase typ 45 ms, max 400 ms;
page program typ 0.7 ms, max 3 ms per 256 B), transport per S13c's proposed bar (p99 < 5 ms)."""
import math

IMG = 262_064                       # the probe app's unsigned size (main spec §12 P23), signed + 68
SLOT = 0x1E0000


def rev3_resume(k, chunk=960):
    written = chunk * k
    detail = written // 1024
    return written, detail * 1024


bad = [k for k in range(1, 300) if rev3_resume(k)[0] != rev3_resume(k)[1]]
print('rev 3: resume offset != bytes_written for', len(bad), 'of 299 drop points (first', bad[:5], ')')


def rev4_resume(k, chunk=512):
    written = chunk * k
    detail = written // chunk
    return written, detail * chunk


bad4 = [k for k in range(1, 4000) if rev4_resume(k)[0] != rev4_resume(k)[1]]
print('rev 4: mismatches over 3 999 drop points:', len(bad4),
      '| largest addressable offset with u16 detail:', 65535 * 512, 'B =', round(65535 * 512 / 2**20, 1), 'MiB >= slot',
      SLOT)

# frame size: header 6 + payload + crc 4, COBS +1 (payload < 254-run assumption is irrelevant: COBS adds
# 1 byte per 254 data bytes at most), + delimiter
payload = 4 + 4 + 2 + 512          # cmd_id, offset, len, data
body = 6 + payload + 4
wire = body + math.ceil(body / 254) + 1
print('DFU_DATA payload', payload, 'B (<= BP_MAX_PAYLOAD 1024), on the wire <=', wire, 'B')

chunks = math.ceil((IMG + 68) / 512)
sectors = math.ceil((IMG + 68) / 4096)
for label, usb_rtt_ms, prog_ms, erase_ms in (('typical', 2.0, 0.7 * 2, 45), ('slow', 5.0, 3.0 * 2, 100),
                                             ('worst', 5.0, 3.0 * 2, 400)):
    wire_ms = wire * 10 / 2_000_000 * 1000 + 16 * 10 / 2_000_000 * 1000    # chunk + ACK
    per_chunk = wire_ms + usb_rtt_ms + prog_ms
    total = chunks * per_chunk + sectors * erase_ms
    print(f'{label:8s}: {chunks} chunks x {per_chunk:.2f} ms + {sectors} erases x {erase_ms} ms = {total / 1000:.1f} s')
print('per-chunk ACK deadline must cover one worst sector erase (400 ms) + program + transport: >= 1 s chosen')
print('DFU_END: SHA-256 over the image + one ECDSA-P256 verify; BEGIN with OTA_WITH_SEQUENTIAL_WRITES erases nothing '
      'up front -> 5 s deadlines are generous')
