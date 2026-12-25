# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""What the app's window gets beside its own code, and the table it speaks to WebView2 by (spec C, C4-12a; acceptance 10):
``native/packaging/stage_host.py`` on a small package of its own. Microsoft's real one is staged by ``test_host_on_windows.py``."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "packaging"))
import stage_host  # noqa: E402

pytestmark = pytest.mark.depsfree
IDL = """
/// [uuid(00000000-0000-0000-0000-000000000000), object] interface Commented : IUnknown {
typedef enum COREWEBVIEW2_KIND { /* a word */ COREWEBVIEW2_KIND_ONE, COREWEBVIEW2_KIND_TWO, COREWEBVIEW2_KIND_FOUR = 0x4,
  COREWEBVIEW2_KIND_FIVE, COREWEBVIEW2_KIND_EIGHT = ( 1 << 3 ) } COREWEBVIEW2_KIND;
[uuid(AAAAAAAA-0000-0000-0000-000000000001), object, pointer_default(unique)]
interface ICoreWebView2 : IUnknown {
  /// The settings.
  [propget] HRESULT Settings([out, retval] ICoreWebView2Settings** settings);
  HRESULT Navigate([in] LPCWSTR uri);
  HRESULT
  add_Closed([in] IHandler* handler,
             [out] EventRegistrationToken* token);
}
[uuid(AAAAAAAA-0000-0000-0000-000000000002), object, pointer_default(unique)]
interface ICoreWebView2_2 : ICoreWebView2 {
  [propput] HRESULT Kind([in] COREWEBVIEW2_KIND kind);
}
"""
HEADER = """
    MIDL_INTERFACE("AAAAAAAA-0000-0000-0000-000000000001")
    ICoreWebView2 : public IUnknown
    MIDL_INTERFACE("AAAAAAAA-0000-0000-0000-000000000002")
    ICoreWebView2_2 : public ICoreWebView2
    typedef struct ICoreWebView2Vtbl
    {
        BEGIN_INTERFACE
        HRESULT ( STDMETHODCALLTYPE *QueryInterface )( This );
        ULONG ( STDMETHODCALLTYPE *AddRef )( This );
        ULONG ( STDMETHODCALLTYPE *Release )( This );
        HRESULT ( STDMETHODCALLTYPE *get_Settings )( This );
        HRESULT ( STDMETHODCALLTYPE *Navigate )( This );
        HRESULT ( STDMETHODCALLTYPE *add_Closed )( This );
        END_INTERFACE
    } ICoreWebView2Vtbl;
    typedef struct ICoreWebView2_2Vtbl
    {
        BEGIN_INTERFACE
        HRESULT ( STDMETHODCALLTYPE *QueryInterface )( This );
        ULONG ( STDMETHODCALLTYPE *AddRef )( This );
        ULONG ( STDMETHODCALLTYPE *Release )( This );
        HRESULT ( STDMETHODCALLTYPE *get_Settings )( This );
        HRESULT ( STDMETHODCALLTYPE *Navigate )( This );
        HRESULT ( STDMETHODCALLTYPE *add_Closed )( This );
        HRESULT ( STDMETHODCALLTYPE *put_Kind )( This );
        END_INTERFACE
    } ICoreWebView2_2Vtbl;
"""


@pytest.fixture
def made(tmp_path, monkeypatch):
    """``made(**files)``: a package with these files in the place of the small one's, and a pin that names it."""
    def make(**changed):
        files = {"LICENSE.txt": b"theirs", "NOTICE.txt": b"more", "loader.dll": b"MZ", "WebView2.idl": IDL.encode(),
                 "build/native/include/WebView2.h": HEADER.encode(), **changed}
        path = tmp_path / "package.nupkg"
        with zipfile.ZipFile(path, "w") as bag:
            for name, content in files.items():
                bag.writestr(name, content)
        pin = {"version": "1.2.3.4", "url": "https://example.org/x", "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "loader": "loader.dll",
               "loader_sha256": hashlib.sha256(b"MZ").hexdigest(), "checked": "ä"}
        (tmp_path / "webview2.pin").write_text(json.dumps(pin))
        monkeypatch.setattr(stage_host, "PIN", tmp_path / "webview2.pin")
        monkeypatch.setattr(stage_host, "API", tmp_path / "webview2_api.py")
        monkeypatch.setattr(stage_host, "INTERFACES", ["ICoreWebView2_2"])
        monkeypatch.setattr(stage_host, "VALUES", ["COREWEBVIEW2_KIND_TWO", "COREWEBVIEW2_KIND_FIVE", "COREWEBVIEW2_KIND_EIGHT"])
        return str(path)
    return make


