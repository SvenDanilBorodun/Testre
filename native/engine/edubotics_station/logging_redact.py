# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""No text of a request in any log line (spec C, C4-07 acceptance 5; Appendix 4 B2).

A Daten URL holds a 30-minute link token in its path, the window's first URL the one-time key, a request's head the
session. The station's own lines never quote a request. Its libraries' do - aiohttp logs up to 100 bytes of a head it
refuses, and an error's text carries the URL it was about -, so ``install`` gives the root logger ONE handler that
writes a record as where it was logged and what kind of error it holds (with the system's number for it), never its
message, its arguments or the error's text: there is then nothing to find and replace, and no spelling to miss.
"""

from __future__ import annotations

import logging
from pathlib import Path
import traceback

from edubotics_runtime.logger import Logger

_LOGGER = Logger("edubotics_station")


class _WhereAndWhat(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        line = f"{record.name}: {record.filename}:{record.lineno}"
        error = record.exc_info[1] if record.exc_info else None
        if error is not None:
            frames = traceback.extract_tb(error.__traceback__)
            raised = f" at {Path(frames[-1].filename).name}:{frames[-1].lineno}" if frames else ""
            number = getattr(error, "winerror", None) or getattr(error, "errno", None)
            line += f" {type(error).__name__}{f' {number}' if isinstance(number, int) else ''}{raised}"
        if record.levelno >= logging.ERROR:
            _LOGGER.error(line)
        elif record.levelno >= logging.WARNING:
            _LOGGER.warning(line)


def install() -> None:
    """Every library's records from now on, Python's own warnings included."""
    logging.getLogger().addHandler(_WhereAndWhat())
    logging.captureWarnings(True)
