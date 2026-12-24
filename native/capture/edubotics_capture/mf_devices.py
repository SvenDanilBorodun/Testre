# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Which cameras are plugged in, in the order OpenCV counts them (spec C, C4-10b (a)). The standard library only.

OpenCV opens a camera by its position in Media Foundation's list (``DeviceList::read`` of its ``cap_msmf.cpp``), and that
position is another camera's as soon as one is pulled out. ``plugged`` reads the same list with what stays with a camera:
its symbolic link, the name Windows shows, the USB socket, and when it came. Who opens looks before and after; two equal
looks mean the position was that camera's all the time. ``arrived`` is what makes them differ when a cable with a loose
contact went and came back in between: the links alone are the same then, and OpenCV looked in the middle.

A link is the system's own text and stays the same over a restart, a new driver and another Windows account. A camera
without a serial number has it from its socket, so in another one it has another link. A serial number is no more than what
the maker wrote: some give every camera of a model the same one, and Windows then gives it to the first and the others a link
from their socket (``roles`` decides what follows from either).

``EDUBOTICS_CAMERA_BACKEND=dshow`` finds a camera's fault with DirectShow, which counts in an order of its own
(``videoInput::getDevice`` of OpenCV's ``cap_dshow.cpp``): the list is then in that order, under the same links.
"""

from __future__ import annotations

import ctypes
import functools
import re
import sys
import threading
import time
from typing import NamedTuple, Optional
import uuid

NAME_MAX = 60                    # of ``title``: Windows' own names are shorter, and the kit keeps 100 letters (kit_state)
E_ACCESSDENIED = 0x80070005      # Windows' privacy switch, at the activation (Microsoft, „Handle the camera privacy setting“)
_SECOND = 10_000_000              # of a time of Windows
_PLACE = re.compile(r"Port_#(\d+)\.Hub_#(\d+)")
_TITLE = re.compile(r"(.*) \(USB-Anschluss \d+, Hub \d+\)", re.DOTALL)
_MODEL = re.compile(r"vid_([0-9a-f]{4})&pid_([0-9a-f]{4})")


class Device(NamedTuple):
    link: str                    # MF_DEVSOURCE_ATTRIBUTE_SOURCE_TYPE_VIDCAP_SYMBOLIC_LINK
    name: str                    # what Windows calls it, the same for two of one kind
    arrived: int = 0             # DEVPKEY_Device_LastArrivalDate, a FILETIME, as Windows gives it; 0 when it gives none
    place: str = ""              # "Port_#0003.Hub_#0001"
    serial: str = ""             # what its maker wrote into it, "" for none
    is_from_before: bool = False             # it arrived before Windows started: who was under the link while the PC was off?


def _shown(name: str) -> str:
    """``name`` as one line, as the kit keeps it (``kit_state.line_of``): the kind read out of the kit is the PC's."""
    return "".join(filter(str.isprintable, name))[:NAME_MAX].strip()


def title(device: Device) -> str:
    """What the page shows and the kit keeps of a camera: its name and its socket, in German."""
    name, place = _shown(device.name), _PLACE.fullmatch(device.place)
    return f"{name} (USB-Anschluss {int(place[1])}, Hub {int(place[2])})" if place else name


def model(link: str, name: str) -> tuple:
    """What two cameras of one kind have in common: the maker's and the product's number out of the link, and the name out of
    ``title``. The kit keeps no third thing: both are in what it keeps anyway."""
    numbers, titled = _MODEL.search(link.lower()), _TITLE.fullmatch(name)
    return (numbers.groups() if numbers else None), _shown(titled[1] if titled else name)


def model_of(device: Device) -> tuple:
    return model(device.link, title(device))


def plugged(dshow: bool = False) -> list:
    """Every camera Windows lists, in the order OpenCV's backend counts. ``OSError`` when Windows does not say."""
    if sys.platform != "win32":
        return []
    listed = _each(lambda activate, link, name: Device(link, name, *_known_behind(link)))
    if not dshow:
        return listed
    known = {_instance(device.link): device for device in listed}
    return [known.get(_instance(path)) or Device(path, "", *_known_behind(path)) for path in _dshow_paths()]


def why_not(link: str) -> int:
    """Windows' own answer (an ``HRESULT``) to opening the camera ``link``, 0 when it lets us, ``None`` when it is not there:
    OpenCV says no more than that it failed."""
    if sys.platform != "win32":
        return None

    def activated(activate, found: str, name: str) -> Optional[int]:
        if found != link:
            return None
        source = ctypes.c_void_p()
        code = _method(activate, 33, ctypes.c_void_p, ctypes.c_void_p)(activate, _MEDIA_SOURCE, ctypes.byref(source))
        if code == 0:
            _release(source)
            _method(activate, 34)(activate)          # ShutdownObject: the camera is free again
        return code & 0xFFFFFFFF
    return next((code for code in _each(activated) if code is not None), None)


def media_foundation_is_there() -> bool:
    """An N edition of Windows has none until its Media Feature Pack is installed, and then OpenCV does not load."""
    try:
        for name in ("mfplat", "mf", "mfreadwrite"):
            ctypes.WinDLL(name)
    except OSError:
        return False
    return True


# ── Media Foundation ─────────────────────────────────────────────────────────────────────────────────────────

def _guid(text: str):
    return ctypes.create_string_buffer(uuid.UUID(text).bytes_le, 16)


_SOURCE_TYPE = _guid("c60ac5fe-252a-478f-a0ef-bc8fa5f7cad3")         # MF_DEVSOURCE_ATTRIBUTE_SOURCE_TYPE
_VIDEO = _guid("8ac3587a-4ae7-42d8-99e0-0a6013eef90f")               # ..._SOURCE_TYPE_VIDCAP_GUID
_LINK = _guid("58f0aad8-22bf-4f8a-bb3d-d2c4978c6e2f")                # ..._SOURCE_TYPE_VIDCAP_SYMBOLIC_LINK
_NAME = _guid("60d0e559-52f8-4fa2-bbce-acdb34a8ec01")                # MF_DEVSOURCE_ATTRIBUTE_FRIENDLY_NAME
_MEDIA_SOURCE = _guid("279a808d-aec7-40c8-9c6b-a6b492c78a66")        # IID_IMFMediaSource
_MF_VERSION = 0x00020070
_begun = threading.Lock()
_started = False


def begin() -> None:
    """Media Foundation and COM for this process, once, on a thread that lives as long as the process does: every other one
    is in its apartment then, OpenCV's included. ``OSError`` when there is none."""
    global _started
    with _begun:
        if not _started:
            ctypes.WinDLL("ole32").CoInitializeEx(None, 0)           # COINIT_MULTITHREADED
            _check(ctypes.WinDLL("mfplat").MFStartup(_MF_VERSION, 0))
            _started = True


def _check(code: int) -> None:
    if code & 0x80000000:
        raise OSError(f"Windows answered {code & 0xFFFFFFFF:#010x}")


def _method(this, slot: int, *types):
    """The method at ``slot`` of a COM object's table."""
    table = ctypes.cast(this, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)))[0]
    return ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p, *types)(table[slot])


