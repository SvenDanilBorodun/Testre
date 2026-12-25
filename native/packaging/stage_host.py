# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Stages what the app's window needs beside its own code (spec C, C4-12a), and makes the table it speaks to WebView2 by.

    <python> -I stage_host.py --destination <dir> [--package <a downloaded nupkg>]

    <dir>\\WebView2Loader.dll             Microsoft's, signed by Microsoft: finds the PC's WebView2 Runtime. ``webview2.pin`` names it
    <dir>\\WebView2-LICENSE.txt           its licence, which goes with every copy, and
    <dir>\\WebView2-NOTICE.txt            the notices of what is in it
    <dir>\\EduBotics.ico                  the window's icon

    <python> -I stage_host.py --api [--check] [--package <a downloaded nupkg>]

writes ``native/host/edubotics_host/webview2_api.py`` out of ``WebView2.idl``, Microsoft's own description of the interfaces, with their
licence beside it and its digest in ``webview2.pin``, or with ``--check`` only compares: a method called by another one's number ends the
process, so no number in that table is ever typed. The numbers and the interfaces' ids are held to Microsoft's C header as well. The file
carries Microsoft's notice and not ours, the one of its kind (``test_native_protocol_headers.py::GENERATED``), so it may hold nothing of ours:
two tables in the form ``written`` gives them.

C7-01's build calls the first after stage_base.ps1, and so does the proof's Windows leg. It runs on any platform. The standard
library only. Exit codes: 0 done; 1 refused or failed (the reason on stderr).
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import shutil
import sys
import urllib.request
import zipfile

PACKAGING = Path(__file__).resolve().parent
REPO = PACKAGING.parents[1]
PIN = PACKAGING / "webview2.pin"
API = REPO / "native" / "host" / "edubotics_host" / "webview2_api.py"            # its licence: API.with_suffix(".LICENSE.txt")
ICON = REPO / "robotis_ai_setup" / "gui" / "assets" / "icon.ico"
DOWNLOAD_S = 120

INTERFACES = """
ICoreWebView2Environment ICoreWebView2EnvironmentOptions ICoreWebView2EnvironmentOptions3
ICoreWebView2Controller ICoreWebView2Controller2 ICoreWebView2Controller4
ICoreWebView2 ICoreWebView2_4 ICoreWebView2_13 ICoreWebView2_18
ICoreWebView2Settings ICoreWebView2Settings9 ICoreWebView2Profile ICoreWebView2Profile2
ICoreWebView2NavigationStartingEventArgs ICoreWebView2NavigationCompletedEventArgs
ICoreWebView2NewWindowRequestedEventArgs ICoreWebView2ProcessFailedEventArgs ICoreWebView2DownloadStartingEventArgs
ICoreWebView2DownloadOperation ICoreWebView2LaunchingExternalUriSchemeEventArgs ICoreWebView2PermissionRequestedEventArgs
ICoreWebView2WebResourceRequestedEventArgs ICoreWebView2WebResourceRequest ICoreWebView2WebResourceResponse
ICoreWebView2CreateCoreWebView2EnvironmentCompletedHandler ICoreWebView2CreateCoreWebView2ControllerCompletedHandler
ICoreWebView2NavigationStartingEventHandler ICoreWebView2NavigationCompletedEventHandler ICoreWebView2NewWindowRequestedEventHandler
ICoreWebView2ProcessFailedEventHandler ICoreWebView2DownloadStartingEventHandler ICoreWebView2LaunchingExternalUriSchemeEventHandler
ICoreWebView2PermissionRequestedEventHandler ICoreWebView2WebResourceRequestedEventHandler
ICoreWebView2ExecuteScriptCompletedHandler ICoreWebView2ClearBrowsingDataCompletedHandler
""".split()
VALUES = """
COREWEBVIEW2_BROWSING_DATA_KINDS_DOWNLOAD_HISTORY COREWEBVIEW2_BROWSING_DATA_KINDS_GENERAL_AUTOFILL
COREWEBVIEW2_BROWSING_DATA_KINDS_PASSWORD_AUTOSAVE COREWEBVIEW2_BROWSING_DATA_KINDS_BROWSING_HISTORY
COREWEBVIEW2_MOVE_FOCUS_REASON_PROGRAMMATIC COREWEBVIEW2_PERMISSION_STATE_DENY
COREWEBVIEW2_PROCESS_FAILED_KIND_BROWSER_PROCESS_EXITED COREWEBVIEW2_PROCESS_FAILED_KIND_RENDER_PROCESS_EXITED
COREWEBVIEW2_WEB_RESOURCE_CONTEXT_DOCUMENT
""".split()
HEADER = '''# Copyright (C) Microsoft Corporation. All rights reserved.
#
# Made by native/packaging/stage_host.py out of Microsoft's WebView2.idl (Microsoft.Web.WebView2 {version}): never edit it. Its
# licence (BSD-3-Clause) is webview2_api.LICENSE.txt beside it.
"""WebView2's interfaces as the window uses them (spec C, C4-12a): name -> (id, base, ((method, (type, ...)), ...)), each interface's own
methods in the order of their numbers; and the values of the enumerations it needs."""

'''


