# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A test gives its stand-in children new orders while they read the old ones (``station_children.Stage``). On Windows that is a
refusal now and then, and it turned a run red that had nothing to do with it (run of 20ec41f1, 2026-12-24)."""

from __future__ import annotations

import os
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent / "tools"))
import station_children  # noqa: E402

HELD_S = 0.5


@pytest.mark.windows
def test_an_order_waits_until_the_child_has_read(tmp_path):
    stage = station_children.Stage(tmp_path)
    stage.order(robot={"hangs": True})
    orders = tmp_path / "orders.json"
    reads = open(orders, encoding="utf-8")
    (tmp_path / "other").write_text("{}", "utf-8")
    with pytest.raises(PermissionError):
        os.replace(tmp_path / "other", orders)                        # so Windows does refuse it, and the next line meets that
    threading.Timer(HELD_S, reads.close).start()
    begun = time.monotonic()
    stage.order(robot={"hangs": False})
    assert HELD_S / 2 < time.monotonic() - begun < 10 and stage.orders() == {"robot": {"hangs": False}}


@pytest.mark.windows
def test_many_orders_beside_a_child_that_reads_all_the_time(tmp_path):
    stage, over, read = station_children.Stage(tmp_path), threading.Event(), []
    stage.order(robot={"number": 0})

    def child():
        while not over.is_set():
            read.append(stage.orders()["robot"]["number"])
    reader = threading.Thread(target=child, daemon=True)
    reader.start()
    for number in range(1, 301):
        stage.order(robot={"number": number})
    over.set()
    reader.join(30)
    assert not reader.is_alive() and read == sorted(read) and len(set(read)) > 10, "each read whole orders, none older ones"


@pytest.mark.depsfree
def test_it_waits_on_windows_alone_and_not_for_ever(monkeypatch):
    refused = []

    def refuses(times):
        def call():
            refused.append(time.monotonic())
            if len(refused) <= times:
                raise PermissionError(13, "Access is denied")
            return "done"
        refused.clear()
        return call
    with pytest.raises(PermissionError):
        monkeypatch.setattr(station_children, "os", SimpleNamespace(name="posix"))
        station_children.in_turn(refuses(1))
    assert len(refused) == 1, "elsewhere it is a missing right, said at once"
    monkeypatch.setattr(station_children, "os", SimpleNamespace(name="nt"))
    assert station_children.in_turn(refuses(3)) == "done"
    with pytest.raises(PermissionError):
        station_children.in_turn(refuses(10_000), within_s=0.05)
