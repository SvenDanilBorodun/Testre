// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// Release 2.41.6 (SPEC-2.41.6 WP-6): a camera tile on the Aufnahme page and a cell
// on the Inferenz page is the largest 4:3 box its grid area allows and shows the
// WHOLE recorded picture (object-fit: contain), CSS only. The layout itself is
// measured in headless Chrome by docs/specs/2026-11-30-dataset-fidelity/wp6/tile_harness.py; this fences the
// rules' text, their place inside `@supports (width: 1cqh)` (an old browser keeps
// today's tiles) and that the width formula's 12px is the tile grid's own gap.

import fs from 'fs';
import path from 'path';
import { describe, expect, it } from 'vitest';

const read = (...p) => fs.readFileSync(path.join(__dirname, '..', ...p), 'utf8');
const norm = (css) => css.replace(/\/\*[\s\S]*?\*\//g, ' ').replace(/\s+/g, ' ').trim();
const RECORD = norm(read('Record', 'record.css'));
const INFERENCE = norm(read('sucher-pages', 'inference.css'));

/** The body of the FIRST `@supports (width: 1cqh) { … }` block of a stylesheet. */
function supportsBlock(css) {
  const head = '@supports (width: 1cqh) {';
  const start = css.indexOf(head);
  if (start < 0) return null;
  let depth = 0;
  for (let i = start + head.length - 1; i < css.length; i += 1) {
    if (css[i] === '{') depth += 1;
    if (css[i] === '}') {
      depth -= 1;
      if (depth === 0) return css.slice(start + head.length, i).trim();
    }
  }
  return null;
}

describe('record.css: the Aufnahme camera tiles', () => {
  const block = supportsBlock(RECORD);

  it('the tile rules live inside @supports (width: 1cqh)', () => {
    expect(block).not.toBeNull();
    expect(block).toContain('.rec-tiles { container-type: size; --rec-cols: 2; --rec-rows: 1; }');
    expect(block).toContain('.rec-tiles.v-both { --rec-rows: 2; }');
    expect(block).toContain('.rec-tiles.one-cam { --rec-cols: 1; }');
    expect(block).toContain(
      '.rec-tile:not(.rec-t3d) { place-self: center; '
      + 'width: min(calc((100cqw - (var(--rec-cols) - 1) * 12px) / var(--rec-cols)), '
      + 'calc((100cqh - (var(--rec-rows) - 1) * 12px) / var(--rec-rows) * 4 / 3)); '
      + 'height: auto; aspect-ratio: 4 / 3; }',
    );
  });

  it('the picture is shown whole, in every browser', () => {
    expect(RECORD).toContain('.rec-tile-fill img { object-fit: contain; }');
    expect(block).not.toContain('object-fit');
  });

  it("the formula's gap is the tile grid's own gap", () => {
    const tiles = RECORD.match(/\.rec-tiles \{ flex: 1;[^}]*\}/);
    expect(tiles).not.toBeNull();
    const gap = tiles[0].match(/gap: (\d+px);/);
    expect(gap[1]).toBe('12px');
    const formulaGaps = block.match(/- 1\) \* (\d+px)/g).map((g) => g.split('* ')[1]);
    expect(formulaGaps).toEqual([gap[1], gap[1]]);
  });

  it('the 3D tile is not touched', () => {
    expect(block).not.toMatch(/\.rec-t3d\s*\{/);
  });
});

describe('inference.css: the Inferenz camera cells', () => {
  const block = supportsBlock(INFERENCE);

  it('the cell rules live inside @supports (width: 1cqh)', () => {
    expect(block).not.toBeNull();
    expect(block).toContain(":root[data-ui='sucher'] .su-inf__grid { container-type: size; }");
    expect(block).toContain(
      ":root[data-ui='sucher'] .su-inf__grid .su-cell { width: min(100%, 100cqh * 4 / 3); "
      + 'aspect-ratio: 4 / 3 !important; }',
    );
  });

  it('the picture is shown whole', () => {
    expect(INFERENCE).toContain(":root[data-ui='sucher'] .su-cell__img { object-fit: contain; }");
  });
});
