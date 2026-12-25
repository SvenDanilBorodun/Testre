---
paths:
  - "native/engine/edubotics_station/**"
  - "native/engine/edubotics_proc/internal_zone.py"
  - "native/tests/test_front_local_zone.py"
  - "native/tests/test_front_rebinding.py"
  - "native/tests/test_front_proxy.py"
  - "native/tests/test_front_no_token_in_logs.py"
  - "native/tests/test_stable_port.py"
  - "native/tests/test_station_settings.py"
  - "native/tests/js/front_page.mjs"
# Named in this rule but governed by another one: no load from these.
mentions:
  - "native/host/edubotics_host/machine.py"
  - "native/host/edubotics_host/session.py"
  - "physical_ai_tools/physical_ai_manager/src/utils/piMode.js"
  - "native/engine/edubotics_robot/internal_http.py"
  - "native/engine/edubotics_proc/net.py"
  - "native/engine/edubotics_proc/listening_loop.py"
  - "native/engine/edubotics_proc/log_drain.py"
  - "native/engine/edubotics_runtime/shutdown.py"
  - "native/engine/edubotics_runtime/logger.py"
  - "native/tests/test_exclusive_listener.py"
  - "native/tests/tools/station_rig.py"
  - "native/tests/differential/rosbridge_transcript.py"
  - "robotis_ai_setup/tests/test_student_nginx_rebinding.py"
  - "physical_ai_tools/physical_ai_manager/nginx.conf"
  - "physical_ai_tools/physical_ai_manager/src/utils/rosConnectionManager.js"
  - "physical_ai_tools/physical_ai_manager/src/utils/mjpegStream.js"
  - "physical_ai_tools/physical_ai_manager/src/features/editDataset/api/datenHttp.js"
---

# native-station-front

_Spec C, C4-07: the station's front, the page's web server on 127.0.0.1: its port, its zone, the window's session, the static files, the hops to the robot tier and the Daten sidecar, and what its log may hold. Loaded automatically when a file matching this rule's `paths:` is read, written or edited; the index is in the root `CLAUDE.md`._

## The rules of a request, in their order (`front.py::Front`)

