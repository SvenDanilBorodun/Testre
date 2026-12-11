# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Camera-side probes of spike S16 (spec B, B04), run inside a stack interpreter (the engine's venv
with ``opencv-python-headless``, or the capture venv with the full ``opencv-python``). Each probe is a
function ``probe_<name>(args) -> dict``; ``s16_msmf.py`` names the probe and the site. Prints ONE
JSON line.

Today's capture code is used READ-ONLY: ``robotis_ai_setup/gui/app/win_camera.py`` is loaded as a
module of a stand-in package over its own directory (so its ``from . import scene_split`` resolves
there) without running the package's ``__init__``; nothing of it is changed.

A later spike (the camera design's S-CAM-1…9, not decided) adds a ``probe_<name>`` here and a row
in ``s16_msmf.py::PROBES``; nothing else changes.

    python camera_probe.py --probe backends|privacy|capture_today --win-camera <file> [--seconds 5]
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import time
import traceback
import types


def load_win_camera(path):
    pkg = types.ModuleType("eb_spike_gui_app")
    pkg.__path__ = [os.path.dirname(path)]
    sys.modules["eb_spike_gui_app"] = pkg
    spec = importlib.util.spec_from_file_location("eb_spike_gui_app.win_camera", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["eb_spike_gui_app.win_camera"] = module
    spec.loader.exec_module(module)
    return module


def probe_backends(args):
    import cv2
    from cv2 import videoio_registry as reg
    names = {b: reg.getBackendName(b) for b in reg.getBackends()}
    camera = {b: reg.getBackendName(b) for b in reg.getCameraBackends()}
    return {"cv2": cv2.__version__, "backends": sorted(names.values()), "camera_backends": sorted(camera.values()),
            "msmf": getattr(cv2, "CAP_MSMF", None) in names, "msmf_camera": getattr(cv2, "CAP_MSMF", None) in camera,
            "build_has_msmf_line": [ln.strip() for ln in cv2.getBuildInformation().splitlines()
                                    if "MSMF" in ln or "Media Foundation" in ln][:4]}


def probe_privacy(args):
    wc = load_win_camera(args.win_camera)
    return {"camera_privacy_blocked": wc.camera_privacy_blocked()}


def _read_for(cap, seconds):
    frames, sizes, first = 0, set(), None
    t0 = time.monotonic()
    while time.monotonic() - t0 < seconds:
        ok, frame = cap.read()
        if not ok or frame is None:
            continue
        frames += 1
        if first is None:
            first = round(time.monotonic() - t0, 3)
        sizes.add(tuple(int(x) for x in frame.shape))
    elapsed = time.monotonic() - t0
    return {"frames": frames, "fps": round(frames / elapsed, 2) if elapsed else 0.0, "first_frame_s": first,
            "shapes": sorted(list(s) for s in sizes)}


def probe_capture_today(args):
    """Today's capture parameters on the cameras Windows lists: ``open_capture`` at 640 x 480 @ 30
    (the gripper/legacy path) and ``open_scene_capture`` (the tower's 1920 x 1080 mode)."""
    wc = load_win_camera(args.win_camera)
    cams = wc.list_windows_cameras()
    out = {"cameras": [getattr(c, "__dict__", str(c)) for c in cams], "runs": []}
    for cam in cams[: args.max_cameras]:
        index = getattr(cam, "index", None)
        run = {"index": index, "name": getattr(cam, "name", None)}
        try:
            cap, info = wc.open_capture(index, 640, 480, 30)     # returns the negotiated format too
            run["readback"] = info
            run["capture"] = _read_for(cap, args.seconds)
            cap.release()
        except Exception as exc:  # noqa: BLE001 - recorded per camera
            run["capture_error"] = f"{type(exc).__name__}: {exc}"[:300]
        try:
            sc_cap = wc.open_scene_capture(index)
            run["scene_mode"] = getattr(sc_cap.mode, "__dict__", str(sc_cap.mode)) if sc_cap.mode else None
            run["scene_capture"] = _read_for(sc_cap, args.seconds)
            sc_cap.release()
        except Exception as exc:  # noqa: BLE001
            run["scene_error"] = f"{type(exc).__name__}: {exc}"[:300]
        out["runs"].append(run)
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--probe", required=True)
    p.add_argument("--win-camera", required=True)
    p.add_argument("--seconds", type=float, default=5.0)
    p.add_argument("--max-cameras", type=int, default=3)
    a = p.parse_args()
    fn = globals().get(f"probe_{a.probe}")
    if fn is None:
        out = {"error": f"no probe {a.probe!r}"}
    else:
        try:
            out = fn(a)
        except Exception as exc:  # noqa: BLE001 - the failure is the result
            out = {"error": f"{type(exc).__name__}: {exc}"[:400], "trace": traceback.format_exc()[-2000:]}
    print(json.dumps(out, default=str), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
