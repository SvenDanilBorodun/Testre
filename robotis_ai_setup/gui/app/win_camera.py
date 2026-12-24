"""Native Windows USB camera enumeration + capture (native-bridge path).

On the Windows student PC the cameras are NOT forwarded into WSL via usbipd
(that bridge caps UVC at ~6-10 Hz and jitters the Dynamixel bus — see CLAUDE.md
"native camera capture bridge"). Instead the GUI opens them directly with
OpenCV's MSMF backend (phosphobot's native-capture model) and streams frames
into the container. This module owns the Windows-side enumeration and the
OpenCV VideoCapture configuration; the streaming lives in camera_bridge.py.

Backend (see `_capture_backend`): we use MSMF, not DirectShow. DSHOW was the
original choice (stable enumeration, topology monikers) but was measured to
refuse to leave YUY2 on these cameras. Enumeration and capture share the
backend so device indices stay consistent.
cv2 is imported lazily so importing this module never hard-fails if OpenCV is
somehow missing from a build — callers get a clear German error when they
actually try to use a camera.

The tower scene camera (``EDUBOTICS_SCENE_CAMERA_PROFILE=tower_v1``) is opened
by ``open_scene_capture`` in one frozen mode, 1920x1080 at 30 fps, with the
camera's own JPEG passed through when Windows hands it over as MJPEG and
decoded by the backend otherwise; this module is the only place under
``gui/app`` that sets a capture property (guard G10).

Disambiguating two identical cameras (R1): the Innomaker U20CAM-720P pair both
report identical name/VID/PID/serial, so we cannot tell "gripper" from "scene"
by metadata. The student assigns roles visually (the GUI shows a preview of
each index); we persist the chosen OpenCV index per role. `device_key()`
returns a best-effort stable key (PnP LocationInfo = physical USB port) so the
GUI can warn when indices shuffle after a replug.
"""

from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass

from . import scene_split

_CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
_SUBPROCESS_KWARGS = {"creationflags": _CREATE_NO_WINDOW} if sys.platform == "win32" else {}

# How many OpenCV indices to probe when enumerating. A classroom rig has 2
# cameras; 8 leaves head-room for a laptop's built-in cam + a couple of spares
# without making the probe (which opens each device briefly) too slow.
_MAX_PROBE = 8

# OpenCV's ids of the three capture properties (cv::VideoCaptureProperties),
# spelled out because cv2 is imported lazily.
_CAP_PROP_FRAME_WIDTH, _CAP_PROP_FRAME_HEIGHT, _CAP_PROP_FPS = 3, 4, 5

# The tower camera's open-method constant (spec 40 S1): MSMF negotiates the
# mode while it opens the device, 1920x1080 at 30 fps.
SCENE_OPEN_PARAMS = (_CAP_PROP_FRAME_WIDTH, scene_split.CAPTURE_W,
                     _CAP_PROP_FRAME_HEIGHT, scene_split.CAPTURE_H,
                     _CAP_PROP_FPS, scene_split.CAPTURE_FPS)
# Every other camera's in the native app's capture process (spec C, C4-10b). It
# is what MSMF negotiates by itself, and asking for it would negotiate again
# (open_capture says what that cost).
ROLE_OPEN_PARAMS = (_CAP_PROP_FRAME_WIDTH, 640, _CAP_PROP_FRAME_HEIGHT, 480, _CAP_PROP_FPS, 30)
_CAP_PROP_POS_MSEC = 0


def _capture_backend(cv2):
    """OpenCV capture backend for BOTH enumeration and capture.

    MSMF by default. On Sven's classroom rig (2026-05-24, Innomaker
    U20CAM-720P, 640x480) **DSHOW** silently refused to leave YUY2 even when
    MJPG was requested and delivered fewer frames than MSMF for the same
    camera and format, so MSMF is the default. This docstring states no frame
    rate: how fast the legacy camera really runs on a school PC is rig gate
    RG-4's measurement, taken with the legacy camera first, on the same PC,
    before the tower camera. Enumeration AND capture MUST use the same
    backend, because the OpenCV device-index order can differ between backends
    (index N under DSHOW may be a different physical camera than index N under
    MSMF), which would scramble the student's gripper/scene role pick.

    Override with EDUBOTICS_CAMERA_BACKEND=dshow for rollback (e.g. if a future
    rig's MSMF driver is flaky — MSMF can emit a transient async ReadSample
    warning at open, harmless here).
    """
    sel = os.environ.get("EDUBOTICS_CAMERA_BACKEND", "msmf").strip().lower()
    if sel == "dshow":
        return cv2.CAP_DSHOW
    return cv2.CAP_MSMF


