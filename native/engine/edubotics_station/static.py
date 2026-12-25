# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The page's files (spec C, C4-07; Appendix 4 B3).

Only what the student build's ``web-manifest.json`` names is a file: ``{"files": ["index.html", "static/js/app-1a2b.js",
...]}``, written by the build that made them (C7-01). It is read once, at the start, into a table of URL path to file; a
request is one lookup in that table, so no path a client sends ever reaches the file system, encoded, relative or named
like a Windows device. Any other path is the page itself: React reads its own routes.

The cache rule follows the file that is SERVED, not the path that was asked: a hashed name that is gone gets the page,
which must not be kept. Beyond the two rules of nginx the rest is revalidated on every use, since a browser would else
keep it for a tenth of its age, across an update of the app.

The page itself is served from memory, with two things written into it on its way out (``with_host``): the build is one for the
Orange Pi and today's Windows product as well, so its file says neither.
"""

from __future__ import annotations

import functools
import json
from pathlib import Path, PurePosixPath
import re

from aiohttp import web

from edubotics_runtime.logger import Logger

MANIFEST = "web-manifest.json"
PAGE = "index.html"
# Our own table: Python's ``mimetypes`` reads the Windows registry, where any program may have renamed ``.js``.
CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8",
    ".json": "application/json", ".txt": "text/plain; charset=utf-8", ".svg": "image/svg+xml", ".png": "image/png",
    ".webp": "image/webp", ".gif": "image/gif", ".ico": "image/x-icon", ".cur": "image/x-icon", ".woff2": "font/woff2",
    ".mp3": "audio/mpeg", ".pdf": "application/pdf", ".stl": "model/stl", ".urdf": "application/xml",
}
_NAME = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]*(/[A-Za-z0-9_-][A-Za-z0-9._-]*)*")
_NEVER_KEPT = {"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0", "Pragma": "no-cache"}
_KEPT = {"Cache-Control": "public, max-age=31536000, immutable"}
_REVALIDATED = {"Cache-Control": "no-cache"}
# What the page may load and speak to: the station itself, and the cloud, which is https. Another program of this PC is neither, and to
# it the browser would bring the window's cookie: a cookie knows no port. The styles are the ones the page's libraries write themselves.
PAGE_POLICY = "; ".join(("default-src 'self'", "style-src 'self' 'unsafe-inline'", "img-src 'self' data: blob:", "connect-src 'self' https: wss:",
                         "frame-src 'none'", "object-src 'none'", "base-uri 'none'", "form-action 'none'", "frame-ancestors 'none'"))
_HOST_BLOCK = '<script type="application/json" id="edubotics-host">{}</script>'       # read by the page's utils/piMode.js
_LOGGER = Logger("edubotics_station")


class BadManifest(ValueError):
    """The build under ``--web`` cannot be served."""


class _ListedFile(web.FileResponse):
    def _get_file_path_stat_encoding(self, accept_encoding: str):
        """aiohttp's own, without its look for a compressed sibling: a file nobody listed."""
        return super()._get_file_path_stat_encoding("")


def with_host(page: bytes, host: dict) -> bytes:
    """The page told by whom it is served, in a data block (no Content Security Policy counts one as a script): it need not
    ask, can never take itself for another host's page and never waits for the answer. And its web manifest is fetched with the
    window's cookie, or each load costs a 401. A page with no place for either is served as it is, and asks."""
    said = json.dumps(host).replace("<", "\\u003c")
    page, blocks = re.subn(rb"<head>", lambda head: head[0] + _HOST_BLOCK.format(said).encode("ascii"), page, count=1)
    page, links = re.subn(rb"<link (?=[^>]*\brel=.?manifest\b)", b'<link crossorigin="use-credentials" ', page, count=1)
    if not (blocks and links):
        _LOGGER.error("the page of the build has no head or names no web manifest: it is served as it is")
    return page


class StaticFiles:
    """The files of the build in ``root``; ``missing`` names the listed ones that are not there."""

    def __init__(self, root: Path) -> None:
        try:
            names = json.loads((root / MANIFEST).read_bytes())["files"]
        except (OSError, ValueError, KeyError, TypeError) as error:
            raise BadManifest(f"{root / MANIFEST} is no manifest ({type(error).__name__})") from None
        if not isinstance(names, list) or not all(isinstance(n, str) and _NAME.fullmatch(n) for n in names):
            raise BadManifest(f"{root / MANIFEST} names something that is no file of the build")
        self.missing = [name for name in names if not (root / name).is_file()]
        self.files = {"/" + name: (root / name, _headers(name)) for name in names if name not in self.missing}
        if "/" + PAGE not in self.files:
            raise BadManifest(f"{root / MANIFEST} names no {PAGE}, or it is missing")
        file, self._page_headers = self.files.pop("/" + PAGE)
        self._page = functools.cache(functools.partial(_page_for, file.read_bytes()))

    def response(self, path: str, host: dict) -> web.StreamResponse:
        """The file of the decoded URL path ``path``, else the page, told that ``host`` serves it."""
        found = self.files.get(path)
        if found is None:
            return web.Response(body=self._page(json.dumps(host)), headers=self._page_headers)
        return _ListedFile(found[0], headers=found[1])


def _page_for(page: bytes, host: str) -> bytes:
    return with_host(page, json.loads(host))


def _headers(name: str) -> dict:
    kind = CONTENT_TYPES.get(PurePosixPath(name).suffix.lower(), "application/octet-stream")
    cache = _NEVER_KEPT if name in (PAGE, "version.json") else _KEPT if name.startswith("static/") else _REVALIDATED
    return {"Content-Type": kind, "Content-Security-Policy": PAGE_POLICY, **cache}         # a worker has its own file's, not the page's
