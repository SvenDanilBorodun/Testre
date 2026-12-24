# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The robot tier as its own process, with the arm link's end of its pipe in the test's hands, and a page on its rosbridge
(spec C, C4-09)."""

from __future__ import annotations

import asyncio
import contextlib
import itertools
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import threading
import time

ENGINE = Path(__file__).resolve().parents[2] / "engine"
if str(ENGINE) not in sys.path:
    sys.path.insert(0, str(ENGINE))
from edubotics_proc import channel, internal_zone, spawn  # noqa: E402

SECRET = "aB3_" + "x" * 39 + "-Z9"
WITHIN_S = 120.0                 # the tier was ready after 2.6 s on a workstation


class RealTier:
    """``with RealTier(connection, environment) as tier``: it is ready and the page is connected. ``before``: a statement
    the tier's Python runs first."""

    def __init__(self, connection, environment: dict, *, before: str = "") -> None:
        self.parent, end = channel.pair()
        ends = ["--control", str(end.number), "--arm-link", str(connection.fileno())]
        code = f"import sys; sys.path[:0] = {[str(ENGINE.parent / name) for name in ('engine', 'armlink', 'protocol')]!r}\n" \
               f"{before}\nfrom edubotics_robot.__main__ import main\nsys.exit(main())"
        self.process = spawn.spawn_child(spawn.python_argv("-c", code, *ends),
                                         inherit_handles=[end.number, connection.fileno()], env=environment,
                                         stdin_lines=[SECRET])
        end.close()
        connection.close()                       # as the station does: whoever keeps an end never sees the other die
        self.log: list = []
        self.events: list = []
        self.heard: dict = {}
        for stream in (self.process.stdout, self.process.stderr):
            threading.Thread(target=self._pump, args=(stream,), daemon=True).start()
        threading.Thread(target=self._listen, daemon=True).start()
        self._ids = itertools.count()
        self._answers: dict = {}
        self._loop = asyncio.new_event_loop()
        self._socket = None

    def _pump(self, stream) -> None:
        for line in stream:
            if not line.startswith(b"objc["):    # macOS on two copies of ffmpeg's library, a page long
                self.log.append(line.decode("utf-8", "replace").rstrip())

    def _listen(self) -> None:
        for line in self.parent.lines():
            self.events.append({"at": time.monotonic(), **json.loads(line)})

    def until(self, there, within_s: float = WITHIN_S):
        end = time.monotonic() + within_s
        while not (found := there()):
            assert time.monotonic() < end and self.process.poll() is None, "\n".join(
                [f"exit {self.process.poll()}", *self.log[-15:], *map(str, self.events[-3:]), *map(str, list(self.heard.values()))])[-6000:]
            time.sleep(0.005)
        return found

    def said(self, event: str) -> list:
        return [said for said in list(self.events) if said["event"] == event]

    def __enter__(self) -> "RealTier":
        try:
            port = self.until(lambda: self.said("ready"))[0]["internal_port"]
            threading.Thread(target=self._loop.run_until_complete, args=(self._page(port),), daemon=True).start()
            self.until(lambda: self._socket)
            for topic, kind in (("/edubotics/activation_state", "std_msgs/msg/String"), ("/task/status", TASK_STATUS)):
                self._send({"op": "subscribe", "topic": topic, "type": kind})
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
                self.process.kill()
                self.process.wait(30)
        self.parent.close()

    def dies(self) -> None:
        """Killed, as by the task manager. Windows' job ends what it had started; here that is this method's to do."""
        started = subprocess.run(["pgrep", "-P", str(self.process.pid)], capture_output=True, text=True).stdout.split()
        self.process.kill()
        for pid in started:
            with contextlib.suppress(ProcessLookupError):
                os.kill(int(pid), signal.SIGKILL)

    # ── the page ───────────────────────────────────────────────────────────
    async def _page(self, port: int) -> None:
        import aiohttp

        async with aiohttp.ClientSession() as session:
            async with session.ws_connect(f"ws://127.0.0.1:{port}{internal_zone.ROSBRIDGE_PATH}", max_msg_size=0,
                                          headers={internal_zone.HEADER: SECRET}) as self._socket:
                async for message in self._socket:
                    said = json.loads(message.data)
                    if said["op"] == "service_response":
                        self._answers[said["id"]] = said["values"]
                    else:
                        self.heard.setdefault(said["topic"], []).append(said["msg"])

    def _send(self, message: dict) -> None:
        asyncio.run_coroutine_threadsafe(self._socket.send_str(json.dumps(message)), self._loop).result(10)

    def ask(self, service: str, **args) -> str:
        """The question's number; ``answered`` waits for it."""
        number = f"q{next(self._ids)}"
        self._send({"op": "call_service", "service": service, "args": args, "id": number})
        return number

    def answered(self, number: str, within_s: float = 15.0) -> dict:
        self.until(lambda: number in self._answers, within_s)
        return self._answers[number]

    def call(self, service: str, **args) -> dict:
        return self.answered(self.ask(service, **args))

    def state(self, wanted: str, within_s: float = 15.0) -> dict:
        def there():
            states = self.heard.get("/edubotics/activation_state")
            return states and (now := json.loads(states[-1]["data"]))["state"] == wanted and now
        return self.until(there, within_s)

    def notices(self) -> list:
        return [said["error"] for said in self.heard.get("/task/status", []) if said["error"]]


TASK_STATUS = "physical_ai_interfaces/msg/TaskStatus"
