# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Probe of spike S7 (spec B, B04): an ATTEMPT at the recorder's FSM smoke test on Windows, whose
blocking imports are recorded — not a pass/fail gate (appendix proofs §3.3 S7).

One run reports the first module that cannot be imported, or where the run stopped otherwise.
``--stub a,b`` replaces exactly those top-level modules (the blockers an earlier run reported) by
empty stand-ins whose attributes are ``unittest.mock.MagicMock``, so the run goes on to the NEXT
blocking import; S7 repeats the run with each new blocker added and records the list. Only a module
no real finder can find is ever stubbed, and only a named one (an optional import a library guards
with ``try``/``except ImportError`` stays missing, as it is). Read-only use of the script.

    python fsm_smoke_attempt.py --script <record_fsm_smoke.py> [--stub a,b,c]
"""

from __future__ import annotations

import argparse
import importlib.abc
import importlib.util
import json
import runpy
import sys
import traceback
import types
from unittest import mock


class _StubLoader(importlib.abc.Loader):
    def create_module(self, spec):
        module = types.ModuleType(spec.name)
        module.__path__ = []                                   # a package: submodules resolve too
        module.__getattr__ = lambda attr, _n=spec.name: mock.MagicMock(name=f"{_n}.{attr}")
        return module

    def exec_module(self, module):
        return None


class StubFinder(importlib.abc.MetaPathFinder):
    """LAST on ``sys.meta_path``: asked only after every real finder said no, and stubs only the
    named top-level modules (and their submodules)."""

    def __init__(self, names):
        self.names = set(names)
        self.stubbed = []

    def find_spec(self, fullname, path=None, target=None):
        if fullname.split(".")[0] not in self.names:
            return None
        self.stubbed.append(fullname)
        return importlib.util.spec_from_loader(fullname, _StubLoader(), is_package=True)


def attempt(script, stub):
    finder = None
    if stub:
        finder = StubFinder(stub)
        sys.meta_path.append(finder)
    out = {"stub": list(stub)}
    try:
        runpy.run_path(script, run_name="__main__")
        out["outcome"] = "returned"
    except SystemExit as exc:
        out["outcome"] = f"exit {exc.code}"
    except ModuleNotFoundError as exc:
        out["outcome"] = "blocked"
        out["blocking_import"] = exc.name
        out["error"] = str(exc)[:300]
    except BaseException as exc:  # noqa: BLE001 - where it stopped is the result
        out["outcome"] = f"raised {type(exc).__name__}"
        out["error"] = f"{type(exc).__name__}: {exc}"[:500]
        out["trace"] = traceback.format_exc()[-1500:]
    if finder is not None:
        out["stubbed_modules"] = finder.stubbed[:200]
    return out


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--script", required=True)
    p.add_argument("--stub", default="")
    a = p.parse_args()
    out = attempt(a.script, [n for n in a.stub.split(",") if n])
    sys.stdout.flush()
    print("\n" + json.dumps(out), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
