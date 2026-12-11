# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Spike S16 — camera capture through Media Foundation (MSMF) as a standard user (spec B, B04;
appendix proofs §3.3 S16; spec C §3.1 S16).

Spec B's row asks whether ``opencv-python-headless`` (the engine's OpenCV) has the MSMF backend;
spec C answers that its wheels are built with ``-DWITH_MSMF=OFF`` and gives the capture process the
FULL ``opencv-python`` in a site of its own (the WSL GUI's pins). This spike measures both sites:
* ``backends_engine_headless`` (recorded): ``cv2.videoio_registry`` in S7's stack venv;
* ``msmf_in_capture_site``: MSMF is a camera backend of ``opencv-python`` 5.0.0.93 in the capture
  venv this spike builds from ``stack/capture-lock-cp313-win.txt``;
* ``camera_privacy`` (recorded): Windows' camera consent through today's ``win_camera``;
* school PC: ``capture_today`` — today's capture parameters (``win_camera.open_capture`` 640 x 480 @
  30 and ``open_scene_capture``, read-only use) on the cameras Windows lists: frames arrive.
Pass: MSMF present in the capture site and, on the school PC, capture works.

The probes are rows of ``PROBES`` (spike id -> probes): the camera design's S-CAM-1…9
(``CAMERA-DESIGN-2026-12-07.md`` §5.3, awaiting the owner) are added as new keys with their probe
functions in ``probes/camera_probe.py`` and a ``groups.json`` row each, run by this same script with
``--spike S-CAM-n``; nothing here is rewritten.
"""

from __future__ import annotations

import json
import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import spike_common as sc  # noqa: E402

SPIKE = "S16"
CAPTURE_LOCK = os.path.join(sc.HERE, "stack", "capture-lock-cp313-win.txt")


class Probe:
    """One probe of a camera spike: which site runs it, in which contexts, and how its result is
    judged into a check (``judge(result) -> (expected, observed, ok)``; ok None = recorded only)."""

    def __init__(self, name, site, probe, contexts, judge, seconds=5.0):
        self.name, self.site, self.probe, self.contexts, self.judge = name, site, probe, contexts, judge
        self.seconds = seconds


def _judge_headless(r):
    if "error" in r:
        return "recorded", f"error: {r['error']}", None
    return ("recorded (spec C: headless is built without MSMF)",
            f"cv2 {r.get('cv2')}: MSMF {'present' if r.get('msmf_camera') else 'absent'}; "
            f"camera backends {r.get('camera_backends')}", None)


def _judge_capture_site(r):
    if "error" in r:
        return "MSMF is a camera backend of opencv-python", f"error: {r['error']}", False
    return ("MSMF is a camera backend of opencv-python",
            f"cv2 {r.get('cv2')}: camera backends {r.get('camera_backends')}", bool(r.get("msmf_camera")))


def _judge_privacy(r):
    return "recorded", json.dumps(r)[:300], None


def _judge_capture_today(r):
    runs = r.get("runs") or []
    good = [x for x in runs if (x.get("capture") or {}).get("frames", 0) >= 30
            and (x.get("capture") or {}).get("fps", 0) >= 10]
    observed = "; ".join(
        f"#{x.get('index')} {x.get('name')}: {(x.get('capture') or {}).get('frames')} frames "
        f"{(x.get('capture') or {}).get('fps')} fps {x.get('readback')}"
        + (f" error {x.get('capture_error')}" if x.get("capture_error") else "")
        for x in runs) or (r.get("error") or "no camera listed")
    return "a listed camera delivers >= 30 frames at >= 10 fps with today's parameters", observed[:400], bool(good)


PROBES = {
    "S16": [
        Probe("backends_engine_headless", "venv", "backends", ("github", "schoolpc", "dev"), _judge_headless),
        Probe("msmf_in_capture_site", "capture", "backends", ("github", "schoolpc", "dev"), _judge_capture_site),
        Probe("camera_privacy", "capture", "privacy", ("github", "schoolpc", "dev"), _judge_privacy),
        Probe("capture_today", "capture", "capture_today", ("schoolpc",), _judge_capture_today),
    ],
    # "S-CAM-1": [Probe("format_census", "capture", "format_census", ("schoolpc",), _judge_census, 60.0)], ...
}


def build_capture_venv(work, timeout_s=1200):
    venv = sc.stack_dirs(work)["capture"]
    shutil.rmtree(venv, ignore_errors=True)
    made = sc.run([sys.executable, "-m", "venv", venv], timeout=300, env=sc.child_env())
    if not made.ok:
        return made, None
    py = sc.venv_python(venv)
    res = sc.run([py, "-m", "pip", "install", "--require-hashes", "--only-binary", ":all:", "--no-deps",
                  "--no-cache-dir", "--disable-pip-version-check", "--no-input", "-r", CAPTURE_LOCK],
                 timeout=timeout_s, env=sc.child_env())
    return res, py


def run_probe(py, p):
    res = sc.run([py, "-I", sc.probe("camera_probe.py"), "--probe", p.probe, "--win-camera", sc.reference("WIN_CAMERA"),
                  "--seconds", str(p.seconds)], timeout=600, env=sc.child_env())
    return sc.last_json_line(res.out) or {"error": f"no result: {res.tail(3)}"[:300]}


def run_probes(spike, args, spike_id, log):
    context = args.context
    sites = {"venv": sc.stack_python(args.work)}
    if any(p.site == "capture" for p in PROBES[spike_id]):
        if args.reuse_venv and sc.stack_python(args.work, "capture"):
            sites["capture"] = sc.stack_python(args.work, "capture")
        else:
            log.line("building the capture venv")
            res, py = build_capture_venv(args.work)
            spike.check("capture_site_install", "the capture lock installs (--require-hashes --only-binary :all:)",
                        "installed" if res.ok else f"failed: {res.tail(2)}"[:380], res.ok)
            sites["capture"] = py if res.ok else None
    for p in PROBES[spike_id]:
        if context not in p.contexts:
            continue
        py = sites.get(p.site)
        if py is None:
            spike.check(p.name, f"the {p.site} site exists", "missing", False)
            continue
        log.line(f"probe {p.name}")
        result = run_probe(py, p)
        spike.metric(p.name, result)
        expected, observed, ok = p.judge(result)
        spike.check(p.name, expected, observed, ok, json.dumps(result, default=str)[:3900])


def extra_args(p):
    p.add_argument("--spike", choices=sorted(PROBES), default=SPIKE,
                   help="which camera spike's probes to run (S16 today; the S-CAM rows once decided)")
    p.add_argument("--reuse-venv", action="store_true", help="development only: reuse an existing capture venv")


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    spike_id = argv[argv.index("--spike") + 1] if "--spike" in argv else SPIKE
    if spike_id not in PROBES:
        print(f"no camera spike {spike_id!r} (known: {sorted(PROBES)})", file=sys.stderr)
        return 2

    def body(spike, args, log):
        if args.reuse_venv and args.context != "dev":
            raise SystemExit("--reuse-venv is for a development run only")
        run_probes(spike, args, spike_id, log)

    return sc.run_spike(spike_id, __doc__.splitlines()[0], body, argv, extra_args)


if __name__ == "__main__":
    sys.exit(main())