class CameraUnavailableError(RuntimeError):
    """OpenCV is missing or a camera index could not be opened."""


def _import_cv2():
    try:
        import cv2  # noqa: PLC0415 — lazy by design
        return cv2
    except Exception as exc:  # noqa: BLE001
        raise CameraUnavailableError(
            "OpenCV (cv2) ist nicht verfügbar — die Kamera-Bridge kann nicht "
            "starten. Bitte EduBotics neu installieren."
        ) from exc


@dataclass
class CameraInfo:
    """A Windows-side capture device discovered by enumeration."""
    index: int          # OpenCV DirectShow device index
    name: str           # FriendlyName from PnP (or a generic fallback)
    location: str = ""  # PnP LocationInfo (physical USB port — stable per port)
    instance_id: str = ""

    def device_key(self) -> str:
        """Best-effort stable identity. LocationInfo encodes the physical USB
        port, which survives replug into the SAME port; falls back to the
        instance id, then the index."""
        return self.location or self.instance_id or f"index:{self.index}"


def _pnp_camera_details() -> list[dict]:
    """Query Windows PnP for present USB cameras (name + location), in PnP order.

    Best-effort: returns [] if PowerShell is unavailable. The order is not
    guaranteed to match the OpenCV index order, so we only use these for
    display names / stability keys, never to *choose* which camera is which —
    that is the student's visual assignment.

    USB-only filter (the `InstanceId -like 'USB\\*'` guard, mirrored in Python):
    the `Camera,Image` PnP class set also returns non-capture imaging devices —
    a networked HP LaserJet MFP's WSD *scanner* enumerates as an `Image`-class
    device (`SWD\\DAFWSDPROVIDER\\...\\SCANNER1`, LocationInfo = an `http://` URL),
    and a phantom `ROOT\\IMAGE` SCSI scanner can appear too. Because such a
    device sorts BEFORE the real UVC camera, the positional name/location zip in
    `list_windows_cameras()` shifted by one and mislabelled the real Innomaker
    as the printer (and gave it the printer's network URL as its stability key);
    in a 2-camera classroom it scrambled the gripper/scene identity anchor.
    Real UVC/WIA webcams always enumerate under `USB\\VID_...`, so restricting to
    `USB\\`-rooted instance ids drops the scanners while keeping every webcam.
    """
    if sys.platform != "win32":
        return []
    try:
        result = subprocess.run(
            [
                "powershell.exe", "-NoProfile", "-Command",
                "Get-PnpDevice -Class Camera,Image -PresentOnly | "
                "Where-Object { $_.Status -eq 'OK' -and "
                "  $_.InstanceId -like 'USB\\*' } | ForEach-Object { "
                "  $loc = (Get-PnpDeviceProperty -InstanceId $_.InstanceId "
                "    -KeyName 'DEVPKEY_Device_LocationInfo' "
                "    -ErrorAction SilentlyContinue).Data; "
                "  '{0}|{1}|{2}' -f $_.FriendlyName, $loc, $_.InstanceId }",
            ],
            capture_output=True, text=True, timeout=10, **_SUBPROCESS_KWARGS,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired):
        return []
    if result.returncode != 0:
        return []
    details = []
    for line in result.stdout.splitlines():
        line = line.strip()
        if "|" not in line:
            continue
        parts = line.split("|")
        name = parts[0].strip() if len(parts) > 0 else ""
        loc = parts[1].strip() if len(parts) > 1 else ""
        inst = parts[2].strip() if len(parts) > 2 else ""
        # Defense-in-depth for the USB-only filter above: skip any non-USB
        # imaging device (network WSD / SCSI scanners) that slips past the
        # PowerShell guard, so it can never shift the positional zip.
        if inst and not inst.upper().startswith("USB\\"):
            continue
        details.append({"name": name, "location": loc, "instance_id": inst})
    return details


