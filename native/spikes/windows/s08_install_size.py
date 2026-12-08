# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Spike S8 — the installed size of the stack, whole and stripped (spec B, B04; appendix proofs §3.3
S8; spec C §3.1 S7/S8).

Measures the pinned interpreter and S7's stack venv (total, the 15 largest top-level directories of
``site-packages``, ``torch/lib/*.lib`` and ``torch/include``), then copies the venv, removes
``torch/lib/*.lib`` and ``torch/include`` from the copy and runs S7's closure imports and LeRobot
writer smoke in the stripped copy. Pass: the sizes are recorded and both still pass stripped (a
failure: keep the part whose removal broke it).
"""

from __future__ import annotations

import glob
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import spike_common as sc  # noqa: E402

SPIKE = "S8"
STRIP = (("torch", "lib", "*.lib"), ("torch", "include"))


def tree_bytes(path):
    total = 0
    for dirpath, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.lstat(os.path.join(dirpath, name)).st_size
            except OSError:
                pass
    return total


def site_packages(venv):
    if sys.platform == "win32":
        return os.path.join(venv, "Lib", "site-packages")
    found = glob.glob(os.path.join(venv, "lib", "python3.*", "site-packages"))
    return found[0] if found else os.path.join(venv, "lib", "site-packages")


def largest(site, n=15):
    rows = []
    for name in os.listdir(site):
        full = os.path.join(site, name)
        rows.append((tree_bytes(full) if os.path.isdir(full) else os.path.getsize(full), name))
    rows.sort(reverse=True)
    return [{"name": name, "mb": round(size / 2**20, 1)} for size, name in rows[:n]]


def strip_targets(site):
    """The paths S8 removes from a copy: every ``torch/lib/*.lib`` file and ``torch/include``."""
    out = []
    for parts in STRIP:
        out.extend(glob.glob(os.path.join(site, *parts)))
    return sorted(out)


def mb(n):
    return round(n / 2**20, 1)


def body(spike, args, log):
    dirs = sc.stack_dirs(args.work)
    py = sc.stack_python(args.work)
    spike.check("stack_present", "S7 built the stack venv", py or "missing", py is not None)
    if py is None:
        return
    runtime = sys.base_prefix
    site = site_packages(dirs["venv"])
    targets = strip_targets(site)
    sizes = {"runtime_mb": mb(tree_bytes(runtime)), "venv_mb": mb(tree_bytes(dirs["venv"])),
             "strip_targets_mb": mb(sum(tree_bytes(t) if os.path.isdir(t) else os.path.getsize(t) for t in targets)),
             "largest": largest(site)}
    sizes["total_mb"] = round(sizes["runtime_mb"] + sizes["venv_mb"], 1)
    spike.metric("sizes", sizes)
    spike.info("sizes", f"runtime {sizes['runtime_mb']} MB + venv {sizes['venv_mb']} MB = {sizes['total_mb']} MB; "
                        f"strippable {sizes['strip_targets_mb']} MB ({len(targets)} paths)")

    log.line("copying the venv and stripping the copy")
    stripped = dirs["stripped"]
    shutil.rmtree(stripped, ignore_errors=True)
    shutil.copytree(dirs["venv"], stripped, symlinks=True)
    for t in strip_targets(site_packages(stripped)):
        if os.path.isdir(t):
            shutil.rmtree(t)
        else:
            os.remove(t)
    spike.metric("stripped_mb", mb(tree_bytes(stripped)))
    spy = sc.venv_python(stripped)

    imp = sc.run([spy, "-I", sc.probe("stack_imports.py")], timeout=900, env=sc.child_env())
    found = sc.last_json_line(imp.out) or {}
    spike.check("stripped_imports", "the closure still imports from the stripped copy",
                "all imported" if found.get("ok") else f"failed {found.get('failed')}: {imp.tail(2)}"[:380],
                bool(found.get("ok")))
    root = os.path.join(args.work, "s8-writer")
    shutil.rmtree(root, ignore_errors=True)
    ws = sc.run([spy, "-I", sc.probe("writer_smoke.py"), "--root", root], timeout=1200, env=sc.child_env())
    wf = sc.last_json_line(ws.out) or {}
    spike.check("stripped_writer_smoke", "S7's writer smoke still passes in the stripped copy",
                "ok" if wf.get("ok") else (wf.get("error") or f"no result: {ws.tail(3)}")[:380],
                bool(wf.get("ok")), (wf.get("trace") or "")[-3900:])


def main(argv=None):
    return sc.run_spike(SPIKE, __doc__.splitlines()[0], body, argv)


if __name__ == "__main__":
    sys.exit(main())