def _release(this) -> None:
    if this:
        _method(this, 2)(this)


def _each(answer) -> list:
    """``answer(activate, link, name)`` for each camera Media Foundation lists."""
    begin()
    attributes, devices, count = ctypes.c_void_p(), ctypes.POINTER(ctypes.c_void_p)(), ctypes.c_uint32()
    _check(ctypes.WinDLL("mfplat").MFCreateAttributes(ctypes.byref(attributes), 1))
    try:
        _check(_method(attributes, 24, ctypes.c_void_p, ctypes.c_void_p)(attributes, _SOURCE_TYPE, _VIDEO))      # SetGUID
        _check(ctypes.WinDLL("mf").MFEnumDeviceSources(attributes, ctypes.byref(devices), ctypes.byref(count)))
        try:
            return [answer(devices[at], _text(devices[at], _LINK), _text(devices[at], _NAME)) for at in range(count.value)]
        finally:
            for at in range(count.value):
                _release(devices[at])
            ctypes.WinDLL("ole32").CoTaskMemFree(devices)
    finally:
        _release(attributes)


def _text(attributes, key) -> str:
    """A text of an ``IMFAttributes``, "" when it has none."""
    text, length = ctypes.c_void_p(), ctypes.c_uint32()
    read = _method(attributes, 13, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)                    # GetAllocatedString
    if read(attributes, key, ctypes.byref(text), ctypes.byref(length)) & 0x80000000 or not text:
        return ""
    try:
        return ctypes.wstring_at(text, length.value)
    finally:
        ctypes.WinDLL("ole32").CoTaskMemFree(text)


# ── what Windows knows of the device behind a link (cfgmgr32) ────────────────────────────────────────────────

class _PropertyKey(ctypes.Structure):
    _fields_ = [("group", ctypes.c_ubyte * 16), ("number", ctypes.c_uint32)]


def _property_key(group: str, number: int) -> _PropertyKey:
    return _PropertyKey((ctypes.c_ubyte * 16)(*uuid.UUID(group).bytes_le), number)


_INSTANCE_ID = _property_key("78c34fc8-104a-4aca-9ea4-524d52996e57", 256)        # DEVPKEY_Device_InstanceId
_LAST_ARRIVAL = _property_key("83da6326-97a6-4088-9453-a1923f573b29", 102)       # DEVPKEY_Device_LastArrivalDate
_LOCATION = _property_key("a45c254e-df1c-4efd-8020-67d146a850e0", 15)            # DEVPKEY_Device_LocationInfo


def can_be_pulled(device: Device) -> bool:
    """A camera on a cable. One of Windows' own making (a virtual one) never arrives and never goes."""
    return device.link.lower().startswith(r"\\?\usb#")


