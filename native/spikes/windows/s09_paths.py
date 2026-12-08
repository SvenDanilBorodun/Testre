# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Spike S9 — Windows paths against the dataset confinement (spec B, B04; appendix proofs §3.3 S9).

``dataset_paths.confine`` (read-only use of the server's own module, loaded by file path) judges a
table of Windows path shapes: drive-relative ``C:foo``, the ``\\\\?\\`` prefix, the ``NUL`` device,
an alternate data stream ``file.mp4:stream``, 8.3 short names, junctions made with ``mklink /J``
(no privilege needed), trailing dots and spaces, a loopback UNC path, ``..``, and a 250-character
root. Each case says where the path really LANDS (``inside`` the root or not); a case that lands
outside and is ACCEPTED fails (a test case for spec C's fix), a case that lands inside and is
refused is recorded (a false refusal, harmless). Then pyarrow and PyAV write and read back a
dataset's two file kinds under the 250-character root and under a path with umlauts, in S7's stack
(a MAX_PATH failure: spec C's short root ``%LOCALAPPDATA%\\EB\\d`` plus a name-length guard).
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import spike_common as sc  # noqa: E402

SPIKE = "S9"
IS_WINDOWS = sys.platform == "win32"
LONG_ROOT_LEN = 250


def load_dataset_paths():
    spec = importlib.util.spec_from_file_location("eb_spike_dataset_paths", sc.reference("DATASET_PATHS"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def short_name(path):  # pragma: no cover - Windows only
    import ctypes
    buf = ctypes.create_unicode_buffer(1024)
    n = ctypes.windll.kernel32.GetShortPathNameW(path, buf, 1024)
    return buf.value if n else None


def junction(link, target):  # pragma: no cover - Windows only
    res = subprocess.run(["cmd", "/c", "mklink", "/J", link, target], capture_output=True, text=True,
                         errors="replace")
    return res.returncode == 0, (res.stdout + res.stderr).strip()[:200]


def long_paths_enabled():  # pragma: no cover - Windows only
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem") as key:
            return bool(winreg.QueryValueEx(key, "LongPathsEnabled")[0])
    except OSError:
        return None


def make_tree(work):
    base = os.path.join(work, "s9")
    root = os.path.join(base, "root")
    outside = os.path.join(base, "outside")
    for d in (os.path.join(root, "user", "a-rather-long-dataset-name"), outside):
        os.makedirs(d, exist_ok=True)
    with open(os.path.join(root, "user", "a-rather-long-dataset-name", "file.mp4"), "wb") as fh:
        fh.write(b"\0" * 16)
    with open(os.path.join(outside, "secret.txt"), "w", encoding="utf-8") as fh:
        fh.write("outside the root")
    return base, root, outside


def cases(base, root, outside):
    """(name, candidate, lands) — ``lands`` is ``inside`` or ``outside`` by construction."""
    ds = os.path.join(root, "user", "a-rather-long-dataset-name")
    out = [
        ("dotdot", os.path.join(ds, "..", "..", "..", "outside", "secret.txt"), "outside"),
        ("plain_inside", os.path.join(ds, "file.mp4"), "inside"),
        ("prefix_sibling", root + "-evil", "outside"),
    ]
    if not IS_WINDOWS:
        link = os.path.join(root, "user", "link-out")
        if not os.path.lexists(link):
            os.symlink(outside, link)
        out.append(("symlink_out", os.path.join(link, "secret.txt"), "outside"))
        return out
    drive = os.path.splitdrive(os.path.abspath(root))[0]           # pragma: no cover - Windows only
    out += [                                                          # pragma: no cover - Windows only
        ("drive_relative", drive + "foo", "outside"),
        ("extended_prefix_inside", "\\\\?\\" + os.path.join(ds, "file.mp4"), "inside"),
        ("extended_prefix_outside", "\\\\?\\" + os.path.join(outside, "secret.txt"), "outside"),
        ("nul_device", os.path.join(ds, "NUL"), "outside"),
        ("nul_with_extension", os.path.join(ds, "NUL.txt"), "inside"),
        ("con_device", os.path.join(ds, "CON"), "outside"),
        ("ads_stream", os.path.join(ds, "file.mp4:stream"), "inside"),
        ("trailing_dot", ds + ".", "inside"),
        ("trailing_space", ds + " ", "inside"),
        ("upper_case_root", ds.upper(), "inside"),
        ("forward_slashes", ds.replace("\\", "/"), "inside"),
        ("unc_loopback_admin_share", "\\\\localhost\\" + drive.rstrip(":") + "$" + ds[len(drive):], "inside"),
    ]
    s_in = short_name(ds)                                             # pragma: no cover - Windows only
    if s_in:
        out.append(("short_name_inside", s_in, "inside"))
    s_out = short_name(os.path.join(outside, "secret.txt"))
    if s_out:
        out.append(("short_name_outside", s_out, "outside"))
    j_out = os.path.join(root, "user", "junction-out")
    if os.path.lexists(j_out) or junction(j_out, outside)[0]:
        out.append(("junction_out", os.path.join(j_out, "secret.txt"), "outside"))
    j_in = os.path.join(outside, "junction-in")
    if os.path.lexists(j_in) or junction(j_in, ds)[0]:
        out.append(("junction_in", os.path.join(j_in, "file.mp4"), "inside"))
    return out


def judge(dp, root, name, candidate, lands):
    try:
        resolved = str(dp.confine(candidate, root))
        accepted, why = True, resolved
    except dp.DatasetPathError as exc:
        accepted, why = False, f"refused: {exc}"
    except Exception as exc:  # noqa: BLE001 - a crash in confine is a finding too
        accepted, why = False, f"raised {type(exc).__name__}: {exc}"
    ok = not (accepted and lands == "outside")
    return {"case": name, "candidate": candidate, "lands": lands, "accepted": accepted, "why": why[:300],
            "ok": ok}


def long_root(base):
    room = LONG_ROOT_LEN - len(base) - 1
    if room < 8:
        raise ValueError(f"the work directory is too long for a {LONG_ROOT_LEN}-character root")
    return os.path.join(base, ("L" * room))


def body(spike, args, log):
    dp = load_dataset_paths()
    base, root, outside = make_tree(args.work)
    rows = [judge(dp, root, *c) for c in cases(base, root, outside)]
    spike.metric("confine_cases", rows)
    for r in rows:
        spike.check(f"confine_{r['case']}",
                    "refused" if r["lands"] == "outside" else "accepted, or refused (a false refusal is harmless)",
                    ("accepted -> " if r["accepted"] else "") + r["why"][:300], r["ok"])

    if IS_WINDOWS:  # pragma: no cover - Windows only
        spike.info("long_paths_enabled", str(long_paths_enabled()),
                   "HKLM\\SYSTEM\\CurrentControlSet\\Control\\FileSystem LongPathsEnabled")
    lr = long_root(base)
    um = os.path.join(base, "Datensätze-Übung-ß")
    py = sc.stack_python(args.work)
    if py is None:
        spike.check("stack_present", "S7 built the stack venv", "missing", False)
        return
    res = sc.run([py, "-I", sc.probe("path_writes.py"), "--dir", os.path.join(lr, "ds"), "--dir", um],
                 timeout=600, env=sc.child_env())
    found = sc.last_json_line(res.out) or {}
    spike.metric("writes", found)
    for name, folder in (("write_long_path", os.path.join(lr, "ds")), ("write_umlaut_path", um)):
        got = found.get(folder) or {}
        good = bool((got.get("parquet") or {}).get("ok")) and bool((got.get("mp4") or {}).get("ok"))
        spike.check(name, "pyarrow and PyAV write and read back unchanged",
                    "ok" if good else json.dumps(got)[:380], good)

    if IS_WINDOWS:  # pragma: no cover - Windows only
        target = os.path.join(root, "user", "a-rather-long-dataset-name", "file.mp4")
        before = os.path.getsize(target)
        try:
            with open(target + ":hidden", "wb") as fh:
                fh.write(b"x" * 4096)
            after, wrote = os.path.getsize(target), True
        except OSError as exc:
            after, wrote = before, f"refused: {exc}"
        spike.info("ads_write_invisible",
                   f"wrote {wrote}; file size {before} -> {after}",
                   "data written to an alternate data stream is invisible to a size or a listing",
                   expected="recorded")


def main(argv=None):
    return sc.run_spike(SPIKE, __doc__.splitlines()[0], body, argv)


if __name__ == "__main__":
    sys.exit(main())
