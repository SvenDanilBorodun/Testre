#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Derive the kit PDFs' two static Inter Tight faces from the teacher web's own variable font.

The safety poster embeds its font (a print shop prints it, and a PDF that only names a font
leaves the shop to substitute one). The source is the OFL font the repository already ships,
``physical_ai_tools/physical_ai_manager/public/fonts/inter-tight-latin-wght-normal.woff2``
(Inter Tight 3.004, latin subset: ä ö ü ß „ “ – · … included), instanced at wght 400 and 700
with fontTools; no outline is changed. The OFL text sits beside the files (OFL-InterTight.txt):
Inter Tight names no Reserved Font Name, so the derived faces keep its name.

A development tool, run by hand when the source font changes; the kit tools read only its
output. It needs ``fonttools==4.61.1 brotli==1.2.0`` (not a repository dependency). The output
is the same bytes on every run (``recalcTimestamp=False``);
``robotis_ai_setup/tests/test_classroom_kit_safety_page.py`` pins the source's and the two
faces' sha256.

Usage:
    python3 tools/fonts/derive_inter_tight.py            # writes tools/fonts/InterTight-{Regular,Bold}.ttf
"""

import sys
from pathlib import Path

from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parents[1] / 'physical_ai_tools' / 'physical_ai_manager' / 'public' / 'fonts' / \
    'inter-tight-latin-wght-normal.woff2'
FACES = ((400, 'Regular'), (700, 'Bold'))


def main():
    for weight, style in FACES:
        font = TTFont(SOURCE, recalcTimestamp=False)
        static = instancer.instantiateVariableFont(font, {'wght': weight}, updateFontNames=True)
        static.flavor = None
        out = HERE / ('InterTight-%s.ttf' % style)
        static.save(out)
        print(out)
    return 0


if __name__ == '__main__':
    sys.exit(main())
