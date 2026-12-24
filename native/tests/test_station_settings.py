# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The account's ``settings.json`` (spec C, C4-07, C4-08a): what it holds is never lost, and never lost silently.

It holds the port, which is the page's origin with the sign-in and the drafts stored under it, and settings of others
(``arm_trim``). Only a missing file is a first start: one that cannot be read is waited for and then refuses the start,
a damaged one is kept under another name. The tests start as the station does, with ``ports.open_listener``.
"""

from __future__ import annotations

import gc
import json
from pathlib import Path
import random
import sys
import threading
import time
import warnings

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import hostile  # noqa: E402
from test_front_local_zone import ANSWER_S  # noqa: E402
from test_robot_tier_boot import product_python  # noqa: E402, F401  (a fixture)
from test_stable_port import SID, Station, _bound, quiet_ports  # noqa: E402, F401  (a fixture)
from edubotics_proc import net  # noqa: E402
from edubotics_runtime.logger import SINK  # noqa: E402
from edubotics_station import ports, settings  # noqa: E402

HELD = {"schema": 1, "arm_trim": {"x": 1.5}, "legacy_notice_ack": "Ü", "of_a_later_release": ["\ud83d", 1e400]}


@pytest.fixture
def stored(tmp_path, quiet_ports, monkeypatch):  # noqa: F811
    """Settings with a port of the range that is not the derived one, so that a lost file shows."""
    monkeypatch.setattr(settings, "PATIENCE_S", 1.0)
    path = tmp_path / "settings.json"
    port = next(port for port in quiet_ports if port != ports.stable_port(SID))
    path.write_text(json.dumps({**HELD, "port": port}), "utf-8")
    return path


@pytest.fixture
def station_lines(monkeypatch):
    """Every line of the station's log."""
    lines: list[str] = []
    monkeypatch.setattr(SINK, "emit", lines.append)
    return lines


def _refuse_reading(monkeypatch, times: float) -> None:
    """``PermissionError`` for the next ``times`` reads: a scanner or a backup holds the file open."""
    real, left = Path.read_bytes, [times]

    def read_bytes(self):
        if self.name == "settings.json" and left[0] > 0:
            left[0] -= 1
            raise PermissionError(13, "Permission denied", str(self))
        return real(self)
    monkeypatch.setattr(Path, "read_bytes", read_bytes)


def _others(folder: Path) -> dict:
    """What lies beside the settings, but the file two stations lock."""
    return {path.name: path.read_bytes() for path in folder.iterdir()
            if path.name not in ("settings.json", "settings.json.lock")}


@pytest.mark.depsfree
def test_a_file_that_cannot_be_read_for_a_moment_is_waited_for(stored, monkeypatch):
    before = stored.read_bytes()
    _refuse_reading(monkeypatch, 3)
    assert _bound(ports.open_listener(SID, stored)) == json.loads(before)["port"]
    assert stored.read_bytes() == before and _others(stored.parent) == {}


@pytest.mark.windows
def test_a_file_another_program_holds_is_waited_for(stored):
    """The real thing: another program has it open and shares nothing, as a virus scanner or a backup does."""
    import _winapi

    before = stored.read_bytes()
    held = _winapi.CreateFile(str(stored), _winapi.GENERIC_READ, 0, 0, _winapi.OPEN_EXISTING, 0, 0)
    released = threading.Timer(0.4, _winapi.CloseHandle, (held,))
    released.start()
    started = time.monotonic()
    assert _bound(ports.open_listener(SID, stored)) == json.loads(before)["port"]
    assert time.monotonic() - started > 0.3 and stored.read_bytes() == before
    released.join(ANSWER_S)


@pytest.mark.depsfree
@pytest.mark.parametrize("new_port", [False, True])
def test_a_file_that_stays_unreadable_refuses_the_start_and_is_left_alone(stored, monkeypatch, new_port):
    """Also when the user asked for another port: the other settings are still in it."""
    before = stored.read_bytes()
    _refuse_reading(monkeypatch, float("inf"))
    with pytest.raises(settings.Unreadable) as refused:
        ports.open_listener(SID, stored, new_port)
    assert str(refused.value) == settings.UNREADABLE_DE.format(path=stored)
    monkeypatch.undo()
    assert stored.read_bytes() == before and _others(stored.parent) == {}


