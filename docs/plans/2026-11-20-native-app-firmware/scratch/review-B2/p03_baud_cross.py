"""Does a board-protocol frame sent at 2 Mbaud look like a Feetech packet to a 1 Mbaud receiver
(the leader adapter's servos during discovery), and does a Feetech PING at 1 Mbaud contain a 0x00
the 2 Mbaud board decoder would treat as a frame end? 8N1 UART model, sampling at bit centres,
every start-edge phase in 1/8-bit steps of the receiver."""
import itertools
def tx_bits(data, bit_us, gap_bits=0):
    w = []
    for b in data:
        bits = [0] + [(b >> i) & 1 for i in range(8)] + [1] + [1] * gap_bits
        w += [(bit_us, x) for x in bits]
    return w
def level_at(w, t):
    acc = 0.0
    for dur, x in w:
        if t < acc + dur:
            return x
        acc += dur
    return 1
def total(w):
    return sum(d for d, _ in w)
def rx(w, bit_us, step=None):
    step = step or bit_us / 8
    t = 0.0; out = []; T = total(w)
    while t < T:
        if level_at(w, t) == 0:  # start edge
            if level_at(w, t + bit_us / 2) != 0:
                t += step; continue
            v = 0
            for i in range(8):
                v |= level_at(w, t + bit_us * (1.5 + i)) << i
            stop_ok = level_at(w, t + bit_us * 9.5) == 1
            out.append((v, stop_ok))
            t += bit_us * 9.5
        else:
            t += step
    return out
probe = bytes.fromhex('00030101010204094544425 07da4dff200'.replace(' ', ''))
for gap in (0, 1, 3):
    seen = rx(tx_bits(probe, 0.5, gap), 1.0)
    vals = [v for v, _ in seen]
    ff_pairs = sum(1 for a, b in zip(vals, vals[1:]) if a == 0xFF and b == 0xFF)
    print('PROBE@2M seen@1M gap', gap, 'bytes', [f'{v:02x}{"" if ok else "!"}' for v, ok in seen], 'FF FF pairs:', ff_pairs)
ping = bytes([0xFF, 0xFF, 11, 2, 1, (~(11 + 2 + 1)) & 0xFF])
seen = rx(tx_bits(ping, 1.0), 0.5)
print('PING(11)@1M seen@2M bytes', [f'{v:02x}{"" if ok else "!"}' for v, ok in seen], 'zero bytes:', sum(1 for v, _ in seen if v == 0))
