# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The firmware on its way into the app (spec C, C7-01 acceptance 8), with an image signed here by a key that lives in this process alone.
What makes a file the firmware is ``robotis_ai_setup/tests/test_native_fwcheck.py``'s, whose image this is."""

from __future__ import annotations

import io
import json
from pathlib import Path
import runpy
import sys

import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "native" / "packaging"))
import fetch_firmware  # noqa: E402

pytestmark = pytest.mark.stack
CHANNEL = "somebody/releases"
ADDRESS = "https://github.com/somebody/releases/releases/download/hat-a-fw-b7/edubotics-hat_a-prod-b7.bin"


@pytest.fixture
def signed(tmp_path, monkeypatch):
    """``(the image, its manifest, the stage)`` with everything where the owner's signing would have put it."""
    theirs = runpy.run_path(str(REPO / "robotis_ai_setup" / "tests" / "test_native_fwcheck.py"))
    key = theirs["ec"].generate_private_key(theirs["ec"].SECP256R1())
    image = theirs["image_of"]()
    image += theirs["block_of"](key, image)
    said = theirs["manifest_of"](image, theirs["pem_of"](key))
    for name, where in (("PIN", "firmware.pin"), ("RELEASE_KEY", "release_pub.pem"), ("ALLOWLIST", "firmware_allowlist.py")):
        monkeypatch.setattr(fetch_firmware, name, tmp_path / where)
    monkeypatch.setattr(fetch_firmware, "NATIVE", tmp_path / "native")
    monkeypatch.setattr(fetch_firmware, "RELEASES", tmp_path / "native" / "releases")
    fetch_firmware.PIN.write_text("7\n")
    fetch_firmware.RELEASE_KEY.write_bytes(theirs["pem_of"](key))
    (fetch_firmware.RELEASES / "7").mkdir(parents=True)
    write(said)
    stage = tmp_path / "app-4.0.0"
    stage.mkdir()
    asked: list = []

    def urlopen(address, timeout):
        asked.append(address)
        return io.BytesIO(image)
    monkeypatch.setattr(fetch_firmware.urllib.request, "urlopen", urlopen)
    return image, said, stage, asked


def write(manifest: dict) -> None:
    (fetch_firmware.RELEASES / "7" / "SIGNED-MANIFEST.json").write_text(json.dumps(manifest), encoding="utf-8")
    fetch_firmware.ALLOWLIST.write_text(fetch_firmware.allowlist(), encoding="utf-8", newline="\n")


def fetched(stage, *more) -> int:
    return fetch_firmware.main(["--stage", str(stage), "--channel", CHANNEL, *more])


def test_the_signed_image_comes_from_the_channel_and_lies_in_the_app(signed, capsys):
    image, said, stage, asked = signed
    assert fetched(stage) == 0 and asked == [ADDRESS]
    assert (stage / "firmware" / said["asset_name"]).read_bytes() == image
    allowed = runpy.run_path(str(fetch_firmware.ALLOWLIST))["FIRMWARE"]
    assert allowed == {"build_number": 7, "signed_sha256": said["signed_sha256"], "protocol": 1, "file": said["asset_name"]}


def test_a_developer_s_file_is_judged_the_same(signed, tmp_path):
    image, _, stage, asked = signed
    (tmp_path / "mine.bin").write_bytes(image)
    assert fetched(stage, "--file", str(tmp_path / "mine.bin")) == 0 and asked == []
    (stage / "firmware").rename(tmp_path / "moved")
    (tmp_path / "mine.bin").write_bytes(image[:-1] + bytes([image[-1] ^ 1]))
    assert fetched(stage, "--file", str(tmp_path / "mine.bin")) == 1 and not (stage / "firmware").exists()


@pytest.mark.parametrize("changed, says", [
    ({"channel": "bench"}, "channel is 'bench'"), ({"build_number": 8}, "says it is build 8"), ({"protocol": 2}, "protocol"),
    ({"asset_name": "../../evil.bin"}, "names another file"), ({"release_tag": "v1"}, "names another file"), ({"signed_sha256": "0" * 64}, "signed_sha256 differs")])
def test_a_manifest_that_says_something_else_stops_it(signed, capsys, changed, says):
    _, said, stage, asked = signed
    write({**said, **changed})
    assert fetched(stage) == 1 and says in capsys.readouterr().err and not (stage / "firmware").exists()
    assert all(address == ADDRESS for address in asked), "no address is made of what a manifest says"


@pytest.mark.parametrize("channel", ["", "https://example.org", "a/b/c", "a/../b"])
def test_a_channel_that_is_no_repository_is_asked_nothing(signed, channel):
    _, _, stage, asked = signed
    assert fetch_firmware.main(["--stage", str(stage), "--channel", channel]) == 1 and asked == []


def test_a_number_without_its_manifest_stops_it(signed, capsys):
    fetch_firmware.PIN.write_text("8\n")
    assert fetched(signed[2]) == 1 and "names build 8" in capsys.readouterr().err


def test_an_allowlist_that_was_not_written_anew_stops_it(signed, capsys):
    fetch_firmware.ALLOWLIST.write_text(fetch_firmware.TEXT.format(None))
    assert fetched(signed[2]) == 1 and "fetch_firmware.py --allowlist" in capsys.readouterr().err


def test_without_a_number_nothing_is_fetched(signed):
    _, _, stage, asked = signed
    fetch_firmware.PIN.write_text("none\n")
    fetch_firmware.main(["--allowlist"])
    assert fetched(stage) == 0 and asked == [] and not (stage / "firmware").exists()
