# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the station does with the lines of its processes (spec C, C4-08a acceptance 11; Appendix 4 B1.3).

Every child's output goes through ``protokoll.Protokoll.pump``: the log file gets every line, the ring the German ones
with a marker, and neither a token, a link of the Daten tab or a pairing code. The bytes here are what a child can write:
no line end, ten million characters, half a character, a token cut in two by the pipe.
"""

from __future__ import annotations

import io
import os
from pathlib import Path
import re
import sys
import threading
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from edubotics_station import protokoll  # noqa: E402

pytestmark = pytest.mark.depsfree
TOKEN = "hf_" + "a" * 34
LINK = "/daten-api/v1/link/abcdef/video.mp4"


class Pieces(io.RawIOBase):
    """A pipe that hands out exactly the pieces it was given."""

    def __init__(self, *pieces: bytes) -> None:
        self._pieces = list(pieces)

    def readable(self) -> bool:
        return True

    def readinto(self, buffer) -> int:
        if not self._pieces:
            return 0
        piece, rest = self._pieces[0][:len(buffer)], self._pieces[0][len(buffer):]
        self._pieces[:1] = [rest] if rest else []
        buffer[:len(piece)] = piece
        return len(piece)


def pumped(tmp_path: Path, *pieces: bytes) -> tuple:
    """The log file's lines without their time, and the ring's."""
    record = protokoll.Protokoll(tmp_path / "logs")
    record.pump(Pieces(*pieces), "robot")
    text = (tmp_path / "logs" / "robot.log").read_text("utf-8") if (tmp_path / "logs" / "robot.log").exists() else ""
    lines = [re.sub(r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d\.\d{3} ", "", line) for line in text.splitlines()]
    return lines, [line for _, line in record.since(0)]


def test_the_file_has_every_line_and_the_ring_the_marked_ones(tmp_path):
    file, ring = pumped(tmp_path, (
        "plain English\n[FEHLER] Kaputt.\r\n[INFO] [physical_ai_server]: the node is up\n"
        "[WARN] [edubotics_station]: [WARNUNG] Bitte prüfen.\n"
        "[INFO] [edubotics_station]: [INFO] Proxy der Schule wird verwendet: a:80\n[STOPP] Halt.\n"
        "see [FEHLER] in the middle\n").encode())
    assert len(file) == 7 and file[0] == "plain English" and file[2] == "[INFO] [physical_ai_server]: the node is up"
    assert ring == ["[FEHLER] Kaputt.", "[WARNUNG] Bitte prüfen.", "[INFO] Proxy der Schule wird verwendet: a:80",
                    "[STOPP] Halt."]


@pytest.mark.parametrize("cut", range(1, 60, 7))
def test_a_token_is_in_neither_wherever_the_pipe_cuts_it(tmp_path, cut):
    line = f"[FEHLER] Antwort: {TOKEN} enc1:abc.def.ghi.jkl Ende\n".encode()
    file, ring = pumped(tmp_path, line[:cut], line[cut:])
    assert file == ring == ["[FEHLER] Antwort: hf_*** enc1:*** Ende"]


def test_a_link_of_the_daten_tab_or_a_pairing_code_is_in_neither(tmp_path):
    file, ring = pumped(tmp_path, f"[FEHLER] GET {LINK} 404\n[WARNUNG] GET /pair/geheim 403\n[STOPP] Halt.\n".encode())
    assert file == ring == ["[STOPP] Halt."]


@pytest.mark.parametrize("cut", range(1, 18))
def test_every_kind_of_line_end_ends_one_line_wherever_the_pipe_cuts_it(tmp_path, cut):
    """A progress bar ends its lines with ``\\r`` alone, Windows with both; the empty line stays one."""
    text = b"10 %\r20 %\r\n30 %\n\n40 %"
    assert pumped(tmp_path, text[:cut], text[cut:])[0] == ["10 %", "20 %", "30 %", "", "40 %"]


def test_a_line_without_end_is_written_when_the_child_is_gone(tmp_path):
    assert pumped(tmp_path, b"[FEHLER] ohne Ende")[1] == ["[FEHLER] ohne Ende"]


def test_bytes_that_are_no_text_stay_one_line(tmp_path):
    file, _ = pumped(tmp_path, b"a \xff\xfe b\nK\xc3", b"\xb6rper\n\x00\x07\x1b[31mrot\n")
    assert file[0] == "a \ufffd\ufffd b" and file[1] == "Körper"
    assert file[2] == "[31mrot", "control characters stay out of a log somebody opens in a terminal"


def test_ten_million_characters_are_one_short_line(tmp_path):
    size = 10_000_000
    started = time.monotonic()
    file, ring = pumped(tmp_path, b"[FEHLER] " + b"x y " * (size // 4) + b"\n[STOPP] danach\n")
    assert time.monotonic() - started < 10
    assert len(file) == 2 and len(file[0]) < protokoll.LINE_MAX + 100 and "characters more" in file[0]
    assert ring[1] == "[STOPP] danach" and len(ring[0]) <= protokoll.RING_LINE_MAX


@pytest.mark.parametrize("before", range(0, 40, 3))
def test_a_token_at_the_cut_of_a_long_line_is_not_left_in_part(tmp_path, before):
    """The kept part ends in the token: as many as 15 of its characters would be no token to the scrubber."""
    start = protokoll.LINE_MAX - before
    file, _ = pumped(tmp_path, b"w " * (start // 2) + TOKEN.encode() + b" " + b"z" * 5000 + b"\n")
    assert "hf_a" not in file[0]
    file, _ = pumped(tmp_path / "run", b"q" * start + TOKEN.encode() + b"z" * 5000 + b"\n")      # one run of characters
    assert "hf_a" not in file[0]


def test_a_full_disk_never_stops_the_pump(tmp_path, monkeypatch):
    """A child that nobody reads blocks on its own stderr, and with it the arm's heartbeat (F11)."""
    record = protokoll.Protokoll(tmp_path / "logs")

    def full(*args, **kwargs):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(protokoll, "open", full, raising=False)
    record.pump(Pieces(b"[FEHLER] eins\n" * 3), "robot")
    assert len(record.since(0)) == 3
    monkeypatch.undo()
    record.pump(Pieces(b"wieder da\n"), "robot")
    text = (tmp_path / "logs" / "robot.log").read_text("utf-8")
    assert "3 lines were not written" in text and text.rstrip().endswith("wieder da")


