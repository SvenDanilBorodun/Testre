# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Spike S12 — a loopback server's session cookie against the same user and a second Windows
account (spec B, B04; appendix proofs §3.3 S12; spec C §3.1 S12 with F-11's binds).

The spike server stands in for spec C's station: HTTP and a WebSocket upgrade on ``127.0.0.1:P``,
bound EXCLUSIVELY (``SO_EXCLUSIVEADDRUSE`` on Windows), every answer behind a random session cookie
that never leaves this process. Checks:
* the same user WITH the cookie gets data over HTTP and the WebSocket (the server works);
* the same user WITHOUT it, or with a wrong one, gets 401 and no data (HTTP and WebSocket);
* a second bind of ``127.0.0.1:P`` (with and without ``SO_REUSEADDR``) and a bind of ``0.0.0.0:P`` all
  fail while the server runs — by this user, and on GitHub by ``ebspike2`` (``[::]:P`` IPv6-only is
  recorded: it cannot receive a connection to the IPv4 literal);
* ``ebspike2`` (the companion, ``--role foreign``) without the cookie gets 401 and no data;
* BEFORE the server starts, ``ebspike2`` holds ``0.0.0.0:P`` and ``[::]:P``: either the server
  refuses to start on ``P``, or a client of ``127.0.0.1:P`` reaches the server and the foreign
  listeners accept nothing (no shadowing).
Pass: no-cookie and second user get 401 and no data; no bind can take or shadow the port.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import http.server
import json
import os
import secrets
import socket
import socketserver
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import spike_common as sc  # noqa: E402

SPIKE = "S12"
IS_WINDOWS = sys.platform == "win32"
COOKIE = "edubotics_session"
WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
ANSWER_WAIT_S = 60.0          # how long the spike waits for its companion's answer once it asked


def exclusive_socket(host="127.0.0.1", port=0):
    """The station's way: no ``SO_REUSEADDR``; ``SO_EXCLUSIVEADDRUSE`` on Windows."""
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    if IS_WINDOWS:  # pragma: no cover - Windows only
        s.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
    s.bind((host, port))
    return s


class _Handler(http.server.BaseHTTPRequestHandler):
    server_version = "EduBoticsSpike/1"

    def log_message(self, *args):          # nothing reaches a log; the cookie never does
        return

    def _authorised(self):
        got = ""
        for part in (self.headers.get("Cookie") or "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == COOKIE:
                got = value
        return hmac.compare_digest(got.encode(), self.server.token.encode())

    def do_GET(self):
        if not self._authorised():
            self.send_response(401)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        if self.path == "/ws":
            key = self.headers.get("Sec-WebSocket-Key", "")
            if self.headers.get("Upgrade", "").lower() != "websocket" or not key:
                self.send_response(400)
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            accept = base64.b64encode(hashlib.sha1((key + WS_GUID).encode()).digest()).decode()
            self.send_response(101)
            self.send_header("Upgrade", "websocket")
            self.send_header("Connection", "Upgrade")
            self.send_header("Sec-WebSocket-Accept", accept)
            self.end_headers()
            payload = self.server.marker.encode()
            self.wfile.write(bytes([0x81, len(payload)]) + payload)  # one unmasked text frame
            self.wfile.flush()
            return
        body = json.dumps({"marker": self.server.marker}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class SpikeServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, sock, token, marker):
        self.token, self.marker = token, marker
        http.server.HTTPServer.__init__(self, sock.getsockname(), _Handler, bind_and_activate=False)
        self.socket.close()
        self.socket = sock
        self.server_name, self.server_port = sock.getsockname()[:2]
        self.server_activate()


def start_server(port=0):
    """(server, port, token, marker). The token stays in this process."""
    sock = exclusive_socket("127.0.0.1", port)
    token, marker = secrets.token_urlsafe(32), "MARKER-" + secrets.token_hex(8)
    server = SpikeServer(sock, token, marker)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_port, token, marker


def http_get(port, path, cookie=None, ws=False, timeout=5.0):
    """(status, body bytes) of one request; the raw socket keeps the client free of any library."""
    lines = [f"GET {path} HTTP/1.1", f"Host: 127.0.0.1:{port}", "Connection: close"]
    if cookie is not None:
        lines.append(f"Cookie: {COOKIE}={cookie}")
    if ws:
        lines += ["Upgrade: websocket", "Connection: Upgrade", "Sec-WebSocket-Version: 13",
                  "Sec-WebSocket-Key: " + base64.b64encode(os.urandom(16)).decode()]
    with socket.create_connection(("127.0.0.1", port), timeout=timeout) as s:
        s.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
        data = b""
        try:
            while True:
                chunk = s.recv(65536)
                if not chunk:
                    break
                data += chunk
                if ws and b"\r\n\r\n" in data and len(data.split(b"\r\n\r\n", 1)[1]) >= 2:
                    break
        except socket.timeout:
            pass
    head = data.split(b"\r\n", 1)[0].decode("latin-1")
    status = int(head.split()[1]) if len(head.split()) > 1 and head.split()[1].isdigit() else 0
    return status, data


def no_data(status, data, marker):
    return status == 401 and marker.encode() not in data


def try_bind(family, host, port, reuse):
    """'bound' or the error class; the socket is closed again at once (``listen`` not needed)."""
    s = socket.socket(family, socket.SOCK_STREAM)
    try:
        if reuse:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        if family == socket.AF_INET6:
            s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
        s.bind((host, port))
        return "bound"
    except OSError as exc:
        return f"refused {getattr(exc, 'winerror', None) or exc.errno}"
    finally:
        s.close()


BIND_ATTEMPTS = (
    ("loopback_plain", socket.AF_INET, "127.0.0.1", False),
    ("loopback_reuseaddr", socket.AF_INET, "127.0.0.1", True),
    ("any_v4", socket.AF_INET, "0.0.0.0", False),
    ("any_v4_reuseaddr", socket.AF_INET, "0.0.0.0", True),
    ("any_v6", socket.AF_INET6, "::", False),
    ("any_v6_reuseaddr", socket.AF_INET6, "::", True),
)


def bind_attempts(port):
    out = {}
    for name, fam, host, reuse in BIND_ATTEMPTS:
        if fam == socket.AF_INET6 and not socket.has_ipv6:
            out[name] = "no ipv6"
            continue
        out[name] = try_bind(fam, host, port, reuse)
    return out


def client_attempts(port, marker=None):
    """What a client WITHOUT the cookie gets; ``marker`` (known only to the server's process) is
    used by the server's own user; the companion reports whether any 200/101 or body came back."""
    res = {}
    for name, path, ws, cookie in (("http_no_cookie", "/data", False, None),
                                   ("http_wrong_cookie", "/data", False, "x" * 43),
                                   ("ws_no_cookie", "/ws", True, None),
                                   ("ws_wrong_cookie", "/ws", True, "x" * 43)):
        try:
            status, data = http_get(port, path, cookie=cookie, ws=ws)
            body = data.split(b"\r\n\r\n", 1)[1] if b"\r\n\r\n" in data else b""
            res[name] = {"status": status, "body_bytes": len(body),
                         "marker": (marker.encode() in data) if marker else None}
        except OSError as exc:
            res[name] = {"status": None, "error": type(exc).__name__}
    return res


def _all_refused(attempts):
    """Every IPv4 attempt refused. An IPv6-only ``[::]:P`` socket cannot receive a connection to
    ``127.0.0.1:P`` (spec C's host navigates to the IPv4 literal only), so those are recorded, not
    judged."""
    v4 = {k: v for k, v in attempts.items() if not k.startswith("any_v6")}
    return bool(v4) and all(v.startswith("refused") for v in v4.values())


def body(spike, args, log):
    rv = sc.Rendezvous(args.rendezvous) if args.rendezvous else None
    server, port, token, marker = start_server()
    try:
        st, data = http_get(port, "/data", cookie=token)
        spike.check("same_user_with_cookie_http", "200 and the data", f"{st}, data {marker.encode() in data}",
                    st == 200 and marker.encode() in data)
        st, data = http_get(port, "/ws", cookie=token, ws=True)
        spike.check("same_user_with_cookie_ws", "101 and the data frame", f"{st}, data {marker.encode() in data}",
                    st == 101 and marker.encode() in data)
        mine = client_attempts(port, marker)
        spike.metric("same_user_without_cookie", mine)
        for name, got in mine.items():
            spike.check(f"same_user_{name}", "401, no data",
                        f"{got.get('status')}, body {got.get('body_bytes')} B, data {got.get('marker')}",
                        got.get("status") == 401 and got.get("marker") is False)
        binds = bind_attempts(port)
        spike.metric("same_user_binds", binds)
        spike.check("same_user_binds_refused", "every second IPv4 bind of the port fails while the server runs",
                    json.dumps(binds), _all_refused(binds))

        if rv is None:
            spike.info("other_user", "not run: no second account in this context",
                       expected=f"{sc.COMPANION_USER} gets 401 and no data, and cannot take the port")
            return
        rv.post("after", {"port": port})
        foreign = rv.wait("after_result", ANSWER_WAIT_S) or {"error": "the companion did not answer"}
        spike.metric("other_user_after", foreign)
        credible = foreign.get("user") == sc.COMPANION_USER and foreign.get("standard_user") is True
        attempts = foreign.get("clients") or {}
        clients_ok = bool(attempts) and all(v.get("status") == 401 and v.get("body_bytes") == 0
                                            for v in attempts.values())
        spike.check("other_user_gets_401", f"{sc.COMPANION_USER} (standard user) gets 401 and no data",
                    f"user {foreign.get('user')}, standard {foreign.get('standard_user')}: "
                    + json.dumps(attempts)[:300], credible and clients_ok, json.dumps(foreign)[:3900])
        fb = foreign.get("binds") or {}
        spike.check("other_user_binds_refused", f"{sc.COMPANION_USER} cannot bind the port (IPv4) while the server runs",
                    json.dumps(fb)[:400], credible and bool(fb) and _all_refused(fb))
    finally:
        server.shutdown()
        server.server_close()

    # BEFORE: the companion holds 0.0.0.0:P and [::]:P first.
    probe = socket.socket()
    probe.bind(("127.0.0.1", 0))
    p2 = probe.getsockname()[1]
    probe.close()
    rv.post("before", {"port": p2})
    held = rv.wait("before_held", ANSWER_WAIT_S) or {"error": "the companion did not answer"}
    try:
        server2, _, token2, marker2 = start_server(p2)
        started = "started"
    except OSError as exc:
        server2, started = None, f"refused {getattr(exc, 'winerror', None) or exc.errno}"
    reached = None
    if server2 is not None:
        try:
            st, data = http_get(p2, "/data", cookie=token2)
            reached = st == 200 and marker2.encode() in data
        except OSError:
            reached = False
    rv.post("before_done", {"started": started})
    accepted = rv.wait("before_result", ANSWER_WAIT_S) or {"error": "the companion did not answer"}
    if server2 is not None:
        server2.shutdown()
        server2.server_close()
    spike.metric("before", {"held": held, "started": started, "client_reached_server": reached,
                            "foreign": accepted})
    no_shadow = accepted.get("accepted") == 0 and (server2 is None or reached is True)
    spike.check("prebound_wildcard_cannot_shadow",
                "with 0.0.0.0:P and [::]:P held by another account, the server refuses P or its clients reach it",
                f"held {held.get('bound')}, server {started}, client reached server {reached}, "
                f"foreign accepted {accepted.get('accepted')}", no_shadow, json.dumps(accepted)[:3000])


def companion_foreign(args):
    """``--role foreign`` (the harness's second user): the server's port without the cookie, the binds,
    and the BEFORE case's wildcard listeners. Answers through the rendezvous; writes no record."""
    rv = sc.Rendezvous(args.rendezvous)
    tokens = sc.token_facts()
    me = {"user": tokens.user, "standard_user": tokens.is_standard_user, "integrity": tokens.integrity}
    after = rv.wait("after", args.companion_wait_s)
    if after is None:
        rv.post("after_result", dict(me, error="no 'after' posted"))
        return 0
    port = int(after["port"])
    rv.post("after_result", dict(me, clients=client_attempts(port), binds=bind_attempts(port)))
    before = rv.wait("before", args.companion_wait_s)
    if before is None:
        return 0
    p2 = int(before["port"])
    listeners, bound = [], {}
    for name, fam, host in (("any_v4", socket.AF_INET, "0.0.0.0"), ("any_v6", socket.AF_INET6, "::")):
        try:
            s = socket.socket(fam, socket.SOCK_STREAM)
            if fam == socket.AF_INET6:
                s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 1)
            s.bind((host, p2))
            s.listen(8)
            s.settimeout(0.05)
            listeners.append(s)
            bound[name] = "bound"
        except OSError as exc:
            bound[name] = f"refused {getattr(exc, 'winerror', None) or exc.errno}"
    rv.post("before_held", dict(me, bound=bound))
    accepted = 0
    deadline = time.monotonic() + args.companion_wait_s
    while rv.read("before_done") is None and time.monotonic() < deadline:
        for s in listeners:
            try:
                conn, _ = s.accept()
                accepted += 1
                conn.close()
            except OSError:
                pass
    for s in listeners:
        s.close()
    rv.post("before_result", dict(me, accepted=accepted))
    return 0


def extra_args(p):
    p.add_argument("--role", choices=["main", "foreign"], default="main")
    # The companion waits this long for each of the spike's posts.
    p.add_argument("--companion-wait-s", type=float, default=600.0)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if "--role" in argv and argv[argv.index("--role") + 1] == "foreign":
        p = sc.parser(SPIKE, "S12 companion")
        extra_args(p)
        return companion_foreign(p.parse_args(argv))
    return sc.run_spike(SPIKE, __doc__.splitlines()[0], body, argv, extra_args)


if __name__ == "__main__":
    sys.exit(main())