@pytest.mark.depsfree
@pytest.mark.parametrize("damaged", [b"", b"{", b"[]", b"null", bytes(512), b"\xff\xfe\x00", b"\xed\xb3\xbf",
                                     b"[" * 100_000, b'{"port": 29200} {}'],
                         ids=["empty", "cut", "a list", "null", "zeros", "utf-16", "no utf-8", "nested", "two"])
def test_a_damaged_file_is_kept_under_another_name(stored, station_lines, damaged):
    """Not JSON, no object, or the zeros a power cut leaves: a first start, said in German, and nothing is erased, nor
    the one that was kept before."""
    for number in (1, 2):
        stored.write_bytes(damaged)
        assert _bound(ports.open_listener(SID, stored)) == ports.stable_port(SID)
        assert json.loads(stored.read_bytes()) == {"schema": 1, "port": ports.stable_port(SID)}
        assert _others(stored.parent) == {f"settings.json.damaged-{n + 1}": damaged for n in range(number)}
        said = [line for line in station_lines if "[WARNUNG]" in line]
        assert len(said) == number
        assert said[-1].endswith("[WARNUNG] " + settings.DAMAGED_DE.format(name=f"settings.json.damaged-{number}"))


@pytest.mark.depsfree
def test_whatever_lies_in_the_file_the_station_starts_and_keeps_what_can_be_kept(stored):
    """A hand, an editor, another program: any object JSON has goes on with its port set, anything else is a first start with
    the old file beside the new one. What can be read and not be written again ended the start in English."""
    dice, damaged = random.Random(23), 0
    for _ in range(300):
        content = {key: value for key, value in ((dice.choice(hostile.TEXTS), hostile.junk(dice)) for _ in range(dice.randrange(5)))}
        content |= {"port": dice.choice([hostile.junk(dice), 27_500, -1, 2 ** 40, True])} if dice.random() < 0.7 else {}
        raw = json.dumps(content if dice.random() < 0.8 else hostile.junk(dice)).encode()
        if dice.random() < 0.3:
            raw = b'{"later": ' + hostile.deep(dice.choice([10, 900, 995, 1_005, 2_000, 9_000, 30_000])).encode() + dice.choice([
                b', "port": 27500}', b"}"])
        elif dice.random() < 0.1:
            raw = dice.randbytes(dice.randrange(200))
        stored.write_bytes(raw)
        port = _bound(ports.open_listener(SID, stored))
        after = json.loads(stored.read_bytes())
        assert after["port"] == port and 1024 <= port < 49152, raw[:80]
        kept = stored.with_name(f"settings.json.damaged-{damaged + 1}")
        if kept.exists():
            assert kept.read_bytes() == raw and after == {"schema": 1, "port": port}
            damaged += 1
        elif stored.read_bytes() != raw:                                       # with a port of its own nothing is written
            assert repr({"schema": 1, **json.loads(raw), "port": port}) == repr(after)
    assert 50 < damaged < 200


@pytest.mark.depsfree
def test_a_damaged_file_that_cannot_be_kept_refuses_the_start(stored, monkeypatch):
    stored.write_bytes(b"{")

    def refused(*args):
        raise PermissionError(13, "held by a scanner")
    monkeypatch.setattr(settings.os, "rename", refused)
    with pytest.raises(settings.Unreadable):
        ports.open_listener(SID, stored)
    assert stored.read_bytes() == b"{" and _others(stored.parent) == {}


@pytest.mark.depsfree
@pytest.mark.parametrize("port", ["29200", True, 80, 49152, 29200.0, None])
def test_every_other_setting_survives_a_write(stored, port):
    """A file that names no port the station stores is whole: nothing is moved away, the port is added, and every
    other key stays, also what a later release writes or only JSON's looser readers take."""
    stored.write_text(json.dumps({**HELD, "schema": 2, "port": port}), "utf-8")
    now = _bound(ports.open_listener(SID, stored))
    assert json.loads(stored.read_bytes()) == {**HELD, "schema": 2, "port": now}
    assert now == ports.stable_port(SID) and _others(stored.parent) == {}
    moved = _bound(ports.open_listener(SID, stored, new_port=True))
    assert json.loads(stored.read_bytes()) == {**HELD, "schema": 2, "port": moved} and moved != now


