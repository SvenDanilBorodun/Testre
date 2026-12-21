#!/usr/bin/env python3
#
# Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
#
# Proprietary and confidential. Licensed under the EduBotics End-User
# Licence Agreement; see LICENSE at the repository root.
"""Render the classroom safety poster: one A3 page, printed by the print shop, laminated, one per robot station.

THE TEXT COMES FROM THE KIT GUIDE: the subsection „Sicherheit an der Roboterstation“ of
``tools/classroom_kit_README.md`` (section „Sicherheit im Unterricht“), so the guide and the
poster can never say different things. Its heading is the poster's title; a paragraph is a
paragraph; a ``- `` item is a rule, which starts with its head in ``**…**``. Anything else in that
subsection (a link, code, a nested list, a table, a rule without a head) is refused, and so is a
text that does not fit the page.

TWO LEVELS OF TYPE (re-verifier RV-PROD, RVP-6): the rule heads are read across the room, the
explanations at the station. Legible means an x-height of at least 0.2° of visual angle, the
critical print size of normal reading (Legge & Bigelow 2011): a head's x-height is at least
``HEAD_READ_MM`` × tan 0.2° (5.24 mm at 1.5 m) on A3, and an explanation's at least
``BODY_READ_MM`` × tan 0.2° (1.75 mm at 0.5 m) even when the same PDF is printed on A4 for a
replacement. The generator refuses a size below either.

The fonts are embedded (a print shop gets the glyphs, never a substitute): Inter Tight Regular and
Bold, ``tools/fonts/`` (OFL, derived from the teacher web's own font by
``tools/fonts/derive_inter_tight.py``), written whole by ``generate_scene_mat.write_pdf``; the
bullets and the rule under the title are one palette raster. No date: the same guide gives the
same page.

Usage:
    python3 tools/generate_safety_page.py              # -> classroom_kit/sicherheit_im_unterricht.pdf
    python3 tools/generate_safety_page.py --out /tmp/poster.pdf
"""

from __future__ import annotations

import argparse
import math
import re
import sys
from pathlib import Path

_TOOLS = Path(__file__).resolve().parent
if str(_TOOLS) not in sys.path:
    sys.path.insert(0, str(_TOOLS))
import generate_scene_mat as kit  # noqa: E402

GUIDE = _TOOLS / 'classroom_kit_README.md'
DEFAULT_OUT = _TOOLS.parent / 'classroom_kit' / 'sicherheit_im_unterricht.pdf'
FONTS = (kit.TrueTypeFont(_TOOLS / 'fonts' / 'InterTight-Regular.ttf'),
         kit.TrueTypeFont(_TOOLS / 'fonts' / 'InterTight-Bold.ttf'))
HEADING = '### Sicherheit an der Roboterstation'
PAGE_MM = (297.0, 420.0)                  # A3 portrait
A4_SCALE = 210.0 / 297.0                  # the same PDF printed on A4 (a replacement)
MARGIN_MM = (18.0, 16.0, 18.0, 14.0)      # left, top, right, bottom
TITLE_MM = 14.0                           # font sizes (mm): the title, a rule's head, the text, the footer
HEAD_MM = 10.0
BODY_MM = 5.0
FOOTER_MM = 3.6
HEAD_LEADING, BODY_LEADING = 1.12, 1.3    # baseline to baseline, of the font size
HEAD_GAP_MM = 1.2                         # a rule's head to its text
GAP_MM = 3.8                              # between two rules (or paragraphs)
BULLET_INDENT_MM = 9.0
BULLET_MM = 3.2                           # the side of a rule's square, centred at its head's x-height
LEGIBLE_DEG = 0.2                         # the smallest x-height read at full speed (critical print size)
HEAD_READ_MM = 1500.0                     # a rule's head is read from across the station ...
BODY_READ_MM = 500.0                      # ... its text close up, also on the A4 replacement
DPI = 300
FOOTER = ('EduBotics · Aushang für jede Roboterstation (A3, laminiert) · aus der Kit-Anleitung, '
          'Abschnitt „Sicherheit im Unterricht“')


def x_height_mm(size_mm, bold=False):
    """The printed x-height of the poster's font at ``size_mm``."""
    font = FONTS[int(bold)]
    return font.x_height * size_mm / font.units


def legible_x_height_mm(distance_mm):
    """The smallest x-height read at full speed from ``distance_mm``."""
    return distance_mm * math.tan(math.radians(LEGIBLE_DEG))


def section(guide_text):
    """The subsection's heading line and its body (up to the next heading of any level)."""
    start = guide_text.index('\n%s\n' % HEADING) + 1
    body_start = start + len(HEADING) + 1
    nxt = re.search(r'^#{1,3} ', guide_text[body_start:], re.M)
    return HEADING[4:], guide_text[body_start:body_start + (nxt.start() if nxt else len(guide_text))]


def blocks(body):
    """``[(kind, text)]``, kind ``'p'`` or ``'li'``: the body's paragraphs and rules, each one line."""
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


def rule_parts(text):
    """A rule's ``(head, explanation)``: the bold run it starts with, and the rest."""
    m = re.match(r'\*\*([^*]+)\*\*(.*)$', text)
    if not m:
        raise ValueError('a rule starts with its head in **…**: %r' % text)
    return m.group(1).strip(), m.group(2).strip()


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


def _width(piece, size_mm, bold):
    return FONTS[int(bold)].width_mm(piece, size_mm)