def test_the_file_rotates_and_the_oldest_goes(tmp_path, monkeypatch):
    monkeypatch.setattr(protokoll, "FILE_BYTES", 2000)
    record = protokoll.Protokoll(tmp_path / "logs")
    record.pump(Pieces(b"".join(b"line %04d\n" % number for number in range(400))), "robot")
    names = sorted(path.name for path in (tmp_path / "logs").iterdir())
    assert names == ["robot.log"] + [f"robot.log.{number}" for number in range(1, protokoll.FILES)]
    assert all(path.stat().st_size <= 2100 for path in (tmp_path / "logs").iterdir())
    assert "line 0399" in (tmp_path / "logs" / "robot.log").read_text("utf-8")


def test_a_file_somebody_holds_goes_on_growing_instead_of_losing_lines(tmp_path, monkeypatch):
    """Windows refuses the rename while a teacher has the log open in an editor."""
    monkeypatch.setattr(protokoll, "FILE_BYTES", 500)
    tries = []

    def held(*args):
        tries.append(args)
        raise PermissionError(13, "in use")
    monkeypatch.setattr(protokoll.os, "replace", held)
    record = protokoll.Protokoll(tmp_path / "logs")
    record.pump(Pieces(b"".join(b"line %04d\n" % number for number in range(200))), "robot")
    assert (tmp_path / "logs" / "robot.log").read_text("utf-8").count("line ") == 200
    assert len(tries) <= 2, "one try a minute, not one a line"


def test_the_ring_is_bounded_and_numbered(tmp_path):
    record = protokoll.Protokoll(tmp_path / "logs")
    for number in range(protokoll.RING_LINES + 50):
        record.add(f"[STOPP] {number}", "robot")
    held = record.since(0)
    assert len(held) == protokoll.RING_LINES and held[-1] == (protokoll.RING_LINES + 50, held[-1][1])
    assert record.since(held[-2][0]) == [held[-1]]


