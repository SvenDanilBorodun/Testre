# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A page of another program on port 80 is never taken for EduBotics' own.

XAMPP, common in schools, serves port 80 too. When it holds the port on the Windows side, Docker
inside the distro reports nothing, and any 200 used to count as „bereit": the program opened the
foreign page and called the environment active. The probes run here for real against small servers
on this machine; the methods of ``gui_app`` (which imports tkinter) run from their own source.
"""

import gzip
import http.server
import os
import pathlib
import socket
import textwrap
import threading
import types
import unittest
from unittest import mock

from gui.app import docker_manager, health_checker

_ROOT = pathlib.Path(__file__).resolve().parents[2]
_GUI_APP = _ROOT / "robotis_ai_setup" / "gui" / "app" / "gui_app.py"
OWN_PAGE = (_ROOT / "physical_ai_tools" / "physical_ai_manager" / "index.html").read_bytes()
XAMPP = b"<!DOCTYPE html><html><head><title>Welcome to XAMPP</title></head><body><h1>XAMPP</h1></body></html>"


class _Server:
    """Answers ``/`` with ``(status, headers, body)``, each successive request with the next one
    (the last repeats); any other path is XAMPP's dashboard. ``paths`` records what was asked."""

    def __init__(self, testcase, *answers):
        self.paths, queue = [], list(answers)
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                outer.paths.append(self.path)
                status, headers, body = (200, {}, XAMPP)
                if self.path == "/":
                    status, headers, body = queue.pop(0) if len(queue) > 1 else queue[0]
                self.send_response(status)
                for name, value in headers.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args):
                pass

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        testcase.addCleanup(server.server_close)
        testcase.addCleanup(server.shutdown)
        self.port = server.server_address[1]


def _raw_server(testcase, reply):
    """A listener that sends ``reply`` as it stands and closes the connection."""
    listener = socket.create_server(("127.0.0.1", 0))
    testcase.addCleanup(listener.close)

    def serve():
        while True:
            try:
                conn, _ = listener.accept()
            except OSError:
                return
            with conn:
                conn.recv(4096)
                conn.sendall(reply)
    threading.Thread(target=serve, daemon=True).start()
    return listener.getsockname()[1]


FOREIGN = {
    "another page": (200, {}, XAMPP),
    "XAMPP's redirect to its dashboard": (302, {"Location": "/dashboard/"}, b""),
    "a page with our title alone": (200, {}, b"<html><title>EduBotics</title><body>Notizen</body></html>"),
    "another React app": (200, {}, b'<html><title>Moodle</title><body><div id="root"></div></body></html>'),
    "a refusal": (403, {}, OWN_PAGE),
    "a server error": (500, {}, b""),
    "a compressed body": (200, {"Content-Encoding": "gzip"}, gzip.compress(OWN_PAGE)),
    "an undecodable body": (200, {}, OWN_PAGE.decode("utf-8").encode("utf-16")),
    "our marks beyond the part that is read": (200, {}, b" " * 70_000 + OWN_PAGE),
}


class WhosePageAnswers(unittest.TestCase):
    def _assert_page(self, port, own, foreign):
        self.assertIs(health_checker.check_web_ui(port=port), own)
        self.assertIs(health_checker.foreign_web_ui(port=port), foreign)

    def test_the_edubotics_page_is_recognised(self):
        self._assert_page(_Server(self, (200, {}, OWN_PAGE)).port, own=True, foreign=False)

    def test_every_other_answer_is_a_foreign_page(self):
        for name, answer in FOREIGN.items():
            with self.subTest(name):
                server = _Server(self, answer)
                self._assert_page(server.port, own=False, foreign=True)
                self.assertEqual(set(server.paths), {"/"}, "a redirect is not followed")

    def test_a_program_that_speaks_no_http_is_foreign(self):
        self._assert_page(_raw_server(self, b"220 mail.example ESMTP\r\n"), own=False, foreign=True)

    def test_nobody_answering_is_not_a_foreign_page(self):
        """The container still starts: nothing listens yet, or Docker's port forwarder accepts and hangs up."""
        with socket.create_server(("127.0.0.1", 0)) as closed:
            port = closed.getsockname()[1]
        self._assert_page(port, own=False, foreign=False)
        self._assert_page(_raw_server(self, b""), own=False, foreign=False)

    def test_a_school_proxy_is_never_asked_for_this_pc(self):
        """urllib sends even localhost through the system's proxy unless an exception names it (Windows'
        setting, or this variable); the proxy's own error page then stands for ours. A browser never does that."""
        own, proxy = _Server(self, (200, {}, OWN_PAGE)), _Server(self, (200, {}, XAMPP))
        env = {k: v for k, v in os.environ.items() if k.lower() not in ("no_proxy", "http_proxy")}
        env["http_proxy"] = f"http://127.0.0.1:{proxy.port}"
        with mock.patch.dict(os.environ, env, clear=True):
            self._assert_page(own.port, own=True, foreign=False)
            health_checker.check_rosbridge(port=own.port)
            health_checker.check_video_server(port=own.port)
        self.assertEqual(proxy.paths, [])

    def test_a_foreign_answer_while_the_container_starts_is_not_the_last_word(self):
        server = _Server(self, (200, {}, XAMPP), (502, {}, b""), (200, {}, OWN_PAGE))
        with mock.patch.object(health_checker, "check_web_ui",
                               lambda _check=health_checker.check_web_ui: _check(port=server.port)):
            self.assertTrue(health_checker.wait_for_web_ui(timeout=20, interval=0))
        self.assertEqual(len(server.paths), 3)


