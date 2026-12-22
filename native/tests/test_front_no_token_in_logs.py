# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""No line the station writes holds a link token, the one-time key, the window's cookie or the internal secret (spec C,
C4-07 acceptance 5; Appendix 4 B2).

A Daten URL carries a 30-minute link token in its PATH. The Windows product's nginx was measured on 35 request shapes
(T1-1, ``datenNginx.test.js``): most leaks came from requests refused before a location was picked and from the error
log of a failing hop. The same kinds are sent here to a real front whose every logger, aiohttp's and asyncio's
included, is at DEBUG, with the hop up, breaking in each way it can, and down. What libraries log about them does hold
the token (``test_the_shapes_have_teeth``), so it is the station's handler that keeps it out.
"""

from __future__ import annotations

import contextlib
import logging
import socket
import sys
import warnings

import pytest

from test_front_local_zone import ANSWER_S, REPO, UPGRADE, RunningFront, StandInHop, exchange
from test_robot_tier_boot import product_python  # noqa: F401  (a fixture)
from test_stable_port import Station

sys.path.insert(0, str(REPO / "physical_ai_tools" / "physical_ai_server"))
from physical_ai_server.daten import link_tokens  # noqa: E402

pytestmark = pytest.mark.stack

TOKEN = link_tokens.mint(bytes(range(32)), link_tokens.dataset_scope("lena/omx_f_wuerfel"))
SECRET = "aB3_" + "x" * 39 + "-Z9"
DATEN_URL = f"/daten-api/v1/ds/{TOKEN}/thumb.jpg"
REFERER = f"Referer: http://127.0.0.1/daten-api/v1/ds/{TOKEN}/thumb.jpg"


def request_shapes(front) -> dict[str, bytes]:
    """Every kind of request as raw bytes, the token in its path, its Referer or whatever it breaks."""
    ours = {"origin": "ours"}
    head = front.head
    made = {f"{method} {DATEN_URL}": head(DATEN_URL, method=method, **ours) for method in (
        "GET", "HEAD", "POST", "PUT", "DELETE", "OPTIONS", "PATCH", "TRACE", "BREW", "G@T")}
    made |= {f"GET {path}": head(path, **ours) for path in (
        DATEN_URL.upper(), DATEN_URL.replace("daten", "%64aten"), "/" + DATEN_URL, f"/static/..{DATEN_URL}",
        f"http://127.0.0.1{DATEN_URL}", f"{DATEN_URL}?x={'y' * 3000}", f"{DATEN_URL}/{'z' * 9000}",
        f"{DATEN_URL}\x01", f"{DATEN_URL} x", f"{DATEN_URL}#%zz", f"/__session?k={TOKEN}&next=/",
        f"/__session?k=x&next={DATEN_URL}")}
    made |= {
        "no version": f"GET {DATEN_URL}\r\n\r\n".encode(),
        "HTTP/9.9": head(DATEN_URL).replace(b"HTTP/1.1", b"HTTP/9.9"),
        "HTTP/1.0": head(DATEN_URL).replace(b"HTTP/1.1", b"HTTP/1.0"), "a blank first": b" " + head(DATEN_URL),
        "a foreign host": head(DATEN_URL, host="evil.example"), "no host": head(DATEN_URL, host=None),
        "no cookie": head(DATEN_URL, cookie=None),
        "a wrong cookie": head(DATEN_URL, cookie=f"edubotics_host_session={TOKEN}"),
        "a foreign origin": head(DATEN_URL, method="POST", origin="http://evil.example"),
        "a handshake": head(DATEN_URL, headers=UPGRADE, **ours),
        "a handshake that is none": head("/rosbridge", headers=[REFERER, *UPGRADE[:2]], **ours),
        "a subprotocol": head("/rosbridge", headers=[f"Sec-WebSocket-Protocol: {TOKEN}", *UPGRADE], **ours),
        "a header without a colon": head(DATEN_URL, headers=[f"broken {TOKEN}"]),
        "a header too long": head(DATEN_URL, headers=[f"X-Long: {TOKEN}{'l' * 9000}"]),
        "a header with a control character": head(DATEN_URL, headers=[f"X-Bad: {TOKEN}\x00"]),
        "a hundred headers more": head(DATEN_URL, headers=[f"X-{i}: {TOKEN}" for i in range(200)]),
        "two lengths": head(DATEN_URL, headers=["Content-Length: 1", "Content-Length: 2"]),
        "a length that is none": head(DATEN_URL, headers=[f"Content-Length: {TOKEN}"]),
        "a broken chunk": head(DATEN_URL, method="POST", headers=["Transfer-Encoding: chunked"], **ours)
        + TOKEN.encode(),
        "a body that never comes": head(DATEN_URL, method="POST", headers=["Content-Length: 10"], **ours),
        "a wait for 100": head(DATEN_URL, headers=["Expect: 100-continue"]),
        "a range that is none": head(DATEN_URL, headers=[f"Range: {TOKEN}"]),
        "a head that never ends": head(DATEN_URL)[:-2],
    }
    made |= {f"a Referer at {path}": head(path, method=method, headers=[REFERER], **ours) for method, path in (
        ("GET", "/"), ("GET", "/version.json"), ("GET", "/static/none.js"), ("POST", "/"), ("GET", "/api/system/x"),
        ("GET", "/video/stream?type=ros_compressed&topic=/x"), ("GET", "/video/stream"), ("GET", "/pair/x"))}
    return made


HOPS = {"refused": None, "silent": b"", "cut head": b"HTTP/1.1 200 OK\r\nX: ", "no HTTP": b"nonsense\r\n\r\n",
        "a cut body": b"HTTP/1.1 200 OK\r\nContent-Length: 99\r\n\r\nx", "good": b"HTTP/1.1 200 OK\r\nContent-Length: 1"
        b"\r\n\r\nx", "an echo": f"HTTP/1.1 500 {TOKEN}\r\n{TOKEN}: {TOKEN}\r\nbroken {TOKEN}\r\n\r\n".encode()}


class _Kept(logging.Handler):
    """What an ordinary handler would have written."""

    def __init__(self) -> None:
        super().__init__(logging.DEBUG)
        self.lines: list[str] = []

    def emit(self, record) -> None:
        with contextlib.suppress(Exception):
            self.lines.append(self.format(record))


@pytest.fixture
def station_log(monkeypatch):
    """Every line of the station's log, and what an ordinary handler would have written, every logger at DEBUG."""
    from edubotics_runtime.logger import SINK
    from edubotics_station import logging_redact

    lines: list[str] = []
    monkeypatch.setattr(SINK, "emit", lines.append)
    root = logging.getLogger()
    ordinary, before = _Kept(), (root.level, list(root.handlers))
    root.addHandler(ordinary)
    logging_redact.install()
    root.setLevel(logging.DEBUG)
    try:
        yield lines, ordinary.lines
    finally:
        root.setLevel(before[0])
        for handler in [h for h in root.handlers if h not in before[1]]:
            root.removeHandler(handler)
        logging.captureWarnings(False)


