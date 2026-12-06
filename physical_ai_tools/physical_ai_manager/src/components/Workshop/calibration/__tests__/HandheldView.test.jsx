/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// The hand-held lens step's view (the Kamera-Tafel, release 2.41.4): the live
// picture through web_video_server (the robot's own JPEGs, its outlines drawn
// in), the 4 × 3 areas with a tick where the board's corners reached and the
// next area marked, the robot's hint line as a live region, the progress chips;
// and for a robot before 2.41.4 (no picture) the grid of filled cells it drew.

import React from 'react';
import { act, fireEvent, render, screen, within } from '@testing-library/react';
import HandheldView, { PICTURE_RETRY_MS } from '../HandheldView';
import { CALIBRATION_DE } from '../calibrationCopy';
import { calibrationView } from '../calibrationModel';

function view(handheld) {
  return calibrationView({
    v: 1, state: 'handheld_running', code: 'handheld_running', message_de: 'x', notes: [], camera: null,
    arm_check: null, handheld, quality: null, fixture: null, droop_warning: null, mat_check: null, skip: null,
  }).handheld;
}

const TAFEL = {
  photos: 7, photos_needed: 15, grid: [4, 3], areas_done: [[0, 0], [3, 2]], area_min_corners: 16,
  tilts: { left: 1, right: 1, top: 0, bottom: 0 }, tilt_photos: 1, near: 2, far: 1, distance_photos: 2,
  next: { kind: 'area', area: [1, 2] },
  hint: { code: 'need_area', message_de: 'Schiebe die Tafel ins markierte Feld (unten, links), bis ihre Marker es berühren.' },
  preview: { topic: '/edubotics/calibration_preview', width: 960, height: 540 },
  views: 7, views_needed: 15, cells: 2, cells_needed: 12, filled: [[0, 0, 1], [3, 2, 1]],
};

