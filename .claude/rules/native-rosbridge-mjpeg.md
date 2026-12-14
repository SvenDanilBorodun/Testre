---
paths:
  - "native/engine/edubotics_robot/rosbridge.py"
  - "native/engine/edubotics_robot/mjpeg.py"
  - "native/engine/edubotics_robot/internal_http.py"
  - "native/engine/edubotics_proc/net.py"
  - "native/tests/test_rosbridge_subset.py"
  - "native/tests/test_mjpeg_source.py"
  - "native/tests/test_exclusive_listener.py"
  - "native/tests/differential/rosbridge_transcript.py"
  - "native/tests/fixtures/rosbridge_reference/**"
  - "native/tests/characterisation/**"
  - "native/tests/js/**"
# Named in this rule but governed by another one: no load from these.
mentions:
  - "native/engine/edubotics_runtime/bus.py"
  - "native/engine/edubotics_robot/bootstrap.py"
  - "native/tests/test_bootstrap_order.py"
  - "native/tests/test_robot_tier_boot.py"
  - "native/engine/edubotics_runtime/qos.py"
  - "native/engine/edubotics_idl/convert.py"
  - "native/tests/differential/scenarios/r09b_latched_replay.py"
  - "physical_ai_tools/physical_ai_manager/src/utils/mjpegStream.js"
  - "physical_ai_tools/physical_ai_manager/src/hooks/useMjpegStream.js"
---

# native-rosbridge-mjpeg

_Spec C, C4-06: the robot tier's internal HTTP server, the rosbridge 2.4.2 subset and the MJPEG source inside it, and their proof against the A6 reference image. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

## The internal HTTP server

- **One listener, ours** (`edubotics_proc/net.py::listen_exclusive`): an IPv4 literal only (never `localhost`), on Windows `SO_EXCLUSIVEADDRUSE` before `bind` and never `SO_REUSEADDR`, no option elsewhere, closed when the bind fails. aiohttp is handed the socket (`web.SockSite`). `test_exclusive_listener.py` holds the order on a recording socket, a real second bind of the port failing with and without `SO_REUSEADDR` (also on the Windows leg), and an AST fence: no module of `native/engine` but `net.py` names `bind`, `listen`, an asyncio server or endpoint, an aiohttp site but `SockSite`, `run_app`, a `socketserver`, `http.server` or `wsgiref` server, `SimpleXMLRPCServer` or `multiprocessing.connection.Listener` (called, handed on, imported, a literal `getattr` or key); `inspect.signature(...).bind` is the one recognised non-socket `bind`; a computed name stays unseen.
- **`internal_http.InternalServer`** serves `ROSBRIDGE_PATH` (`/rosbridge`, WebSocket) and `STREAM_PATH` (`/video/stream`) on `127.0.0.1:0`, the station's paths, from an event loop on its own thread. EVERY request must carry `HEADER` (`X-EduBotics-Internal`) with the tier's internal secret, compared with `hmac.compare_digest` in a middleware before any handler: without it the transport is closed with no byte answered (no 101, no status line) and one WARNING names no path. The secret is the first line of the tier's stdin (`read_secret`: 43 to 128 characters of base64url, as `secrets.token_urlsafe(32)` makes); without one the tier refuses with exit 2. `__main__` starts the server before `bootstrap.boot`, puts its port into `ready` as `internal_port` and stops it after the node (`test_bootstrap_order.py` holds the order). Before the node's `rclpy.init()` and after its shutdown both paths answer 503 (`live_bus`). `handler_cancellation`: a lost connection cancels its handler, so a waiting stream and pending calls end with their client, and a connection reset while frames flow leaves no traceback, no 'Error handling request' and no unretrieved task exception in the log. `stop` closes every WebSocket with 1001, ends every stream and the loop, each half within `STOP_S`.

## The rosbridge subset (`rosbridge.py`)

