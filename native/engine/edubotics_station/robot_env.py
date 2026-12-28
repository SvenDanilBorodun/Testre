# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What this PC gives a start of the robot's environment (spec C, C4-08a; Appendix 4 B6). The standard library only.

The compose files said which variables reach a container; for the native app these tables do, for every child: the robot
tier with its sidecar and workers, the arm link, also the one that only looks, and the capture process. What stands in
none of them goes in nowhere. ``COMPUTED`` is the station's to say, whatever stands in the PC's environment.
``HANDED_ON`` is what Windows and Python need of it, and the school's proxy. ``FORWARDED`` are the values a rig may carry,
``CAPTURE_VARIABLES`` the one the capture process gets beside them, and nobody else.
``RETIRED`` reach nobody, with the reason; when somebody set one, or another name of ours or of a library that would have
listened to it (``LISTENED_TO``), the log names it: it would otherwise look as if it counted.

A list of what stays out instead would miss the next one: a cache folder for the whole PC takes a student's private
datasets to where the next one reads them, an endpoint gets the token, a certificate file of an Anaconda that is gone ends
every call. No child ever finds a Hugging Face token of this PC: the student's comes from the page, into memory
(``hf-token.md``).
"""

from __future__ import annotations

import contextlib
import os
from pathlib import Path
import secrets
import shutil

from edubotics_proc import sandbox
from edubotics_runtime.logger import Logger
from edubotics_station import kit_state, policy, settings, texts_de
from edubotics_station.school_proxy import SCHOOL_PROXY
from edubotics_station.supervisor import Prepared, Refused

ROBOT_TYPE = "v1_studio"                     # the native app's one robot
KEY_FILE = "hf_token_key.json"               # hf_token_crypto.KEY_FILE_NAME, the robot's public key
# Where the installed ``datasets`` keeps what it reads. It names a lock after the WHOLE path of this folder, inside this
# folder, so on Windows the folder counts twice: one letter, directly in the account's folder. ``test_recorded_paths.py``
# holds the two numbers to what a recording really opens below it.
READ_CACHE = "c"
_LOCK, _TABLE = 108, 156                     # beside twice the folder's length; beside it once
PATH_MAX = 259                               # Windows' MAX_PATH counts the end of the text as well
ROOT_MAX = (PATH_MAX - _LOCK) // 2 - 1 - len(READ_CACHE)       # the longest account's folder a recording fits below
COMPUTED = frozenset({
    "EDUBOTICS_ROBOT_TYPE", "EDUBOTICS_CALIB_DIR", "EDUBOTICS_DATA_ROOT", "EDUBOTICS_SCENE_CAMERA_PROFILE",
    "EDUBOTICS_WRIST_CAMERA"})
FORWARDED = frozenset({
    "EDUBOTICS_ARM_TRIM", "EDUBOTICS_CARRY_KEEP_ROLL", "EDUBOTICS_COLLISION_DEBOUNCE_MS", "EDUBOTICS_COLLISION_EFFORT_J1",
    "EDUBOTICS_COLLISION_EFFORT_J2", "EDUBOTICS_COLLISION_EFFORT_J3", "EDUBOTICS_COLLISION_EFFORT_J4",
    "EDUBOTICS_COLLISION_EFFORT_J5", "EDUBOTICS_COLLISION_ENABLED", "EDUBOTICS_COLLISION_GPIO_TOPIC",
    "EDUBOTICS_COLLISION_RESUME_TOL_RAD", "EDUBOTICS_COLLISION_USE_OVERLOAD_BIT", "EDUBOTICS_COLLISION_VELOCITY_GATE",
    "EDUBOTICS_DROP_HEIGHT_M", "EDUBOTICS_GRASP_CLEARANCE_M", "EDUBOTICS_GRASP_HELD_MAX_RAD",
    "EDUBOTICS_GRASP_HELD_MIN_TRAVEL_FRAC", "EDUBOTICS_GRASP_RETRY", "EDUBOTICS_GRASP_ROLL_DEG", "EDUBOTICS_GRASP_SETTLE_S",
    "EDUBOTICS_GRASP_Z_FROM_PLANE", "EDUBOTICS_HOME_FLOOR_TOL_M", "EDUBOTICS_HOME_SELFCOLL_WARN_M",
    "EDUBOTICS_INFERENCE_NEXT_ROW", "EDUBOTICS_OBSERVE_POSE", "EDUBOTICS_OUTPUT_MAX_PER_S", "EDUBOTICS_PICKUP_CLOSE_RAD",
    "EDUBOTICS_RECLAIM_ABSENT_S", "EDUBOTICS_RECLAIM_MOVE_M", "EDUBOTICS_RELEASE_MOVE_M", "EDUBOTICS_TAG_EDGE_TOL_FRAC",
    "EDUBOTICS_TAG_SIZE_M", "EDUBOTICS_TAG_YAW_FRAMES", "EDUBOTICS_TAG_YAW_MIN_RESULTANT", "EDUBOTICS_VCODEC",
    "EDUBOTICS_WHILE_EMPTY_FRAMES", "EDUBOTICS_WHILE_EMPTY_SECONDS", "EDUBOTICS_WHILE_MAX_SECONDS",
    "EDUBOTICS_WHILE_SETTLE_S", "EDUBOTICS_WHILE_STALL_PASSES"})
CAPTURE_VARIABLES = frozenset({"EDUBOTICS_CAMERA_BACKEND"})             # =dshow, to find a camera's fault (spec C, C4-10): decided
_ARM = "the arm container's: the native app's arm link and its board take the arm container's place"
_CAMERAS = "the arm container's: the capture process is told its cameras in bridge_start"
_COMPOSE = "a setting of Docker's network, volumes or images, which the native app does not have"
RETIRED = {
    "EDUBOTICS_RECORD_RULE": "the native app records `grid` only",
    "EDUBOTICS_REQUIRE_ACTIVATION": "nothing moves before a student activates the robot (owner Q-C6)",
    "EDUBOTICS_DATASET_EDIT_SUBPROCESS": "the server package reads it no more; the composes still name it",
    "EDUBOTICS_FOLLOWER_ONLY": "whether a leader is used is decided on the page, never by a variable",
    **dict.fromkeys(("EDUBOTICS_FEETECH_BOOT_POS_TOL_TICKS", "EDUBOTICS_FEETECH_EDGE_MARGIN_TICKS",
                     "EDUBOTICS_FEETECH_GOAL_EDGE_MARGIN_TICKS", "EDUBOTICS_FEETECH_JOINT_SIGNS",
                     "EDUBOTICS_FEETECH_TORQUE_ABORT_TICKS"), _ARM),
    **dict.fromkeys(("EDUBOTICS_CAMERA_FRAMERATE", "EDUBOTICS_CAMERA_HEIGHT", "EDUBOTICS_CAMERA_INGEST_PORT",
                     "EDUBOTICS_CAMERA_INGEST_HOST", "EDUBOTICS_CAMERA_NAMES", "EDUBOTICS_CAMERA_PIXEL_FORMAT",
                     "EDUBOTICS_CAMERA_SOURCE", "EDUBOTICS_CAMERA_WIDTH"), _CAMERAS),
    "EDUBOTICS_CAMERA_JPEG_QUALITY": "the capture process's own constant (C4-10b): what a dataset holds is no PC's to change",
    **dict.fromkeys(("EDUBOTICS_BIND_HOST", "EDUBOTICS_HOST_USB_BRIDGE", "EDUBOTICS_LAN_OPEN", "EDUBOTICS_ROS_NET_GATEWAY",
                     "EDUBOTICS_ROS_NET_SUBNET"), _COMPOSE),
}
HANDED_ON = frozenset({
    # Windows' own: a program without SystemRoot has no sockets, and one without TEMP writes where it may not
    "SYSTEMROOT", "WINDIR", "SYSTEMDRIVE", "COMSPEC", "PATH", "PATHEXT", "TEMP", "TMP", "OS", "USERPROFILE", "HOMEDRIVE",
    "HOMEPATH", "LOCALAPPDATA", "APPDATA", "PROGRAMDATA", "ALLUSERSPROFILE", "PUBLIC", "PROGRAMFILES", "PROGRAMFILES(X86)",
    "PROGRAMW6432", "COMMONPROGRAMFILES", "COMMONPROGRAMFILES(X86)", "COMMONPROGRAMW6432", "DRIVERDATA", "COMPUTERNAME",
    "USERNAME", "USERDOMAIN", "USERDOMAIN_ROAMINGPROFILE", "LOGONSERVER", "SESSIONNAME", "NUMBER_OF_PROCESSORS",
    "PROCESSOR_ARCHITECTURE", "PROCESSOR_IDENTIFIER", "PROCESSOR_LEVEL", "PROCESSOR_REVISION",
    # the way out of a school (school_proxy)
    "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY",
    # development on macOS and Linux
    "HOME", "USER", "LOGNAME", "SHELL", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE", "LD_LIBRARY_PATH"})
LISTENED_TO = ("EDUBOTICS_", "HF_", "HUGGING", "SSL", "REQUESTS_", "CURL_", "PYTHON", "CODE_", "TORCH_", "TRANSFORMERS_",
               "OMP_", "KMP_")
_LOGGER = Logger("edubotics_station")


def longest_path(root) -> int:
    """How long the longest path gets that a recording below the account's folder ``root`` opens."""
    folder = len(f"{root}\\{READ_CACHE}".encode("utf-16-le")) // 2                       # Windows counts in UTF-16
    return max(2 * folder + _LOCK, folder + _TABLE)