class Refused(Exception):
    """Something is not what this script stages."""


def package(given=None) -> zipfile.ZipFile:
    pin = json.loads(PIN.read_text("utf-8"))
    if given is None:
        with urllib.request.urlopen(pin["url"], timeout=DOWNLOAD_S) as answer:
            content = answer.read()
    else:
        content = Path(given).read_bytes()
    if (found := hashlib.sha256(content).hexdigest()) != pin["sha256"]:
        raise Refused(f"the package hashes to {found}, webview2.pin says {pin['sha256']}")
    return zipfile.ZipFile(io.BytesIO(content))


def stage(bag: zipfile.ZipFile, target: Path) -> None:
    pin = json.loads(PIN.read_text("utf-8"))
    loader = bag.read(pin["loader"])
    if hashlib.sha256(loader).hexdigest() != pin["loader_sha256"]:
        raise Refused("the loader is another one than webview2.pin names")
    target.mkdir(parents=True)
    (target / "WebView2Loader.dll").write_bytes(loader)
    (target / "WebView2-LICENSE.txt").write_bytes(bag.read("LICENSE.txt"))
    (target / "WebView2-NOTICE.txt").write_bytes(bag.read("NOTICE.txt"))
    shutil.copyfile(ICON, target / "EduBotics.ico")


# ── the table ────────────────────────────────────────────────────────────────────────────────────────────────

def described(idl: str) -> tuple:
    """``(interfaces, values)`` of an IDL text: every line of an interface is understood, or this refuses."""
    text = re.sub(r"/\*.*?\*/", "", re.sub(r"//[^\n]*", "", idl), flags=re.S)
    interfaces = {}
    for iid, name, base, body in re.findall(
            r"\[uuid\(([0-9A-Fa-f-]+)\)[^\]]*\]\s*interface\s+(\w+)\s*:\s*(\w+)\s*\{(.*?)\n\}", text, re.S):
        methods = []
        for line in filter(None, (" ".join(line.split()) for line in body.split(";"))):
            match = re.fullmatch(r"(?:\[(propget|propput)\] )?HRESULT (\w+) ?\((.*)\)", line)
            if match is None:
                raise Refused(f"{name}: not understood: {line}")
            kind, method, given = match.groups()
            types = []
            for part in filter(None, (p.strip() for p in re.sub(r"\[[^\]]*\]", "", given).split(","))):
                words = part.replace("*", " * ").split()
                types.append([word for word in words if word not in ("*", "const")][0] + "*" * words.count("*"))
            methods.append(({"propget": "get_", "propput": "put_", None: ""}[kind] + method, tuple(types)))
        interfaces[name] = (iid.lower(), base, tuple(methods))
    values = {}
    for body in re.findall(r"typedef enum \w+ \{(.*?)\}", text, re.S):
        number = -1
        for entry in filter(None, (" ".join(entry.split()) for entry in body.split(","))):
            name, _, said = (part.strip() for part in entry.partition("="))
            one, _, places = said.strip("()").partition("<<")                    # „1 << 9", „0x40", nothing
            number = int(one, 0) << int(places or "0", 0) if said else number + 1
            values[name] = number
    return interfaces, values


