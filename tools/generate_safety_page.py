#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Render the classroom safety poster, one A4 page posted at every robot station (owner, 2026-12-20).

THE TEXT COMES FROM THE KIT GUIDE: the subsection „Sicherheit an der Roboterstation“ of
``tools/classroom_kit_README.md`` (section „Sicherheit im Unterricht“), so the guide and the
poster can never say different things. Its heading is the poster's title; a paragraph is a
paragraph, a ``- `` item a bullet, ``**…**`` bold. Anything else in that subsection (a link,
code, a nested list, a table) is refused, and so is a text that does not fit the page: the
poster stays one sheet a teacher prints on any printer.

The drawing, the text metrics and the PDF writer are ``generate_scene_mat``'s: the texts are
PDF text in the built-in Helvetica (WinAnsi, so ä ö ü ß print as they are), the bullets and the
rule under the title one palette raster, no date, so the same guide gives the same page.

Usage:
    python3 tools/generate_safety_page.py              # -> classroom_kit/sicherheit_im_unterricht.pdf
    python3 tools/generate_safety_page.py --out /tmp/poster.pdf
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

_TOOLS = Path(__file__).resolve().parent
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))
import generate_scene_mat as kit  # noqa: E402

GUIDE = _TOOLS / 'classroom_kit_README.md'
DEFAULT_OUT = _TOOLS.parent / 'classroom_kit' / 'sicherheit_im_unterricht.pdf'
HEADING = '### Sicherheit an der Roboterstation'
PAGE_MM = (210.0, 297.0)                  # A4 portrait
MARGIN_MM = (16.0, 15.0, 16.0, 14.0)      # left, top, right, bottom
TITLE_MM = 10.0                           # font sizes (mm): the title, the text, the footer
BODY_MM = 4.8
FOOTER_MM = 2.8
LEADING = 1.3                             # baseline to baseline, of the font size
GAP_MM = 3.0                              # between two paragraphs or bullets
BULLET_INDENT_MM = 6.0
BULLET_MM = 1.6                           # the side of a bullet's square, centred at x-height's middle
BULLET_RISE = 0.27                        # that middle above the baseline, of the font size
DPI = 150
FOOTER = ('EduBotics · Aushang für jede Roboterstation · aus der Kit-Anleitung, '
          'Abschnitt „Sicherheit im Unterricht“')


def section(guide_text):
    """The subsection's heading line and its body (up to the next heading of any level)."""
    start = guide_text.index('\n%s\n' % HEADING) + 1
    body_start = start + len(HEADING) + 1
    nxt = re.search(r'^#{1,3} ', guide_text[body_start:], re.M)
    return HEADING[4:], guide_text[body_start:body_start + (nxt.start() if nxt else len(guide_text))]


def blocks(body):
    """``[(kind, text)]``, kind ``'p'`` or ``'li'``: the body's paragraphs and bullets, each one line."""
    out = []
    for chunk in re.split(r'\n\s*\n', body.strip('\n')):
        lines = chunk.split('\n')
        if lines[0].startswith('- '):
            items = []
            for line in lines:
                if line.startswith('- '):
                    items.append(line[2:].strip())
                elif line.startswith('  ') and items and not line.lstrip().startswith(('- ', '* ')):
                    items[-1] += ' ' + line.strip()
                else:
                    raise ValueError('only a flat list of „- “ items is printable: %r' % line)
            out.extend(('li', item) for item in items)
        else:
            out.append(('p', ' '.join(line.strip() for line in lines)))
    for _kind, text in out:
        if re.search(r'[`\[\]<>|#*]', text.replace('**', '')):
            raise ValueError('only plain text and **bold** are printable: %r' % text)
        if text.count('**') % 2:
            raise ValueError('an unclosed **: %r' % text)
    return out


def units(text):
    """The words of ``text`` as wrap units, each a list of ``(piece, bold)``: ``**`` toggles bold
    and is never printed, and a piece glued to the one before (the comma after a bold phrase)
    stays in its unit, so no line ever starts with it."""
    out = []
    parts = text.split('**')
    for i, part in enumerate(parts):
        for m in re.finditer(r'\S+', part):
            glued = m.start() == 0 and i > 0 and parts[i - 1][-1:].strip() != '' and bool(out)
            if glued:
                out[-1].append((m.group(0), i % 2 == 1))
            else:
                out.append([(m.group(0), i % 2 == 1)])
    return out


