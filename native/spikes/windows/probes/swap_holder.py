# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Probe of spike S10 (spec B, B04): a FOREIGN reader that keeps files of a dataset open — the
player, a virus scanner, Explorer's preview — while S10 swaps the dataset. Each file is opened the
way such a reader would: ``open()`` (CPython's default share mode on Windows: read and write, no
delete), PyAV's ``av.open`` for an mp4 and ``pyarrow.parquet.ParquetFile`` for a parquet. Holds them
until the stop file exists (or ``--max-s`` passes), then prints ONE JSON line.

    python swap_holder.py --hold <file> [--hold <file> ...] --ready <file> --stop <file> [--max-s 600]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time


def open_like_a_reader(path):
    held = []
    with_python = open(path, "rb")                       # noqa: SIM115 - held on purpose
    held.append(("open", with_python))
    if path.endswith(".mp4"):
        import av
        held.append(("av.open", av.open(path)))
    elif path.endswith(".parquet"):
        import pyarrow.parquet as pq
        held.append(("pyarrow.ParquetFile", pq.ParquetFile(path)))
    return held


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--hold", action="append", required=True)
    p.add_argument("--ready", required=True)
    p.add_argument("--stop", required=True)
    p.add_argument("--max-s", type=float, default=600.0)
    a = p.parse_args()
    held, opened, errors = [], [], {}
    for path in a.hold:
        try:
            for kind, obj in open_like_a_reader(path):
                held.append(obj)
                opened.append({"path": os.path.basename(path), "how": kind})
        except Exception as exc:  # noqa: BLE001 - recorded
            errors[path] = f"{type(exc).__name__}: {exc}"[:200]
    with open(a.ready, "w", encoding="utf-8") as fh:
        fh.write("ready")
    deadline = time.monotonic() + a.max_s
    while not os.path.exists(a.stop) and time.monotonic() < deadline:
        time.sleep(0.05)
    print(json.dumps({"opened": opened, "errors": errors, "held_s_max": a.max_s,
                      "stopped_by": "stop file" if os.path.exists(a.stop) else "max_s"}), flush=True)
    for obj in held:
        try:
            obj.close()
        except Exception:  # noqa: BLE001
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