def _known_behind(link: str) -> tuple:
    """``(arrived, place, serial, is_from_before)`` of the device behind ``link``."""
    manager = ctypes.WinDLL("cfgmgr32")
    instance = _text_of(_property(manager.CM_Get_Device_Interface_PropertyW, ctypes.c_wchar_p(link), _INSTANCE_ID))
    return _known_of(manager, instance)


def _known_of(manager, instance: str) -> tuple:
    """The socket and the serial number are the parent's for a camera with more than one part."""
    node, parent = ctypes.c_uint32(), ctypes.c_uint32()
    if not instance or manager.CM_Locate_DevNodeW(ctypes.byref(node), ctypes.c_wchar_p(instance), 0):
        return 0, "", "", False
    arrived = int.from_bytes(_property(manager.CM_Get_DevNode_PropertyW, node, _LAST_ARRIVAL)[:8], "little")
    if "&MI_" in instance.upper() and not manager.CM_Get_Parent(ctypes.byref(parent), node, 0):
        node = parent
        instance = _text_of(_property(manager.CM_Get_DevNode_PropertyW, node, _INSTANCE_ID))
    place = _text_of(_property(manager.CM_Get_DevNode_PropertyW, node, _LOCATION))
    own = instance.rpartition("\\")[2]
    serial = "" if "&" in own else own           # one of Windows' own invention has an „&“
    is_from_before = 0 < arrived < _start_of_windows() - 60 * _SECOND        # a minute is the clock's, set right after a start
    return arrived, place if _PLACE.fullmatch(place) else "", serial, is_from_before


@functools.cache                                 # one answer for this process: a clock that is set later changes no camera
def _start_of_windows() -> int:
    ticks = ctypes.WinDLL("kernel32").GetTickCount64
    ticks.restype = ctypes.c_uint64
    return int((time.time() + 11_644_473_600 - ticks() / 1000) * _SECOND)        # since 1601, as Windows counts


def _text_of(value: bytes) -> str:
    return value.decode("utf-16-le", "replace").rstrip("\0")


def _property(function, of, key: _PropertyKey) -> bytes:
    """A property's bytes, none when Windows does not know it."""
    kind, size, value = ctypes.c_uint32(), ctypes.c_uint32(2048), ctypes.create_string_buffer(2048)
    if function(of, ctypes.byref(key), ctypes.byref(kind), value, ctypes.byref(size), 0):
        return b""
    return value.raw[:size.value]


# ── DirectShow's order ───────────────────────────────────────────────────────────────────────────────────────

_DEVICE_ENUM = _guid("62be5d10-60eb-11d0-bd3b-00a0c911ce86")         # CLSID_SystemDeviceEnum
_CREATE_DEV_ENUM = _guid("29840822-5b84-11d0-bd3b-00a0c911ce86")     # IID_ICreateDevEnum
_VIDEO_INPUT = _guid("860bb310-5d01-11d0-bd3b-00a0c911ce86")         # CLSID_VideoInputDeviceCategory
_PROPERTY_BAG = _guid("55272a00-42cb-11ce-8135-00aa004bb851")        # IID_IPropertyBag


def _instance(link: str) -> str:
    """A link without the class of the interface behind it: DirectShow and Media Foundation name the same camera in two."""
    return link.lower().rpartition("#")[0] or link.lower()


def _dshow_paths() -> list:
    """The link of each camera in DirectShow's order, "" for one that has none: OpenCV counts it all the same."""
    begin()
    maker, enumerator, paths = ctypes.c_void_p(), ctypes.c_void_p(), []
    _check(ctypes.WinDLL("ole32").CoCreateInstance(_DEVICE_ENUM, None, 1, _CREATE_DEV_ENUM, ctypes.byref(maker)))
    try:
        create = _method(maker, 3, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_uint32)
        if create(maker, _VIDEO_INPUT, ctypes.byref(enumerator), 0) != 0:                    # S_FALSE: there is none
            return []
        try:
            while True:
                moniker = ctypes.c_void_p()
                if _method(enumerator, 3, ctypes.c_uint32, ctypes.c_void_p, ctypes.c_void_p)(
                        enumerator, 1, ctypes.byref(moniker), None) != 0:
                    return paths
                try:
                    paths.append(_device_path(moniker))
                finally:
                    _release(moniker)
        finally:
            _release(enumerator)
    finally:
        _release(maker)


def _device_path(moniker) -> str:
    bag, value = ctypes.c_void_p(), (ctypes.c_uint64 * 3)()          # a VARIANT: its kind, then a BSTR in the second word
    if _method(moniker, 9, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p)(
            moniker, None, None, _PROPERTY_BAG, ctypes.byref(bag)) != 0:
        return ""
    try:
        if _method(bag, 3, ctypes.c_wchar_p, ctypes.c_void_p, ctypes.c_void_p)(bag, "DevicePath", value, None) != 0:
            return ""
        path = ctypes.wstring_at(value[1]) if value[0] & 0xFFFF == 8 and value[1] else ""
        ctypes.WinDLL("oleaut32").VariantClear(value)
        return path
    finally:
        _release(bag)