- **A port of rosbridge 2.4.2, never a redesign**: rosbridge_library's MultiSubscriber, SubscriberManager, Subscription and MessageHandler rules on bus handles and one asyncio loop. Ops `subscribe`, `unsubscribe`, `call_service`; field checks `basic_type_check`'s (a float `throttle_rate` drops the subscribe, logged). One bus subscription per topic for every client, rosbridge's QoS (depth 10, VOLATILE and BEST_EFFORT; TRANSIENT_LOCAL and RELIABLE when every publisher latches; BEST_EFFORT when one is). The topic's type is the graph's; a given `type` loads in either spelling; a wrong-typed FIRST subscription of a topic is refused (logged, nothing sent), a wrong-typed one after a right one is logged and receives the topic converted with its own type. Every later `subscribe` op gets a short-lived reader whose first message (a latched topic's replay) goes to the new subscribers only, so a client re-subscribing a non-latched topic receives its next message twice, as from 2.4.2. Per client and topic the ids merge to one stream at the minimum `throttle_rate` and `queue_length` (`_Throttle`: pass, leading-edge throttle, or the newest N one per interval); a `publish` frame holds exactly `op`, `topic`, `msg`.
- **Calls**: the type comes from the graph (a `type` field is ignored), `args` an object, a list mapped onto the fields in order, anything else no args; IDL defaults fill the rest (`edubotics_idl/convert.py`, rosbridge's texts). Every call is a task of the loop with no pool bound and NO time limit (owner R14). A missing service answers at once. A connection's end cancels its pending calls and frees its topics.
- **Refused**, one WARNING per client and op, nothing on the bus, no frame: every publishing op (`advertise`, `publish`, the service-server and action ops, `fragment`, `png`). An unknown op, a message without `op`, a bad field: no frame, one log line. A message that is no JSON object: no frame; `MALFORMED_LIMIT` (8) within 10 s close the connection (1008). Frames are compact ASCII JSON with `null` for every non-finite float, also in a fixed-size array; a message over 1 000 000 characters is ONE frame; `compression` is served as `none` (one WARNING per client). A client with more than `SEND_BACKLOG_BYTES` (64 MiB) waiting is closed (1013); 2.4.2 buffers without a bound.
- **Another bus participant** (`bus.py`: the subset's handles have `participant`): a topic carries one type per participant and a publisher matches only subscriptions of its type, so a browser's wrong-typed subscription never makes the node's `create_publisher` raise. The graph reads (`topic_types`, `publisher_profiles`, `service_type`) answer every participant. A latched writer's history reaches a late reader only when it is TRANSIENT_LOCAL and RELIABLE (`qos.receives_history`, measured with real rclpy and held by `native/tests/differential/scenarios/r09b_latched_replay.py`): a page that subscribed before a latched publisher existed gets no replay on a later subscribe op, as from 2.4.2.

## The MJPEG source (`mjpeg.py`)

- `type=ros_compressed&topic=<bare topic>` streams the bus topic `<topic>/compressed` (React's `utils/mjpegStream.js::videoStreamUrl` sends it bare); the query is decoded once; any other `type`, and a topic that is no ROS name, is 404. web_video_server 2.1.1's wire as recorded: `Content-Type: multipart/x-mixed-replace;boundary=boundarydonotcross`, the body opening with the boundary, per part `Content-type`, `X-Timestamp`, `Content-Length`, the frame's bytes untouched, then CRLF and the boundary (the one module of `native/engine` that writes a CR: `test_robot_tier_boot.py::SOCKET_CRLF`). Each stream subscribes RELIABLE VOLATILE depth 1 before its head goes out (a BEST_EFFORT publisher is never streamed, as from web_video_server) and waits for a first frame however long. `RateRule`: at most `max_fps` parts a second (15; a URL value of 1 to 30), a frame a part when its arrival is at least `1/max_fps - T/2` after the last part's, `T` the median of the last 30 inter-arrival times (`1/max_fps` before 5 are known); an accepted frame replaces the one still waiting, never queued.

## The proof

- **`native/tests/differential/rosbridge_transcript.py`**: one fixture node (rclpy names only, both sides), one aiohttp client, 35 cases (every A5 row, the type rules, the late latched publisher, the MJPEG wire and a BEST_EFFORT camera). `--record` runs real rosbridge and web_video_server beside the fixture in `REFERENCE_IMAGE` (local, never pulled; committed code only) into `fixtures/rosbridge_reference/`; the subset host (`--serve subset`) runs the runtime, the fixture and `InternalServer` in one process. `rosbridge_transcript.properties` keeps classes, never interleavings. `test_rosbridge_subset.py` holds every case to the reference but those `INTENTIONAL_CASES` names, which must answer `SUBSET_EXPECTED` and still differ; with `EDUBOTICS_REFERENCE_CHECK=1` it records the reference again.
- **`native/tests/characterisation/`**: `transcripts.py` runs t01 (idle connect) and t02 (a simulator program) against the image's real node under its bringup launch and against the real robot tier (`ready`'s `internal_port`, the secret); `test_characterisation.py` holds them equal but for `transcripts.PENDING` gaps, each naming its closing package and failing once it no longer occurs (the Daten state until C5-05). `INTENTIONAL.py` holds every meant difference with its reason; an entry no case uses fails.
- **Node harnesses** (`native/tests/js/`): `stream_urls.mjs` and `mjpeg_reader.mjs` run the app's own `mjpegStream.js` (`createMjpegParser`, `boundaryFromContentType`; `hooks/useMjpegStream.js` reads the same way) in `test_mjpeg_source.py`, which needs `node` only; `roslib_client.mjs` drives the app's own roslib 1.4.1 through a relay that adds the internal header and runs where `physical_ai_manager/node_modules` is installed.
