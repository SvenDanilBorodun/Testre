# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The robot tier: today's node on the compatibility runtime, a child of the station (spec C, C4-05; Appendix 4 B1).

``python -X utf8 -I -m edubotics_robot --control <n>`` (``__main__``): ``bootstrap`` (the import path, the
environment it requires, the one boot order), ``control`` (its end of the control channel: ``ready`` out,
``shutdown`` or the channel's end in, read by the runtime), ``internal_http`` (C4-06: the station's hop, serving
``rosbridge``, the rosbridge 2.4.2 subset, and ``mjpeg``, the MJPEG source). Later packages add the Daten sidecar
(C4-05c), the arm bridge (C4-09) and the camera ingest (C4-10).
"""
