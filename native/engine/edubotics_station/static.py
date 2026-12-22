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
"""

from __future__ import annotations

import json
from pathlib import Path, PurePosixPath
import re

from aiohttp import web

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


class BadManifest(ValueError):
    """The build under ``--web`` cannot be served."""


class _ListedFile(web.FileResponse):
    def _get_file_path_stat_encoding(self, accept_encoding: str):
        """aiohttp's own, without its look for a compressed sibling: a file nobody listed."""
        return super()._get_file_path_stat_encoding("")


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

    def response(self, path: str) -> web.FileResponse:
        """The file of the decoded URL path ``path``, else the page."""
        file, headers = self.files.get(path) or self.files["/" + PAGE]
        return _ListedFile(file, headers=headers)


def _headers(name: str) -> dict:
    kind = CONTENT_TYPES.get(PurePosixPath(name).suffix.lower(), "application/octet-stream")
    cache = _NEVER_KEPT if name in (PAGE, "version.json") else _KEPT if name.startswith("static/") else _REVALIDATED
    return {"Content-Type": kind, **cache}