- **`Host`** (`zones.py::LocalZone`): exactly one, `127.0.0.1:<P>`; anything else, `localhost:<P>` included, closes the connection without a byte, on every path and for a request with `Expect` (aiohttp's low-level `web.Server`, no application). aiohttp's parser itself refuses HTTP/1.1 with no `Host` or two, and a malformed head, with its 400. The zone is made from the accepting socket's own address, never from a header; the lan zone (C7-03) is a second listener with a zone of its own.
- **`/__session?k=<key>&next=<path>`** (`session.py`): GET only; `next` is decoded once and must be a path of this origin in printable ASCII (`//…`, a backslash, a tab, a missing or a second `next` are 400 and spend no key); the one-time key is the first line of the station's stdin and good once (403 after that). It answers 303 with the cookie `edubotics_host_session` (256 bits of its own, `HttpOnly; SameSite=Strict; Path=/`), `no-referrer` and `no-store`. **The host navigates through the WebView2 API**: a navigation that a page starts is cross-site, so the browser stores the Strict cookie but does not send it to `next`, and the key is spent. **`Front.new_session`** (the host's `new_session {key}`, answered by `session_ready`) replaces the session whole: the old cookie and an unspent old key open nothing any more, every open connection is closed, and the environment stays.
- **The cookie** on every other path: 401 without a body. **`Origin`** then: what carries `Upgrade`, and `/rosbridge` always, needs exactly `http://127.0.0.1:<P>` (absent is refused); any method but GET and HEAD is refused with a foreign one. 403. The cookie is no answer to either: browsers send it from every port of 127.0.0.1.
- **Each rule stops an attack the others let through**, and `test_front_local_zone.py::test_each_rule_alone_stops_an_attack` proves it on the real code by taking one out at a time. Never merge or drop one because another „covers“ it.
- **The page has a policy of its own** (`static.PAGE_POLICY`, `Content-Security-Policy` on every file of the build: a script started as a worker has its own file's, not the page's): scripts, sockets, pictures and media of the station itself, `https:` and `wss:` for the cloud, `data:` and `blob:` pictures, inline styles (Blockly, the code editor and the toasts write them), and no frame, form, object or base at all. Its point is the PC: a cookie knows no port, so without it whatever the page loads from another port of 127.0.0.1 brings the window's session along (nine ways of nine, in Chromium). Never add `http:`, `ws:` or a frame to it. A page that needs something new from outside fails in the app's window alone and not in the browser of a developer: look at it behind the station's front.
- **The four security headers** go onto every response from one place (`front.py::_Request`'s prepare hook), the parser's 400, the 101 and relayed answers included; the Daten paths and `/__session` say `no-referrer`. Their values and the cache rules are `nginx.conf`'s, which the tests read. INTENTIONAL: a method a path does not take is 405 where nginx says 403.

## Paths

- **The page is told who serves it, on its way out and never in the file** (`static.with_host`: `index.html` is the Pi's and the teacher web's too): the zone's `marker` as a JSON data block that `utils/piMode.js` reads before it asks for the marker, and `crossorigin="use-credentials"` on the manifest's link. A page without `<head>` or without that link is served as it is, with one `[ERROR]`.
- Routes match the path as it was sent; a path spelled any other way is the page. `/rosbridge`, `/video/stream` (GET), `/daten-api/` (GET, HEAD), `/pi-mode.json` (`{"pi": false, "station": "windows"}`); `/api/system/` is `system_api.py`'s (`native-station-supervisor.md`); `/pair/` is 404 JSON, never the page.
- **Static files** (`static.py::StaticFiles`): only what the build's `web-manifest.json` names, `{"files": ["index.html", …]}` (the build writes it, C7-01), read once into a table; a request is a lookup in it and never a path on disk. A name that is no plain relative path, or no `index.html`, refuses the start; a listed file that is missing is logged and becomes the page. The cache rule follows the file that is SERVED (a hashed name that is gone gets the page and its `no-store`); what is neither the page, `version.json` nor under `static/` is `no-cache`, so an update of the app reaches the window. A compressed copy beside a listed file is never served, though aiohttp looks for one. The content types are `static.CONTENT_TYPES`, never Python's `mimetypes`, which reads the Windows registry; a new kind of file in `public/` needs an entry.

## The hops (`proxy.py::Hops`)

- The supervisor says what is there: `open(secret)` before it starts a tier, `tier_event(event)` with every control event of it (`ready`'s `internal_port`, `port` for `daten`, in either order), `close()` when it is gone. No port, nobody listening or a broken answer is 502, for Daten `{"error": "sidecar_down"}`, which its page retries.
- **Allowlists cross a hop, both ways** (`REQUEST_HEADERS`, `RESPONSE_HEADERS`): never the cookie, `Origin`, `Referer`, a page's own `X-EduBotics-Internal`, or a hop's CORS header. The internal header goes out exactly once. Header, paths and the secret's shape are `edubotics_proc/internal_zone.py`'s, which the robot tier reads too.
- **No byte goes out before the listener is known to be this account's** (`_OwnListeners`, `ports.py::listener_account`: Windows' TCP table and the owning process's token): a sidecar that dies frees its port before the station hears of it, any account of the PC may bind it, and the secret opens the arm. The connection is closed whenever the answer is not this account, a lookup that fails included. The hops never use the environment's proxies (aiohttp's `trust_env` stays off here; `native-network-trust.md` has the list), and keep no connection.
- Bodies are relayed as they come and as they are (nothing is unpacked: the length a hop states is that of its bytes; no compression is offered on `/rosbridge`); an answer cut short closes the page's connection, never ends as if whole. A picture ends with its connection.
- `/rosbridge` connects to the tier first, then accepts the page. The tier's end closes the page with 1012, and `rosConnectionManager` reconnects.

## Port and process

- **The port is the page's origin, so an account keeps it** (`ports.py`): `stable_port(SID)` in 29184–29951, the first free one from there at the first start, stored as `port` in `%LOCALAPPDATA%\EduBoticsStation\settings.json` beside the other settings. A stored port is waited for `PORT_RELEASE_S` and then `bind_failed {port}`: nothing bound, stored or served until `rebind`; only `new_port: true` moves on and writes one German `[WARNUNG]` line (another one when the new port could not be stored). `LAN_PORT` lies outside the range.
- **`settings.json` is lost to nobody** (`settings.py`, for every writer). Only `FileNotFoundError` is a first start. A file that cannot be read is waited for (`PATIENCE_S`) and then `settings.Unreadable`: exit 4, the German sentence is the last line of stderr, the file stays as it is. A damaged one is kept as `settings.json.damaged-<n>` and said in German. A writer holds `locked` from its read to its store and stores every key it read (a lock file that is there and cannot be opened is waited for, then `Unreadable`; without a lock only where that file cannot even be made); the port is chosen under the same lock, so two first starts at once store the port that is served.
- `python -X utf8 -I -m edubotics_station --control <n> --web <dir>`: `port`, then `ready`; `shutdown` or the channel's end is exit 0; refusals are one English line, exit 2 or 3; exit 5 is a station whose listener ended, which nobody could reach any more. A line that is no event is skipped, as in the robot tier's `ControlChannel`, and never quoted: an event may carry a key (`new_session`, C4-12).
- The loop is `listening_loop.py::new_event_loop`, never asyncio's own (`native-rosbridge-mjpeg.md`).
- **The station loads nothing of the robot's stack** (no `edubotics_robot`, no numpy): the System page comes up when that stack does not. `__main__` loads no aiohttp before `main()`: aiohttp makes its TLS contexts at import, and Windows' certificate store must go in first (P17).
- **No text of a request in any log line** (`logging_redact.py`): the station's own lines quote none, and a library's record is written as its logger, its place and the kind of its error. Never log a path, a header or an exception's text here.

## The proof

- `test_front_local_zone.py::RunningFront` is a real `Front` on a real exclusive socket, asked with raw bytes. The relays run against `rosbridge_transcript.SubsetHost`, the Daten sidecar's own HTTP server and once the whole real tier; the page's side is React's own `mjpegStream.js`, `rosConnectionManager.js` with the app's roslib and `datenHttp.js` in Node (`js/front_page.mjs`; without the app's node_modules the roslib test skips, and `EDUBOTICS_REQUIRE_ROSLIB=1` makes that a failure).
