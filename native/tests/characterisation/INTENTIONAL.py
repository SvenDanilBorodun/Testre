# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Every difference between the reference image and the native robot tier that is meant (spec C, Appendix 1 A7).

A transcript case whose properties differ from the reference's names one entry here (``rosbridge_transcript.py``'s
``INTENTIONAL_CASES``); a difference without an entry is a defect, and an entry no case uses fails the test
(``test_rosbridge_subset.py::test_every_intentional_entry_is_used``). Each entry says what the reference does,
what the robot tier does instead, and why.
"""

INTENTIONAL = {
    "v1_start_needs_a_leader": (
        "Spec C C5-01, owner R6: in the reference a V1's leader source is the command rail, so a START is accepted and ends after "
        "5 s without data, with a sentence about the first source that is silent. The robot tier records the leader's own "
        "readings and knows from the arm bridge whether the arm follows a leader: a START is refused at once with the reason, "
        "nothing is claimed, and there is nothing a FINISH could end."),
    "v1_may_have_a_leader": (
        "Spec C C5-01, owner R6: the reference's V1 has no leader, the native one may have one and is whole without. Whoever asks "
        "for a take with a leader where none sends reads that none sends, not that this robot has none. The page offers it only "
        "where the station has found one (/roboter-studio/status)."),
    "client_publish_refused": (
        "Appendix 1 A5 row 10 (VB-03): rosbridge 2.4.2 accepts a page's advertise and publish and the message reaches "
        "the bus (/leader/joint_trajectory, the command rail: 2 of 2 arrived in the reference); the subset refuses "
        "every publishing op (advertise, publish, the service-server and action ops, fragment, png) with one WARNING "
        "per client and op, no frame, nothing on the bus. No shipped page publishes."),
    "rosbridge_malformed_frames_close": (
        "Appendix 1 A5 row 14: rosbridge keeps a connection that sends anything; the subset closes it (1008) after 8 "
        "messages that are no JSON object within 10 s. roslib never sends one."),
    "rosbridge_no_call_time_limit": (
        "Appendix 1 A5 row 15, owner R14 (2026-11-28): rosbridge answers 'Timeout exceeded while waiting for service "
        "response' after its default_call_service_timeout of 5.0 s (or a sent 'timeout') while the handler runs on; "
        "the subset answers when the handler returns. User-visible: a call taking 5-60 s - the manual home glide "
        "inside the jog callback, /workflow/start across the torque assert - answers its real result where today's "
        "product reports a failure after 5 s; React's own per-call timers are the only bound."),
    "rosbridge_missing_service_at_once": (
        "Appendix 1 A5 row 16: for a name the graph lists without a server (a node holds a client for it) rosbridge "
        "waits its server_ready_timeout of 1.0 s before 'does not exist'; in one process a service exists or not, "
        "so the subset answers at once with the same text."),
    "rosbridge_no_fragmentation": (
        "Appendix 1 A5 row 18: rosbridge sends a message over its max_message_size of 1 000 000 characters as "
        "'fragment' ops, which roslib 1.4.1 drops (today's page never receives such a message); the subset sends it "
        "as ONE publish frame. User-visible: such a message now reaches the page."),
    "rosbridge_compression_is_none": (
        "Appendix 1 A5 row 21: rosbridge honours compression png, cbor and cbor-raw; the subset serves every "
        "subscription as 'none' and logs one WARNING per client. roslib 1.4.1 always sends 'none'."),
    "mjpeg_waits_for_first_frame": (
        "Appendix 4 B3: web_video_server 2.1.1 falls back to its mjpeg streamer for a topic without a publisher and "
        "ends the response after about 0.2 s with no part; the MJPEG source keeps the stream open until the first "
        "frame comes (React's reader gives up after 8 s and reconnects)."),
    "mjpeg_only_ros_compressed": (
        "Appendix 4 B3: web_video_server answers type=mjpeg and type=png with 200 and never answers vp8 or h264 for "
        "a compressed-only topic; the MJPEG source answers every type but ros_compressed, and a topic that is no ROS "
        "name, with 404. React sends only ros_compressed."),
    "mjpeg_max_fps": (
        "Owner OD-CAM-5 (revision 9): web_video_server sends every frame of the topic; the MJPEG source thins a "
        "stream by the arrival rule of mjpeg.RateRule (max_fps default 15, a URL max_fps of 1-30), the newest frame: "
        "15.0 parts a second from a 30 fps camera, every frame of a 15 fps one and of a topic up to 1.5 x max_fps "
        "(20 fps at 15 keeps 20, the owner's table), at most about 1.5 x max_fps parts a second."),
    "mjpeg_response_framing": (
        "web_video_server 2.1.1 answers a stream as HTTP/1.0 with 'Connection: close' and "
        "'Access-Control-Allow-Origin: *'; the MJPEG source answers HTTP/1.1 with 'Transfer-Encoding: chunked' "
        "(aiohttp's form of a body of unknown length) and neither header. Its one client is the station's relay "
        "(C4-07), which answers the browser on its own origin with its own headers; the framing is that hop's only, "
        "and the app's reader reads the chunked stream (test_mjpeg_source.py's React reader)."),
}
