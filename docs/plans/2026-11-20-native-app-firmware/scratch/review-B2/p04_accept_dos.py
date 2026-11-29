"""multiprocessing.connection.Listener.accept() with an authkey has no timeout: a peer that
connects and never answers the challenge holds accept() forever, so the arm link's one-client
accept never reaches the real engine. POSIX AF_UNIX leg (same accept()/deliver_challenge code as
AF_PIPE on Windows)."""
import os, socket, tempfile, threading, time
from multiprocessing.connection import Listener, Client
d = tempfile.mkdtemp(); addr = os.path.join(d, 'armlink.sock'); key = os.urandom(32)
lst = Listener(addr, family='AF_UNIX', authkey=key)
accepted = []
def acceptor():
    try:
        c = lst.accept(); accepted.append(('ok', time.monotonic()))
    except Exception as e:
        accepted.append((type(e).__name__, time.monotonic()))
t = threading.Thread(target=acceptor, daemon=True); t.start()
rogue = socket.socket(socket.AF_UNIX); rogue.connect(addr)   # connects, never answers
time.sleep(0.2)
t0 = time.monotonic()
def legit():
    try:
        c = Client(addr, family='AF_UNIX', authkey=key); accepted.append(('client_ok', time.monotonic()))
    except Exception as e:
        accepted.append(('client_' + type(e).__name__, time.monotonic()))
threading.Thread(target=legit, daemon=True).start()
time.sleep(5.0)
print('after 5 s: accept results', accepted, 'acceptor alive', t.is_alive())
rogue.close(); time.sleep(0.5)
print('after rogue closed:', [(r, round(ts - t0, 2)) for r, ts in accepted])
