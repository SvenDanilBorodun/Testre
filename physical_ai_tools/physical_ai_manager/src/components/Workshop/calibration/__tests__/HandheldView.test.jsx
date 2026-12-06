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
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import HandheldView from '../HandheldView';
import { PREVIEW_STALL_MS } from '../usePreviewStream';
import { installFakeMjpegFetch } from '../../../../hooks/__tests__/fakeMjpegFetch';
import { FRAME_STALL_MS, RECONNECT_NOTICE_MS } from '../../../../utils/mjpegStream';
import { CALIBRATION_DE } from '../calibrationCopy';
import { pictogramPoint } from '../SpotPictogram';
import { calibrationView } from '../calibrationModel';

function view(handheld) {
  return calibrationView({
    v: 1, state: 'handheld_running', code: 'handheld_running', message_de: 'x', notes: [], camera: null,
    arm_check: null, handheld, quality: null, fixture: null, droop_warning: null, mat_check: null, skip: null,
  }).handheld;
}

// The live picture is read by hooks/useMjpegStream (2.41.9): a fake
// web_video_server answers, and the tests feed it by hand.
let fake;
beforeEach(() => { fake = installFakeMjpegFetch(); });
afterEach(() => { fake.restore(); vi.useRealTimers(); });

async function tick(ms = 0) {
  await act(async () => { await vi.advanceTimersByTimeAsync(ms); });
}

const PREVIEW_URL = /^\/video\/stream\?type=ros_compressed&default_transport=compressed&topic=\/edubotics\/calibration_preview&t=\d+-\d+$/;

const TAFEL = {
  photos: 7, photos_needed: 15, grid: [4, 3], areas_done: [[0, 0], [3, 2]], area_min_corners: 16,
  tilts: { left: 1, right: 1, top: 0, bottom: 0 }, tilt_photos: 1, near: 2, far: 1, distance_photos: 2,
  next: { kind: 'area', area: [1, 2] },
  hint: { code: 'need_area', message_de: 'Schiebe die Tafel ins markierte Feld (unten, links), bis ihre Marker es berühren.' },
  preview: { topic: '/edubotics/calibration_preview', width: 960, height: 540 },
  views: 7, views_needed: 15, cells: 2, cells_needed: 12, filled: [[0, 0, 1], [3, 2, 1]],
};

