"""Re-derive the Feetech bus cycle arithmetic for the two-bus topology (architect B probe).

Framing from feetech_bus.build_packet: instruction = FF FF id len instr params cksum
=> 6 + n_params bytes; status = FF FF id len err params cksum => 6 + L bytes.
1 Mbit/s 8N1 => 10 us per byte.
"""
import sys
sys.path.insert(0, sys.argv[1])
import feetech_bus as fb

US_PER_BYTE = 10.0  # 1 Mbit/s, 8N1


def sync_read_req(n_ids):
    return len(fb.build_packet(fb.BROADCAST_ID, fb.INSTR_SYNC_READ, bytes([56, 6]) + bytes(range(1, n_ids + 1))))


def status_len(L):
    return 6 + L


def sync_write_len(n, L):
    params = bytes([41, L]) + b''.join(bytes([i]) + bytes(L) for i in range(1, n + 1))
    return len(fb.build_packet(fb.BROADCAST_ID, fb.INSTR_SYNC_WRITE, params))


def cycle_us(n, L_read, L_write, t_turn, t_gap=20.0, write=True):
    t = sync_read_req(n) * US_PER_BYTE + t_gap
    t += n * (status_len(L_read) * US_PER_BYTE + t_turn)
    if write:
        t += t_gap + sync_write_len(n, L_write) * US_PER_BYTE
    return t


print('sync_read request bytes, 6 ids:', sync_read_req(6))
print('status bytes L=6:', status_len(6), ' L=15:', status_len(15), ' L=2:', status_len(2))
print('sync_write bytes 6 x 7:', sync_write_len(6, 7), ' 6 x 2 (goal only):', sync_write_len(6, 2))
rows = [
    ('Follower 6, L=6 + write 7 B', 6, 6, 7, True),
    ('Follower 6, L=15 + write 7 B', 6, 15, 7, True),
    ('Follower 6, L=15 + goal-only write', 6, 15, 2, True),
    ('Leader 6, L=2 read only (positions)', 6, 2, 0, False),
    ('Leader 6, L=6 read only', 6, 6, 0, False),
]
print('t_turn(us):', [20, 50, 100, 150, 500])
for name, n, lr, lw, w in rows:
    vals = [cycle_us(n, lr, lw, tt, write=w) / 1000.0 for tt in (20, 50, 100, 150, 500)]
    print(f'{name:40s}', ' '.join(f'{v:5.2f}' for v in vals), 'ms')
# duty at 100 Hz for the follower full-health row
for tt in (20, 100):
    print(f'duty at 100 Hz, follower L=15 + write 7, t_turn={tt}: {cycle_us(6,15,7,tt)/10000*100:.1f} %')
# a single missing servo costs a per-reply timeout in the firmware design: show 0.5 ms vs today's 20 ms
print('today driver sync_read deadline for 6 ids at 20 ms timeout:', 20 * (1 + 6), 'ms')
