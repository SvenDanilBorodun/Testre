# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the broker side of S1 and S5 shares (spec B, B05): the engine stand-in, the loopback port a
student process must not reach, the run pipes, starting a probe inside the container and reading its
lines. The pure parts (``probe_lines``, ``spec_argument``, ``judged_check``) are held by the tests.
"""

from __future__ import annotations

import base64
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time

import eb_spike_sandbox

HERE = os.path.dirname(os.path.abspath(__file__))
matrix = eb_spike_sandbox.load("matrix")
pipes = eb_spike_sandbox.load("pipes")


def spec_argument(spec):
    """The probe's one argument: base64 of compact JSON (no quoting trouble on a command line)."""
    return base64.b64encode(json.dumps(spec, separators=(",", ":")).encode("utf-8")).decode("ascii")


def probe_lines(text):
    """{probe name: its fields} from a probe's stdout (one JSON object per line; anything else, a
    traceback for instance, is skipped). The last line of a name wins."""
    out = {}
    for line in (text or "").splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("probe"), str):
            out[obj["probe"]] = obj
    return out


def judged_check(spike, name, kind, outcome, observed):
    """One check of a table: expected text and ``ok`` from ``matrix``."""
    return spike.check(name, matrix.expected_text(kind), observed, matrix.judge(kind, outcome))


def describe_run(res):
    """Why a contained process gave no line: it never started (the Win32 error), it was stopped at its
    bound, or it ended with this exit code (an NTSTATUS such as 0xC0000142, a DLL that could not
    initialise, is shown in hex) and this output."""
    if res.error is not None:
        return f"not started: {res.error}"
    if res.timed_out:
        return f"stopped at its bound; {res.tail(2)}"
    rc = res.rc if res.rc is None else f"0x{res.rc & 0xFFFFFFFF:08X}"
    return f"exited {rc}; {res.tail(2) or 'no output'}"


def rc_value(rc):
    """An exit code as a record writes it: an NTSTATUS (0xC0000000 and above, also when read signed) in
    hex, as ``describe_run`` writes it — sandbox run 48890633999's records said "rc 3221225794" for
    0xC0000142 — every other code in decimal."""
    if rc is None:
        return "None"
    code = int(rc) & 0xFFFFFFFF
    return f"0x{code:08X}" if code >= 0xC0000000 else str(rc)


def rc_text(res):
    """``rc <code>`` of a contained process that ran, else why it did not (``describe_run``): a record never
    says "rc None" (sandbox run 48867783949 lost the Win32 error of S2's javac and S-J's compile that way)."""
    return describe_run(res) if res.rc is None else f"rc {rc_value(res.rc)}"


def control_result(res, marker):
    """(started, text) of a user32 control start (``winsta.user32_gate``): started when it exited 0 and
    wrote ``marker`` (on stdout or stderr: ``java -version`` writes stderr); else ``describe_run``."""
    if res.rc == 0 and marker in (res.out or "") + (res.err or ""):
        return True, f"started: exit 0, '{marker}' written"
    return False, describe_run(res)


def short(obj, limit=380):
    text = obj if isinstance(obj, str) else json.dumps(obj, sort_keys=True, ensure_ascii=False)
    return text if len(text) <= limit else text[: limit - 3] + "..."


class EngineStandIn:
    """A plain process of the same user, outside any container and job: the engine a student process
    must not open."""

    def __init__(self):
        self.proc = subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(900)"],
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.pid = self.proc.pid

    def alive(self):
        """Still running: its pid is still its own (a probe's answers about the pid are about it)."""
        return self.proc.poll() is None

    def close(self):
        self.proc.kill()
        self.proc.wait(10)


class LoopbackListener:
    """``127.0.0.1:<port>``: the engine's port. Counts the connections it accepted."""

    def __init__(self):
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(8)
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self.accepted = 0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self):
        while not self._stop.is_set():
            try:
                conn, _ = self.sock.accept()
            except OSError:
                continue
            self.accepted += 1
            conn.close()

    def close(self):
        self._stop.set()
        self._thread.join(2.0)
        self.sock.close()


def internet_control(host="github.com", port=443, timeout_s=5.0):
    """The broker's own attempt (the control of ``connect_internet``): {"host", "ip", "port"} when it
    reached the host, else None and why."""
    try:
        ip = socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)[0][4][0]
        with socket.create_connection((ip, port), timeout=timeout_s):
            pass
        return {"host": host, "ip": ip, "port": port}, "reached"
    except OSError as exc:
        return None, f"{type(exc).__name__}: {exc}"[:200]


class RunPipes:
    """The run pipe on each route the container might open, each served once in a thread of its own."""

    def __init__(self, routes, timeout_s):  # pragma: no cover - Windows only
        self.servers, self.results, self.threads, self.sddl = {}, {}, [], {}
        for route, (create_path, open_path, sddl) in routes.items():
            try:
                server = pipes.create_server(create_path, sddl)
            except OSError as exc:
                self.results[route] = {"created": False, "error": f"{type(exc).__name__}: {exc}"[:200]}
                continue
            self.servers[route] = (server, open_path)
            self.sddl[route] = pipes.read_back_sddl(server.handle)
            t = threading.Thread(target=self._serve, args=(route, server, timeout_s), daemon=True)
            t.start()
            self.threads.append(t)

    def _serve(self, route, server, timeout_s):  # pragma: no cover - Windows only
        self.results[route] = dict(pipes.serve_once(server, timeout_s), created=True)

    def open_paths(self):
        return {route: open_path for route, (_server, open_path) in self.servers.items()}

    def close(self):  # pragma: no cover - Windows only
        for server, _ in self.servers.values():
            server.close()
        for t in self.threads:
            t.join(2.0)


def copy_probe(name, run_dir):
    """The probe script copied into the run directory (the container reads nothing else of ours)."""
    target = os.path.join(run_dir, name)
    shutil.copyfile(os.path.join(HERE, name), target)
    return target


def wait_until(pred, timeout_s, poll_s=0.05):
    deadline = time.monotonic() + timeout_s
    while not pred():
        if time.monotonic() >= deadline:
            return False
        time.sleep(poll_s)
    return True
