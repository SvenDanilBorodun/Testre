#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Render the Kamera-Tafel, the board of „Kamera mit der Tafel vermessen“ (release 2.41.4; resting on the table
since the release after 2.41.6).

ONE A4 SHEET IN LANDSCAPE FOR BOTH ARMS, printed on any printer at any size. The
lens step gives every view its own pose, so a uniform print scale cannot be seen
and the lens comes out the same for every scale; an anisotropic print and a bent
board are parameters of the solve (``workflow/autocal/handheld.py``). What does
matter is that the sheet lies FLAT: glued on cardboard; it rests on the table at
the spots the robot shows, nobody holds it in the hand.

EVERYTHING COMES FROM ``scene_fixture.HANDHELD_BOARD`` (below the contract block of
``physical_ai_server/workflow/scene_fixture.py``, so a reprint never changes
``contract_hash()``): the grid, the tag size, the pitch, the ids
(``handheld_board_tag_corners``: row-major, top-left first, every tag upright with
its top toward +x of the board frame, the sheet's top edge). The board frame's
origin is the sheet's centre; the drawing, the raster and the PDF writer are
``generate_scene_mat``'s (the same contract gives the same bytes).

Printed besides the tags: a German title, „Flach auf Pappe kleben · Druckgröße
egal“ in the top edge and the family, the ids and the step's name in the bottom
edge, every line at least one tag module clear of the tags.

Usage:
    python3 tools/generate_kamera_tafel.py                  # -> classroom_kit/kamera_tafel.pdf
    python3 tools/generate_kamera_tafel.py --dpi 600 --out /tmp/tafel.pdf
"""

from __future__ import annotations

import argparse
import sys
from dataclasses import dataclass, field
from pathlib import Path

_TOOLS = Path(__file__).resolve().parent
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))
import generate_scene_mat as kit  # noqa: E402
from generate_scene_mat import sf  # noqa: E402

BOARD = sf.HANDHELD_BOARD
PAGE_MM = tuple(BOARD['page_mm'])                      # A4 landscape (width, height)
PAGE_FRAME = kit.Frame(0.0, PAGE_MM[1], 'right')       # x = u, y = up from the page's bottom edge
# The board frame on the page: its origin at the sheet's centre, x toward the top edge, y toward the left edge.
BOARD_FRAME = kit.Frame(PAGE_MM[0] / 2.0, PAGE_MM[1] / 2.0, 'up')
_PAGE_MARGIN_MM = 6.0                                   # a text keeps this far from the sheet's edge (printers)
TITLE = 'EduBotics Kamera-Tafel'
INSTRUCTION = 'Flach auf Pappe kleben · Druckgröße egal'


@dataclass
class Sheet:
    """The board's tags (``(id, cx, cy, size_mm)`` in the board frame), the texts (page mm)."""
    title: str
    tags: tuple
    texts: list = field(default_factory=list)


def tags_mm():
    """``((id, cx, cy, size), …)`` in millimetres of the board frame, from the contract module."""
    size = BOARD['tag_size_m'] * 1000.0
    out = []
    for tid, corners in sf.handheld_board_tag_corners():
        cx = sum(c[0] for c in corners) / 4.0 * 1000.0
        cy = sum(c[1] for c in corners) / 4.0 * 1000.0
        out.append((tid, cx, cy, size))
    return tuple(out)


def tag_area_box():
    """``(u0, v0, u1, v1)`` page mm of the tag grid grown by one tag module on every side (the quiet zone a
    text must keep clear)."""
    module = BOARD['tag_size_m'] * 1000.0 / 8.0
    boxes = [BOARD_FRAME.page_box(cx - s / 2.0, cy - s / 2.0, cx + s / 2.0, cy + s / 2.0) for _t, cx, cy, s in tags_mm()]
    return (min(b[0] for b in boxes) - module, min(b[1] for b in boxes) - module,
            max(b[2] for b in boxes) + module, max(b[3] for b in boxes) + module)


def _centred(texts, v, size, text, bold=False):
    w = kit.text_width_mm(text, size, bold)
    texts.append(kit.PageText(PAGE_MM[0] / 2.0 - w / 2.0, v, size, text, bold))


def layout():
    ids = sf.handheld_board_ids()
    sheet = Sheet(TITLE, tags_mm())
    top = tag_area_box()[1]
    _centred(sheet.texts, top - 12.0, 5.0, TITLE, True)
    _centred(sheet.texts, top - 4.5, 3.6, INSTRUCTION)
    bottom = tag_area_box()[3]
    _centred(sheet.texts, bottom + 8.0, 3.0,
             f'{sf.TAG_FAMILY} · Marker {ids[0]}–{ids[-1]} · {BOARD["cols"]} × {BOARD["rows"]} Marker · '
             'für „Kamera mit der Tafel vermessen“ (beide Roboter)')
    return sheet


def page_conflicts(sheet):
    """Every text that leaves the printable page or touches the tags' quiet zone or another text. ``[]`` = none."""
    out = []
    area = tag_area_box()
    boxes = [(f'text „{t.text}“', t.box()) for t in sheet.texts]
    for name, box in boxes:
        if (box[0] < _PAGE_MARGIN_MM or box[1] < _PAGE_MARGIN_MM or box[2] > PAGE_MM[0] - _PAGE_MARGIN_MM
                or box[3] > PAGE_MM[1] - _PAGE_MARGIN_MM):
            out.append(f'{name} leaves the printable page')
        if kit._box_hits_box(box, area):
            out.append(f'{name} touches the tags')
    for i, (name_a, box_a) in enumerate(boxes):
        for name_b, box_b in boxes[i + 1:]:
            if kit._box_hits_box(box_a, box_b):
                out.append(f'{name_a} overlaps {name_b}')
    return out


def render_sheet(sheet, dpi=kit.DPI_DEFAULT):
    raster = kit.Raster(dpi, 0.0, 0.0, *PAGE_MM)
    raster.frame = PAGE_FRAME
    for tid, cx, cy, size in sheet.tags:
        kit.draw_tag(raster, BOARD_FRAME, tid, cx, cy, size)
    return raster


def default_out():
    return kit.KIT_DIR / 'kamera_tafel.pdf'


def write_sheet(sheet, out, dpi=kit.DPI_DEFAULT):
    problems = page_conflicts(sheet)
    if problems:
        raise RuntimeError('sheet layout: ' + '; '.join(problems))
    return kit.write_pdf(out, PAGE_MM[0], PAGE_MM[1], render_sheet(sheet, dpi), sheet.texts, sheet.title)


def build_parser():
    parser = argparse.ArgumentParser(description='Render the Kamera-Tafel (the hand-held lens step board) as an A4 PDF.')
    parser.add_argument('--dpi', type=int, default=kit.DPI_DEFAULT,
                        help=f'raster resolution of the graphics (default {kit.DPI_DEFAULT})')
    parser.add_argument('--out', type=Path, default=None, help='output PDF (default classroom_kit/kamera_tafel.pdf)')
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    if not kit.DPI_RANGE[0] <= args.dpi <= kit.DPI_RANGE[1]:
        parser.error(f'--dpi must lie in {kit.DPI_RANGE[0]}..{kit.DPI_RANGE[1]}')
    out = write_sheet(layout(), args.out or default_out(), args.dpi)
    ids = sf.handheld_board_ids()
    print(f'Wrote {out} (A4 landscape, {args.dpi} dpi, tags {ids[0]}–{ids[-1]})')
    return 0


if __name__ == '__main__':
    sys.exit(main())