@pytest.mark.depsfree
def test_a_store_is_whole_or_not_at_all(stored, monkeypatch):
    """The new file is on the disk before it takes the old one's name: a power cut leaves one of the two, never zeros.
    And a scanner that holds the old one for a moment is waited for here too."""
    said, left = [], [2]
    fsync, replace = settings.os.fsync, settings.os.replace

    def written(number):
        said.append(("on the disk", settings.os.fstat(number).st_size > 0))
        fsync(number)

    def refused(new, path):
        said.append("replaced")
        if left[0]:
            left[0] -= 1
            raise PermissionError(13, "Permission denied", str(path))
        replace(new, path)
    monkeypatch.setattr(settings.os, "fsync", written)
    monkeypatch.setattr(settings.os, "replace", refused)
    moved = _bound(ports.open_listener(SID, stored, new_port=True))
    assert said == [("on the disk", True)] + ["replaced"] * 3
    assert json.loads(stored.read_bytes())["port"] == moved and _others(stored.parent) == {}


@pytest.mark.depsfree
def test_two_first_starts_at_once_store_the_port_that_is_served(tmp_path, quiet_ports, monkeypatch):  # noqa: F811
    """One of them binds the account's port and stores it; the other waits, finds it stored and taken, and says so. It
    must never take the next port and store that one over the first: the first one's page lives there."""
    monkeypatch.setattr(ports, "PORT_RELEASE_S", 0.1)
    listen = net.listen_exclusive

    def slowly(**where):
        listener = listen(**where)
        time.sleep(0.3)                                       # the other one searches between this bind and its store
        return listener
    monkeypatch.setattr(ports.net, "listen_exclusive", slowly)
    path = tmp_path / "EduBoticsStation" / "settings.json"
    together, served, refused = threading.Barrier(2), [], []

    def start():
        together.wait(ANSWER_S)
        try:
            served.append(ports.open_listener(SID, path))
        except ports.PortTaken as taken:
            refused.append(taken.port)
    starts = [threading.Thread(target=start) for _ in range(2)]
    for thread in starts:
        thread.start()
    for thread in starts:
        thread.join(ANSWER_S)
    bound = [_bound(listener) for listener in served]
    assert bound == [ports.stable_port(SID)] == refused == [json.loads(path.read_bytes())["port"]]


def _refuse_the_lock_file(monkeypatch, times: float) -> None:
    """``PermissionError`` for the next ``times`` tries to open the lock's file, as while a scanner reads it."""
    left = [times]

    def opened(path, *mode, **how):
        if str(path).endswith(".lock") and left[0] > 0:
            left[0] -= 1
            raise PermissionError(13, "Permission denied", str(path))
        return open(path, *mode, **how)
    monkeypatch.setattr(settings, "open", opened, raising=False)


@pytest.mark.depsfree
@pytest.mark.parametrize("refused", [0, 3])
def test_two_writers_never_lose_each_others_keys(stored, monkeypatch, refused):
    """Another writer (C4-08a's arm trim) holds the lock from its read to its store. The station waits for it, also when
    the lock's file cannot be opened at first: without the lock one of the two keys was gone."""
    stored.write_text(json.dumps({"schema": 1}), "utf-8")
    inside, go = threading.Event(), threading.Event()

    def writer():
        with settings.locked(stored):
            content = settings.read(stored)
            inside.set()
            go.wait(ANSWER_S)
            settings.store(stored, {**content, "arm_trim": {"x": 2}})
    other = threading.Thread(target=writer)
    other.start()
    assert inside.wait(ANSWER_S)
    _refuse_the_lock_file(monkeypatch, refused)
    threading.Timer(0.5, go.set).start()
    port = _bound(ports.open_listener(SID, stored))
    other.join(ANSWER_S)
    assert json.loads(stored.read_bytes()) == {"schema": 1, "arm_trim": {"x": 2}, "port": port}


@pytest.mark.depsfree
def test_a_lock_file_that_stays_closed_refuses_the_start(stored, monkeypatch):
    """It is there, so another station may hold it: nothing is read, stored or served without it."""
    before = stored.read_bytes()
    stored.with_name("settings.json.lock").write_bytes(b"")
    _refuse_the_lock_file(monkeypatch, float("inf"))
    with pytest.raises(settings.Unreadable):
        ports.open_listener(SID, stored, new_port=True)
    assert stored.read_bytes() == before and _others(stored.parent) == {}


