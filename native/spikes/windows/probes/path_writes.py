# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Probe of spike S9 (spec B, B04): write a parquet file (pyarrow) and a short mp4 (PyAV, libx264)
into each given directory, read both back and compare. A write that fails must fail cleanly: no
partial file left behind. Prints ONE JSON line; exit 0 always (the verdict is the driver's).

    python path_writes.py --dir <d1> [--dir <d2> ...]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import traceback

FRAMES, H, W = 10, 64, 96


def parquet_roundtrip(folder):
    import pyarrow as pa
    import pyarrow.parquet as pq
    path = os.path.join(folder, "data", "chunk-000", "file-000.parquet")
    table = pa.table({"frame_index": list(range(FRAMES)), "value": [i * 0.5 for i in range(FRAMES)]})
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        pq.write_table(table, path)
        back = pq.read_table(path)
        return {"path_len": len(path), "ok": back.equals(table)}
    except Exception as exc:  # noqa: BLE001 - the failure is the result
        return {"path_len": len(path), "ok": False, "error": f"{type(exc).__name__}: {exc}"[:300],
                "left_behind": os.path.exists(path)}


def mp4_roundtrip(folder):
    import av
    import numpy as np
    path = os.path.join(folder, "videos", "observation.images.scene", "chunk-000", "file-000.mp4")
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with av.open(path, "w") as out:
            stream = out.add_stream("libx264", rate=30)
            stream.width, stream.height, stream.pix_fmt = W, H, "yuv420p"
            for i in range(FRAMES):
                img = np.full((H, W, 3), 20 + 20 * i, dtype=np.uint8)
                for packet in stream.encode(av.VideoFrame.from_ndarray(img, format="rgb24")):
                    out.mux(packet)
            for packet in stream.encode():
                out.mux(packet)
        with av.open(path) as inp:
            frames = [f.to_ndarray(format="rgb24") for f in inp.decode(video=0)]
        levels = [int(f.mean()) for f in frames]
        good = len(frames) == FRAMES and all(abs(levels[i] - (20 + 20 * i)) <= 3 for i in range(FRAMES))
        return {"path_len": len(path), "ok": good, "frames": len(frames)}
    except Exception as exc:  # noqa: BLE001
        return {"path_len": len(path), "ok": False, "error": f"{type(exc).__name__}: {exc}"[:300],
                "left_behind": os.path.exists(path)}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--dir", action="append", required=True)
    a = p.parse_args()
    out = {}
    for folder in a.dir:
        try:
            out[folder] = {"parquet": parquet_roundtrip(folder), "mp4": mp4_roundtrip(folder)}
        except Exception:  # noqa: BLE001
            out[folder] = {"error": traceback.format_exc()[-800:]}
    print(json.dumps(out), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