def test_the_table_is_what_the_description_says(made, tmp_path):
    given = made()
    assert stage_host.main(["--api", "--package", given]) == 0 and stage_host.main(["--api", "--check", "--package", given]) == 0
    table: dict = {}
    exec((tmp_path / "webview2_api.py").read_text("utf-8"), table)
    one, two = "aaaaaaaa-0000-0000-0000-000000000001", "aaaaaaaa-0000-0000-0000-000000000002"
    assert table["INTERFACES"] == {
        "ICoreWebView2": (one, "IUnknown", (("get_Settings", ("ICoreWebView2Settings**",)), ("Navigate", ("LPCWSTR",)),
                                            ("add_Closed", ("IHandler*", "EventRegistrationToken*")))),
        "ICoreWebView2_2": (two, "ICoreWebView2", (("put_Kind", ("COREWEBVIEW2_KIND",)),))}
    assert table["VALUES"] == {"KIND_TWO": 1, "KIND_FIVE": 5, "KIND_EIGHT": 8}
    made_of_it = (tmp_path / "webview2_api.py").read_text("utf-8")
    pin = json.loads((tmp_path / "webview2.pin").read_text("utf-8"))
    assert "1.2.3.4" in made_of_it and pin["interface_table_sha256"] == hashlib.sha256(made_of_it.encode()).hexdigest() and pin["checked"] == "ä"
    assert (tmp_path / "webview2_api.LICENSE.txt").read_text("utf-8") == "theirs\n"


@pytest.mark.parametrize("name, content", [("webview2_api.py", "INTERFACES = {}"), ("webview2_api.LICENSE.txt", "ours\n"),
                                           ("webview2.pin", None)])
def test_what_was_changed_by_hand_is_seen(made, tmp_path, name, content):
    """The table, their licence, and the digest beside the archive's."""
    given = made()
    assert stage_host.main(["--api", "--package", given]) == 0
    if content is None:
        pin = json.loads((tmp_path / name).read_text("utf-8"))
        content = json.dumps({**pin, "interface_table_sha256": "0" * 64})
    (tmp_path / name).write_text(content, encoding="utf-8")
    assert stage_host.main(["--api", "--check", "--package", given]) == 1


@pytest.mark.parametrize("change", [
    {"WebView2.idl": IDL.replace("HRESULT Navigate([in] LPCWSTR uri);", "void Navigate(LPCWSTR uri);").encode()},          # a line nobody understands
    {"build/native/include/WebView2.h": HEADER.replace("*Navigate", "*Other", 1).encode()},
    {"build/native/include/WebView2.h": HEADER.replace("HRESULT ( STDMETHODCALLTYPE *add_Closed )( This );\n", "").encode()},
    {"build/native/include/WebView2.h": HEADER.replace('0002")', '0003")').encode()}, {"build/native/include/WebView2.h": b""}])
def test_two_words_of_microsoft_s_that_differ_are_no_table(made, tmp_path, capsys, change):
    """A number that is wrong ends the window of a class, so the description and the C header have to say the same."""
    assert stage_host.main(["--api", "--package", made(**change)]) == 1
    assert not (tmp_path / "webview2_api.py").exists() and "stage_host: " in capsys.readouterr().err


def test_what_is_staged(made, tmp_path):
    assert stage_host.main(["--destination", str(tmp_path / "host"), "--package", made()]) == 0
    assert sorted(path.name for path in (tmp_path / "host").iterdir()) == ["EduBotics.ico", "WebView2-LICENSE.txt", "WebView2-NOTICE.txt", "WebView2Loader.dll"]
    assert (tmp_path / "host" / "WebView2Loader.dll").read_bytes() == b"MZ"


@pytest.mark.parametrize("wrong", ["another archive", "another loader", "no archive", "a folder that is there"])
def test_nothing_else_is_staged(made, tmp_path, wrong):
    given, target = made(**({"loader.dll": b"evil"} if wrong == "another loader" else {})), tmp_path / "host"
    if wrong == "another archive":
        with open(given, "ab") as file:
            file.write(b"x")
    elif wrong == "no archive":
        given += ".none"
    elif wrong == "a folder that is there":
        target.mkdir()
    assert stage_host.main(["--destination", str(target), "--package", given]) == 1
    assert not (target / "WebView2Loader.dll").exists()


def test_the_real_table_has_every_name_the_window_uses():
    """Also without the package: a name that is missing shows on Windows alone otherwise."""
    import re

    native = Path(stage_host.__file__).resolve().parents[1]
    source = (native / "host" / "edubotics_host" / "app_window.py").read_text("utf-8")
    table: dict = {}
    exec(stage_host.API.read_text("utf-8"), table)
    named = set(re.findall(r'"(ICoreWebView2\w*)"', source))
    assert named <= set(table["INTERFACES"]) and len(named) > 10
    methods = {method for _, _, own in table["INTERFACES"].values() for method, _ in own}
    events = set(re.findall(r'\.on\("(\w+)"', source))
    assert {f"add_{event}" for event in events} <= methods and len(events) == 9
    assert {f"put_{name}" for name in re.findall(r'\.put\("(\w+)"', source)} <= methods
    assert set(re.findall(r'VALUES\["(\w+)"\]', source)) <= set(table["VALUES"])