describe('HandheldView — the Kamera-Tafel', () => {
  it('streams the robot\'s picture through web_video_server, the bytes passed through', async () => {
    vi.useFakeTimers();
    render(<HandheldView handheld={view(TAFEL)} onCancel={() => {}} />);
    await tick();
    expect(fake.requests).toHaveLength(1);
    expect(fake.requests[0].url).toMatch(PREVIEW_URL);
    const img = screen.getByRole('img', { name: CALIBRATION_DE.HANDHELD_PICTURE });
    expect(img.dataset.stream).toBe('/video/stream?type=ros_compressed&default_transport=compressed&topic=/edubotics/calibration_preview');
    fake.pushFrames(1);
    await tick();
    expect(img.getAttribute('src')).toMatch(/^blob:/);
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

  it('a picture that stops coming says so while it is asked for again; „Abbrechen" cancels', async () => {
    vi.useFakeTimers();
    const onCancel = vi.fn();
    render(<HandheldView handheld={view(TAFEL)} onCancel={onCancel} />);
    await tick();
    fake.pushFrames(1);
    await tick();
    fake.end();
    await tick(RECONNECT_NOTICE_MS);
    expect(screen.getByText(CALIBRATION_DE.HANDHELD_PICTURE_MISSING)).toBeInTheDocument();
    // The picture stays mounted (its last frame under the sentence): the reader needs it.
    expect(screen.getByRole('img', { name: CALIBRATION_DE.HANDHELD_PICTURE })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: CALIBRATION_DE.HANDHELD_CANCEL }));
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it('a picture that did not come is asked for again by the reader, with a new stream, and comes back', async () => {
    vi.useFakeTimers();
    render(<HandheldView handheld={view(TAFEL)} onCancel={() => {}} />);
    await tick();
    fake.pushFrames(1);
    await tick();
    fake.end();
    await tick(500);
    expect(fake.requests).toHaveLength(2);
    expect(fake.requests[1].url).toMatch(PREVIEW_URL);
    expect(fake.requests[1].url).not.toBe(fake.requests[0].url);
    fake.pushFrames(1);
    await tick();
    expect(screen.queryByText(CALIBRATION_DE.HANDHELD_PICTURE_MISSING)).toBeNull();
  });

  it('the preview (at most 5 a second, paused while the robot solves) allows a longer stall than a camera', async () => {
    expect(PREVIEW_STALL_MS).toBeGreaterThan(FRAME_STALL_MS);
    vi.useFakeTimers();
    render(<HandheldView handheld={view(TAFEL)} onCancel={() => {}} />);
    await tick();
    fake.pushFrames(1);
    await tick();
    await tick(FRAME_STALL_MS + 1000);
    expect(fake.requests[0].aborted).toBe(false);
    await tick(PREVIEW_STALL_MS);
    expect(fake.requests[0].aborted).toBe(true);
  });

  it('a robot from 2.41.4 to 2.41.6 solving (its `next` is null: the set is complete) pauses the picture too', async () => {
    vi.useFakeTimers();
    const { rerender } = render(<HandheldView handheld={view(TAFEL)} onCancel={() => {}} />);
    await tick();
    fake.pushFrames(1);
    await tick();
    rerender(<HandheldView handheld={view({ ...TAFEL, photos: 15, next: null })} onCancel={() => {}} />);
    await tick();
    expect(fake.requests[0].aborted).toBe(true);
    await tick(PREVIEW_STALL_MS + RECONNECT_NOTICE_MS + 10000);
    expect(screen.queryByText(CALIBRATION_DE.HANDHELD_PICTURE_MISSING)).toBeNull();
    expect(fake.requests).toHaveLength(1);
  });

  it('a malformed `next` is not taken for a finished set', async () => {
    vi.useFakeTimers();
    render(<HandheldView handheld={view({ ...TAFEL, next: { kind: 'unknown' } })} onCancel={() => {}} />);
    await tick();
    expect(fake.requests).toHaveLength(1);
    expect(fake.requests[0].aborted).toBe(false);
  });

  it('the next area\'s motion stops under reduced motion (motion-safe only)', () => {
    render(<HandheldView handheld={view(TAFEL)} onCancel={() => {}} />);
    const next = within(screen.getByRole('list', { name: CALIBRATION_DE.HANDHELD_GRID }))
      .getAllByRole('listitem').find((a) => a.dataset.next === 'true');
    expect(next.className).toContain('motion-safe:animate-pulse');
    expect(next.className).not.toMatch(/(^|\s)animate-pulse/);
  });
});

// „Kamera mit der Tafel vermessen“: the robot sends its plan (handheld.Capture.progress).
const PLAN = [
  { name: 'P1', kind: 'flat', label_de: 'Flach, neben dem Roboter auf der Seite ohne Turm', status: 'done',
    footprint: [[0.205, -0.1015], [0.205, -0.3985], [-0.005, -0.3985], [-0.005, -0.1015]], facing_deg: null },
  { name: 'P2', kind: 'stand', label_de: 'Stehend, Seite ohne Turm: Marker zur Kamera, steil', status: 'active',
    footprint: [[0.10, -0.10], [0.0, -0.40], [-0.10, -0.35], [0.0, -0.05]], facing_deg: 110.5 },
  { name: 'P3', kind: 'stand', label_de: 'Stehend, Seite ohne Turm: etwas nach hinten gedreht, steil', status: 'skipped',
    footprint: [[0.10, -0.15], [0.0, -0.45], [-0.10, -0.40], [0.0, -0.10]], facing_deg: 151.0 },
  { name: 'R1', kind: 'stand', label_de: 'Stehend, Seite ohne Turm: Marker zur Kamera, weit zurückgelehnt',
    status: 'open', footprint: [[0.15, -0.05], [0.05, -0.35], [0.0, -0.30], [0.10, 0.0]], facing_deg: 90.0 },
];
const TABLE = {
  photos: 1, photos_needed: 3, plan: PLAN, spot: 1,
  ghost: { spot: 'P2', kind: 'stand', sheet: [[400, 300], [700, 310], [690, 500], [410, 480]],
    foot: [[410, 480], [690, 500]], image: [1920, 1080] },
  match: 'off', view_rotation_deg: 180,
  hint: { code: 'place_stand', message_de: 'Platz 2 von 3 – Stehend, Seite ohne Turm: Marker zur Kamera, steil. Stelle …' },
  preview: { topic: '/edubotics/calibration_preview', width: 960, height: 540 },
};

describe('TablePlanView — „Kamera mit der Tafel vermessen“', () => {
  const show = (extra = {}, props = {}) => render(
    <HandheldView handheld={view({ ...TABLE, ...extra })} onCancel={() => {}} onSkipSpot={() => {}} {...props} />,
  );

  it('streams the robot\'s picture through web_video_server and asks for it again when it does not come', async () => {
    vi.useFakeTimers();
    show();
    await tick();
    expect(fake.requests[0].url).toMatch(PREVIEW_URL);
    expect(fake.requests[0].url).toMatch(/-0$/);
    fake.pushFrames(1);
    await tick();
    const img = screen.getByRole('img', { name: CALIBRATION_DE.HANDHELD_PICTURE });
    expect(img.getAttribute('src')).toMatch(/^blob:/);
    fake.end();
    await tick(RECONNECT_NOTICE_MS);
    expect(screen.getByText(CALIBRATION_DE.HANDHELD_PICTURE_MISSING)).toBeInTheDocument();
    expect(fake.requests.length).toBeGreaterThanOrEqual(2);
    expect(fake.requests[1].url).toMatch(/-1$/);
    fake.pushFrames(1);
    await tick();
    expect(screen.queryByText(CALIBRATION_DE.HANDHELD_PICTURE_MISSING)).toBeNull();
  });

  it('while the robot solves (no spot open) the picture keeps its last frame, its stream closes and nothing says it is lost', async () => {
    // service.py: the capture's end sets `run.solving`, the looks stop and the
    // state keeps `handheld.preview` until the result; the Pi's solve time is
    // unmeasured. A stream with no frames there is not a lost picture.
    vi.useFakeTimers();
    const solvingPlan = PLAN.map((p) => ({ ...p, status: p.status === 'skipped' ? 'skipped' : 'done' }));
    const { rerender } = render(
      <HandheldView handheld={view(TABLE)} onCancel={() => {}} onSkipSpot={() => {}} />,
    );
    await tick();
    fake.pushFrames(1);
    await tick();
    const shown = screen.getByRole('img', { name: CALIBRATION_DE.HANDHELD_PICTURE }).getAttribute('src');
    rerender(
      <HandheldView handheld={view({ ...TABLE, plan: solvingPlan, spot: null, ghost: null, photos: 3 })}
        onCancel={() => {}} onSkipSpot={() => {}} />,
    );
    await tick();
    expect(fake.requests[0].aborted).toBe(true);
    await tick(PREVIEW_STALL_MS + RECONNECT_NOTICE_MS + 60000);
    expect(screen.queryByText(CALIBRATION_DE.HANDHELD_PICTURE_MISSING)).toBeNull();
    expect(screen.getByRole('img', { name: CALIBRATION_DE.HANDHELD_PICTURE }).getAttribute('src')).toBe(shown);
    expect(fake.requests).toHaveLength(1);
    // „needs_more": the capture resumes and so does the picture, at once.
    rerender(<HandheldView handheld={view(TABLE)} onCancel={() => {}} onSkipSpot={() => {}} />);
    await tick();
    expect(fake.requests).toHaveLength(2);
  });

  it('draws the ghost where the robot says, in capture pixels, the foot of a standing spot thicker', () => {
    show();
    const ghost = screen.getByRole('img', { name: CALIBRATION_DE.TABLE_GHOST });
    expect(ghost.getAttribute('viewBox')).toBe('0 0 1920 1080');
    // eslint-disable-next-line testing-library/no-node-access
    const sheet = ghost.querySelector('polygon');
    expect(sheet.getAttribute('points')).toBe('400,300 700,310 690,500 410,480');
    // eslint-disable-next-line testing-library/no-node-access
    const foot = ghost.querySelector('line');
    expect([foot.getAttribute('x1'), foot.getAttribute('y1'), foot.getAttribute('x2'), foot.getAttribute('y2')])
      .toEqual(['410', '480', '690', '500']);
    expect(sheet.getAttribute('stroke-dasharray')).not.toBeNull();
    expect(sheet.getAttribute('class')).toContain('stroke-[var(--accent)]');
    expect(sheet.getAttribute('class')).toContain('motion-safe:animate-pulse');
    expect(sheet.getAttribute('class')).not.toMatch(/(^|\s)animate-pulse/);
  });

  it('the ghost turns emerald and solid while the board lies in place', () => {
    show({ match: 'in_place' });
    // eslint-disable-next-line testing-library/no-node-access
    const sheet = screen.getByRole('img', { name: CALIBRATION_DE.TABLE_GHOST }).querySelector('polygon');
    expect(sheet.getAttribute('stroke-dasharray')).toBeNull();
    expect(sheet.getAttribute('class')).toContain('stroke-emerald-600');
    expect(sheet.getAttribute('class')).not.toContain('stroke-[var(--accent)]');
    expect(sheet.getAttribute('class')).not.toContain('animate-pulse');
  });

  it('a flat spot has no foot; no ghost draws nothing', () => {
    show({ ghost: { ...TABLE.ghost, kind: 'flat', foot: null } });
    const ghost = screen.getByRole('img', { name: CALIBRATION_DE.TABLE_GHOST });
    // eslint-disable-next-line testing-library/no-node-access
    const lines = ghost.querySelectorAll('line');
    expect(lines).toHaveLength(0);
    cleanup();
    show({ ghost: null });
    expect(screen.queryByRole('img', { name: CALIBRATION_DE.TABLE_GHOST })).toBeNull();
  });

  it('„Bild drehen" turns the picture 180 ↔ 0 and the sketches follow', () => {
    show();
    const figure = screen.getByTestId('table-picture');
    expect(figure.dataset.rotation).toBe('180');
    const sketches = () => within(screen.getByRole('list', { name: CALIBRATION_DE.TABLE_PLAN }))
      .getAllByRole('img').map((s) => s.dataset.rotation);
    expect(sketches()).toEqual(['180', '180', '180', '180']);
    fireEvent.click(screen.getByRole('button', { name: CALIBRATION_DE.TABLE_ROTATE }));
    expect(screen.getByTestId('table-picture').dataset.rotation).toBe('0');
    expect(sketches()).toEqual(['0', '0', '0', '0']);
    fireEvent.click(screen.getByRole('button', { name: CALIBRATION_DE.TABLE_ROTATE }));
    expect(screen.getByTestId('table-picture').dataset.rotation).toBe('180');
    cleanup();
    show({ view_rotation_deg: 0 });
    expect(screen.getByTestId('table-picture').dataset.rotation).toBe('0');
  });

  it('the plan: every spot with its sketch, its words and its state; the current one is the step', () => {
    show();
    const items = within(screen.getByRole('list', { name: CALIBRATION_DE.TABLE_PLAN })).getAllByRole('listitem');
    expect(items).toHaveLength(4);
    expect(items[0]).toHaveTextContent(PLAN[0].label_de);
    expect(items[0]).toHaveTextContent(CALIBRATION_DE.TABLE_SPOT_DONE);
    // eslint-disable-next-line testing-library/no-node-access
    expect(items[0].querySelector('svg')).not.toBeNull();
    expect(items[1]).toHaveAttribute('aria-current', 'step');
    expect(items[1]).toHaveTextContent(CALIBRATION_DE.TABLE_SPOT_ACTIVE);
    expect(items[2]).toHaveTextContent(CALIBRATION_DE.TABLE_SPOT_SKIPPED);
    expect(items[3]).toHaveTextContent(CALIBRATION_DE.TABLE_SPOT_OPEN);
    expect(items.filter((i) => i.getAttribute('aria-current') === 'step')).toHaveLength(1);
    expect(within(items[1]).getByRole('img', { name: PLAN[1].label_de })).toBeInTheDocument();
  });

  it('a sketch is the table seen from the student: the camera\'s view turned by the picture\'s turn', () => {
    // camera view: sx = −y, sy = −x; turned by 180 (the student's view): sx = y, sy = x
    expect(pictogramPoint([0.2, -0.3], 0)).toEqual([0.3, -0.2]);
    expect(pictogramPoint([0.2, -0.3], 180)).toEqual([-0.3, 0.2]);
  });

  it('„Diesen Platz überspringen" skips the current spot; without a spot it is disabled', () => {
    const onSkipSpot = vi.fn();
    show({}, { onSkipSpot });
    fireEvent.click(screen.getByRole('button', { name: CALIBRATION_DE.TABLE_SKIP }));
    expect(onSkipSpot).toHaveBeenCalledTimes(1);
    cleanup();
    show({ spot: null, ghost: null }, { onSkipSpot });
    expect(screen.getByRole('button', { name: CALIBRATION_DE.TABLE_SKIP })).toBeDisabled();
    cleanup();
    show({}, { onSkipSpot, disabled: true });
    expect(screen.getByRole('button', { name: CALIBRATION_DE.TABLE_SKIP })).toBeDisabled();
  });

  it('the hint is the robot\'s line in a live region; the photos are counted', () => {
    show();
    const hint = screen.getByRole('status');
    expect(hint).toHaveAttribute('aria-live', 'polite');
    expect(hint.dataset.hint).toBe('place_stand');
    expect(hint).toHaveTextContent('Platz 2 von 3');
    expect(screen.getByText('Fotos: 1 von 3')).toBeInTheDocument();
  });

  it('the intro and the print of the Kamera-Tafel open in a new tab', () => {
    show();
    expect(screen.getByText(CALIBRATION_DE.TABLE_INTRO)).toBeInTheDocument();
    const link = screen.getByRole('link', { name: CALIBRATION_DE.TABLE_PDF });
    expect(link).toHaveAttribute('href', '/kamera_tafel.pdf');
    expect(link).toHaveAttribute('target', '_blank');
    expect(link.getAttribute('rel')).toContain('noopener');
    expect(screen.getByText(CALIBRATION_DE.TABLE_PDF_HINT)).toBeInTheDocument();
  });

  it('„Abbrechen" cancels', () => {
    const onCancel = vi.fn();
    show({}, { onCancel });
    fireEvent.click(screen.getByRole('button', { name: CALIBRATION_DE.HANDHELD_CANCEL }));
    expect(onCancel).toHaveBeenCalledTimes(1);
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
