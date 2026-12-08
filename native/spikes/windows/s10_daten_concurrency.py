# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Spike S10 — Daten's dataset swaps under Windows file semantics (spec B, B04; appendix proofs §3.3
S10; spec C §3.1 S10).

In S7's stack, as a standard user:
1. ``daten_smoke``: ``.github/scripts/daten_smoke.py`` (read-only use) with the server package on the
   path and, on Windows, the spike-local ``fcntl`` stand-in (``probes/shims/fcntl.py``,
   ``msvcrt.locking``) in front of it.
2. ``swap_rename_with_reader``: 200 swaps through today's ``hub_sync.swap_in`` while a foreign
   process holds one mp4 and one parquet of the dataset open (``open()``, PyAV, pyarrow); after every
   attempt the dataset must be the old copy or the new one, complete. Refused swaps and leftovers are
   recorded (NTFS refuses a directory rename while a file inside is open — expected).
3. ``swap_generation_with_reader``: the same 200 swaps in spec C's default shape (generation
   directories and a ``CURRENT`` pointer replaced with ``os.replace``): every swap must succeed, no
   data lost, old generations deleted once nothing holds them (deferrals recorded).
Real-time protection matters (spec C: GitHub's image has it off): the harness's ``context.json``
says whether it was on; the school-PC run is the authority.
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import spike_common as sc  # noqa: E402

SPIKE = "S10"
IS_WINDOWS = sys.platform == "win32"


def stack_env(work):
    parent = os.path.join(sc.REPO, *sc.REFERENCE_FILES["SERVER_PACKAGE_PARENT"].split("/"))
    path = [parent]
    if IS_WINDOWS:
        path.insert(0, os.path.join(sc.HERE, "probes", "shims"))   # never on POSIX: it would shadow fcntl
    return sc.child_env({"PYTHONPATH": os.pathsep.join(path), "HF_HUB_OFFLINE": "1",
                         "TMP": os.path.join(work, "tmp"), "TEMP": os.path.join(work, "tmp"),
                         "TMPDIR": os.path.join(work, "tmp")})


def body(spike, args, log):
    py = sc.stack_python(args.work)
    spike.check("stack_present", "S7 built the stack venv", py or "missing", py is not None)
    if py is None:
        return
    os.makedirs(os.path.join(args.work, "tmp"), exist_ok=True)
    env = stack_env(args.work)
    defender = spike.facts.get("defender_realtime")
    spike.info("defender_realtime", str(defender),
               "Defender's real-time protection during the run (GitHub's image has it off; the school PC decides)")

    log.line("daten_smoke")
    ds = sc.run([py, sc.reference("DATEN_SMOKE")], timeout=args.smoke_timeout_s, env=env, cwd=args.work)
    numbers = sc.last_json_line(ds.out)
    spike.metric("daten_smoke", {"rc": ds.rc, "timed_out": ds.timed_out, "seconds": round(ds.seconds, 1),
                                 "numbers": numbers, "tail": ds.tail(30)[-3000:]})
    spike.check("daten_smoke", "daten_smoke.py passes on Windows (fcntl stand-in)",
                "passed" if ds.ok else ("timed out" if ds.timed_out else f"exit {ds.rc}: {ds.tail(2)}")[:380],
                ds.ok, ds.tail(30)[-3900:])

    for mode, name in (("rename", "swap_rename_with_reader"), ("generation", "swap_generation_with_reader")):
        log.line(f"{args.swaps} swaps, mode {mode}")
        res = sc.run([py, sc.probe("swap_loop.py"), "--base", os.path.join(args.work, f"s10-{mode}"),
                      "--mode", mode, "--swaps", str(args.swaps)], timeout=args.swap_timeout_s, env=env)
        found = sc.last_json_line(res.out) or {"error": f"no result: {res.tail(3)}"}
        spike.metric(name, found)
        holder = found.get("holder") or {}
        held = len(holder.get("opened") or [])
        if mode == "rename":
            good = "error" not in found and found.get("data_loss") == 0 and held > 0
            observed = (f"{found.get('ok_swaps')} swapped, {found.get('failed_swaps')} refused "
                        f"{found.get('errors')}, data loss {found.get('data_loss')}, "
                        f"leftovers max {found.get('leftovers_max')}, {held} handles held")
            expected = "no data lost in 200 swaps with a reader holding files (refusals and leftovers recorded)"
        else:
            good = ("error" not in found and found.get("data_loss") == 0
                    and found.get("ok_swaps") == args.swaps and held > 0)
            observed = (f"{found.get('ok_swaps')} of {args.swaps} swapped, data loss {found.get('data_loss')}, "
                        f"deferred deletes max {found.get('deferred_deletes_max')}, {held} handles held")
            expected = "every pointer swap succeeds with a reader holding files, no data lost"
        spike.check(name, expected, (found.get("error") or observed)[:400], good, json.dumps(found)[:3900])


def extra_args(p):
    p.add_argument("--swaps", type=int, default=200)
    p.add_argument("--smoke-timeout-s", type=float, default=1800.0)
    p.add_argument("--swap-timeout-s", type=float, default=900.0)


def main(argv=None):
    return sc.run_spike(SPIKE, __doc__.splitlines()[0], body, argv, extra_args)


if __name__ == "__main__":
    sys.exit(main())
