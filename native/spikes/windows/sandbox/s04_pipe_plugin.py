# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Spike S4's pytest plugin (spec B, B05): loaded with ``-p s04_pipe_plugin`` before any test module is
imported, it installs ``pipe_socket_adapter`` so the unedited code-RPC tests (read-only use) build their
AF_UNIX sockets on named pipes. ``EB_S4_BACKEND=posix-emulation`` installs it off Windows too, over the
POSIX emulation (how the listed subset was derived and is re-checked)."""

from __future__ import annotations

import os

import eb_spike_sandbox

psa = eb_spike_sandbox.load("pipe_socket_adapter")

if os.environ.get("EB_S4_BACKEND") == "posix-emulation":
    psa.install(psa.PosixEmulationBackend(), force=True)
else:
    psa.install()