def wrap(text_units, width_mm, size_mm):
    """Greedy lines of units, one space between two units, none wider than ``width_mm``."""
    space = _width(' ', size_mm, False)
    lines, line, used = [], [], 0.0
    for unit in text_units:
        w = sum(_width(piece, size_mm, bold) for piece, bold in unit)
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


def line_texts(line, u, v, size_mm, colour=kit.TEXT_INK):
    """One ``PageText`` per run of pieces of the same weight on a line starting at ``u``, and the
    line's right end."""
    out = []
    space = _width(' ', size_mm, False)
    run, run_bold, run_u, x = '', None, u, u
    for k, unit in enumerate(line):
        for j, (piece, bold) in enumerate(unit):
            gap = k > 0 and j == 0
            if run and bold != run_bold:
                out.append(kit.PageText(run_u, v, size_mm, run, run_bold, colour))
                run = ''
            if gap:
                x += space
                if run:
                    run += ' '
            if not run:
                run_bold, run_u = bold, x
            run += piece
            x += _width(piece, size_mm, bold)
    if run:
        out.append(kit.PageText(run_u, v, size_mm, run, run_bold, colour))
    return out, x


def layout(guide_text):
    """``(texts, raster)`` of the poster; ValueError when the text does not fit one page or a size
    is below its legibility bar."""
    if x_height_mm(HEAD_MM, bold=True) < legible_x_height_mm(HEAD_READ_MM):
        raise ValueError('a rule head of %.1f mm is not legible from %.0f m' % (HEAD_MM, HEAD_READ_MM / 1000))
    if x_height_mm(BODY_MM) * A4_SCALE < legible_x_height_mm(BODY_READ_MM):
        raise ValueError('a rule text of %.1f mm is not legible on A4 from %.1f m' % (BODY_MM, BODY_READ_MM / 1000))
    title, body = section(guide_text)
    left, top, right, bottom = MARGIN_MM
    width = PAGE_MM[0] - left - right
    raster = kit.Raster(DPI, 0.0, 0.0, PAGE_MM[0], PAGE_MM[1])
    texts, ends = [], []

    def put(text, u, v, size_mm, colour=kit.TEXT_INK):
        out, end = line_texts(text, u, v, size_mm, colour)
        texts.extend(out)
        ends.append(end)

    v = top + kit._ASCENT * TITLE_MM
    for line in wrap(units('**%s**' % title), width, TITLE_MM):
        put(line, left, v, TITLE_MM)
        v += HEAD_LEADING * TITLE_MM
    rule_v = v - HEAD_LEADING * TITLE_MM + kit._DESCENT * TITLE_MM + 2.5
    raster.rect(left, rule_v, PAGE_MM[0] - right, rule_v + 1.2, kit.LINE)
    v = rule_v + 1.2 + GAP_MM + kit._ASCENT * BODY_MM
    for kind, text in blocks(body):
        if kind == 'p':
            for line in wrap(units(text), width, BODY_MM):
                put(line, left, v, BODY_MM)
                v += BODY_LEADING * BODY_MM
            v += GAP_MM - BODY_LEADING * BODY_MM + kit._ASCENT * HEAD_MM
            continue
        head, rest = rule_parts(text)
        u = left + BULLET_INDENT_MM
        square_v = v - x_height_mm(HEAD_MM, bold=True) / 2.0 - BULLET_MM / 2.0
        raster.rect(left, square_v, left + BULLET_MM, square_v + BULLET_MM, kit.LINE)
        for line in wrap(units('**%s**' % head), width - BULLET_INDENT_MM, HEAD_MM):
            put(line, u, v, HEAD_MM)
            v += HEAD_LEADING * HEAD_MM
        v += HEAD_GAP_MM - HEAD_LEADING * HEAD_MM + kit._DESCENT * HEAD_MM + kit._ASCENT * BODY_MM
        for line in wrap(units(rest), width - BULLET_INDENT_MM, BODY_MM) if rest else ():
            put(line, u, v, BODY_MM)
            v += BODY_LEADING * BODY_MM
        if not rest:
            v += BODY_LEADING * BODY_MM - kit._ASCENT * BODY_MM - kit._DESCENT * HEAD_MM
        v += GAP_MM - BODY_LEADING * BODY_MM + kit._ASCENT * HEAD_MM
    footer_v = PAGE_MM[1] - bottom
    last = max(t.v for t in texts)
    last_size = [t.size_mm for t in texts if t.v == last][0]
    if last + kit._DESCENT * last_size > footer_v - FOOTER_MM - GAP_MM:
        raise ValueError('the safety rules do not fit one A3 page: shorten the subsection „%s“' % title)
    footer = wrap(units(FOOTER), width, FOOTER_MM)
    if len(footer) != 1:
        raise ValueError('the footer must fit one line')
    put(footer[0], left, footer_v, FOOTER_MM, kit.TEXT_SOFT)
    if max(ends) > PAGE_MM[0] - right + 1e-6:
        raise ValueError('a line runs past the right margin')
    return texts, raster


def write_poster(out=DEFAULT_OUT, guide=GUIDE):
    texts, raster = layout(Path(guide).read_text(encoding='utf-8'))
    return kit.write_pdf(out, PAGE_MM[0], PAGE_MM[1], raster, texts, 'EduBotics Sicherheit an der Roboterstation',
                         fonts=FONTS)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    parser.add_argument('--out', default=str(DEFAULT_OUT), help='the PDF to write')
    args = parser.parse_args(argv)
    print(write_poster(args.out))
    return 0


if __name__ == '__main__':
    sys.exit(main())