def _width(unit, size_mm):
    return sum(kit.text_width_mm(piece, size_mm, bold) for piece, bold in unit)


def wrap(text_units, width_mm, size_mm):
    """Greedy lines of units, one space between two units, none wider than ``width_mm``."""
    space = kit.text_width_mm(' ', size_mm)
    lines, line, used = [], [], 0.0
    for unit in text_units:
        w = _width(unit, size_mm)
        if w > width_mm:
            raise ValueError('the word %r is wider than the page' % ''.join(p for p, _b in unit))
        if line and used + space + w > width_mm:
            lines.append(line)
            line, used = [], 0.0
        used += (space if line else 0.0) + w
        line.append(unit)
    if line:
        lines.append(line)
    return lines


def line_texts(line, u, v, size_mm):
    """One ``PageText`` per run of pieces of the same weight on a line starting at ``u``."""
    out = []
    space = kit.text_width_mm(' ', size_mm)
    run, run_bold, run_u, x = '', None, u, u
    for k, unit in enumerate(line):
        for j, (piece, bold) in enumerate(unit):
            gap = k > 0 and j == 0
            if run and bold != run_bold:
                out.append(kit.PageText(run_u, v, size_mm, run, run_bold))
                run = ''
            if gap:
                x += space
                if run:
                    run += ' '
            if not run:
                run_bold, run_u = bold, x
            run += piece
            x += kit.text_width_mm(piece, size_mm, bold)
    if run:
        out.append(kit.PageText(run_u, v, size_mm, run, run_bold))
    return out


def layout(guide_text):
    """``(texts, raster)`` of the poster; ValueError when the text does not fit one page."""
    title, body = section(guide_text)
    left, top, right, bottom = MARGIN_MM
    width = PAGE_MM[0] - left - right
    raster = kit.Raster(DPI, 0.0, 0.0, PAGE_MM[0], PAGE_MM[1])
    texts = []
    v = top + kit._ASCENT * TITLE_MM
    for line in wrap(units('**%s**' % title), width, TITLE_MM):
        texts.extend(line_texts(line, left, v, TITLE_MM))
        v += LEADING * TITLE_MM
    rule_v = v - LEADING * TITLE_MM + kit._DESCENT * TITLE_MM + 2.0
    raster.rect(left, rule_v, PAGE_MM[0] - right, rule_v + 0.8, kit.LINE)
    v = rule_v + 0.8 + GAP_MM + kit._ASCENT * BODY_MM
    footer_v = PAGE_MM[1] - bottom
    for kind, text in blocks(body):
        indent = BULLET_INDENT_MM if kind == 'li' else 0.0
        lines = wrap(units(text), width - indent, BODY_MM)
        if kind == 'li':
            square_v = v - BULLET_RISE * BODY_MM - BULLET_MM / 2.0
            raster.rect(left + 0.6, square_v, left + 0.6 + BULLET_MM, square_v + BULLET_MM,
                        kit.LINE)
        for line in lines:
            texts.extend(line_texts(line, left + indent, v, BODY_MM))
            v += LEADING * BODY_MM
        v += GAP_MM
    last_baseline = v - GAP_MM - LEADING * BODY_MM
    if last_baseline + kit._DESCENT * BODY_MM > footer_v - FOOTER_MM - GAP_MM:
        raise ValueError('the safety rules do not fit one A4 page: shorten the subsection „%s“' % title)
    footer = wrap(units(FOOTER), width, FOOTER_MM)
    if len(footer) != 1:
        raise ValueError('the footer must fit one line')
    texts.extend(kit.PageText(t.u, t.v, t.size_mm, t.text, t.bold, kit.TEXT_SOFT)
                 for t in line_texts(footer[0], left, footer_v, FOOTER_MM))
    for t in texts:
        if t.box()[2] > PAGE_MM[0] - right + 1e-6:
            raise ValueError('a line runs past the right margin: %r' % t.text)
    return texts, raster


def write_poster(out=DEFAULT_OUT, guide=GUIDE):
    texts, raster = layout(Path(guide).read_text(encoding='utf-8'))
    return kit.write_pdf(out, PAGE_MM[0], PAGE_MM[1], raster, texts, 'EduBotics Sicherheit an der Roboterstation')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--out', default=str(DEFAULT_OUT), help='the PDF to write')
    args = parser.parse_args(argv)
    print(write_poster(args.out))
    return 0


if __name__ == '__main__':
    sys.exit(main())
