# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Probe of spike S10 (spec B, B04): N dataset swaps while a foreign reader holds one mp4 and one
parquet of the dataset open (``swap_holder.py``), in two shapes, each after every attempt checked for
data loss — the dataset must be the old copy or the new one, complete, never missing or mixed.

``rename``: today's swap, ``hub_sync.swap_in`` (read-only use of the server's module): the target
renamed to its bak, the tmp copy renamed into place, the bak removed; ``hub_sync.recover`` after a
failure, as the node's boot recovery would. NTFS refuses a directory rename while a file inside is
open (spec C §3.1 S10 expects exactly that); the question is whether anything is lost.
``generation``: spec C's default — each copy is a directory ``gen-<n>`` and ``CURRENT`` names the
live one, replaced with ``os.replace``; an old generation is deleted when nothing holds it.

    python swap_loop.py --base <dir> --mode rename|generation --swaps 200
Prints ONE JSON line; exit 0 always (the verdict is the driver's).
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
import traceback

FILES = {"meta/info.json": b'{"codebase_version": "v3.0"}\n',
         "data/chunk-000/file-000.parquet": None,
         "videos/observation.images.scene/chunk-000/file-000.mp4": None}
HELD = ("data/chunk-000/file-000.parquet", "videos/observation.images.scene/chunk-000/file-000.mp4")


def build_template(folder):
    """A small dataset tree whose parquet and mp4 really are what their names say."""
    import av
    import numpy as np
    import pyarrow as pa
    import pyarrow.parquet as pq
    for rel, content in FILES.items():
        path = os.path.join(folder, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        if content is not None:
            with open(path, "wb") as fh:
                fh.write(content)
    pq.write_table(pa.table({"frame_index": list(range(30))}),
                   os.path.join(folder, "data", "chunk-000", "file-000.parquet"))
    mp4 = os.path.join(folder, "videos", "observation.images.scene", "chunk-000", "file-000.mp4")
    with av.open(mp4, "w") as out:
        st = out.add_stream("libx264", rate=30)
        st.width, st.height, st.pix_fmt = 64, 48, "yuv420p"
        for i in range(30):
            for pkt in st.encode(av.VideoFrame.from_ndarray(np.full((48, 64, 3), i * 8, dtype=np.uint8),
                                                            format="rgb24")):
                out.mux(pkt)
        for pkt in st.encode():
            out.mux(pkt)


def digest(folder):
    """Hash of every file under ``folder`` except ``gen.txt`` (the generation stamp)."""
    h = hashlib.sha256()
    for dirpath, dirs, files in os.walk(folder):
        dirs.sort()
        for name in sorted(files):
            if name == "gen.txt":
                continue
            path = os.path.join(dirpath, name)
            h.update(os.path.relpath(path, folder).replace("\\", "/").encode())
            with open(path, "rb") as fh:
                h.update(fh.read())
    return h.hexdigest()


def stamp(folder):
    try:
        with open(os.path.join(folder, "gen.txt"), encoding="utf-8") as fh:
            return int(fh.read().strip())
    except (OSError, ValueError):
        return None


def fresh_copy(template, dst, gen):
    shutil.copytree(template, dst)
    with open(os.path.join(dst, "gen.txt"), "w", encoding="utf-8") as fh:
        fh.write(str(gen))


def error_key(exc):
    return f"{type(exc).__name__}/{getattr(exc, 'winerror', None) or getattr(exc, 'errno', None)}"


def start_holder(paths, base):
    ready, stop = os.path.join(base, "holder.ready"), os.path.join(base, "holder.stop")
    for f in (ready, stop):
        if os.path.exists(f):
            os.remove(f)
    args = [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)), "swap_holder.py"),
            "--ready", ready, "--stop", stop]
    for p in paths:
        args += ["--hold", p]
    proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
    deadline = time.monotonic() + 60
    while not os.path.exists(ready) and time.monotonic() < deadline and proc.poll() is None:
        time.sleep(0.05)
    return proc, stop


def stop_holder(proc, stop):
    with open(stop, "w", encoding="utf-8") as fh:
        fh.write("stop")
    out = proc.communicate(timeout=60)[0]
    for line in reversed(out.strip().splitlines()):
        if line.startswith("{"):
            return json.loads(line)
    return {"error": "holder gave no result"}


