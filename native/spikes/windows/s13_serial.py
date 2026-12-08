# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Spike S13a — the CH343P USB-serial chip without admin (spec B, B04; appendix proofs §3.3 S13a).
The PC-only part of S13; S13b (resets on open) and S13c (latency) need the ``diag`` firmware and are
B03's bench scripts (FX-B6).

As a standard user, with the HAT (both USB ports) and the plain adapter plugged in, 12 V OFF:
* which driver bound each ``USB\\VID_1A86&PID_55D3`` device (``usbser``, Windows' own CDC driver, or
  WCH's ``CH343SER``), its COM port, whether the port is live (``HARDWARE\\DEVICEMAP\\SERIALCOMM``) and
  the device's PnP status;
* the school's device-installation policy (``…\\Policies\\Microsoft\\Windows\\DeviceInstall\\Restrictions``)
  and whether a WCH driver sits in the driver store;
* each live port opens for this user, and a second open while the first is held is refused (the
  error code is what the arm link's "port busy" text must name; B13a asked for it).
Run once online and once offline (``--network``): Windows Update may bring WCH's driver.
Pass (school PC): a COM port appears for every device without admin. GitHub has no USB: the
device checks are recorded as absent there and the PC-side facts still are.
"""

from __future__ import annotations

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import spike_common as sc  # noqa: E402

SPIKE = "S13a"
IS_WINDOWS = sys.platform == "win32"
VID_PID = "VID_1A86&PID_55D3"


def _reg_values(root, path):  # pragma: no cover - Windows only
    import winreg
    out = {}
    with winreg.OpenKey(root, path) as key:
        i = 0
        while True:
            try:
                name, value, _kind = winreg.EnumValue(key, i)
            except OSError:
                break
            out[name] = value if isinstance(value, (int, str)) else repr(value)
            i += 1
    return out


def _reg_subkeys(root, path):  # pragma: no cover - Windows only
    import winreg
    out = []
    with winreg.OpenKey(root, path) as key:
        i = 0
        while True:
            try:
                out.append(winreg.EnumKey(key, i))
            except OSError:
                break
            i += 1
    return out


def install_policy():  # pragma: no cover - Windows only
    import winreg
    base = r"SOFTWARE\Policies\Microsoft\Windows\DeviceInstall\Restrictions"
    try:
        values = _reg_values(winreg.HKEY_LOCAL_MACHINE, base)
    except OSError:
        return {"present": False}
    lists = {}
    for sub in ("AllowDeviceIDs", "DenyDeviceIDs", "AllowInstanceIDs", "DenyInstanceIDs", "AllowDeviceClasses",
                "DenyDeviceClasses"):
        try:
            lists[sub] = list(_reg_values(winreg.HKEY_LOCAL_MACHINE, base + "\\" + sub).values())
        except OSError:
            pass
    return {"present": True, "values": values, "lists": lists}


def live_ports():  # pragma: no cover - Windows only
    import winreg
    try:
        return _reg_values(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DEVICEMAP\SERIALCOMM")
    except OSError:
        return {}


def ch343_devices():  # pragma: no cover - Windows only
    """Every instance Windows has seen of the chip, with its driver and COM port."""
    import winreg
    live = set(str(v) for v in live_ports().values())
    found = []
    try:
        ids = [k for k in _reg_subkeys(winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Enum\USB")
               if k.upper().startswith(VID_PID)]
    except OSError:
        return []
    for dev_id in ids:
        base = r"SYSTEM\CurrentControlSet\Enum\USB" + "\\" + dev_id
        for inst in _reg_subkeys(winreg.HKEY_LOCAL_MACHINE, base):
            row = {"device": dev_id, "instance": inst}
            try:
                vals = _reg_values(winreg.HKEY_LOCAL_MACHINE, base + "\\" + inst)
                row.update({k: vals.get(k) for k in ("Service", "FriendlyName", "Driver", "Mfg")})
            except OSError as exc:
                row["error"] = f"{type(exc).__name__}"
            try:
                port = _reg_values(winreg.HKEY_LOCAL_MACHINE, base + "\\" + inst + r"\Device Parameters").get("PortName")
            except OSError:
                port = None
            row["port"] = port
            row["live"] = port in live if port else False
            found.append(row)
    return found


def pnp_status():  # pragma: no cover - Windows only
    """PnP status (ConfigManagerErrorCode; 28 = no driver) through CIM, best effort."""
    script = ("Get-CimInstance Win32_PnPEntity | Where-Object { $_.PNPDeviceID -like 'USB\\VID_1A86&PID_55D3*' } | "
              "Select-Object PNPDeviceID,Name,Service,Status,ConfigManagerErrorCode,Present | ConvertTo-Json -Compress")
    res = sc.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], timeout=120)
    try:
        data = json.loads(res.out) if res.out.strip() else []
    except ValueError:
        return {"error": res.tail(3)[:300]}
    return data if isinstance(data, list) else [data]


def driver_store():  # pragma: no cover - Windows only
    repo = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "DriverStore", "FileRepository")
    try:
        return sorted(n for n in os.listdir(repo) if n.lower().startswith(("ch343", "ch341", "ch9102", "wch")))
    except OSError as exc:
        return [f"unreadable: {type(exc).__name__}"]


def open_port(port):  # pragma: no cover - Windows only
    """(first open result, second open result while the first is held): 'opened' or the error code."""
    import ctypes
    from ctypes import wintypes
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateFileW.restype = wintypes.HANDLE
    k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, ctypes.c_void_p,
                              wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
    invalid = wintypes.HANDLE(-1).value
    path = "\\\\.\\" + port

    def attempt():
        h = k.CreateFileW(path, 0xC0000000, 0, None, 3, 0, None)
        return (h, "opened") if h and h != invalid else (None, ctypes.get_last_error())

    h1, first = attempt()
    second = None
    if h1:
        h2, second = attempt()
        if h2:
            k.CloseHandle(h2)
        k.CloseHandle(h1)
    return first, second


def body(spike, args, log):
    spike.metric("network", args.network)
    if not IS_WINDOWS:
        spike.info("platform", "not Windows: nothing to measure (development run)")
        return
    pol = install_policy()  # pragma: no cover - Windows only
    spike.metric("device_install_policy", pol)
    spike.info("device_install_policy", ("none" if not pol.get("present") else json.dumps(pol))[:400],
               "IT allowlists USB\\VID_1A86&PID_55D3 when DenyUnspecified is set (appendix proofs §3.3 S13a)")
    store = driver_store()
    spike.info("driver_store_wch", json.dumps(store)[:400], "a WCH driver in the store makes S13c run on both drivers")
    devices = ch343_devices()
    status = pnp_status()
    spike.metric("devices", devices)
    spike.metric("pnp_status", status)
    live = [d for d in devices if d.get("live")]
    spike.info("drivers_bound", json.dumps([{k: d.get(k) for k in ("device", "Service", "port", "live")}
                                            for d in devices])[:400], "usbser (Windows CDC) or CH343SER (WCH)")
    if not args.expect_device:
        spike.info("com_appears", f"{len(live)} live port(s); no device expected in this context (no USB)")
    else:
        problems = [s for s in (status if isinstance(status, list) else [])
                    if isinstance(s, dict) and s.get("ConfigManagerErrorCode") not in (0, None)]
        spike.check("com_appears", f"a COM port for every plugged {VID_PID} device, without admin",
                    f"{len(live)} live port(s) {[d.get('port') for d in live]}; PnP problems {len(problems)}",
                    bool(live) and not problems, json.dumps(status)[:3900])
    for d in live:
        port = d["port"]
        first, second = open_port(port)
        spike.check(f"open_{port.lower()}", f"{port} opens for a standard user", str(first), first == "opened")
        spike.info(f"second_open_{port.lower()}", str(second),
                   "the error a second opener gets: what the arm link's port-busy text names",
                   expected="refused, ERROR_ACCESS_DENIED (5)")


def extra_args(p):
    p.add_argument("--network", choices=["online", "offline", "unknown"], default="unknown")
    p.add_argument("--expect-device", action="store_true",
                   help="the school-PC run: the HAT and the adapter are plugged in")


def main(argv=None):
    return sc.run_spike(SPIKE, __doc__.splitlines()[0], body, argv, extra_args)


if __name__ == "__main__":
    sys.exit(main())
