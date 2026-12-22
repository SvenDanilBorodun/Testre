# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The station: the window's web server on 127.0.0.1 (spec C, C4-07; Appendix 4 B1, B2, B3).

``python -X utf8 -I -m edubotics_station --control <n> --web <dir>`` (``__main__``): ``ports`` (the account's stable
port), ``front`` (every request's one way through the rules), ``zones`` (whose requests a listener takes), ``session``
(the one-time key and the window's cookie), ``static`` (the page's files, from the build's manifest only), ``proxy``
(the hops to the robot tier and the Daten sidecar), ``logging_redact`` (no request text in any log line). Later
packages add ``/api/system`` and the supervisor of every other process (C4-08a).

It never loads the robot's stack: the System page must come up when that stack does not.
"""
