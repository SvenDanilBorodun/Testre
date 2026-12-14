# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Judge what the runtime's log sink wrote against its guarantee (spec C, C4-04 A1 rule 5; C4-05).

    python sink_report.py <stderr file> <lines emitted> <logger name>    prints the verdict, exits 1 on a violation

The records judged are ``[INFO] [<logger name>]: NNNN …`` with NNNN the record's emission index, the overflow
lines ``[WARN] [edubotics_runtime]: <n> log lines were dropped while stderr was not read``. The guarantee follows
from the sink's accounting (``edubotics_runtime.logger._Sink``): ``emit`` queues a line or counts its drop, and the
writer reads the queue's emptiness and takes the count, each in ONE critical section of the sink's lock, and every
put happens under that lock, so the emptiness the writer reads is exact. Hence:

* every emitted record is either written, in emission order, or counted in exactly one overflow line;
* an overflow line is decided at an instant the queue is empty and reports every drop counted until then, so the
  records written before it are exactly those emitted before that instant and not dropped: with ``e`` the number
  of records emitted before it, the records before it number ``e`` minus the drops reported so far, each has an
  index below ``e``, and every record after it has an index of at least ``e``;
* a drop needs a full queue, and the queue is empty at every overflow line's instant, so two overflow lines are at
  least ``QUEUE_LINES + 1`` records apart: ``n`` emitted records produce at most ``n // (QUEUE_LINES + 1)``.
"""

from __future__ import annotations

from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "engine"))
from edubotics_runtime.logger import OVERFLOW_LOGGER, QUEUE_LINES  # noqa: E402

NOTICE = re.compile(rf"^\[WARN\] \[{OVERFLOW_LOGGER}\]: (\d+) log lines were dropped while stderr was not read$")


def violations(lines: list[str], emitted: int, name: str) -> list[str]:
    """Every way ``lines`` (the sink's output, one record per item) breaks the guarantee; empty when it holds."""
    record = re.compile(rf"^\[INFO\] \[{re.escape(name)}\]: (\d{{4,}}) ")
    events = []                                  # ("record", index) or ("notice", count), in stderr's order
    found = []
    for number, line in enumerate(lines):
        if (match := record.match(line)) is not None:
            events.append(("record", int(match.group(1))))
        elif (match := NOTICE.match(line)) is not None:
            events.append(("notice", int(match.group(1))))
        else:
            found.append(f"line {number} is neither a record of {name!r} nor an overflow line: {line[:80]!r}")
    indices = [value for kind, value in events if kind == "record"]
    if any(b <= a for a, b in zip(indices, indices[1:])):
        found.append("the records are not in emission order (or one is written twice)")
    if indices and not 0 <= min(indices) <= max(indices) < emitted:
        found.append(f"a record index lies outside 0..{emitted - 1}")
    reported = 0
    notices = 0
    for position, (kind, value) in enumerate(events):
        if kind != "notice":
            continue
        notices += 1
        reported += value
        before = [v for k, v in events[:position] if k == "record"]
        after = [v for k, v in events[position + 1:] if k == "record"]
        decided_at = len(before) + reported      # the records emitted before the overflow line was decided
        if value <= 0:
            found.append(f"overflow line {notices} reports {value} lines")
        if before and max(before) >= decided_at:
            found.append(f"overflow line {notices} follows record {max(before)}, emitted after its {decided_at} "
                         "records: it was decided before the queue had drained")
        if after and min(after) < decided_at:
            found.append(f"overflow line {notices} precedes record {min(after)}, emitted before its {decided_at} "
                         "records: it reported drops counted after the queue had drained")
    if len(indices) + reported != emitted:
        found.append(f"{len(indices)} records written + {reported} reported dropped != {emitted} emitted")
    if notices > emitted // (QUEUE_LINES + 1):
        found.append(f"{notices} overflow lines for {emitted} records: at most {emitted // (QUEUE_LINES + 1)}")
    return found


def main(argv: list[str]) -> int:
    path, emitted, name = argv
    with open(path, encoding="utf-8") as handle:
        lines = handle.read().splitlines()
    found = violations(lines, int(emitted), name)
    notices = sum(1 for line in lines if NOTICE.match(line))
    print(f"{'VIOLATED' if found else 'held'}: {notices} overflow line(s); " + "; ".join(found))
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
