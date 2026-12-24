# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The previews' way through the station: ``camera_pictures`` without a camera, a process or a browser (spec C, C4-10 (b))."""

from __future__ import annotations

import asyncio
import multiprocessing
from pathlib import Path
import sys
import threading
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "engine"))
from edubotics_station import camera_pictures  # noqa: E402

pytestmark = pytest.mark.depsfree


class Table:
    laid: list = []

    def __init__(self) -> None:
        self.told: list = []
        self.pictures = camera_pictures.Pictures(lambda event, **fields: self.told.append((event, *fields.values())))
        self.theirs = None

    def process(self) -> "Table":
        """One capture process's end of the pipe, and the station's reader of the other."""
        ours, self.theirs = multiprocessing.Pipe(duplex=False)
        self.reader = threading.Thread(target=self.pictures.read, args=(ours,), daemon=True)
        self.reader.start()
        self.laid.append(self)
        return self

    def sends(self, number: int, picture: bytes = b"") -> None:
        self.theirs.send_bytes(number.to_bytes(4, "big") + picture)

    def ends(self) -> None:
        self.theirs.close()
        self.reader.join(10)
        assert not self.reader.is_alive()


@pytest.fixture(autouse=True)
def every_reader_ends():
    yield
    while Table.laid:
        Table.laid.pop().ends()


def run(page) -> None:
    asyncio.run(asyncio.wait_for(page, 20))


def test_a_page_gets_the_pictures_of_its_camera_and_of_no_other():
    async def page() -> None:
        table = Table().process()
        tower, wrist = table.pictures.open("tower", 1), table.pictures.open("wrist", 1)
        assert table.told == [("preview_start", 1, "tower", 1), ("preview_start", 2, "wrist", 1)]
        table.sends(2, b"w1"), table.sends(1, b"t1"), table.sends(7, b"nobody's")
        assert await tower.next() == b"t1" and await wrist.next() == b"w1"
        table.pictures.close(tower)
        assert table.told[2:] == [("preview_stop", 1)]
        table.sends(1, b"late"), table.sends(2, b"w2")
        assert await wrist.next() == b"w2" and await tower.next() is None
    run(page())


def test_two_pages_share_a_camera_and_the_last_one_closes_it():
    """A page that is loaded anew asks before the old one's connection has ended: the camera would be closed and opened again."""
    async def page() -> None:
        table = Table().process()
        old, new = table.pictures.open("tower", 1), table.pictures.open("tower", 1)
        table.sends(1, b"t1")
        assert await old.next() == await new.next() == b"t1"
        table.pictures.close(old)
        table.pictures.close(old)
        assert table.told == [("preview_start", 1, "tower", 1)]
        table.pictures.close(new)
        assert table.told[1:] == [("preview_stop", 1)]
        table.pictures.open("tower", 1)
        assert table.told[2:] == [("preview_start", 2, "tower", 1)], "a number is never used again: a late picture is nobody's"
        table.pictures.open("tower", 2)
        assert table.told[3:] == [("preview_start", 3, "tower", 2)], "what was plugged in there since may be another camera"
    run(page())


def test_the_oldest_page_gives_way():
    """A browser has six connections for this server; a page that only opens would take them all."""
    async def page() -> None:
        table = Table().process()
        views = [table.pictures.open(f"camera {number}", 1) for number in range(camera_pictures.VIEWS_MAX + 2)]
        assert [told for told in table.told if told[0] == "preview_stop"] == [("preview_stop", 1), ("preview_stop", 2)]
        assert await views[0].next() is None and await views[1].next() is None
        table.sends(3, b"p")
        assert await views[2].next() == b"p"
        table.pictures.stop()
        assert len([told for told in table.told if told[0] == "preview_stop"]) == len(views)
        table.pictures.stop()
        assert len(table.told) == 2 * len(views), "a click without a preview is no line for the capture process"
    run(page())


def test_a_slow_page_gets_the_newest_and_holds_nobody_up():
    async def page() -> None:
        table = Table().process()
        slow = table.pictures.open("tower", 1)
        begun = time.monotonic()
        for number in range(400):
            await asyncio.to_thread(table.sends, 1, b"%d " % number + b"x" * 50_000)
        assert time.monotonic() - begun < 10, "the pipe is emptied although nobody looks"
        table.sends(1)
        while slow._is_over is False:
            await asyncio.sleep(0.01)
        assert (await slow.next()).startswith(b"399 "), "the last one, which may be the black one, is shown"
        assert await slow.next() is None
    run(page())


def test_the_end_of_a_preview_ends_its_pages_and_tells_nobody():
    async def page() -> None:
        table = Table().process()
        first, second = table.pictures.open("tower", 1), table.pictures.open("tower", 1)
        table.sends(1)
        assert await first.next() is None and await second.next() is None
        table.pictures.close(first), table.pictures.close(second)
        assert table.told == [("preview_start", 1, "tower", 1)], "the capture process ended it itself"
    run(page())


def test_a_capture_process_that_is_gone_ends_every_page():
    async def page() -> None:
        table = Table().process()
        view, waiting = table.pictures.open("tower", 1), table.pictures.open("wrist", 1)
        table.sends(1, b"t1")
        assert await view.next() == b"t1"
        await asyncio.to_thread(table.ends)
        assert await view.next() is None and await waiting.next() is None
        table.process()
        again = table.pictures.open("tower", 1)
        table.sends(3, b"t2")
        assert await again.next() == b"t2"
    run(page())


def test_pages_that_come_and_go_while_pictures_flow_leave_nothing_behind():
    async def page() -> None:
        table = Table().process()
        going = True

        def flow() -> None:
            while going:
                for number in range(1, 200):
                    table.sends(number, b"p" * 100)
        flowing = threading.Thread(target=flow, daemon=True)
        flowing.start()
        for number in range(300):
            views = [table.pictures.open(f"camera {number % 4}", 1) for _ in range(2)]
            await asyncio.sleep(0)
            for view in views:
                table.pictures.close(view)
        going = False
        await asyncio.to_thread(flowing.join, 10)
        assert table.pictures._views == [] and table.pictures._devices == {}
        starts, stops = ([told[1] for told in table.told if told[0] == what] for what in ("preview_start", "preview_stop"))
        assert starts == stops == list(range(1, 301))
    run(page())


def test_a_part_is_whole_with_the_next_delimiter():
    """A browser shows a picture when it reads the delimiter behind it: without it everybody would see the one before."""
    part = camera_pictures.part(b"\xff\xd8jpeg\xff\xd9")
    head, _, rest = part.partition(b"\r\n\r\n")
    assert head == b"Content-Type: image/jpeg\r\nContent-Length: 8" and rest == b"\xff\xd8jpeg\xff\xd9\r\n--picture\r\n"
    boundary = camera_pictures.CONTENT_TYPE.partition("boundary=")[2]
    assert camera_pictures.BEGIN == b"--" + boundary.encode() + b"\r\n"
