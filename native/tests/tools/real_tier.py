# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The robot tier as its own process, with the arm link's end of its pipe in the test's hands, and a page on its rosbridge
(spec C, C4-09)."""

from __future__ import annotations

import asyncio
import itertools
import json
from pathlib import Path
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import family  # noqa: E402
import product_path  # noqa: E402
from edubotics_proc import channel, internal_zone, spawn  # noqa: E402

SECRET = "aB3_" + "x" * 39 + "-Z9"
WITHIN_S = 120.0                 # the tier was ready after 2.6 s on a workstation
TASK_STATUS = "physical_ai_interfaces/msg/TaskStatus"


class Page:
    """A page on a rosbridge: it hears what the arm's card shows, and presses."""

    HEARS = (("/edubotics/activation_state", "std_msgs/msg/String"), ("/task/status", TASK_STATUS))

    def __init__(self) -> None:
        self.heard: dict = {}
        self.heard_at: dict = {}                 # beside it: when
        self._ids = itertools.count()
        self.answers: dict = {}
        self._loop = asyncio.new_event_loop()
        self._socket = None

    def until(self, there, within_s: float = WITHIN_S):
        end = time.monotonic() + within_s
        while not (found := there()):
            assert time.monotonic() < end and self.is_there(), self.tells()
            time.sleep(0.005)
        return found

    def is_there(self) -> bool:
        return True

    def tells(self) -> str:
        return "\n".join(map(str, self.heard.values()))[-6000:]

    def opens(self, url: str, headers: dict) -> None:
        self._thread = threading.Thread(target=self._loop.run_until_complete, args=(self._page(url, headers),), daemon=True, name="page")
        self._thread.start()
        self.until(lambda: self._socket)
        for topic, kind in self.HEARS:
            self.subscribes(topic, kind)

    def subscribes(self, topic: str, kind: str) -> None:
        self._send({"op": "subscribe", "topic": topic, "type": kind})

    async def _page(self, url: str, headers: dict) -> None:
        import aiohttp

        async with aiohttp.ClientSession() as session:
            async with session.ws_connect(url, max_msg_size=0, headers=headers) as self._socket:
                async for message in self._socket:
                    said = json.loads(message.data)
                    if said["op"] == "service_response":
                        self.answers[said["id"]] = said["values"]
                    else:
                        self.heard_at.setdefault(said["topic"], []).append(time.monotonic())
                        self.heard.setdefault(said["topic"], []).append(said["msg"])

    def close(self) -> None:
        if self._loop.is_running():              # else the other end is gone, and the page went with it
            asyncio.run_coroutine_threadsafe(self._socket.close(), self._loop)
        self._thread.join(10)
        self._loop.close()

    def _send(self, message: dict) -> None:
        asyncio.run_coroutine_threadsafe(self._socket.send_str(json.dumps(message)), self._loop).result(10)

    def ask(self, service: str, **args) -> str:
        """The question's number; ``answered`` waits for it."""
        number = f"q{next(self._ids)}"
        self._send({"op": "call_service", "service": service, "args": args, "id": number})
        return number

    def answered(self, number: str, within_s: float = 15.0) -> dict:
        self.until(lambda: number in self.answers, within_s)
        return self.answers[number]

    def call(self, service: str, **args) -> dict:
        return self.answered(self.ask(service, **args))

    def cards(self) -> list:
        """What the activation's card has shown so far, the newest last."""
        return [json.loads(said["data"]) for said in self.heard.get("/edubotics/activation_state", [])]

    def state(self, wanted: str, within_s: float = 15.0) -> dict:
        return self.until(lambda: (cards := self.cards()) and cards[-1]["state"] == wanted and cards[-1], within_s)

    def notices(self) -> list:
        return [said["error"] for said in self.heard.get("/task/status", []) if said["error"]]


class RealTier(Page):
    """``with RealTier(connection, environment) as tier``: it is ready and the page is connected. ``before``: a statement
    the tier's Python runs first. ``preamble``: it takes pictures, from whoever knows this."""

    def __init__(self, connection, environment: dict, *, before: str = "", asked_for: bool = True, preamble=None) -> None:
        super().__init__()
        self.parent, end = channel.pair()
        ends = ["--control", str(end.number), "--arm-link", str(connection.fileno()), *(["--asked-for"] if asked_for else [])]
        code = product_path.CODE + f"{before}\nfrom edubotics_robot.__main__ import main\nsys.exit(main())"
        self.process = spawn.spawn_child(spawn.python_argv("-c", code, *ends),
                                         inherit_handles=[end.number, connection.fileno()], env=environment,
                                         stdin_lines=[SECRET, *([preamble] if preamble else [])])
        end.close()
        connection.close()                       # as the station does: whoever keeps an end never sees the other die
        self.log: list = []
        self.events: list = []
        for stream in (self.process.stdout, self.process.stderr):
            threading.Thread(target=self._pump, args=(stream,), daemon=True).start()
        threading.Thread(target=self._listen, daemon=True).start()

    def _pump(self, stream) -> None:
        for line in stream:
            if not line.startswith(b"objc["):    # macOS on two copies of ffmpeg's library, a page long
                self.log.append(line.decode("utf-8", "replace").rstrip())

    def _listen(self) -> None:
        for line in self.parent.lines():
            self.events.append({"at": time.monotonic(), **json.loads(line)})

    def is_there(self) -> bool:
        return self.process.poll() is None

    def tells(self) -> str:
        return "\n".join([f"exit {self.process.poll()}", *self.log[-15:], *map(str, self.events[-3:]), *map(str, list(self.heard.values()))])[-6000:]

    def said(self, event: str) -> list:
        return [said for said in list(self.events) if said["event"] == event]

    def __enter__(self) -> "RealTier":
        try:
            port = self.until(lambda: self.said("ready"))[0]["internal_port"]
            self.opens(f"ws://127.0.0.1:{port}{internal_zone.ROSBRIDGE_PATH}", {internal_zone.HEADER: SECRET})
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *exc) -> None:
        if self.process.poll() is None:
            self.parent.send("shutdown")
            try:
                self.process.wait(30)
            finally:
                if self.process.poll() is None:
                    family.end(self.process.pid)
                self.process.wait(30)
        self.parent.close()

    def dies(self) -> None:
        family.end(self.process.pid)
