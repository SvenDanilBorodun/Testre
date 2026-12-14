# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The robot tier's stop: the parent's control channel shuts the context down (spec C, C4-04; Appendix 1 R14).

On ROS a SIGINT shuts the context down; the native robot tier has no console and gets no signal. Its parent
talks to it over a control channel, JSON lines, one object per line with an ``event`` key (Appendix 4 B1.3).
``configure(stream, on_event)`` names the channel before ``main()`` runs (C4-05's bootstrap); the next
``rclpy.init()`` of the default context starts ``ControlChannel`` on it. ``shutdown``, and the end of the stream
(the parent is gone), shut the context down: every ``spin()`` and ``spin_once()`` then ends exactly as under
rclpy, judged by ``ros_shutdown.ended_by_shutdown`` (IDEA-C1 condition c). Any other event goes to
``on_event`` (the robot tier's own events, C4-05); a line that is not such an object is logged and skipped.

The runtime installs no signal handler: a SIGINT reaches whatever handler the process has (``main()`` sets
``SIG_DFL``), which is not how the product stops (INTENTIONAL, ``native-engine.md``).
"""

from __future__ import annotations

import json
import threading

from edubotics_runtime.logger import Logger

_LOGGER = Logger("edubotics_runtime")
_configured = None


def configure(stream, on_event=None) -> None:
    """Read the control channel from the binary ``stream`` once the default context is initialised."""
    global _configured
    _configured = (stream, on_event)


def start_for(context) -> None:
    """Start the configured channel for ``context`` (``rclpy.init()`` of the default context calls this)."""
    global _configured
    if _configured is not None:
        stream, on_event = _configured
        _configured = None
        ControlChannel(stream, context, on_event).start()


class ControlChannel(threading.Thread):
    """Reads the parent's events; ``shutdown`` or the stream's end shuts ``context`` down."""

    def __init__(self, stream, context, on_event=None) -> None:
        super().__init__(daemon=True, name="edubotics-control")
        self._stream = stream
        self._context = context
        self._on_event = on_event

    def run(self) -> None:
        for raw in self._stream:
            try:
                event = json.loads(raw)
                name = event["event"]
            except (ValueError, TypeError, KeyError):
                _LOGGER.error(f"control channel: a line that is no event was skipped: {raw[:200]!r}")
                continue
            if name == "shutdown":
                break
            if self._on_event is not None:
                try:
                    self._on_event(event)
                except Exception as error:  # noqa: BLE001 - the channel must keep reading for the stop
                    _LOGGER.error(f"control channel: the handler of {name!r} failed: {error!r}")
            else:
                _LOGGER.warning(f"control channel: the event {name!r} has no handler")
        self._context.try_shutdown()
