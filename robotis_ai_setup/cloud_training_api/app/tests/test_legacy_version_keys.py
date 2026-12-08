# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""`/version` still answers every key a 2.41.x client reads (spec C, C4-00).

Every Windows GUI and every Orange Pi of the fleet stays on ``release/2.41``
while ``main`` deploys the cloud API on each merge, and both poll ``/version``
for their update and their legal links. The keys the tag ``v2.41.9``'s handler
answered are recorded in ``robotis_ai_setup/tests/fixtures/legacy_client_241/
cloud_api.json``; ``tests/test_legacy_client_contract.py`` checks them by AST.
This test runs ``main``'s handler itself, with every variable unset and with
every variable set, so a key built at run time (the legal links come from a
loop) is checked as served.

House pattern: ``fastapi`` stubbed in ``sys.modules`` when it is not installed,
the async handler driven by ``asyncio.run``.
"""

from __future__ import annotations

import asyncio
import json
import os
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve()
APP_PARENT = HERE.parents[2]
if str(APP_PARENT) not in sys.path:
    sys.path.insert(0, str(APP_PARENT))
FIXTURE = HERE.parents[3] / "tests" / "fixtures" / "legacy_client_241" / "cloud_api.json"


def _ensure_fastapi() -> None:
    if "fastapi" in sys.modules:
        return
    try:
        import fastapi  # noqa: F401
        return
    except ImportError:
        pass
    m = types.ModuleType("fastapi")

    class _Router:
        def __init__(self, *a, **k):
            pass

        def _deco(self, *a, **k):
            return lambda fn: fn

        get = post = patch = delete = put = _deco

    m.APIRouter = _Router
    sys.modules["fastapi"] = m


_ensure_fastapi()

from app.routes import version as ver  # noqa: E402

_ENV_SET = {
    "GUI_VERSION": "2.41.9",
    "GUI_RELEASE_REPO": "owner/releases",
    "GUI_DOWNLOAD_URL": "https://github.com/owner/releases/releases/download/v2.41.9/EduBotics_Setup.exe",
    "GUI_INSTALLER_SHA256": "a" * 64,
    "PI_AGENT_SHA256": "b" * 64,
    "RAILWAY_GIT_COMMIT_SHA": "c" * 40,
    "LEGAL_IMPRESSUM_URL": "https://example.org/impressum",
    "LEGAL_DATENSCHUTZ_URL": "https://example.org/datenschutz",
    "LEGAL_NUTZUNGSBEDINGUNGEN_URL": "https://example.org/nutzung",
}
_JSON_TYPES = ((type(None), "null"), (bool, "boolean"), (str, "string"), (int, "number"), (float, "number"),
               (list, "array"), (dict, "object"))


def _json_type(value) -> str:
    return next(name for cls, name in _JSON_TYPES if isinstance(value, cls))


def _answer(env: dict) -> dict:
    with mock.patch.dict(os.environ, {}, clear=False):
        for key in (*_ENV_SET, "BUILD_COMMIT"):
            os.environ.pop(key, None)
        os.environ.update(env)
        return asyncio.run(ver.get_latest_version())


class VersionKeysOfTheFleet(unittest.TestCase):
    def setUp(self):
        routes = json.loads(FIXTURE.read_text(encoding="utf-8"))["routes"]
        (route,) = [r for r in routes if (r["method"], r["path"]) == ("GET", "/version")]
        self.keys = route["response"]["keys"]
        self.assertGreaterEqual(len(self.keys), 9, "the update, the Pi agent's and the legal links' keys")

    def test_every_recorded_key_is_served(self):
        for label, env in (("nothing set", {}), ("everything set", _ENV_SET)):
            body = _answer(env)
            json.dumps(body)  # a JSON answer
            for key, shape in self.keys.items():
                with self.subTest(env=label, key=key):
                    self.assertIn(key, body)
                    if shape["types"] != ["any"]:
                        self.assertIn(_json_type(body[key]), shape["types"])

    def test_the_fleets_update_keys_carry_the_advertised_release(self):
        body = _answer(_ENV_SET)
        self.assertEqual(body["version"], "2.41.9")
        self.assertTrue(body["download_url"].endswith("/v2.41.9/EduBotics_Setup.exe"))
        self.assertTrue(body["pi_agent_download_url"].endswith("/v2.41.9/edubotics-pi-agent.tar.gz"))
        for key in ("legal_impressum_url", "legal_datenschutz_url", "legal_nutzungsbedingungen_url"):
            self.assertTrue(body[key].startswith("https://example.org/"), key)


if __name__ == "__main__":
    unittest.main()