async def _send_all(front, hop_answer) -> None:
    async def answer(reader, writer, head):
        if hop_answer is None or b"Content-Length: 99" in hop_answer:
            writer.write(hop_answer or b"")
            writer.transport.abort()
        else:
            writer.write(hop_answer)
    hop = StandInHop(answer)
    port = await hop.start()
    if hop_answer is None:
        await hop.stop()
    front.hops.open(SECRET)
    front.hops.tier_event({"event": "ready", "internal_port": port, "ingest_port": None})
    front.hops.tier_event({"event": "port", "name": "daten", "port": port, "code": None})
    return hop


def _run_every_shape(tmp_path) -> tuple[int, list[str]]:
    """Each shape against each state of the hop; how many shapes, and the secrets that must stay out."""
    with RunningFront(tmp_path) as front:
        made = request_shapes(front)
        for hop_answer in HOPS.values():
            hop = front.run(_send_all(front, hop_answer))
            for shape in made.values():
                exchange(front.port, shape.replace(b"\r\n", b"\r\nConnection: close\r\n", 1), quiet_s=0.4)
            with socket.create_connection(("127.0.0.1", front.port), timeout=ANSWER_S) as leaving:
                leaving.sendall(made[f"GET {DATEN_URL}"])               # gone before the answer
            if hop_answer is not None:
                front.run(hop.stop())
        front.hops.close()
        for shape in made.values():
            exchange(front.port, shape.replace(b"\r\n", b"\r\nConnection: close\r\n", 1), quiet_s=0.4)
        return len(made), [TOKEN, front.key, front.cookie.split("=", 1)[1], SECRET]