def camera_privacy_blocked() -> "bool | None":
    """Best-effort: is Windows blocking desktop apps from the camera?

    Windows 10/11 has a global "Let desktop apps access your camera" toggle
    (Settings → Privacy & security → Camera). When OFF, OpenCV's
    ``VideoCapture.isOpened()`` silently returns False for EVERY camera, so the
    GUI's scan finds nothing even though Device Manager shows the camera as
    healthy. This is one of the most common "no cameras found" causes on a
    fresh student PC. We read the ConsentStore registry value so the GUI can
    surface a precise fix instead of a generic "keine Kameras".

    Returns True if access is denied, False if allowed, None if undeterminable
    (non-Windows, registry unreadable, key absent → treat as "unknown").
    """
    if sys.platform != "win32":
        return None
    try:
        import winreg  # type: ignore[import-untyped]
    except ImportError:
        return None
    # The per-machine desktop-app (NonPackaged) consent governs OpenCV here.
    # HKCU wins for the logged-in user; "Deny" means blocked.
    for hive, sub in (
        (winreg.HKEY_CURRENT_USER,
         r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\webcam\NonPackaged"),
        (winreg.HKEY_CURRENT_USER,
         r"Software\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\webcam"),
        (winreg.HKEY_LOCAL_MACHINE,
         r"SOFTWARE\Microsoft\Windows\CurrentVersion\CapabilityAccessManager\ConsentStore\webcam\NonPackaged"),
    ):
        try:
            with winreg.OpenKey(hive, sub) as k:
                val, _ = winreg.QueryValueEx(k, "Value")
                if isinstance(val, str) and val.strip().lower() == "deny":
                    return True
        except OSError:
            continue
    return False


def list_windows_cameras(max_probe: int = _MAX_PROBE) -> list[CameraInfo]:
    """Enumerate openable OpenCV (DirectShow) camera indices.

    Probes indices 0..max_probe-1, keeping those that open. PnP details are
    zipped on in discovery order for display names + stability keys. Each probe
    opens and immediately releases the device, so do NOT call this while the
    capture bridge is running on the same camera.
    """
    cv2 = _import_cv2()
    backend = _capture_backend(cv2)
    pnp = _pnp_camera_details()
    cams: list[CameraInfo] = []
    for idx in range(max_probe):
        cap = cv2.VideoCapture(idx, backend)
        try:
            opened = cap.isOpened()
        finally:
            cap.release()
        if not opened:
            continue
        meta = pnp[len(cams)] if len(cams) < len(pnp) else {}
        cams.append(CameraInfo(
            index=idx,
            name=meta.get("name") or f"Kamera {idx}",
            location=meta.get("location", ""),
            instance_id=meta.get("instance_id", ""),
        ))
    return cams


def _readback(cap, cv2) -> dict:
    """Read back what the backend (DirectShow or MSMF) actually negotiated
    (NOT what we requested).

    `set()` returns True even when the driver silently clamps to its nearest
    supported descriptor, so the only way to know the real format/rate is to
    `get()` it back. (On MSMF the fourcc read-back is garbage — callers flag
    that via info["msmf"] and ignore it.)
    """
    raw_fourcc = int(cap.get(cv2.CAP_PROP_FOURCC))
    try:
        fourcc = (raw_fourcc.to_bytes(4, "little")
                  .decode("latin1", "replace").strip("\x00 "))
    except Exception:  # noqa: BLE001
        fourcc = str(raw_fourcc)
    return {
        "fourcc": fourcc,
        "fps": float(cap.get(cv2.CAP_PROP_FPS) or 0.0),
        "width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or 0),
        "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or 0),
    }


def open_capture(index: int, width: int, height: int, fps: float):
    """Open and configure a VideoCapture for streaming.

    Forces MJPG fourcc (camera-side JPEG — the only way 2×640×480@30 fits a
    USB 2.0 budget and matches phosphobot) and the target resolution/fps.
    Raises CameraUnavailableError if the device won't open.

    Returns ``(cap, info)`` where ``info`` is the *negotiated* format read back
    from the driver (``{"fourcc","fps","width","height"}``). DirectShow / UVC
    silently downgrade to the camera's nearest supported frame-interval
    descriptor — e.g. an Innomaker that exposes a 15 fps MJPG mode will quietly
    run at 15 even though we asked for 30, with no error. The caller MUST
    inspect ``info`` and surface a mismatch (a steady 15 Hz with no error in the
    logs is exactly this trap). We also retry the format push once, because
    some UVC cameras only expose the 30 fps interval under MJPG and a stale
    graph can otherwise pin the rate.
    """
    cv2 = _import_cv2()
    backend = _capture_backend(cv2)
    cap = cv2.VideoCapture(index, backend)
    if not cap.isOpened():
        cap.release()
        raise CameraUnavailableError(
            f"Kamera mit Index {index} konnte nicht geöffnet werden."
        )

    is_msmf = backend == cv2.CAP_MSMF

    def _apply():
        if is_msmf:
            # MSMF: set ONLY the MJPG fourcc. Measured 2026-05-24 that setting
            # CAP_PROP_FRAME_WIDTH/HEIGHT/FPS on MSMF triggers a ~12 s open
            # re-negotiation AND pins the camera to a slower ~24 fps mode;
            # setting only the fourcc opens in ~3 s — 640x480 MJPG @ ~30 fps on
            # the Innomaker U20CAM-720P. (By OpenCV's MSMF source that set is
            # refused and changes nothing: the FOURCC selects an output
            # conversion there, and the 640x480 @ 30 is MSMF's default mode,
            # chosen by size and rate; see open_scene_capture.) We do
            # NOT request a resolution here; if a camera's native size differs
            # from the target, the capture worker centre-crops a frame of
            # another aspect ratio to the target's and then resizes it
            # (camera_bridge.crop_to_target_aspect). (MSMF reports an empty
            # fourcc read-back — harmless.)
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        else:
            # DSHOW (rollback path): FOURCC must be set LAST or the camera stays
            # on YUY2 (uncompressed, ~14 fps). Size/fps first, fourcc last.
            cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
            cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
            cap.set(cv2.CAP_PROP_FPS, fps)
            cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))

    _apply()
    info = _readback(cap, cv2)
    # DSHOW only: if it reported a non-MJPG fourcc (YUY2 fallback), push the
    # format once more and re-read. MSMF reports an empty fourcc, so this never
    # fires there.
    if not is_msmf and info["fourcc"] and info["fourcc"] != "MJPG":
        _apply()
        info = _readback(cap, cv2)
    # Asks for a 1-deep buffer so read() returns the freshest frame, not a
    # backlog. Only some DirectShow drivers honour it; OpenCV's MSMF backend
    # does not support the property at all (set() returns False and nothing
    # changes; data-pipeline review A, mi-6), so on the default backend it is
    # a no-op.
    try:
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    except Exception:  # noqa: BLE001
        pass
    # MSMF returns a garbage-but-non-empty CAP_PROP_FOURCC read-back; flag it so
    # callers don't false-warn about a "non-MJPG" format on the MSMF path.
    info["msmf"] = is_msmf
    return cap, info