def handed_on(environment) -> dict:
    """What of the PC's ``environment`` a child gets."""
    return {name: value for name, value in environment.items() if name.upper() in HANDED_ON or name in FORWARDED}


def wrist_camera(kit: kit_state.Kit) -> str:
    """``EDUBOTICS_WRIST_CAMERA``: whether the robot tier reads a camera on the wrist."""
    return "1" if kit.wrist_camera else "0"


def cameras_of(kit: kit_state.Kit) -> dict:
    """The capture process's words for the kit (``edubotics_capture/ops.py``): every entry, and the roles among them that a
    lesson uses. A wrist's camera that is switched off is named too, or it would be taken for the scene's when that one is
    missing."""
    used = [camera["role"] for camera in kit.camera_roles if kit.wrist_camera or camera["role"] != "gripper"]
    return {"roles": kit.camera_roles, "used": used, "profile": kit.scene_camera_profile}


class Place:
    """This PC and this account, as ``supervisor.Supervisor`` needs them for a start."""

    def __init__(self, user_root: Path, settings_file: Path, kit: kit_state.KitState) -> None:
        self.root, self.settings_file, self.kit = user_root, settings_file, kit
        self._calibration = None             # the folder the last start got

    def take(self, use):
        """Hold the robot of this PC; the German reason why not."""
        return self.kit.take(use)

    def let_go(self, use) -> None:
        self.kit.release(use)

    def robot(self):
        """The same for as long as nobody else had the robot."""
        return self.kit.robot()

    def board_is(self, number) -> None:
        """Which arm is at the cable; ``None``: nobody knows."""
        self.kit.calibration.board_is(number)

    def heard(self, word: dict) -> None:
        """Which calibration the robot tier took, and why."""
        self.kit.calibration.heard(word)

    def prepare(self, use) -> Prepared:
        """The folders and the environment of one start. After Windows was asked for the school's proxy, whose answer is
        in this process's own environment."""
        if longest_path(self.root) > PATH_MAX and not policy.long_paths():
            raise Refused(texts_de.ROOT_TOO_LONG_DE.format(path=self.root, most=ROOT_MAX))
        if (why := self.take(use)) is not None:              # a start whose look is a moment old goes without one
            raise Refused(why)
        try:
            self._calibration = self.kit.own_folder()
        except kit_state.Untrusted as refusal:
            raise Refused(str(refusal)) from None
        for name in ("datasets", "hf", "run/robot-key"):
            (self.root / name).mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(OSError):                # the key of the last tier: a page would encrypt for nobody
            (self.root / "run" / "robot-key" / KEY_FILE).unlink()
        shutil.rmtree(self.root / READ_CACHE, ignore_errors=True)
        try:
            kit, trim = self.kit.read(), settings.read(self.settings_file).get("arm_trim")
        except settings.Unreadable:
            raise Refused(texts_de.FILE_FAILED_DE) from None
        except kit_state.Untrusted as refusal:
            raise Refused(str(refusal)) from None
        environment = self.environment()
        if isinstance(trim, bool):
            environment["EDUBOTICS_ARM_TRIM"] = "1" if trim else "0"
        ignored = sorted(name for name in os.environ if name.startswith(LISTENED_TO)
                         and name not in FORWARDED | COMPUTED | CAPTURE_VARIABLES)
        if ignored:
            _LOGGER.warning("these variables of the PC reach nobody: " + "; ".join(
                name + (f" ({RETIRED[name]})" if name in RETIRED else "") for name in ignored))
        return Prepared(environment, cameras_of(kit))

    def cameras(self) -> dict:
        """What the capture process has to know of the kit; reads its file."""
        return cameras_of(self.kit.read())

    def camera_is(self, role: str, was: tuple, camera) -> None:
        """What the capture process knows now of an entry of the kit (``kit_state.with_camera``)."""
        self.kit.camera_is(role, was, camera)

    def capture_environment(self) -> dict:
        """The capture process's: every other child's, and what only a camera reads."""
        return self.environment() | {name: os.environ[name] for name in CAPTURE_VARIABLES & set(os.environ)}

    def environment(self) -> dict:
        """A child's whole environment, now. No file is read for it: the supervisor's thread asks, for the capture process."""
        return handed_on(SCHOOL_PROXY.environment()) | {
            "EDUBOTICS_ROBOT_TYPE": ROBOT_TYPE,
            "EDUBOTICS_CALIB_DIR": str(self._calibration or self.kit.named_folder()),
            "EDUBOTICS_DATA_ROOT": str(self.root / "datasets"),
            "EDUBOTICS_SCENE_CAMERA_PROFILE": self.kit.seen.scene_camera_profile,
            "EDUBOTICS_WRIST_CAMERA": wrist_camera(self.kit.seen),
            "HF_HOME": str(self.root / "hf"),
            "HF_HUB_DISABLE_TELEMETRY": "1",
            "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1",
            # LeRobot reads a dataset's episode table through a cache that keeps a copy per version and never reuses one:
            # it goes with the tier, as it goes with the container in the images.
            "HF_DATASETS_CACHE": str(self.root / READ_CACHE),
            "CODE_PACKAGE_SID": sandbox.package_sid(),
            "CODE_CONTROL_PIPE": rf"\\.\pipe\edubotics-code-{secrets.token_urlsafe(16)}"}