def test_no_line_holds_a_token(tmp_path, station_log, capfd):
    """Acceptance 5, and the station's own secrets with it."""
    lines, ordinary = station_log
    count, kept_out = _run_every_shape(tmp_path)
    assert count >= 35
    out, err = capfd.readouterr()
    everything = [*lines, *out.splitlines(), *err.splitlines()]
    assert lines, "nothing was logged: the refusals and the broken hops leave a line"
    for secret in [*kept_out, TOKEN[:40], TOKEN.upper(), "daten-api"]:
        assert not [line for line in everything if secret in line], secret
    assert any(TOKEN in line for line in ordinary), "the shapes have no teeth: no library logged the token"


def test_a_library_record_is_one_line_naming_where_and_what_kind(station_log):
    """The logger, the place that wrote it and the kind of error with its own place; never its message, its arguments
    or the error's text."""
    lines, _ = station_log
    logger = logging.getLogger("aiohttp.server")
    logger.warning("asked for %s", DATEN_URL)
    try:
        raise ValueError(DATEN_URL)
    except ValueError:
        logger.exception("failed at\n%s", DATEN_URL)
    warnings.simplefilter("always")
    warnings.warn(f"never awaited: {DATEN_URL}", RuntimeWarning)
    mine = [line for line in lines if "aiohttp.server" in line]
    assert len(mine) == 2 and [line for line in lines if "]: py.warnings: " in line]
    here = "test_front_no_token_in_logs.py"
    assert mine[0].startswith("[WARN] [edubotics_station]: aiohttp.server: ") and here in mine[0]
    assert mine[1].startswith("[ERROR] [edubotics_station]: aiohttp.server: ") and "ValueError at" in mine[1]
    try:
        raise PermissionError(13, DATEN_URL)
    except OSError:
        logger.exception("failed at %s", DATEN_URL)
    assert "PermissionError 13 at" in lines[-1]                    # the system's number, which says why
    assert not [line for line in lines if "\n" in line or TOKEN in line]


def test_the_process_keeps_it_out_too(product_python, tmp_path):  # noqa: F811
    """The station itself, whose stderr the host writes into a file: a head the parser refuses leaves a line of
    aiohttp's, and nothing of the head."""
    with Station(product_python, tmp_path) as station:
        port = station.event()["port"]
        station.event()
        for head in (f"GET {DATEN_URL}\r\nbroken\r\n\r\n", f"G@T {DATEN_URL} HTTP/1.1\r\n\r\n",
                     f"GET {DATEN_URL} HTTP/1.1\r\nHost: evil.example\r\n{REFERER}\r\n\r\n"):
            exchange(port, head.encode())
        station.channel.send("shutdown", reason="window_closed")
        assert station.ended() == 0
    assert [line for line in station.output if "]: aiohttp.server: " in line], station.output
    assert not [line for line in station.output if "daten-api" in line or TOKEN[:40] in line]
