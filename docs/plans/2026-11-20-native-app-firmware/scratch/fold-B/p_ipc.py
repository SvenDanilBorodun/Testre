"""fold-B probe (spec B rev 4, FX-E1): the engine <-> arm-link IPC as ONE pre-connected pipe that the
station creates and hands to its two children (POSIX leg: multiprocessing.Pipe() = socketpair, fds passed
with subprocess pass_fds; the Windows leg uses inherited handles and is spike S11/S12's).

Checks:
 1. two children talk over the inherited ends; the version handshake has a 2 s deadline;
 2. a SILENT peer (holds its end, never writes) cannot block the other: the handshake deadline fires;
 3. there is nothing a third process can connect to (no address, no listener);
 4. the station MUST close its own copies: with them open, a dead peer is never seen (no EOF);
    with them closed, the survivor sees EOF within milliseconds;
 5. a peer that never reads makes a raw send block once the socket buffer is full (why the arm link's
    outbound side is one sender thread with a bounded queue, FX-E4).
Contrast: review-B2's p04 shows a multiprocessing Listener blocked by a silent peer."""
import multiprocessing.connection as mpc
import os
import signal
import subprocess
import sys
import textwrap
import time

CHILD = textwrap.dedent(r'''
    import multiprocessing.connection as mpc, sys, time, os
    role, fd = sys.argv[1], int(sys.argv[2])
    conn = mpc.Connection(fd)
    if role == 'armlink':
        # wait for I_HELLO at most 2 s (the deadline), answer, then echo until EOF
        t0 = time.monotonic()
        if not conn.poll(2.0):
            print('HANDSHAKE_TIMEOUT after %.2f s' % (time.monotonic() - t0), flush=True); sys.exit(4)
        msg = conn.recv_bytes()
        conn.send_bytes(b'I_HELLO_ACK:' + msg)
        try:
            while True:
                m = conn.recv_bytes()
                conn.send_bytes(m)
        except EOFError:
            print('ARMLINK_EOF', flush=True); sys.exit(0)
    elif role == 'engine':
        conn.send_bytes(b'v1')
        print('ENGINE_GOT', conn.recv_bytes().decode(), flush=True)
        time.sleep(float(sys.argv[3]))
    elif role == 'silent':
        time.sleep(float(sys.argv[3]))
''')


def spawn(role, conn, *extra):
    fd = conn.fileno()
    return subprocess.Popen([sys.executable, '-I', '-c', CHILD, role, str(fd), *extra], pass_fds=(fd,),
                            stdout=subprocess.PIPE, text=True)


def case_talk():
    a, b = mpc.Pipe()
    pa = spawn('armlink', a)
    pb = spawn('engine', b, '0.2')
    a.close(); b.close()                     # the station keeps no copy
    out_b = pb.communicate(timeout=10)[0].strip()
    t0 = time.monotonic()
    out_a = pa.communicate(timeout=10)[0].strip()
    print('1. talk:', out_b, '|', out_a, '| arm link saw EOF %.1f ms after the engine exited' %
          ((time.monotonic() - t0) * 1000), '| exit codes', pb.returncode, pa.returncode)


def case_silent():
    a, b = mpc.Pipe()
    t0 = time.monotonic()
    pa = spawn('armlink', a)
    pb = spawn('silent', b, '5')
    a.close(); b.close()
    out_a = pa.communicate(timeout=10)[0].strip()
    print('2. silent peer: arm link ->', out_a, 'exit', pa.returncode, 'after %.2f s' % (time.monotonic() - t0))
    pb.kill(); pb.wait()


def case_station_keeps_copies():
    a, b = mpc.Pipe()
    pa = spawn('armlink', a)
    pb = spawn('engine', b, '0.1')
    # BUG under test: the station does not close a and b
    pb.communicate(timeout=10)
    try:
        out = pa.communicate(timeout=1.5)[0]
        print('4a. station kept its copies: arm link output', out.strip())
    except subprocess.TimeoutExpired:
        print('4a. station kept its copies: arm link still blocked 1.5 s after the engine exited (no EOF)')
        pa.kill(); pa.wait()
    a.close(); b.close()


def case_kill():
    a, b = mpc.Pipe()
    pa = spawn('armlink', a)
    pb = spawn('engine', b, '30')
    a.close(); b.close()
    time.sleep(0.5)
    t0 = time.monotonic()
    pb.send_signal(signal.SIGKILL)
    out_a = pa.communicate(timeout=10)[0].strip().splitlines()[-1]
    print('4b. engine SIGKILLed: arm link ->', out_a, 'after %.1f ms' % ((time.monotonic() - t0) * 1000))
    pb.wait()


def case_no_address():
    a, b = mpc.Pipe()
    try:
        print('3. no address: getsockname of an end ->', repr(a._handle) if False else
              __import__('socket').socket(fileno=os.dup(a.fileno())).getsockname(), '(anonymous socketpair)')
    finally:
        a.close(); b.close()


def case_full_buffer():
    a, b = mpc.Pipe()
    import threading
    sent = [0]
    frame = b'x' * 200                       # ~ one I_FOLLOWER
    def writer():
        try:
            while True:
                a.send_bytes(frame)
                sent[0] += 1
        except Exception:
            pass
    th = threading.Thread(target=writer, daemon=True)
    th.start()
    time.sleep(1.0)
    n1 = sent[0]
    time.sleep(0.5)
    print('5. a peer that never reads: the raw sender stopped after', n1, 'frames of 200 B (still',
          sent[0], 'after 0.5 s more) = %.2f s of 100 Hz follower samples' % (n1 / 100))
    a.close(); b.close()


case_talk()
case_silent()
case_no_address()
case_station_keeps_copies()
case_kill()
case_full_buffer()
