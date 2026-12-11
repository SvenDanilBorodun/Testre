# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The pinned Temurin 21 JDK of S2 and S-J (spec B, B05): download as the standard user, refuse any
other bytes, unpack with ``zipfile`` into a folder the package SID was granted read and execute on
BEFORE the files arrived (they inherit it), and the javac output parser both spikes judge by.

The pin is ``jdk.json``. ``fetch`` is shared: whichever spike of a run comes first downloads, the other
reuses the unpacked JDK. ``javac_errors`` reads javac's report in the shape ``supervisor.parse_javac_output``
expects (``<file>:<line>: error: <message>`` and the ``symbol:`` line).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import time
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
PIN_PATH = os.path.join(HERE, "jdk.json")
CHUNK = 1 << 20
_ERROR_LINE = re.compile(r"^(?P<file>(?:[A-Za-z]:)?[^\r\n:]+\.java):(?P<line>\d+): error: (?P<message>.+?)\r?$",
                         re.MULTILINE)
_SYMBOL_LINE = re.compile(r"^\s*symbol:\s+\S", re.MULTILINE)


def pin():
    with open(PIN_PATH, encoding="utf-8") as fh:
        return json.load(fh)


def javac_errors(text):
    """[(file, line, message)] of javac's ``error:`` lines; and whether a ``symbol:`` line follows."""
    errors = [(m.group("file"), int(m.group("line")), m.group("message").strip())
              for m in _ERROR_LINE.finditer(text or "")]
    return errors, bool(_SYMBOL_LINE.search(text or ""))


def sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(CHUNK), b""):
            h.update(block)
    return h.hexdigest()


def tree_bytes(path):
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total


def fetch(sandbox, grant=None, log=None):
    """The unpacked JDK's home under ``<sandbox>/jdk`` (reused when complete): (home, detail).
    ``grant(path)`` is called on the empty target folder before anything is unpacked."""
    p = pin()
    base = os.path.join(sandbox, "jdk")
    home = os.path.join(base, p["archive_root"])
    marker = os.path.join(base, ".eb-spike-complete")
    if os.path.isfile(marker) and os.path.isfile(os.path.join(home, "bin", "java.exe")):
        return home, "reused"
    shutil.rmtree(base, ignore_errors=True)
    os.makedirs(base)
    if grant is not None:
        grant(base)
    archive = os.path.join(sandbox, p["file"])
    started = time.monotonic()
    if not (os.path.isfile(archive) and os.path.getsize(archive) == p["size"] and sha256_file(archive) == p["sha256"]):
        tmp = archive + ".part"
        try:
            with urllib.request.urlopen(p["url"], timeout=60) as resp, open(tmp, "wb") as out:
                shutil.copyfileobj(resp, out, CHUNK)
            got_size, got_sha = os.path.getsize(tmp), sha256_file(tmp)
            if got_size != p["size"] or got_sha != p["sha256"]:
                raise OSError(f"the JDK archive is {got_size} bytes with sha256 {got_sha}; the pin says "
                              f"{p['size']} bytes and {p['sha256']}")
            os.replace(tmp, archive)
        finally:
            if os.path.exists(tmp):           # a broken or refused download leaves nothing behind
                os.remove(tmp)
    downloaded = time.monotonic() - started
    with zipfile.ZipFile(archive) as z:
        for member in z.namelist():
            if member.startswith(("/", "\\")) or ".." in member.replace("\\", "/").split("/"):
                raise OSError(f"an unsafe path in the JDK archive: {member!r}")
        z.extractall(base)
    os.remove(archive)
    with open(marker, "w", encoding="utf-8") as fh:
        fh.write(p["release_name"] + "\n")
    if log:
        log.line(f"JDK {p['release_name']} fetched in {downloaded:.0f} s, unpacked in {time.monotonic() - started:.0f} s")
    return home, f"{p['release_name']} fetched and unpacked in {time.monotonic() - started:.0f} s"


def exe(home, name):
    return os.path.join(home, "bin", name + (".exe" if sys.platform == "win32" else ""))
