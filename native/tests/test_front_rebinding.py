# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""DNS rebinding against the station front (spec C, C4-07 acceptance 1; Appendix 4 B2).

A page whose host name re-resolves to 127.0.0.1 after it loaded is same-origin with ``http://<its name>:<P>/`` and
could read whatever the station answers it. ``Host`` is the one thing such a page cannot choose. The cases are those
of ``robotis_ai_setup/tests/test_student_nginx_rebinding.py`` (the Windows product's nginx, 444), read from that file,
on the real front; the station serves exactly ``127.0.0.1:<P>``, so nginx's other own names are foreign here too:
``localhost`` may resolve to ``[::1]``, where another account of the PC may listen (measured, spike S12).
"""

from __future__ import annotations

import ast

from multidict import CIMultiDict
import pytest

from test_front_local_zone import INDEX, REPO, RunningFront, exchange, upgrade
from edubotics_station import zones

pytestmark = pytest.mark.stack

NGINX_TEST = REPO / "robotis_ai_setup" / "tests" / "test_student_nginx_rebinding.py"


def _nginx_cases() -> tuple[tuple, tuple, tuple]:
    """The paths, the foreign and the own ``Host`` values of the nginx test's ``StudentConfig``."""
    (student,) = [n for n in ast.parse(NGINX_TEST.read_text(encoding="utf-8")).body
                  if isinstance(n, ast.ClassDef) and n.name == "StudentConfig"]
    (paths,) = [ast.literal_eval(n.value) for n in student.body
                if isinstance(n, ast.Assign) and n.targets[0].id == "PATHS"]
    hosts = {}
    for function in (n for n in student.body if isinstance(n, ast.FunctionDef)):
        for loop in (n for n in ast.walk(function) if isinstance(n, ast.For) and n.target.id == "host"):
            hosts[function.name] = ast.literal_eval(loop.iter)
    return (paths, hosts["test_a_foreign_host_gets_nothing_on_any_location"],
            hosts["test_our_own_names_still_work"])


PATHS, FOREIGN, NGINX_OWN = _nginx_cases()
STATION_PATHS = (*PATHS, "/rosbridge", "/__session?k=x&next=%2F", "/pi-mode.json", "/api/system/status", "/pair/x",
                 "/nowhere")


@pytest.fixture(scope="module")
def front(tmp_path_factory):
    with RunningFront(tmp_path_factory.mktemp("rebinding")) as running:
        yield running


def test_the_cases_are_nginxs():
    assert len(PATHS) >= 6 and len(FOREIGN) >= 7 and "localhost" in NGINX_OWN


def test_a_foreign_host_closes_the_connection_on_every_path(front):
    """Not one byte is answered, with the window's cookie and our own Origin beside it: also for a handshake, and for
    our own address spelled any other way."""
    own = f"127.0.0.1:{front.port}"
    hosts = [*FOREIGN, *NGINX_OWN, f"localhost:{front.port}", f"[::1]:{front.port}", f"127.1:{front.port}",
             f"rebind.attacker.example:{front.port}", f"{own}.evil.example", f"127.0.0.1:0{front.port}", f"{own},x",
             f"x@{own}", f"0.0.0.0:{front.port}", ""]
    for host in hosts:
        for path in STATION_PATHS:
            for method in ("GET", "POST"):
                answer = front.ask(path, method=method, host=host, origin="ours")
                assert answer.raw == b"", (host, path, method, answer.raw[:80])
        assert upgrade(front, host=host, origin="ours").raw == b"", host
    assert front.ask("/").body == INDEX


def test_no_host_or_two_get_nothing_of_the_app(front):
    """HTTP/1.0 without one is closed like a foreign one. The HTTP parser refuses what HTTP/1.1 forbids, none and two,
    with its own 400 before any rule runs; the front's own count holds whatever the parser lets through."""
    own = f"127.0.0.1:{front.port}"
    for path in STATION_PATHS:
        assert exchange(front.port, front.head(path, host=None).replace(b"HTTP/1.1", b"HTTP/1.0")) == b"", path
        for host in (None, [own, "evil.example"], ["evil.example", own], [own, own]):
            assert front.ask(path, host=host, origin="ours").status == 400, (path, host)
    zone = zones.LocalZone(front.port)
    for headers, ours in (([own], True), ([], False), ([own, own], False), ([own, "evil.example"], False)):
        assert zone.is_ours(CIMultiDict([("Host", host) for host in headers])) is ours


def test_each_request_of_a_connection_is_judged(front):
    """A rebound page's request after one of ours on the same connection (a proxy's reuse) gets nothing either."""
    good = front.head("/version.json")
    bad = front.head("/version.json", host="evil.example")
    answered = exchange(front.port, good + bad)
    assert answered.count(b"HTTP/1.1 200") == 1 and answered.count(b"buildId") == 1


def test_a_wait_for_100_continue_is_no_way_around_it(front):
    """Nothing is answered before the ``Host`` was judged, no ``100 Continue`` either."""
    asked = front.head("/api/system/status", method="POST", host="evil.example",
                       headers=["Expect: 100-continue", "Content-Length: 1"])
    assert exchange(front.port, asked) == b""
