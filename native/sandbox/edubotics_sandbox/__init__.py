# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""The Windows sandbox for students' Python and Java programs (spec C, C6-03): ``broker`` stands outside it and starts,
watches and ends one program at a time; ``win_spawn`` is the wall (an AppContainer in a Job Object), ``win_limits`` what a
program may use, ``win_acl`` what it may read, ``student_start`` the first lines that run inside.

What the station has to know of it, the container's name and the broker's command line, is the engine's
(``edubotics_proc/sandbox.py``). What it hands down and hears back is in ``broker``'s own words."""