def test_the_stations_own_lines_are_in_both_also_when_nobody_reads_its_stderr(tmp_path):
    """The tee stands between the log sink and stderr: the host that read it may be gone (B1.3), and a traceback of a
    thread belongs into the file."""
    class Broken(io.StringIO):
        def write(self, text):
            raise BrokenPipeError
    record = protokoll.Protokoll(tmp_path / "logs")
    tee = record.tee(Broken(), "station")
    for part in ("[WARN] [edubotics_station]: [WARN", "UNG] Der Anschluss ist belegt.\nTraceback (most", " recent)\n"):
        with pytest.raises(BrokenPipeError):
            tee.write(part)
    assert [line for _, line in record.since(0)] == ["[WARNUNG] Der Anschluss ist belegt."]
    assert "Traceback (most recent)" in (tmp_path / "logs" / "station.log").read_text("utf-8")


def test_every_marked_line_of_a_child_reaches_the_page(tmp_path):
    """The spec's seven; what has none of them is for the maintainer alone."""
    marked = [f"[{marker}] Satz." for marker in ("FEHLER", "WARNUNG", "STOPP", "OK", "DATEN", "CLOUD", "TECHNIK")]
    file, ring = pumped(tmp_path, "\n".join([*marked, "[SPEAK] x", "[INFO] child's own", ""]).encode())
    assert ring == marked and len(file) == len(marked) + 2


def test_a_slow_disk_holds_neither_the_page_nor_another_child(tmp_path, monkeypatch):
    """``since`` is asked on the station's own loop, which serves the camera pictures and the robot's wire as well."""
    log, writing, go_on = protokoll.Protokoll(tmp_path / "logs"), threading.Event(), threading.Event()
    log.add("[FEHLER] vorher", "station")
    write = protokoll._File.write

    def slowly(self, line):
        if self._path.name == "capture.log":
            writing.set()
            go_on.wait(20)
        write(self, line)
    monkeypatch.setattr(protokoll._File, "write", slowly)
    slow = threading.Thread(target=log.add, args=("[WARNUNG] langsam", "capture"), daemon=True)
    slow.start()
    try:
        assert writing.wait(10)
        begun = time.monotonic()
        assert [line for _, line in log.since(0)] == ["[FEHLER] vorher", "[WARNUNG] langsam"], "the page has it first"
        log.add("[OK] der Roboter", "robot-tier")
        assert time.monotonic() - begun < 1.0 and "der Roboter" in (tmp_path / "logs" / "robot-tier.log").read_text("utf-8")
    finally:
        go_on.set()
        slow.join(20)


def test_many_children_at_once_lose_and_mix_nothing(tmp_path, monkeypatch):
    inside, together = [], []
    write = protokoll._File._write

    def watched(self, line):
        inside.append(line)
        together.append(len(inside))
        time.sleep(0.0001)
        write(self, line)
        inside.pop()
    monkeypatch.setattr(protokoll._File, "_write", watched)
    record = protokoll.Protokoll(tmp_path / "logs")
    pumps = [threading.Thread(target=record.pump, args=(Pieces(b"".join(
        b"[STOPP] %d.%d\n" % (child, number) for number in range(100))), "robot")) for child in range(4)]
    for pump in pumps:
        pump.start()
    for pump in pumps:
        pump.join(30)
    lines = (tmp_path / "logs" / "robot.log").read_text("utf-8").splitlines()
    assert len(lines) == 400 == len({line.split("[STOPP] ")[1] for line in lines}) and len(record.since(0)) == 400
    assert set(together) == {1}


def test_the_scrubber_is_the_server_packages_own():
    from edubotics_sources import SERVER_PACKAGE_PARENT, REPO_ROOT

    assert protokoll.scrub.__code__.co_filename == os.path.join(
        REPO_ROOT, *SERVER_PACKAGE_PARENT.split("/"), "physical_ai_server", "data_processing", "hf_token_store.py")
