"""Probe: which server-package modules fail to IMPORT when the POSIX-only stdlib
modules Windows lacks are unimportable. Simulation on macOS (not a Windows run):
it proves "module X imports fcntl/resource/pwd/grp/termios at import time", not
that X works on Windows.

Usage: python win_import_blockers.py <path to physical_ai_tools/physical_ai_server>
"""
import importlib
import os
import pkgutil
import sys

ROOT = sys.argv[1]
sys.path.insert(0, ROOT)
sys.dont_write_bytecode = True

POSIX_ONLY = ('fcntl', 'resource', 'pwd', 'grp', 'termios', 'pty', 'tty', 'syslog', 'crypt')
for name in POSIX_ONLY:
    sys.modules[name] = None          # import -> ImportError

import physical_ai_server  # noqa: E402

rows = {'posix': [], 'ros': [], 'other': [], 'ok': 0}
for mod in pkgutil.walk_packages(physical_ai_server.__path__, 'physical_ai_server.'):
    name = mod.name
    try:
        importlib.import_module(name)
        rows['ok'] += 1
    except BaseException as e:  # noqa: BLE001
        text = f'{type(e).__name__}: {e}'
        if any(f"'{p}'" in text or f'import of {p} ' in text for p in POSIX_ONLY):
            rows['posix'].append((name, text))
        elif any(k in text for k in ('rclpy', 'physical_ai_interfaces', '_msgs', 'std_srvs', 'cv_bridge',
                                     'rosbag', 'ament', 'launch')):
            rows['ros'].append((name, text.split('\n')[0][:110]))
        else:
            rows['other'].append((name, text.split('\n')[0][:140]))

print('imported ok:', rows['ok'])
print('\nBLOCKED BY A POSIX-ONLY STDLIB MODULE (%d):' % len(rows['posix']))
for n, t in rows['posix']:
    print('  ', n, '->', t)
print('\nBLOCKED BY ROS (%d):' % len(rows['ros']))
for n, t in rows['ros']:
    print('  ', n, '->', t)
print('\nOTHER (%d):' % len(rows['other']))
for n, t in rows['other']:
    print('  ', n, '->', t)