def run_rename(base, swaps):
    import physical_ai_server.data_processing.hub_sync as H
    template = os.path.join(base, "template")
    ns = os.path.join(base, "ns")
    target = os.path.join(ns, "ds")
    build_template(template)
    os.makedirs(ns, exist_ok=True)
    fresh_copy(template, target, 0)
    want = digest(template)
    holder, stop = start_holder([os.path.join(target, *h.split("/")) for h in HELD], base)
    res = {"mode": "rename", "swaps": swaps, "ok_swaps": 0, "failed_swaps": 0, "errors": {}, "data_loss": 0,
           "loss_examples": [], "leftovers_max": 0, "recover_errors": 0}
    current = 0
    try:
        for i in range(1, swaps + 1):
            tmp = target + ".tmp_edit"
            shutil.rmtree(tmp, ignore_errors=True)
            fresh_copy(template, tmp, i)
            try:
                H.swap_in(tmp, target, None, ".tmp_edit", ".bak_edit")
                res["ok_swaps"] += 1
                current = i
            except Exception as exc:  # noqa: BLE001 - a refused swap is the expected Windows result
                res["failed_swaps"] += 1
                key = error_key(exc)
                res["errors"][key] = res["errors"].get(key, 0) + 1
                try:
                    H.recover(target)
                except Exception:  # noqa: BLE001
                    res["recover_errors"] += 1
            g = stamp(target)
            if not os.path.isdir(target) or g not in (current, i) or digest(target) != want:
                res["data_loss"] += 1
                if len(res["loss_examples"]) < 5:
                    res["loss_examples"].append({"swap": i, "exists": os.path.isdir(target), "stamp": g})
            else:
                current = g
            left = [n for n in os.listdir(ns) if n.startswith("ds.")]
            res["leftovers_max"] = max(res["leftovers_max"], len(left))
        res["leftovers_end"] = sorted(n for n in os.listdir(ns) if n.startswith("ds."))
    finally:
        res["holder"] = stop_holder(holder, stop)
    return res


def run_generation(base, swaps):
    template = os.path.join(base, "template")
    ds = os.path.join(base, "gen-ds")
    build_template(template)
    os.makedirs(ds, exist_ok=True)
    fresh_copy(template, os.path.join(ds, "gen-0"), 0)
    pointer = os.path.join(ds, "CURRENT")
    with open(pointer, "w", encoding="utf-8") as fh:
        fh.write("gen-0")
    want = digest(template)
    holder, stop = start_holder([os.path.join(ds, "gen-0", *h.split("/")) for h in HELD], base)
    res = {"mode": "generation", "swaps": swaps, "ok_swaps": 0, "failed_swaps": 0, "errors": {}, "data_loss": 0,
           "loss_examples": [], "deferred_deletes_max": 0, "delete_errors": {}}
    try:
        for i in range(1, swaps + 1):
            gen = f"gen-{i}"
            fresh_copy(template, os.path.join(ds, gen), i)
            try:
                with open(pointer + ".tmp", "w", encoding="utf-8") as fh:
                    fh.write(gen)
                os.replace(pointer + ".tmp", pointer)
                res["ok_swaps"] += 1
            except Exception as exc:  # noqa: BLE001
                res["failed_swaps"] += 1
                key = error_key(exc)
                res["errors"][key] = res["errors"].get(key, 0) + 1
            with open(pointer, encoding="utf-8") as fh:
                live = fh.read().strip()
            live_dir = os.path.join(ds, live)
            if stamp(live_dir) is None or digest(live_dir) != want:
                res["data_loss"] += 1
                if len(res["loss_examples"]) < 5:
                    res["loss_examples"].append({"swap": i, "live": live})
            deferred = 0
            for name in os.listdir(ds):
                if name.startswith("gen-") and name != live:
                    try:
                        shutil.rmtree(os.path.join(ds, name))
                    except OSError as exc:
                        deferred += 1
                        key = error_key(exc)
                        res["delete_errors"][key] = res["delete_errors"].get(key, 0) + 1
            res["deferred_deletes_max"] = max(res["deferred_deletes_max"], deferred)
    finally:
        res["holder"] = stop_holder(holder, stop)
    return res


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--base", required=True)
    p.add_argument("--mode", choices=["rename", "generation"], required=True)
    p.add_argument("--swaps", type=int, default=200)
    a = p.parse_args()
    shutil.rmtree(a.base, ignore_errors=True)
    os.makedirs(a.base, exist_ok=True)
    t = time.monotonic()
    try:
        out = run_rename(a.base, a.swaps) if a.mode == "rename" else run_generation(a.base, a.swaps)
    except Exception as exc:  # noqa: BLE001
        out = {"mode": a.mode, "error": f"{type(exc).__name__}: {exc}", "trace": traceback.format_exc()[-2000:]}
    out["seconds"] = round(time.monotonic() - t, 2)
    print(json.dumps(out), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
