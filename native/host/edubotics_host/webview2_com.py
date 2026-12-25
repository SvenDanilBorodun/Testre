# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""COM as WebView2 uses it, with ctypes alone (spec C, C4-12a): calling an object by the number of a method, and being one.

A mistake here is no exception: it ends the process, and with it the window of a class. So the four that kill cannot be made:

* **nothing is ever given back.** There is no ``Release`` in this module. An object of the browser's we have been handed stays
  counted as ours until the process ends, which costs some bytes for each page that is opened; one given back too often, or by the
  garbage collector on another thread, is memory of somebody else.
* **nothing of ours is ever freed** either: what the browser may still call lives as long as the process.
* **what was only lent ends with the call.** An object a handler is handed is the browser's own again when the handler returns, unless it
  was asked to ``keep`` it: one that is used later is refused here, before the memory of something else is taken for it.
* **no number is typed.** Which method has which number and which types comes from ``webview2_api.py``, made out of Microsoft's
  description and held to their C header (``stage_host.py``).

What is left is asked for on the wrong thread, which is refused here, and an exception in a function of ours, which is written down and
answered with an error code. Only ``app_window.py`` imports this module (``test_host_window.py``).
"""

from __future__ import annotations

import ctypes
from ctypes import c_int32, c_int64, c_uint32, c_void_p
import sys
import threading
import traceback
import uuid

from edubotics_host.webview2_api import INTERFACES

PROTOTYPE = getattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE)              # the second on another platform: there is one convention
S_OK, E_NOTIMPL, E_NOINTERFACE, E_FAIL = 0, -2147467263, -2147467262, -2147467259
UNKNOWN = "00000000-0000-0000-c000-000000000046"
_UNKNOWN_METHODS = (("QueryInterface", ("GUID*", "void**")), ("AddRef", ()), ("Release", ()))


class RECT(ctypes.Structure):
    _fields_ = [(name, c_int32) for name in ("left", "top", "right", "bottom")]


class COLOR(ctypes.Structure):
    _fields_ = [(name, ctypes.c_uint8) for name in ("a", "r", "g", "b")]


_KINDS = {"BOOL": c_int32, "INT": c_int32, "INT32": c_int32, "int": c_int32, "UINT": c_uint32, "UINT32": c_uint32, "INT64": c_int64,
          "UINT64": ctypes.c_uint64, "double": ctypes.c_double, "HRESULT": c_int32, "HWND": c_void_p, "LPCWSTR": ctypes.c_wchar_p,
          "LPWSTR": c_void_p, "EventRegistrationToken": c_int64, "RECT": RECT, "COREWEBVIEW2_COLOR": COLOR}


class ComError(OSError):
    def __init__(self, what: str, code: int) -> None:
        super().__init__(f"{what}: 0x{code & 0xFFFFFFFF:08x}")
        self.code = code


def ctype_of(name: str):
    if name.endswith("*"):
        return c_void_p
    if name in _KINDS:
        return _KINDS[name]
    if name.startswith("COREWEBVIEW2_"):         # an enumeration
        return c_int32
    raise TypeError(f"no such type: {name}")


def methods(interface: str) -> tuple:
    """Every method of an interface with its types, in the order of their numbers."""
    if interface == "IUnknown":
        return _UNKNOWN_METHODS
    _, base, own = INTERFACES[interface]
    return methods(base) + own


_known: dict = {}


def _method(interface: str, name: str) -> tuple:
    """``(number, types, prototype)``."""
    found = _known.get((interface, name))
    if found is None:
        for number, (each, types) in enumerate(methods(interface)):
            if each == name:
                found = _known[interface, name] = number, types, PROTOTYPE(c_int32, c_void_p, *map(ctype_of, types))
                break
        else:
            raise AttributeError(f"{interface} has no {name}")
    return found


def take_text(pointer) -> str:
    """The text the browser allocated for us, and its memory given back: the one thing that is, once, here."""
    if not pointer:
        return ""
    free = ctypes.WinDLL("ole32").CoTaskMemFree
    free.argtypes, free.restype = (c_void_p,), None
    try:
        return ctypes.wstring_at(pointer)
    finally:
        free(pointer)


def give_text(text: str, out) -> int:
    """``text`` where the browser asks for one, in memory it frees."""
    allocate = ctypes.WinDLL("ole32").CoTaskMemAlloc
    allocate.argtypes, allocate.restype = (ctypes.c_size_t,), c_void_p
    content = ctypes.create_unicode_buffer(text)
    memory = allocate(ctypes.sizeof(content))
    if not memory:
        return E_FAIL
    ctypes.memmove(memory, content, ctypes.sizeof(content))
    ctypes.cast(out, ctypes.POINTER(c_void_p))[0] = memory
    return S_OK


class Object:
    """An object of the browser's under one of its interfaces, for the thread that got it; ``lent``: for the length of one call."""

    def __init__(self, pointer: int, interface: str, lent: bool = False) -> None:
        self._pointer, self._interface, self._lent, self._thread = pointer, interface, lent, threading.get_ident()

    def _function(self, method: str):
        if threading.get_ident() != self._thread:
            raise RuntimeError(f"{self._interface}.{method} is asked for on another thread")
        number, _, prototype = _method(self._interface, method)
        return prototype(ctypes.cast(self.pointer, ctypes.POINTER(ctypes.POINTER(c_void_p)))[0][number])

    @property
    def pointer(self) -> int:
        if self._pointer is None:
            raise RuntimeError(f"this {self._interface} was only lent, and its call is over")
        return self._pointer

    def call(self, method: str, *given) -> None:
        code = self._function(method)(self._pointer, *given)
        if code < 0:
            raise ComError(f"{self._interface}.{method}", code)

    def keep(self) -> "Object":
        """For what was only lent."""
        self._function("AddRef")(self._pointer)
        self._lent = False
        return self

    def goes_back(self) -> None:
        if self._lent:
            self._pointer = None

    def get(self, name: str):
        (kind,) = _method(self._interface, "get_" + name)[1]
        kind = kind[:-1]
        out = ctype_of(kind)()
        self.call("get_" + name, ctypes.byref(out))
        if kind.endswith("*"):
            return Object(out.value, kind[:-1]) if out.value else None
        return take_text(out.value) if kind == "LPWSTR" else bool(out.value) if kind == "BOOL" else out.value

    def put(self, name: str, value) -> None:
        self.call("put_" + name, value.pointer if isinstance(value, Object) else value)

    def query(self, interface: str) -> "Object":
        """``ComError`` with ``E_NOINTERFACE`` from a browser that is too old to have it."""
        out = c_void_p()
        self.call("QueryInterface", (ctypes.c_uint8 * 16).from_buffer_copy(uuid.UUID(INTERFACES[interface][0]).bytes_le), ctypes.byref(out))
        return Object(out.value, interface)

    def on(self, event: str, does) -> None:
        """``does(args)`` at every ``event``; ``args`` is good for the length of the call."""
        kind = _method(self._interface, "add_" + event)[1][0]
        self.call("add_" + event, handler(kind[:-1], lambda sender, args: does(args)), ctypes.byref(c_int64()))