@dataclass(frozen=True)
class SceneMode:
    """What the backend negotiated for the tower camera, read back at the open.

    ``fourcc`` is the camera's own format (``"MJPG"``, ``"YUY2"``, ``"NV12"``,
    ...; ``""`` when the backend reports none), ``passthrough`` whether the
    camera's own JPEG is handed over (else the backend decodes every frame)."""
    fourcc: str
    width: int
    height: int
    fps: float
    passthrough: bool


@dataclass
class SceneCapture:
    """The tower camera's VideoCapture together with the mode it opened in.
    ``read`` and ``release`` are the VideoCapture's."""
    cap: object
    mode: SceneMode | None = None

    def read(self):
        return self.cap.read()

    def sample_ms(self) -> float:
        """Media Foundation's own time of the last frame read: a diagnostic."""
        return float(self.cap.get(_CAP_PROP_POS_MSEC) or 0.0)

    def release(self):
        self.cap.release()


def _fourcc_text(value) -> str:
    """A FOURCC read back as a double, as text; ``""`` for anything that is not
    four printable characters (MSMF reports a decoded output format's GUID
    as a small number, DSHOW may report 0)."""
    try:
        raw = int(value) & 0xFFFFFFFF
    except (TypeError, ValueError, OverflowError):
        return ""
    text = raw.to_bytes(4, "little").decode("latin1").strip("\x00 ")
    return text if len(text) == 4 and text.isascii() and text.isprintable() else ""


