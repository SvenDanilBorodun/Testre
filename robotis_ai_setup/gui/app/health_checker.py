"""Health checking for containers and web UI."""

import http.client
import time
import urllib.request
import urllib.error

from .constants import PORT_WEB_UI, WEB_UI_POLL_INTERVAL, WEB_UI_POLL_TIMEOUT


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        return None


# Every probe asks this PC itself. urllib's default opener would hand even
# localhost to the school's proxy (Windows' proxy setting covers it unless an
# exception names it; a browser never does that) and would follow a redirect to
# somebody else's page.
_DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect)

# In the index.html of every release from 2.41.0 on (and long before), so an
# older image is recognised too. nginx serves it uncompressed to a client that
# asks for no encoding, and it is about 1 kB long.
_OWN_PAGE_MARKS = (b"<title>EduBotics</title>", b'<div id="root">')
_PAGE_READ_MAX = 64 * 1024


def _own_page(host: str, port: int) -> bool | None:
    """Whose page answers on the web UI's port: ``True`` EduBotics' own,
    ``False`` another program's (XAMPP serves port 80 too), ``None`` nobody's yet
    (nothing listens, or Docker's port forwarder hangs up while nginx starts)."""
    try:
        with _DIRECT.open(f"http://{host}:{port}/", timeout=3) as resp:
            page = resp.read(_PAGE_READ_MAX)
            return resp.status == 200 and all(mark in page for mark in _OWN_PAGE_MARKS)
    except urllib.error.HTTPError as exc:   # a redirect or an error page: ours is a plain 200
        exc.close()
        return False
    except OSError:                         # URLError, a timeout and a dropped connection are OSErrors
        return None
    except http.client.HTTPException:       # something that speaks no HTTP
        return False


def check_web_ui(host: str = "localhost", port: int = PORT_WEB_UI) -> bool:
    """Check if EduBotics' own web UI is responding."""
    return _own_page(host, port) is True


def foreign_web_ui(host: str = "localhost", port: int = PORT_WEB_UI) -> bool:
    """Check if another program's page answers where the web UI should be."""
    return _own_page(host, port) is False


# Both robot transports are probed THROUGH the physical_ai_manager nginx
# same-origin proxy, because as of 2026-08-06 they have no host port publish
# at all (see docker-compose.yml): rosbridge is unauthenticated, and a
# cross-origin WebSocket handshake gets no CORS preflight, so any page open in
# the student's browser could have driven the arm. The proxy paths below are
# the ONLY route in, and nginx gates /rosbridge on an Origin allowlist that
# deliberately admits an ABSENT Origin (a browser cannot omit it on a WS
# handshake) — which is exactly why these two non-browser probes still work.
#
# BOTH constants must name a path an nginx `location` actually PROXIES. This
# is not a formality: `/video/` was correct only while nginx carried a
# `location /video/` PREFIX. Narrowing that to `location = /video/stream`
# (to keep web_video_server's HTML-reflecting `stream_viewer` off our origin)
# left this probe matching nothing but the SPA catch-all
# `location / { try_files $uri /index.html; }` — which answers 200 from
# nginx itself. `check_video_server` therefore returned True even with the
# robot container stopped: a health check that could never fail. The paths
# are now fenced against nginx.conf by
# tests/test_rosbridge_origin_gate.py::ProbePathsActuallyRouteToTheUpstream.
_PROXY_ROSBRIDGE_PATH = "/rosbridge"
# The exact path the app itself requests (`<base>/stream?…`), so the probe
# rides the same location the cameras do. Any answer that is not one of
# nginx's own gateway errors proves web_video_server replied — a 4xx to a
# topic-less GET is a liveness signal, exactly as for rosbridge's 400.
_PROXY_VIDEO_PATH = "/video/stream"

# An nginx 502/503/504 means "the upstream did not answer" — the robot
# container is down. ANY other HTTP status is proof the upstream replied and
# is therefore alive, including 4xx: a plain GET to rosbridge's WebSocket
# endpoint answers 400 ('Can "Upgrade" only to "WebSocket".'), which is a
# LIVENESS signal, not a failure.
_UPSTREAM_DOWN_STATUSES = frozenset({502, 503, 504})


def _upstream_alive(path: str, host: str, port: int, timeout: int = 3) -> bool:
    """True when the proxied upstream itself answered.

    Deliberately NOT `status == 200`: this must never become a stub that
    always returns True, and it must not report a live robot as dead just
    because the endpoint answers 4xx to a non-WebSocket GET.
    """
    url = f"http://{host}:{port}{path}"
    req = urllib.request.Request(url, method="GET")
    try:
        with _DIRECT.open(req, timeout=timeout) as resp:
            return resp.status not in _UPSTREAM_DOWN_STATUSES
    except urllib.error.HTTPError as exc:
        # urllib raises on >=400, so the rosbridge 400 lands here — that is
        # the alive case. Only nginx's own gateway errors mean down.
        # HTTPError IS a response object and holds an open socket; these
        # probes run in a poll loop, so close it explicitly rather than
        # leaving it to the GC.
        try:
            exc.close()
        except Exception:  # noqa: BLE001
            pass
        return exc.code not in _UPSTREAM_DOWN_STATUSES
    except (urllib.error.URLError, OSError, TimeoutError):
        # nginx itself unreachable (manager container down / port closed).
        return False


def check_rosbridge(host: str = "localhost", port: int = PORT_WEB_UI) -> bool:
    """Check if rosbridge is alive behind the manager's same-origin proxy.

    Stronger than the old raw TCP connect to the published :9090: a docker
    port-publish accepts a TCP connection as soon as docker-proxy binds, even
    when the process inside the container is dead. Going through the proxy
    means only an answer FROM ROSBRIDGE counts.
    """
    return _upstream_alive(_PROXY_ROSBRIDGE_PATH, host, port)


def check_video_server(host: str = "localhost", port: int = PORT_WEB_UI) -> bool:
    """Check if web_video_server is alive behind the manager's proxy."""
    return _upstream_alive(_PROXY_VIDEO_PATH, host, port)


def wait_for_web_ui(
    timeout: int = WEB_UI_POLL_TIMEOUT,
    interval: int = WEB_UI_POLL_INTERVAL,
    callback=None,
) -> bool:
    """Poll until web UI is ready or timeout.

    Args:
        timeout: Max seconds to wait.
        interval: Seconds between polls.
        callback: Optional function called with (elapsed, timeout) for progress.

    Returns:
        True if web UI became available.
    """
    start = time.time()
    while time.time() - start < timeout:
        if check_web_ui():
            return True
        elapsed = int(time.time() - start)
        if callback:
            callback(elapsed, timeout)
        time.sleep(interval)
    return False


def full_health_check() -> dict[str, bool]:
    """Run all health checks and return results."""
    return {
        "web_ui": check_web_ui(),
        "rosbridge": check_rosbridge(),
        "video_server": check_video_server(),
    }
