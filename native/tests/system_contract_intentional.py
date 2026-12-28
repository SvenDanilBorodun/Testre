# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Where the station answers ``/api/system`` otherwise than the Pi agent, and why (spec C, C4-08a; Appendix 4 B4). An entry
nothing needs any more fails ``test_system_api_contract.py``."""

from __future__ import annotations

_NO_LOGIN = "the window of this PC has the host's session; a page of another device logs in on a listener of its own (C7-03)"
_NO_PAGE_SERVER = "the station serves the page itself: there is no page server of another version to be found out"

# (method, path, outcome of the fixture): why the station has no such outcome, and what it answers there.
NOT_HERE = {
    ("GET", "/auth/state", "claimed or not"): (404, _NO_LOGIN),
    ("POST", "/auth/session", "no ticket"): (404, _NO_LOGIN),
    ("POST", "/auth/claim", "no ticket"): (404, "nobody claims a school's PC (owner Q-C7, R12)"),
    ("POST", "/auth/logout", "signed out"): (404, _NO_LOGIN),
    ("POST", "/phone/toggle", "switched off"): (404, "the phone camera is retired (PLAN 2.5)"),
    ("POST", "/update", "started"): (409, "the app's own update is C7-02's; until then the page is told so"),
    ("POST", "/scan-arms", "the leader alone"): (
        409, "spec B's verdict names what is wrong with the follower; a leader alone is not told apart"),
    ("POST", "/cameras/roles", "two for one role"): (400, "a dataset has one „scene“: the Pi took the last one without a word"),
    ("POST", "/cameras/roles", "an entry without a path"): (400, "an entry that is none is said, not left out"),
    ("POST", "/scene-camera-profile", "the tower without a camera"): (
        400, "the profile is the probe's to decide (Appendix 2 T3), and there is no camera to try"),
    ("POST", "/factory-reset", "confirmed by words"): (400, "what deletes a year of recordings takes the page's own booleans"),
    ("POST", "/environment/start", "an older page server"): (None, _NO_PAGE_SERVER),
    ("POST", "/environment/start", "a page server that does not answer"): (None, _NO_PAGE_SERVER),
    ("POST", "/environment/start", "the arm runs alone"): (
        None, "the arm link never outlives its tier: they are started and ended as a pair"),
    ("POST", "/environment/start", "the state cannot be read"): (
        None, "the station owns its children and knows their state; there is no Docker to be asked"),
}

# (method, path): the keys only the station's answer has, and why; „list[].key“ for one of a list's entries.
MORE = {
    ("GET", "/cameras/scan"): {
        "cameras[].arrived": "since when it is plugged in: the page sends it back, and a choice is of the camera it showed"},
    ("GET", "/status"): {
        "host_kind": "the page words itself for a Windows PC", "zone": "what a page of another device may not do is locked",
        "lan_mode": "the iPad's card (C7-03)", "phone_supported": "there is no phone camera",
        "update_mode": "whether the app or the IT updates", "firmware": "the board's version (C7-02)",
        "wrist_camera": "the kit's camera on the wrist (F-25)", "arm": "the arm link's own words on both arms (owner R6)",
        "kit": "whose robot it is and whose arm check (owner R8, R17)", "capture": "why no camera opens",
        "sandbox": "why no own program runs (C6-03)", "environment": "whether it starts, ends or comes back just now",
        "proxy_notes": "what the last look-up of the school's proxy said (P17)",
        "last_end": "how the last start, or what it brought up, ended: the page that asked may be gone by then",
        "last_reset": "how the last reset ended, for the same reason",
        "legacy_product": "whether the WSL product is still on this PC (C7-05); a Pi never had it"},
    ("GET", "/roboter-studio/status"): {"message": "what happens on the way to the leader: nothing restarts, the arm moves (C5-02)"},
    ("POST", "/factory-reset"): {"kit_arm_check_remains": "another account's arm check still counts for this robot"},
}
# (method, path): the keys only the Pi's answer has, and why the station's must not.
FEWER = {
    ("POST", "/factory-reset"): {"setup_code": "nobody claims a school's PC, so there is no code"},
}
# (method, path, key): the types the station answers beside the Pi's.
OTHER_TYPES = {
    ("GET", "/status", "images"): "there are no container images",
}
# Routes the Pi has not.
OWN_ROUTES = {("POST", "/wrist-camera"): "the kit's camera on the wrist (F-25, B4)",
              ("POST", "/leader/check"): "a leader without a calibration step has a look instead (C5-02, owner O4 Q3)",
              ("POST", "/host/close"): "the X of the app's window (C4-12); a Pi has none",
              ("POST", "/legacy-product/ack"): "„Verstanden“ on the WSL product's card (C7-05)"}
# Routes of the agent's router the fixture has no JSON answer of.
NO_JSON = {("GET", "/"): "its health under another name", ("GET", "/auth/check"): "nginx's question; there is no nginx",
           ("POST", "/auth/setup-code"): "nobody claims a school's PC", ("GET", "/protokoll"): "a stream, tested beside this"}
