# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""No test asks anybody outside this computer (``tools/own_computer.py``), planted: whoever is asked for is named, and the test is red
though it has caught the refusal. The names and addresses here are nobody's (RFC 2606, RFC 5737)."""

from __future__ import annotations

import ast
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

TESTS = Path(__file__).resolve().parent
SERVER_TESTS = TESTS.parents[1] / "physical_ai_tools" / "physical_ai_server" / "test"
PACKAGING = TESTS.parent / "packaging"

pytestmark = pytest.mark.depsfree
CONFTEST = f"""
import sys
sys.path.insert(0, {str(TESTS / "tools")!r})
import own_computer
def pytest_configure(config):
    config.pluginmanager.register(own_computer)
"""
PLANTED = """
import asyncio, contextlib, http.server, socket, subprocess, sys, threading, urllib.request
import own_computer
import pytest

ASKS = "import contextlib, urllib.request\\nwith contextlib.suppress(OSError):\\n    urllib.request.urlopen({!r}, timeout=20)"

def test_red_a_name():
    with contextlib.suppress(OSError):
        socket.create_connection(("cloud.example.com", 443), timeout=1)

def test_red_an_address():
    with contextlib.suppress(OSError), socket.socket() as line:
        line.connect(("192.0.2.1", 80))

def test_red_a_word_without_a_connection():
    with contextlib.suppress(OSError), socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as line:
        line.sendto(b"x", ("192.0.2.2", 9))

def test_red_in_a_loop():
    async def asks():
        await asyncio.open_connection("loop.example.com", 443)
    with contextlib.suppress(OSError):
        asyncio.run(asks())

def test_red_a_thread():
    def asks():
        with contextlib.suppress(OSError):
            socket.gethostbyname("thread.example.com")
    thread = threading.Thread(target=asks)
    thread.start()
    thread.join()

def test_red_a_child():
    assert subprocess.run([sys.executable, "-I", "-c", ASKS.format("https://child.example.com/x")], timeout=60).returncode == 0

def test_red_a_child_without_tls():
    assert subprocess.run([sys.executable, "-I", "-c", ASKS.format("http://plain.example.com/x")], timeout=60).returncode == 0

@pytest.fixture
def leaves_with_a_question():
    yield
    with contextlib.suppress(OSError):
        socket.getaddrinfo("fixture.example.com", 443)

def test_red_its_fixture(leaves_with_a_question):
    pass

def test_green_on_purpose():
    with own_computer.on_purpose():
        socket.getaddrinfo("192.0.2.1", 80)
    assert own_computer.way_out()["HTTPS_PROXY"] == "http://127.0.0.1:1", "whoever has one gets it back"

def test_green_this_computer():
    class Says(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(204)
            self.end_headers()
    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), Says) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        there = f"http://127.0.0.1:{server.server_port}/"
        assert urllib.request.urlopen(there, timeout=20).status == 204
        child = f"import urllib.request; assert urllib.request.urlopen({there!r}, timeout=20).status == 204"
        assert subprocess.run([sys.executable, "-I", "-c", child], timeout=60).returncode == 0
        server.shutdown()
    socket.getaddrinfo("localhost", 80)
    socket.getaddrinfo(None, 80)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as line, contextlib.suppress(OSError):       # a PC without a network
        line.connect(("192.0.2.1", 9))
        own = line.getsockname()[0]
        with socket.create_server((own, 0)) as server:
            socket.create_connection(server.getsockname(), timeout=20).close()
    first, second = socket.socketpair()
    first.close(), second.close()
"""
ASKED = {
    "a_name": "cloud.example.com:443 (socket.getaddrinfo", "an_address": "192.0.2.1:80 (socket.connect",
    "a_word_without_a_connection": "192.0.2.2:9 (socket.sendto", "in_a_loop": "loop.example.com:443 (socket.getaddrinfo",
    "a_thread": "thread.example.com:None (socket.gethostbyname", "a_child": "CONNECT child.example.com:443 HTTP/1.",
    "a_child_without_tls": "GET http://plain.example.com/x HTTP/1.", "its_fixture": "fixture.example.com:443 (socket.getaddrinfo"}
# Who leads out by intent, and why.
ON_PURPOSE = {
    "test_sandbox_self_test.py::test_the_far_address_lets_the_account_itself_wait": "an address nobody has: how long a silence is",
    "test_sandbox_escape_matrix.py::_public_host": "what the wall around a student's program is held against",
    "test_sandbox_escape_matrix.py::matrix": "and what a program without the wall reaches there",
    "student_build.py::packages_for": "npm ci, where nobody has installed the packages",
    "sandbox_rig.py::_stage": "the Java of the students' sandbox, which jdk.pin names (Windows)",
    "test_host_on_windows.py::_package": "Microsoft's part of the app's window, which webview2.pin names (Windows)",
    "test_lerobot051_trains_native_dataset.py::test_the_051_trainer_trains_what_the_native_recorder_wrote": "the weights a training begins with"}