# ── being one ────────────────────────────────────────────────────────────────────────────────────────────────

_ours: dict = {}          # address: (its functions, every address of the same object by its interface's id)
_tables: dict = {}        # interface: (its table, the functions in it)


def implement(functions: dict) -> int:
    """An object of ours: ``{interface: {method: function}}``; its address under the first of them. A method without a function says
    that it is none."""
    faces = {interface: (c_void_p * 1)(ctypes.addressof(_table(interface))) for interface in functions}
    addresses = {INTERFACES[interface][0]: ctypes.addressof(face) for interface, face in faces.items()}
    first = next(iter(addresses.values()))
    for interface, face in faces.items():
        _ours[ctypes.addressof(face)] = functions[interface], {UNKNOWN: first, **addresses}, face
    return first


def handler(interface: str, does) -> int:
    """An object with the one method ``Invoke``; what it is handed comes as ``Object``, lent, or as text or number."""
    kinds = INTERFACES[interface][2][0][1]

    def invoke(*given) -> None:
        handed = [Object(value, kind[:-1], lent=True) if value and kind[:-1] in INTERFACES else (value or "") if kind == "LPCWSTR" else value
                  for value, kind in zip(given, kinds)]
        try:
            does(*handed)
        finally:
            for each in handed:
                if isinstance(each, Object):
                    each.goes_back()
    return implement({interface: {"Invoke": invoke}})


def _table(interface: str):
    if interface not in _tables:
        functions = []
        for name, types in methods(interface):
            does = {"QueryInterface": _query_interface, "AddRef": lambda this: 2, "Release": lambda this: 1}.get(name) or _function(name)
            functions.append(PROTOTYPE(c_int32, c_void_p, *map(ctype_of, types))(does))
        _tables[interface] = (c_void_p * len(functions))(*[ctypes.cast(each, c_void_p).value for each in functions]), functions
    return _tables[interface][0]


def _query_interface(this, wanted, out) -> int:
    address = _ours[this][1].get(str(uuid.UUID(bytes_le=ctypes.string_at(wanted, 16))))
    ctypes.cast(out, ctypes.POINTER(c_void_p))[0] = address
    return S_OK if address else E_NOINTERFACE


def _function(name: str):
    def called(this, *given) -> int:
        try:
            does = _ours[this][0].get(name)
            return E_NOTIMPL if does is None else does(*given) or S_OK
        except BaseException:   # noqa: BLE001 - nothing of Python's crosses into the browser's code
            traceback.print_exc(file=sys.stderr)
            return E_FAIL
    return called