describe('HandheldView — the Kamera-Tafel', () => {
  it('streams the robot\'s picture through web_video_server, the bytes passed through', () => {
    render(<HandheldView handheld={view(TAFEL)} onCancel={() => {}} />);
    const src = screen.getByRole('img', { name: CALIBRATION_DE.HANDHELD_PICTURE }).getAttribute('src');
    expect(src).toMatch(/^\/video\/stream\?type=ros_compressed&default_transport=compressed&topic=\/edubotics\/calibration_preview&t=\d+-0$/);
  });

  it('draws the twelve areas: a tick where the corners reached, the next one marked', () => {
    render(<HandheldView handheld={view(TAFEL)} onCancel={() => {}} />);
    const areas = within(screen.getByRole('list', { name: CALIBRATION_DE.HANDHELD_GRID })).getAllByRole('listitem');
    expect(areas).toHaveLength(12);
    const done = areas.filter((a) => a.dataset.done === 'true').map((a) => a.dataset.area);
    expect(done).toEqual(['0:0', '3:2']);
    const next = areas.filter((a) => a.dataset.next === 'true');
    expect(next.map((a) => a.dataset.area)).toEqual(['1:2']);
    expect(next[0]).toHaveAccessibleName('Feld unten, links: als Nächstes');
    expect(areas[0]).toHaveAccessibleName('Feld oben, ganz links: fertig');
    expect(areas[1]).toHaveAccessibleName('Feld oben, links: noch offen');
    // the tick is the registry's icon, never a glyph
    // eslint-disable-next-line testing-library/no-node-access
    expect(areas[0].querySelector('svg')).not.toBeNull();
    expect(areas[0].textContent).toBe('');
  });

  it('the hint line is the robot\'s, in a live region', () => {
    render(<HandheldView handheld={view(TAFEL)} onCancel={() => {}} />);
    const hint = screen.getByRole('status');
    expect(hint).toHaveAttribute('aria-live', 'polite');
    expect(hint).toHaveTextContent('Schiebe die Tafel ins markierte Feld (unten, links), bis ihre Marker es berühren.');
    expect(hint.dataset.hint).toBe('need_area');
  });

  it('the progress: photos, the four tilts, near and far', () => {
    render(<HandheldView handheld={view(TAFEL)} onCancel={() => {}} />);
    expect(screen.getByText('Fotos: 7 von 15')).toBeInTheDocument();
    const tilts = within(screen.getByRole('group', { name: CALIBRATION_DE.HANDHELD_TILTS }));
    expect(tilts.getByText('links tiefer').dataset.done).toBe('true');
    expect(tilts.getByText('oben tiefer').dataset.done).toBe('false');
    expect(screen.getByText('Nah: 2 von 2').dataset.done).toBe('true');
    expect(screen.getByText('Weit: 1 von 2').dataset.done).toBe('false');
  });

  it('beyond the required photos the line names no goal: what is missing are the areas and chips without a tick', () => {
    // A real kit read „Fotos: 21 von 15“ as finished while an area, two tilts and the near photos were missing.
    render(<HandheldView handheld={view({ ...TAFEL, photos: 21, views: 21 })} onCancel={() => {}} />);
    expect(screen.getByText('Fotos: 21 – genug')).toBeInTheDocument();
    expect(screen.queryByText(/von 15/)).toBeNull();
    render(<HandheldView handheld={view({ ...TAFEL, photos: 14, views: 14 })} onCancel={() => {}} />);
    expect(screen.getByText('Fotos: 14 von 15')).toBeInTheDocument();
  });

  it('a picture that does not come says so; „Abbrechen" cancels', () => {
    const onCancel = vi.fn();
    render(<HandheldView handheld={view(TAFEL)} onCancel={onCancel} />);
    fireEvent.error(screen.getByRole('img', { name: CALIBRATION_DE.HANDHELD_PICTURE }));
    expect(screen.getByText(CALIBRATION_DE.HANDHELD_PICTURE_MISSING)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: CALIBRATION_DE.HANDHELD_CANCEL }));
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it('a picture that did not come is asked for again after a moment, with a new stream', () => {
    vi.useFakeTimers();
    try {
      render(<HandheldView handheld={view(TAFEL)} onCancel={() => {}} />);
      const first = screen.getByRole('img', { name: CALIBRATION_DE.HANDHELD_PICTURE }).getAttribute('src');
      fireEvent.error(screen.getByRole('img', { name: CALIBRATION_DE.HANDHELD_PICTURE }));
      expect(screen.queryByRole('img', { name: CALIBRATION_DE.HANDHELD_PICTURE })).toBeNull();
      act(() => { vi.advanceTimersByTime(PICTURE_RETRY_MS - 1); });
      expect(screen.getByText(CALIBRATION_DE.HANDHELD_PICTURE_MISSING)).toBeInTheDocument();
      act(() => { vi.advanceTimersByTime(1); });
      const again = screen.getByRole('img', { name: CALIBRATION_DE.HANDHELD_PICTURE }).getAttribute('src');
      expect(again).not.toBe(first);
      expect(again).toContain('topic=/edubotics/calibration_preview&');
      expect(PICTURE_RETRY_MS).toBe(3000);
    } finally {
      vi.useRealTimers();
    }
  });

  it('the next area\'s motion stops under reduced motion (motion-safe only)', () => {
    render(<HandheldView handheld={view(TAFEL)} onCancel={() => {}} />);
    const next = within(screen.getByRole('list', { name: CALIBRATION_DE.HANDHELD_GRID }))
      .getAllByRole('listitem').find((a) => a.dataset.next === 'true');
    expect(next.className).toContain('motion-safe:animate-pulse');
    expect(next.className).not.toMatch(/(^|\s)animate-pulse/);
  });
});

describe('HandheldView — a robot before 2.41.4', () => {
  it('no picture: the grid of filled cells and the plate\'s hint', () => {
    render(<HandheldView handheld={view({ views: 2, views_needed: 18, cells: 2, cells_needed: 9, grid: [4, 3],
      filled: [[0, 0, 0], [3, 2, 1]] })} onCancel={() => {}} />);
    expect(screen.queryByRole('img', { name: CALIBRATION_DE.HANDHELD_PICTURE })).toBeNull();
    expect(screen.getByText(CALIBRATION_DE.HANDHELD_HINT)).toBeInTheDocument();
    const grid = screen.getByRole('group', { name: CALIBRATION_DE.HANDHELD_GRID });
    // eslint-disable-next-line testing-library/no-node-access
    expect(grid.querySelectorAll('[data-filled="true"]')).toHaveLength(2);
  });
});
