"""Probe (M9): is time.monotonic_ns() one clock across processes? A child reports its
monotonic_ns; the parent brackets the request. On a shared clock the child's value lies
inside [sent, received]. Indicative only on macOS; Windows is spike S11's job."""
import multiprocessing as mp
import time

def child(conn):
    while True:
        msg = conn.recv()
        if msg is None:
            return
        conn.send(time.monotonic_ns())

if __name__ == '__main__':
    a, b = mp.Pipe()
    p = mp.Process(target=child, args=(b,))
    p.start()
    outside, rtts = 0, []
    for _ in range(2000):
        t0 = time.monotonic_ns(); a.send(1); tc = a.recv(); t1 = time.monotonic_ns()
        outside += not (t0 <= tc <= t1)
        rtts.append(t1 - t0)
    a.send(None); p.join()
    rtts.sort()
    print(f'2000 round trips: child stamp outside [send, recv] {outside} times; '
          f'rtt p50 {rtts[1000]/1e3:.1f} us p99 {rtts[1980]/1e3:.1f} us; clock {time.get_clock_info("monotonic")}')