@pytest.mark.depsfree
def test_a_lock_another_writer_never_gives_back_refuses_the_start(stored):
    """And the lock's file is closed again there, so that a later try does not meet its own."""
    before = stored.read_bytes()
    gc.collect()                                        # what an earlier test left behind is not this one's
    with settings.locked(stored), warnings.catch_warnings(record=True) as warned:
        warnings.simplefilter("always")
        with pytest.raises(settings.Unreadable):
            ports.open_listener(SID, stored)
        gc.collect()
    assert stored.read_bytes() == before and [w for w in warned if w.category is ResourceWarning] == []
    assert _bound(ports.open_listener(SID, stored)) == json.loads(before)["port"]


@pytest.mark.windows
def test_a_lock_file_another_program_holds_is_waited_for(stored):
    """The real thing, as for the settings themselves."""
    import _winapi

    lock = stored.with_name("settings.json.lock")
    lock.write_bytes(b"")
    held = _winapi.CreateFile(str(lock), _winapi.GENERIC_READ, 0, 0, _winapi.OPEN_EXISTING, 0, 0)
    released = threading.Timer(0.4, _winapi.CloseHandle, (held,))
    released.start()
    started = time.monotonic()
    assert _bound(ports.open_listener(SID, stored)) == json.loads(stored.read_bytes())["port"]
    assert time.monotonic() - started > 0.3
    released.join(ANSWER_S)


@pytest.mark.depsfree
def test_a_folder_that_takes_no_new_file_needs_no_lock(stored, monkeypatch):
    """The lock's file is not there and cannot be made: nobody can store anything here, so nobody can lose anything, and
    the stored port is served at once."""
    _refuse_the_lock_file(monkeypatch, float("inf"))
    started = time.monotonic()
    assert _bound(ports.open_listener(SID, stored)) == json.loads(stored.read_bytes())["port"]
    assert time.monotonic() - started < settings.PATIENCE_S


@pytest.mark.depsfree
def test_a_new_port_that_could_not_be_stored_is_not_called_the_new_one(stored, station_lines, monkeypatch):
    """A full disk: the station serves on the new port, and the user is told that the next start asks again."""
    before = json.loads(stored.read_bytes())

    def full(number):
        raise OSError(28, "No space left on device")
    monkeypatch.setattr(settings.os, "fsync", full)
    port = _bound(ports.open_listener(SID, stored, new_port=True))
    german = [line for line in station_lines if "[WARNUNG]" in line]
    assert len(german) == 1 and german[0].endswith("[WARNUNG] " + ports.PORT_NOT_KEPT_DE.format(port=port))
    assert "ab jetzt" not in german[0] and json.loads(stored.read_bytes()) == before


@pytest.mark.depsfree
def test_a_folder_nobody_can_write_does_not_stop_the_start(tmp_path, quiet_ports, monkeypatch):  # noqa: F811
    """Nothing can be stored there, so nothing can be lost: the station serves on the account's derived port."""
    def refused(self, *args, **kwargs):
        raise PermissionError(13, "Permission denied", str(self))
    monkeypatch.setattr(Path, "mkdir", refused)
    assert _bound(ports.open_listener(SID, tmp_path / "EduBoticsStation" / "settings.json")) == ports.stable_port(SID)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.stack
def test_the_station_says_in_german_why_it_cannot_start(product_python, tmp_path):  # noqa: F811
    """The process: exit 4, no event, and the last line it writes is the sentence the host shows. A folder in the
    file's place is a file that cannot be read on every system and for every account."""
    unreadable = tmp_path / "local" / "EduBoticsStation" / "settings.json"
    unreadable.mkdir(parents=True)
    with Station(product_python, tmp_path) as station:
        with pytest.raises(EOFError):
            station.channel.receive(ANSWER_S)
        assert station.ended() == 4
        assert station.output[-1] == settings.UNREADABLE_DE.format(path=unreadable)
    assert unreadable.is_dir() and list(unreadable.iterdir()) == []