def in_the_header(header: str) -> dict:
    """The same out of ``WebView2.h``: name -> (id, every method in the order of its number, the inherited ones first)."""
    ids = {name: iid.lower() for iid, name in re.findall(r'MIDL_INTERFACE\("([0-9A-Fa-f-]+)"\)\s*(\w+) :', header)}
    tables = re.findall(r"typedef struct (\w+)Vtbl\s*\{(.*?)END_INTERFACE", header, re.S)
    return {name: (ids[name], tuple(re.findall(r"STDMETHODCALLTYPE \*(\w+)\s*\)", body))) for name, body in tables if name in ids}


def table(bag: zipfile.ZipFile) -> str:
    interfaces, values = described(bag.read("WebView2.idl").decode("utf-8-sig"))
    wanted, queue = {}, list(INTERFACES)
    while queue:
        if (name := queue.pop()) not in wanted and name != "IUnknown":
            wanted[name] = interfaces[name]
            queue.append(interfaces[name][1])
    theirs = in_the_header(bag.read("build/native/include/WebView2.h").decode("utf-8-sig"))
    for name, (iid, base, methods) in wanted.items():
        every = [method for method, _ in methods]
        while base != "IUnknown":
            every, base = [method for method, _ in interfaces[base][2]] + every, interfaces[base][1]
        if theirs.get(name) != (iid, ("QueryInterface", "AddRef", "Release", *every)):
            raise Refused(f"{name}: the IDL and the C header do not say the same")
    return written(wanted, {name.removeprefix("COREWEBVIEW2_"): values[name] for name in VALUES}, json.loads(PIN.read_text("utf-8"))["version"])


def written(interfaces: dict, values: dict, version: str) -> str:
    """The file, whole: nothing stands in it that is not in the two tables."""
    lines = [HEADER.format(version=version), "INTERFACES = {\n"]
    for name, (iid, base, methods) in sorted(interfaces.items()):
        lines.append(f'    "{name}": ("{iid}", "{base}", (\n')
        lines += [f'        ("{method}", ({"".join(json.dumps(kind) + ", " for kind in types).rstrip()})),\n' for method, types in methods]
        lines.append("    )),\n")
    lines.append("}\n\nVALUES = {\n")
    lines += [f'    "{name}": {value},\n' for name, value in values.items()]
    return "".join([*lines, "}\n"])


def digest_of(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def write_api(bag: zipfile.ZipFile) -> None:
    text, pin = table(bag), json.loads(PIN.read_text("utf-8"))
    API.write_text(text, encoding="utf-8", newline="\n")
    API.with_suffix(".LICENSE.txt").write_text(licence(bag), encoding="utf-8", newline="\n")
    PIN.write_text(json.dumps({**pin, "interface_table_sha256": digest_of(text)}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def check_api(bag: zipfile.ZipFile) -> None:
    text = API.read_text("utf-8")
    if text != table(bag) or digest_of(text) != json.loads(PIN.read_text("utf-8")).get("interface_table_sha256"):
        raise Refused("webview2_api.py is not what the pinned package says: stage_host.py --api")
    if API.with_suffix(".LICENSE.txt").read_text("utf-8") != licence(bag):
        raise Refused("webview2_api.LICENSE.txt is not the pinned package's licence: stage_host.py --api")


def licence(bag: zipfile.ZipFile) -> str:
    return "\n".join(bag.read("LICENSE.txt").decode("utf-8-sig").splitlines()).rstrip() + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Stage what the app's window needs beside its own code.")
    parser.add_argument("--destination", type=Path)
    parser.add_argument("--api", action="store_true", help="write webview2_api.py instead")
    parser.add_argument("--check", action="store_true", help="with --api: only compare")
    parser.add_argument("--package", type=Path, help="the pinned package, when it is there already")
    args = parser.parse_args(argv)
    if (args.destination is None) != args.api or args.check and not args.api:
        parser.error("either --destination, or --api")
    try:
        with package(args.package) as bag:
            if not args.api:
                stage(bag, args.destination)
            elif args.check:
                check_api(bag)
            else:
                write_api(bag)
    except (Refused, OSError, KeyError, ValueError) as error:
        print(f"stage_host: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