def _method(name, ns):
    source = _GUI_APP.read_text(encoding="utf-8")
    start = source.index(f"    def {name}(self")
    end = source.index("\n    def ", start + 1)
    exec(compile(textwrap.dedent(source[start:end]), str(_GUI_APP), "exec"), ns)  # noqa: S102
    return ns[name]


class _SyncThread:
    def __init__(self, target=None, daemon=None):
        self.start = target


class TheProgramOpensOnlyItsOwnPage(unittest.TestCase):
    def setUp(self):
        self.log, self.status, self.opened, self.shown, self.buttons = [], [], [], [], {}
        self.bridge = []

    def _owner(self, ready, foreign, cloud_only):
        def button(name):
            return types.SimpleNamespace(config=lambda state=None, **_k: self.buttons.__setitem__(name, state))
        flag = types.SimpleNamespace(get=lambda: cloud_only)
        self.ns = {
            "ROBOT_PROFILES": {"omx_full": {}}, "PROFILE_TOWER": "tower_v1", "PROFILE_LEGACY": "legacy",
            "ENV_FILE": "/fake/.env", "PORT_WEB_UI": 80, "threading": types.SimpleNamespace(Thread=_SyncThread),
            "config_generator": types.SimpleNamespace(
                generate_env_file=lambda *a, **k: "", generate_cloud_only_env=lambda *a, **k: ""),
            "wsl_bridge": types.SimpleNamespace(list_serial_devices=lambda: ["/dev/l", "/dev/f"]),
            "docker_manager": types.SimpleNamespace(
                start_containers=lambda **k: True, start_cloud_only=lambda **k: True,
                port_taken_de=docker_manager.port_taken_de),
            "health_checker": types.SimpleNamespace(
                wait_for_web_ui=lambda callback=None: ready, foreign_web_ui=lambda: foreign,
                full_health_check=lambda: {"web_ui": ready}),
            "tk": types.SimpleNamespace(NORMAL="normal", DISABLED="disabled"),
            "messagebox": types.SimpleNamespace(showwarning=lambda title, text: self.shown.append(text)),
            "_redact_secret_env_line": lambda line: line,
        }
        return types.SimpleNamespace(
            cloud_only=flag, phone_camera_enabled=types.SimpleNamespace(get=lambda: False),
            tower_camera_enabled=types.SimpleNamespace(get=lambda: False), gpu_available=False,
            hardware=types.SimpleNamespace(leader=types.SimpleNamespace(serial_path="/dev/l"),
                                           follower=types.SimpleNamespace(serial_path="/dev/f")),
            root=types.SimpleNamespace(after=lambda _d, fn=None, *a: fn(*a) if fn else None),
            progress=types.SimpleNamespace(start=lambda *a: None, stop=lambda *a: None),
            btn_start=button("start"), btn_stop=button("stop"), btn_open_browser=button("open"),
            _stop_camera_previews=lambda: None, _selected_robot_profile=lambda: "omx_full",
            _hardware_ready=lambda *a: True, _update_robot_type_combo_state=lambda: None,
            _update_start_button=lambda: None, _set_status=self.status.append, _log=self.log.append,
            _start_camera_bridge=lambda phone_enabled=False: self.bridge.append("camera"),
            _start_rs_control_server=lambda *a: self.bridge.append("control"),
            _stop_rs_control_server=lambda: None, _open_webview=lambda: self.opened.append("window"))

    def _start(self, ready, foreign, cloud_only=False):
        owner = self._owner(ready, foreign, cloud_only)
        _method("_start_environment", self.ns)(owner)
        return owner

    def _assert_told(self, text, button):
        self.assertIn("Port 80 ist schon belegt", text)
        self.assertIn("Beende dieses Programm", text)
        self.assertIn(f"„{button}“", text)

    def test_a_start_that_finds_a_foreign_page_says_so_and_is_not_active(self):
        for cloud_only in (False, True):
            with self.subTest(cloud_only=cloud_only):
                self.setUp()
                owner = self._start(ready=False, foreign=True, cloud_only=cloud_only)
                self.assertEqual((self.opened, self.bridge), ([], []))
                self.assertIs(owner.running, False)
                self.assertNotIn("open", self.buttons)
                self.assertEqual(self.status[-1], "Start fehlgeschlagen")
                self._assert_told("\n".join(line for line in self.log if line.startswith("[FEHLER]")),
                                  "Umgebung starten")

    def test_a_page_that_is_only_late_is_opened_as_before(self):
        for ready in (True, False):
            with self.subTest(ready=ready):
                self.setUp()
                owner = self._start(ready=ready, foreign=False)
                self.assertEqual((self.opened, self.bridge), (["window"], ["camera", "control"]))
                self.assertIs(owner.running, True)
                self.assertEqual(self.status[-1], "Aktiv — Umgebung läuft")

    def test_the_button_opens_no_foreign_page_either(self):
        """A web server started after EduBotics takes „localhost" over while the environment runs."""
        source = _GUI_APP.read_text(encoding="utf-8")
        button = source[source.index('text="Web-Oberfläche öffnen"'):][:200]
        self.assertIn("command=self._open_webview_by_hand,", button)
        for foreign in (True, False):
            with self.subTest(foreign=foreign):
                self.setUp()
                owner = self._owner(ready=True, foreign=foreign, cloud_only=False)
                _method("_open_webview_by_hand", self.ns)(owner)
                self.assertEqual(self.opened, [] if foreign else ["window"])
                self.assertEqual(len(self.shown), 1 if foreign else 0)
                if foreign:
                    self._assert_told(self.shown[0], "Web-Oberfläche öffnen")
                    self.assertIn(self.shown[0], self.log[-1])


if __name__ == "__main__":
    unittest.main()