# Who names a program that downloads and gets no download out of it, and why.
FETCHES_NOTHING = {
    "test_sandbox_stage.py::test_a_stage_is_built_from_nothing": "refused before it, for the folder is not empty",
    "test_packaging_shape.py::test_the_committed_pin_and_allowlist_agree": "--allowlist and --check read what is committed",
    "test_fetch_firmware.py::test_without_a_number_nothing_is_fetched": "that is what it holds",
    "lesson_rig.py::main": "a word in its help"}


def test_whoever_is_asked_for_is_named_and_the_test_is_red(tmp_path):
    (tmp_path / "conftest.py").write_text(CONFTEST, "utf-8")
    (tmp_path / "test_planted.py").write_text(PLANTED, "utf-8")
    result = subprocess.run([sys.executable, "-m", "pytest", "-q", "-rA", "-p", "no:cacheprovider", "--rootdir", str(tmp_path), str(tmp_path)],
                            cwd=tmp_path, env={**os.environ, "https_proxy": "http://127.0.0.1:1", "HTTPS_PROXY": "http://127.0.0.1:1"}, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
    said = result.stdout
    red = {name: block for name, block in re.findall(r"_ ERROR at teardown of test_red_(\w+) _+\n(.*?)(?=\n_{5,}|\n={5,})", said, re.S)}
    assert {name for name, asked in ASKED.items() if asked in red.get(name, "")} == set(ASKED), said
    assert set(red) == set(ASKED), said
    assert re.search(rf"\b{len(ASKED) + 2} passed, {len(ASKED)} errors", said.splitlines()[-1]), "the tests themselves saw nothing"


def test_who_leads_out_on_purpose_is_on_the_list():
    found = set()
    for path in [*TESTS.rglob("*.py"), *SERVER_TESTS.rglob("*.py")]:
        text = path.read_text("utf-8")
        if not re.search(r"on_purpose\(\)|way_out\(\)", text) or path.name in ("own_computer.py", Path(__file__).name):
            continue
        for function in ast.walk(ast.parse(text)):
            if isinstance(function, ast.FunctionDef) and any(
                    isinstance(node, ast.Call) and ast.unparse(node.func).endswith(("on_purpose", "way_out")) for node in ast.walk(function)):
                found.add(f"{path.name}::{function.name}")
    assert found == set(ON_PURPOSE)


def _downloads() -> dict:
    """By program of ``native/packaging``: its functions that fetch something, and its ``main``."""
    found = {}
    for path in PACKAGING.glob("*.py"):
        fetch = {function.name for function in ast.walk(ast.parse(path.read_text("utf-8"))) if isinstance(function, ast.FunctionDef) and any(
            isinstance(node, ast.Call) and ast.unparse(node.func).endswith("urlopen") for node in ast.walk(function))}
        if fetch:
            found[path.stem] = fetch | {"main"}
    return found


def _fetches(function: ast.FunctionDef, downloads: dict) -> bool:
    """It calls one of those and gives it nothing it could take instead, or starts a child in whose words one of the programs stands."""
    calls = [node for node in ast.walk(function) if isinstance(node, ast.Call)]
    for call in calls:
        program, _, name = ast.unparse(call.func).rpartition(".")
        if name in downloads.get(program, ()) and (not call.args or name == "main" and not re.search("--(package|jdk|stage)", ast.unparse(call))):
            return True
    words = " ".join(node.value for statement in function.body[bool(ast.get_docstring(function)):] for node in ast.walk(statement)
                     if isinstance(node, ast.Constant) and isinstance(node.value, str))
    return any(ast.unparse(call.func).startswith("subprocess.") for call in calls) and any(re.search(rf"\b{program}\b", words) for program in downloads)


def test_a_program_that_downloads_has_a_way_out():
    """Two were found without one that only Windows starts: the Java of the sandbox, and the part every window test hangs on (2026-12-28).
    Not seen: a program whose name is handed in from elsewhere, and one of PowerShell's, which asks Windows for its proxy and not us."""
    downloads = _downloads()
    assert set(downloads) == {"fetch_firmware", "stage_host", "stage_sandbox"}, "whoever fetches from here on is one of them"
    planted = ast.parse("def a():\n    stage_host.package()\ndef b():\n    subprocess.run([python, '-c', 'import stage_sandbox'])\n"
                        "def c():\n    stage_host.package(there)\ndef d():\n    'stage_sandbox'\n    subprocess.run([python])\n")
    assert [_fetches(function, downloads) for function in planted.body] == [True, True, False, False]
    without = [f"{path.name}::{function.name}" for path in [*TESTS.rglob("*.py"), *SERVER_TESTS.rglob("*.py")] if path.name != Path(__file__).name
               for function in ast.walk(ast.parse(path.read_text("utf-8")))
               if isinstance(function, ast.FunctionDef) and _fetches(function, downloads) and "way_out()" not in ast.unparse(function)]
    assert sorted(without) == sorted(FETCHES_NOTHING), "each has env=own_computer.way_out(), or a reason here"
