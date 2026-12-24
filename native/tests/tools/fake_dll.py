# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""A Windows DLL in Python, called through ctypes with the prototypes the code under test declares (spec C, C4-08a): a
structure of the wrong shape, a pointer cut to 32 bits, memory freed twice or an argument of the wrong kind shows here as
it would on Windows. What Windows answers is the test's to say; what it really answers is the Windows leg's."""

from __future__ import annotations

import ctypes
import types


class FakeDll:
    """A subclass has ``do_<Name>(self, *arguments)`` for each function; ``last_error`` is what ``GetLastError`` says."""

    last_error = 0

    def __getattr__(self, name: str):
        if name.startswith("_") or not hasattr(type(self), "do_" + name):
            raise AttributeError(f"function '{name}' not found")
        implementation = getattr(self, "do_" + name)
        prototype = types.SimpleNamespace(argtypes=None, restype=ctypes.c_int)

        class Function:
            def __setattr__(self, key, value) -> None:
                setattr(prototype, key, value)

            def __call__(self, *arguments):
                failed = []

                def called(*given):
                    try:
                        return implementation(*given)
                    except BaseException as error:      # noqa: BLE001 - ctypes would only print it
                        failed.append(error)
                        return 0
                result = ctypes.CFUNCTYPE(prototype.restype, *prototype.argtypes)(called)(*arguments)
                if failed:
                    raise failed[0]
                return result
        self.__dict__[name] = Function()
        return self.__dict__[name]

    def install(self, monkeypatch) -> "FakeDll":
        """Every ``ctypes.WinDLL`` is this one, and it is what fails."""
        monkeypatch.setattr(ctypes, "WinDLL", lambda name, **kw: self, raising=False)
        monkeypatch.setattr(ctypes, "get_last_error", lambda: self.last_error, raising=False)
        monkeypatch.setattr(ctypes, "WinError", lambda code=0, *text: OSError(code, "Windows"), raising=False)
        return self
