# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The robot tier's end of its control channel (spec C, C4-05; Appendix 4 B1.3).

The station talks to the robot tier over one inherited duplex pipe (``edubotics_proc.channel``), JSON lines both
ways. The runtime's ``ControlChannel`` (``edubotics_runtime.shutdown``) is the pipe's ONE reader: ``attach`` hands
it the stream before ``main()`` runs, so the node's ``rclpy.init()`` starts reading it; ``shutdown``, and the end
of the stream (the station is gone), shut the context down there, and every other event comes to ``_on_event``
here. The lines reach the runtime through ``_watched``, which sets ``stopped`` before the runtime acts on such a
stop, so the tier can tell a boot the station ended from one that failed (``__main__``). Otherwise this module
only writes: ``send`` from any thread.

``ready {internal_port, ingest_port}`` goes out once, when the node is up - constructed and added to its executor.
The node file's ``main()`` is not edited and the runtime announces no node, so a watcher reads the context's node
table (``Context.find_node``, runtime-only, Appendix 1 A1 rule 4) every ``READY_POLL_S`` until the node has its
executor (the vendored ``add_node`` sets it after the constructor returned); it sends nothing when the context went
down first. Both ports are ``None`` until filled: ``__main__`` sets ``internal_port`` (the internal HTTP server,
C4-06) before the boot; ``before_ready`` (``bootstrap``'s, the camera ingest, C4-10) sets ``ingest_port`` in that moment, on
this thread: a node needs the context that ``main()`` makes. A tier whose ingest does not start is ready all the same, without
a port and with a German line.

Whoever handles an event of the station's names himself for it (``on``): ``leader`` (C5-02), a student's press. ``orderly_end``
(C5-04) and ``session_end`` (C4-12) have nobody yet: each is logged and changes nothing.
"""

from __future__ import annotations

import json
import threading
import time

from edubotics_proc.channel import Channel
from edubotics_runtime.logger import Logger

READY_POLL_S = 0.02
NO_PICTURES_DE = ("Der Roboter bekommt gerade keine Kamerabilder. Bitte die Umgebung stoppen und noch einmal starten. Hilft das "
                  "nicht, bitte den PC neu starten.")
_LOGGER = Logger("edubotics_robot")


class Control:
    """The robot tier's end of its control channel."""

    def __init__(self, channel: Channel) -> None:
        self._channel = channel
        self.ready_fields = {"internal_port": None, "ingest_port": None}
        self._handlers: dict = {}
        self.stopped = threading.Event()      # a stop was asked for: ``shutdown``, the station's end, ``end_tier``

    @classmethod
    def from_handle(cls, number: int) -> "Control":
        """The end this process inherited as ``--control <number>`` (``ChannelError`` when it is none)."""
        return cls(Channel.from_handle(number))

    def attach(self, node_name: str, before_ready=lambda: None) -> None:
        """Before the node's ``main()``: the runtime reads the channel from ``rclpy.init()`` on, and ``ready`` goes
        out once the node called ``node_name`` is up and ``before_ready`` was called."""
        from edubotics_runtime import shutdown

        shutdown.configure(self._watched(self._channel.lines()), self._on_event)
        threading.Thread(target=self._announce_ready, args=(node_name, before_ready), daemon=True,
                         name="edubotics-ready").start()

    def on(self, event: str, handler) -> None:
        """``handler(the event)``, on the thread that also brings the stop: it waits for nothing."""
        self._handlers[event] = handler

    def end_tier(self) -> bool:
        """The tier's own end, as the station's ``shutdown`` would end it; ``False`` before the node's ``rclpy.init()``
        and after a stop: there is no context to shut down."""
        from edubotics_runtime.context import get_default_context

        context = get_default_context()
        if not context.ok():
            return False
        self.stopped.set()
        context.try_shutdown()
        return True

    def send(self, event: str, **fields) -> None:
        """Send one event to the station; a station that is gone is logged (its end of the stream stops the tier)."""
        try:
            self._channel.send(event, **fields)
        except OSError as error:
            _LOGGER.warning(f"control channel: {event!r} was not sent, the station is gone ({error!r})")

    def _announce_ready(self, node_name: str, before_ready) -> None:
        from edubotics_runtime.context import get_default_context

        initialised = False
        while True:
            context = get_default_context()
            if context.ok():
                initialised = True
                node = context.find_node(node_name)
                if node is not None and node.executor is not None:
                    try:
                        before_ready()
                    except Exception as error:   # noqa: BLE001 - the arm works without a camera
                        _LOGGER.error(f"the camera ingest did not start ({type(error).__name__}: {error})")
                        _LOGGER.error("[FEHLER] " + NO_PICTURES_DE)
                    self.send("ready", **self.ready_fields)
                    return
            elif initialised:
                return                               # the context went down before the node was up
            time.sleep(READY_POLL_S)

    def _watched(self, lines):
        """``lines`` as the runtime reads them; ``stopped`` is set before it receives ``shutdown`` or the end."""
        for raw in lines:
            if _names_shutdown(raw):
                self.stopped.set()
            yield raw
        self.stopped.set()

    def _on_event(self, event: dict) -> None:
        if (handler := self._handlers.get(event.get("event"))) is not None:
            handler(event)
        else:
            _LOGGER.warning(f"control channel: the event {event.get('event')!r} is not handled by this robot tier")


def _names_shutdown(raw: bytes) -> bool:
    try:
        event = json.loads(raw)
    except ValueError:
        return False
    return isinstance(event, dict) and event.get("event") == "shutdown"