def _scene_mode(cap, cv2, passthrough: bool) -> SceneMode:
    def number(prop):
        try:
            return float(cap.get(prop) or 0.0)
        except Exception:  # noqa: BLE001 — an unreadable property is unknown
            return 0.0
    return SceneMode(fourcc=_fourcc_text(number(cv2.CAP_PROP_FOURCC)),
                     width=int(number(cv2.CAP_PROP_FRAME_WIDTH)),
                     height=int(number(cv2.CAP_PROP_FRAME_HEIGHT)),
                     fps=number(cv2.CAP_PROP_FPS), passthrough=passthrough)


def open_scene_capture(index: int, open_params=SCENE_OPEN_PARAMS) -> SceneCapture:
    """Open the tower scene camera in its one mode (spec 40 S1, decision D4);
    with ``ROLE_OPEN_PARAMS`` any other camera, by the same rules.

    MSMF: ``cv2.VideoCapture(index, cv2.CAP_MSMF, SCENE_OPEN_PARAMS)``; OpenCV
    applies the size and the rate right after the open. With
    ``EDUBOTICS_CAMERA_BACKEND=dshow`` the DSHOW order of ``open_capture``
    instead (size and rate first, the MJPG fourcc last). Then
    ``CAP_PROP_CONVERT_RGB`` 0, so the backend hands over the camera's own
    sample (on MSMF always a 1xN uint8 array of the raw buffer, whatever its
    format), and the camera's format is read back.

    OpenCV's MSMF backend picks the camera mode by size and rate ONLY, never
    by format (``FormatStorage::findBestVideoFormat``; setting the FOURCC
    selects an output conversion there, not a camera format), and a tie goes
    to whichever mode Windows lists first. So the camera may run 1920x1080 as
    YUY2 or NV12, or as an NV12 the Windows camera service decodes from MJPEG,
    whose raw buffers are no JPEG at all. When the format read back is not
    MJPG, ``CAP_PROP_CONVERT_RGB`` goes back to 1 and the backend decodes every
    frame (the verifier's decoded fallback, judged by its rate). An unknown
    format is treated the same way: a decoded frame works for every format.

    Returns a ``SceneCapture`` (its ``mode`` is the negotiated ``SceneMode``);
    raises CameraUnavailableError if the device does not open.
    """
    cv2 = _import_cv2()
    backend = _capture_backend(cv2)
    if backend == cv2.CAP_MSMF and open_params != ROLE_OPEN_PARAMS:
        cap = cv2.VideoCapture(index, backend, list(open_params))
    else:
        cap = cv2.VideoCapture(index, backend)
    if not cap.isOpened():
        cap.release()
        raise CameraUnavailableError(
            f"Kamera mit Index {index} konnte nicht geöffnet werden."
        )
    if backend != cv2.CAP_MSMF:
        _, width, _, height, _, fps = open_params
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, height)
        cap.set(cv2.CAP_PROP_FPS, fps)
        cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_CONVERT_RGB, 0)
    native = _scene_mode(cap, cv2, passthrough=True)
    if native.fourcc.upper() == "MJPG":
        return SceneCapture(cap, native)
    cap.set(cv2.CAP_PROP_CONVERT_RGB, 1)
    return SceneCapture(cap, SceneMode(native.fourcc, native.width, native.height,
                                       native.fps, passthrough=False))
