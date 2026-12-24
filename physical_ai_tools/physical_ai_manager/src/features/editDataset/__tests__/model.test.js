// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// Daten 2.0 pure models (spec §J.B step 1): the episode-number parser, the
// player's frame math, the chart data, the German formatting, the hint
// sentences, the sync badge and the merge checks.

import React from 'react';
import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import MergePanel from '../../../components/Daten/MergePanel';
import COPY from '../datenCopy';
import * as CONTRACT from '../datenContract';
import { everyFifth, parseEpisodeNumbers, toRangeText } from '../model/episodeNumbers';
import {
  ariaValueText, clampFrame, frameAt, frameFraction, frameLabel, idxFromCurrentTime, idxFromMediaTime,
  lastFrame, scrubTarget, seekTime, shiftTarget, stepTarget, timeLabel,
} from '../model/playerClock';
import {
  MAX_CHART_POINTS, columnDegrees, downsampleMinMax, jointChart, spansZero, toDegrees, yDomain,
} from '../model/chartData';
import {
  episodeNumbers, fill, fillParts, fmtBytes, fmtBytesProgress, fmtDate, fmtDay, fmtFps, fmtGB, fmtKnown, fmtNum, fmtTime, joinAnd,
  knownNumber, plural,
} from '../model/format';
import { cardModel, keepBothTip } from '../model/cardModel';
import { hintBand, hintText, hintTick } from '../model/hintText';
import { syncBadge } from '../model/syncBadge';
import { CHECK_IDS, mergeChecks } from '../model/mergeChecks';
import {
  cameraLabel, codecName, driverCamera, jointLabel, nameFromRepo, orderCameras, robotName, taskNameOf,
} from '../model/labels';

// V1-5: „Beide behalten" keeps every NEW episode of both sides (G-2); what was
// deleted or replaced on either side since the last sync stays gone. No copy
// may promise more — not „alle Episoden", not „verliert nichts".
describe('„Beide behalten" says what it does (V1-5, G-2)', () => {
  const all = [];
  const walk = (v) => {
    if (typeof v === 'string') all.push(v);
    else if (v && typeof v === 'object') Object.values(v).forEach(walk);
  };
  walk(COPY);

  it('the tip carries the core sentence', () => {
    expect(COPY.keepBoth.tip.startsWith('„Beide behalten“ behält alle neuen Episoden von hier und von Hugging Face. '
      + 'Was seit dem letzten Abgleich auf einer Seite gelöscht oder ersetzt wurde, bleibt weg.')).toBe(true);
  });

  it('no Daten sentence promises that nothing is lost', () => {
    const promises = all.filter((t) => /verliert nichts|Behält alle Episoden|bleibt gelöscht\./.test(t));
    expect(promises).toEqual([]);
  });

  // T2-1: without a recorded sync there is no base, the merge is the union and
  // a deleted episode comes back; the tip says exactly that, and only there
  // „alle Episoden" is true.
  it('a dataset with no recorded sync: the union, and its tip says deleted episodes come back', () => {
    expect(COPY.keepBoth.tipNoBase).toContain('behält alle Episoden von hier und von Hugging Face');
    expect(COPY.keepBoth.tipNoBase).toContain('kommen auch Episoden zurück, die auf einer Seite gelöscht wurden');
    expect(COPY.keepBoth.tipNoBase).not.toContain('bleibt weg');
    const card = (record) => ({ local: { record } });
    expect(keepBothTip(card(null))).toBe(COPY.keepBoth.tipNoBase);
    expect(keepBothTip(card({ hub_sha: null }))).toBe(COPY.keepBoth.tipNoBase);
    expect(keepBothTip({ local: null })).toBe(COPY.keepBoth.tipNoBase);
    expect(keepBothTip(card({ hub_sha: 'abc' }))).toBe(COPY.keepBoth.tip);
    expect(all.filter((t) => t.includes('alle Episoden von hier')).length).toBe(1);
  });
});

// T2-5: unknown is never 0 — `Number(null)` is 0.
describe('unknown numbers (T2-5)', () => {
  it('knownNumber: a finite number, else null', () => {
    expect([0, 12, 2.5, '30', ' 4 '].map(knownNumber)).toEqual([0, 12, 2.5, 30, 4]);
    expect([null, undefined, '', '  ', 'x', true, false, NaN, Infinity, {}, []].map(knownNumber)).toEqual(Array(11).fill(null));
  });

  it('fmtKnown: „–" for unknown, the format for a known value (0 included)', () => {
    expect(fmtKnown(null, fmtBytes)).toBe('–');
    expect(fmtKnown(undefined, (s) => fmtTime(s, false))).toBe('–');
    expect(fmtKnown(0, (s) => fmtTime(s, false))).toBe('0:00');
    expect(fmtKnown(620e6, fmtBytes)).toBe('620 MB');
    expect(fmtKnown(24)).toBe('24');
  });

  const ctx = { own: 'lena', ownerNames: {}, busyKinds: [], job: null, uploadPct: null, stateSeen: true, lib: {}, inSync: true };
  it('a card with null numbers shows „–", never „0"/„0:00"', () => {
    const m = cardModel({
      id: 'lena/omx_f_b', ns: 'lena', name: 'omx_f_b', local: null,
      hub: { id: 'lena/omx_f_b', head: 'h', total_episodes: null, duration_s: null, size_bytes: null, fps: null },
      sync: { state: 'unknown', reason: 'unreachable', head: 'h' },
    }, ctx);
    expect(m.stats).toEqual({ episodes: '–', duration: '–', size: '–', fps: '–' });
    expect(m.badge.state).toBe('unknown');
  });

  it('a known 0 stays 0; a copy being fetched shows the fetch dialog\'s numbers (T2-4)', () => {
    const m = cardModel({
      id: 'lena/omx_f_n', ns: 'lena', name: 'omx_f_n', local: null, hub: null,
      sync: { state: 'unknown', reason: 'not_asked', head: null },
      fetchNumbers: { total_episodes: 0, duration_s: 480, size_bytes: 620e6, fps: 30 },
    }, ctx);
    expect(m.stats).toEqual({ episodes: '0', duration: '8:00', size: '620 MB', fps: '30' });
  });
});

// F1 (2026-12-11): a dataset a hard end left with its crash marker. Since every
// episode is checkpointed it is usually intact; „Reparieren" makes the robot
// judge it and, where needed, rebuild its last consistent state.
describe('„Reparieren" on the crashed card (F1)', () => {
  const ID = 'lena/omx_f_k';
  const crashed = (hub) => ({
    id: ID, ns: 'lena', name: 'omx_f_k',
    local: { id: ID, state: 'in_session', meta_digest: 'd', total_episodes: 5 },
    hub: hub ? { id: ID, head: 'h', total_episodes: 4 } : null,
    sync: hub ? { state: 'current', head: 'h' } : { state: 'local', head: null },
  });
  const ctx = (patch = {}) => ({
    own: 'lena', ownerNames: {}, busyKinds: [], job: null, uploadPct: null, stateSeen: true,
    lib: { stamps: { [ID]: 1 }, entrySeq: { [ID]: 2 } }, inSync: true, ...patch,
  });

  it('is the first action, with or without a hub copy, and needs no Hugging Face token', () => {
    const plain = cardModel(crashed(false), ctx({ inSync: false }));
    expect(plain.kind).toBe('crashed');
    expect(plain.actions.map((a) => a.id)).toEqual(['repair', 'delete_whole']);
    expect(plain.actions[0]).toMatchObject({ label: COPY.card.repair, variant: 'primary', title: COPY.card.repairTitle });
    expect(plain.actions[0].disabled).toBeFalsy();
    expect(cardModel(crashed(true), ctx()).actions.map((a) => a.id)).toEqual(['repair', 'load_online', 'delete_whole']);
  });

  it('is there for a dataset that was found damaged, beside everything else (2026-12-23)', () => {
    const found = (local) => ({ ...crashed(true), local: { ...crashed(true).local, state: 'ok', ...local } });
    const m = cardModel(found({ damaged: true }), ctx());
    expect(m.kind).toBe('ok');
    expect(m.actions.map((a) => a.id)).toEqual(['repair', 'view']);
    expect(m.hint).toMatchObject({ kind: 'bad', text: COPY.card.damaged });
    expect(COPY.card.damaged).toContain('„Reparieren“');
    expect(m.menu.map((i) => i.id)).toContain('delete');
    expect(cardModel(found({ damaged: false }), ctx()).actions.map((a) => a.id)).toEqual(['view']);
  });

  it('and for one Daten cannot open: not only the deletion', () => {
    const cannot = (state) => cardModel({ ...crashed(false), local: { ...crashed(false).local, state } }, ctx());
    expect(cannot('incomplete').actions.map((a) => a.id)).toEqual(['repair', 'delete_whole']);
    expect(cannot('incomplete').hint.text).toContain('„Reparieren“');
    ['old_format', 'unsupported'].forEach((state) => expect(cannot(state).actions.map((a) => a.id)).toEqual(['delete_whole']));
  });

  it('but not for one without any episode: there is nothing to repair', () => {
    const m = cardModel({ ...crashed(false), local: { ...crashed(false).local, state: 'empty', total_episodes: 0 } }, ctx());
    expect(m.actions.map((a) => a.id)).toEqual(['delete_whole']);
    expect(m.hint).toMatchObject({ kind: 'state', text: 'Noch keine Episode.' });
    expect(m.stats.episodes).toBe('0');
    expect(JSON.stringify(m)).not.toMatch(/Unvollständig|Reparieren/);
  });

  it('the crashed line names it', () => {
    expect(COPY.card.repair).toBe('Reparieren');
    expect(COPY.card.crashed).toContain('„Reparieren“');
  });

  it('a running repair shows its progress instead of the crashed line and its actions', () => {
    const m = cardModel(crashed(true), ctx({
      busyKinds: ['edit'], job: { job_id: 'j', op: 'repair', state: 'running', stage: 'copy', done: 1, total: 4 },
    }));
    expect(m.kind).toBe('busy');
    expect(m.actions).toEqual([]);
    expect(m.progress).toMatchObject({ label: COPY.card.repairing, pct: 25, cancel: null });
    expect(m.hint.text).not.toBe(COPY.card.crashed);
  });

  it('the robot\'s own check at boot (an edit lease, no job of this page) shows „Wird bearbeitet"', () => {
    const m = cardModel(crashed(false), ctx({ busyKinds: ['edit'] }));
    expect(m.kind).toBe('busy');
    expect(m.progress.label).toBe(COPY.card.editing);
  });

  it('the contract carries the action and its job', () => {
    expect(CONTRACT.ACTIONS).toContain('repair');
    expect(CONTRACT.JOB_OPS).toContain('repair');
  });
});

describe('a dataset the robot cannot read just now (C5-05)', () => {
  const id = 'lena/omx_f_a';
  const local = { id, ns: 'lena', name: 'omx_f_a', state: 'unreadable' }; // all the robot sends of it
  const ctx = (patch = {}) => ({
    own: 'lena', ownerNames: {}, busyKinds: [], job: null, uploadPct: null, stateSeen: true, lib: {}, inSync: true, ...patch,
  });
  const card = (patch = {}) => ({
    id, ns: 'lena', name: 'omx_f_a', local, hub: null, sync: { state: 'unknown', reason: 'not_asked', head: null }, ...patch,
  });

  it('says so, and offers nothing: no delete, no upload, no menu', () => {
    [card(), card({ hub: { id, head: 'h', private: false }, sync: { state: 'online', reason: null, head: 'h' } })].forEach((c) => {
      const m = cardModel(c, ctx());
      expect(m.kind).toBe('unreadable');
      expect(m.hint.text).toBe('Gerade nicht lesbar. Die Seite versucht es gleich noch einmal.');
      expect(m.hint.kind).not.toBe('bad');
      expect([m.actions, m.actions2, m.menu, m.badge, m.progress, m.note]).toEqual([[], [], null, null, null, null]);
      expect(m.stats).toEqual({ episodes: '–', duration: '–', size: '–', fps: '–' });
      expect(JSON.stringify(m)).not.toMatch(/Unvollständig|löschen|Hochladen/);
    });
  });

  it('after two minutes it offers what needs no look into it: the online version and the deletion', () => {
    const hub = { id, head: 'h', private: false };
    const m = cardModel(card({ hub }), ctx({ neverAnswers: true }));
    expect(m.kind).toBe('unreadable');
    expect(m.hint).toMatchObject({ kind: 'bad', text: COPY.card.unreadableStill });
    expect(m.actions.map((a) => [a.id, !!a.disabled])).toEqual([['load_online', false], ['delete_whole', false]]);
    expect(cardModel(card({ hub }), ctx({ neverAnswers: true, inSync: false })).actions[0].disabled).toBe(true);
    expect(cardModel(card(), ctx({ neverAnswers: true })).actions.map((a) => a.id)).toEqual(['delete_whole']);
    expect(cardModel(card({ hub }), ctx({ neverAnswers: true, busyKinds: ['download'] })).actions).toEqual([]);
  });

  it('is no longer part of a merge while it cannot be read', () => {
    const m = cardModel(card(), ctx({ mergeMode: true, mergeSelected: true }));
    expect(m.mergePick).toEqual({ selected: false, disabled: true, title: COPY.card.unreadable });
  });
});

describe('the shared contract (§J.2)', () => {
  it('carries the codes and states the page switches on', () => {
    expect(CONTRACT.HTTP_PORT).toBe(8095);
    expect(CONTRACT.API_PREFIX).toBe('/daten-api/v1');
    expect(CONTRACT.SYNC_STATES).toEqual(['local', 'online', 'current', 'changed', 'newer', 'conflict', 'unknown']);
    expect(CONTRACT.JOB_FAIL_CODES).toContain('stale');
    expect(Object.isFrozen(CONTRACT.ACTIONS)).toBe(true);
  });
});

describe('parseEpisodeNumbers (D9, §G6)', () => {
  it('reads numbers and ranges, 1-based in, 0-based out, sorted and unique', () => {
    expect(parseEpisodeNumbers('3, 5, 10-15', 20)).toEqual({ indices: [2, 4, 9, 10, 11, 12, 13, 14], errors: [] });
    expect(parseEpisodeNumbers('5 5 3;3', 20).indices).toEqual([2, 4]);
    expect(parseEpisodeNumbers('', 20)).toEqual({ indices: [], errors: [] });
  });

  it('takes an en or em dash and spaces around the dash', () => {
    expect(parseEpisodeNumbers('2–4', 10).indices).toEqual([1, 2, 3]);
    expect(parseEpisodeNumbers('2 — 4', 10).indices).toEqual([1, 2, 3]);
    expect(parseEpisodeNumbers('2 - 4, 6', 10).indices).toEqual([1, 2, 3, 5]);
  });

  it('swaps a reversed range', () => {
    expect(parseEpisodeNumbers('6-4', 10).indices).toEqual([3, 4, 5]);
  });

  it('one German error per bad token, the good ones still counted', () => {
    const r = parseEpisodeNumbers('x, 3, 0, 12-14', 12);
    expect(r.indices).toEqual([2]);
    expect(r.errors).toEqual([
      '„x“ ist keine Episodennummer.',
      '0: Es gibt nur Episode 1 bis 12.',
      '12-14: Es gibt nur Episode 1 bis 12.',
    ]);
  });

  it('„0-1000000" with max 12 is ONE error, never expanded (< 5 ms)', () => {
    const t0 = performance.now();
    const r = parseEpisodeNumbers('0-1000000', 12);
    const ms = performance.now() - t0;
    expect(r.errors).toEqual(['0-1000000: Es gibt nur Episode 1 bis 12.']);
    expect(r.indices).toEqual([]);
    expect(ms).toBeLessThan(5);
  });

  it('a number past nine digits is not a number', () => {
    expect(parseEpisodeNumbers('1234567890', 12).errors).toEqual(['„1234567890“ ist keine Episodennummer.']);
  });

  it('toRangeText collapses runs, 1-based', () => {
    expect(toRangeText([2, 4, 9, 10, 11, 12, 13, 14])).toBe('3, 5, 10-15');
    expect(toRangeText([1, 3, 4])).toBe('2, 4-5');
    expect(toRangeText([])).toBe('');
    expect(toRangeText([3, 3, 1])).toBe('2, 4');
  });

  it('„Jede 5. Episode" picks 5, 10, 15 …', () => {
    expect(everyFifth(12)).toEqual([4, 9]);
    expect(everyFifth(4)).toEqual([]);
  });
});

describe('playerClock (§F2)', () => {
  it('seeks to the middle of the frame', () => {
    expect(seekTime(0, 30)).toBeCloseTo(0.5 / 30, 12);
    expect(seekTime(10, 30)).toBeCloseTo(10.5 / 30, 12);
  });

  it('reads the frame from mediaTime by rounding, clamped into the episode', () => {
    expect(idxFromMediaTime(10 / 30, 30, 600)).toBe(10);
    expect(idxFromMediaTime(10.4 / 30, 30, 600)).toBe(10);
    expect(idxFromMediaTime(10.6 / 30, 30, 600)).toBe(11);
    expect(idxFromMediaTime(-1, 30, 600)).toBe(0);
    expect(idxFromMediaTime(100, 30, 600)).toBe(599);
  });

  it('the rAF fallback floors currentTime with a small epsilon', () => {
    expect(idxFromCurrentTime(10 / 30, 30, 600)).toBe(10);
    expect(idxFromCurrentTime(10.99 / 30, 30, 600)).toBe(10);
    expect(idxFromCurrentTime(1000, 30, 600)).toBe(599);
  });

  it('the end is L-1; steps go by index and clamp', () => {
    expect(lastFrame(600)).toBe(599);
    expect(lastFrame(0)).toBe(0);
    expect(stepTarget(599, 1, 600)).toBe(599);
    expect(stepTarget(0, -1, 600)).toBe(0);
    expect(stepTarget(10, 1, 600)).toBe(11);
    expect(shiftTarget(10, 5, 30, 600)).toBe(160);
    expect(shiftTarget(10, -5, 30, 600)).toBe(0);
    expect(clampFrame(1e9, 600)).toBe(599);
  });

  it('the scrubber maps fractions to frames and back', () => {
    expect(scrubTarget(0, 600)).toBe(0);
    expect(scrubTarget(1, 600)).toBe(599);
    expect(scrubTarget(0.5, 601)).toBe(300);
    expect(frameFraction(599, 600)).toBe(1);
    expect(frameFraction(0, 1)).toBe(0);
  });

  it('labels: time, „Bild i / n", aria-valuetext; hint seconds → frame', () => {
    expect(timeLabel(102, 30, 600)).toEqual(['0:03,4', '0:20,0']);
    expect(frameLabel(0, 600)).toBe('Bild 1 / 600');
    expect(ariaValueText(102, 30, 600)).toBe('0:03,4 von 0:20,0');
    expect(frameAt(7.3, 30, 600)).toBe(219);
  });
});

describe('chartData (§F5)', () => {
  it('converts radians to degrees, the gripper too', () => {
    expect(toDegrees(Math.PI)).toBeCloseTo(180, 9);
    expect(columnDegrees([[0, Math.PI / 2], [1, -Math.PI]], 1)).toEqual([90, -180]);
  });

  it('keeps a short series whole and caps a long one at 600 points, keeping min and max per bucket', () => {
    expect(downsampleMinMax([1, 2, 3]).map((p) => p.v)).toEqual([1, 2, 3]);
    const n = 6000;
    const values = Array.from({ length: n }, (_, i) => Math.sin(i / 50));
    values[3333] = 99; // a spike
    values[4444] = -99;
    const pts = downsampleMinMax(values);
    expect(pts.length).toBeLessThanOrEqual(MAX_CHART_POINTS);
    expect(pts.some((p) => p.i === 3333 && p.v === 99)).toBe(true);
    expect(pts.some((p) => p.i === 4444 && p.v === -99)).toBe(true);
    // frame order
    for (let i = 1; i < pts.length; i += 1) expect(pts[i].i).toBeGreaterThan(pts[i - 1].i);
  });

  it('pads the y range to at least 10°, and knows when it spans zero', () => {
    const [lo, hi] = yDomain([1, 2], [3]);
    expect(hi - lo).toBeGreaterThanOrEqual(10);
    expect((hi + lo) / 2).toBeCloseTo(2, 9);
    expect(spansZero(yDomain([-20, 20]))).toBe(true);
    expect(spansZero(yDomain([5, 30]))).toBe(false);
  });

  it('jointChart builds the follower and leader series of one joint', () => {
    const data = { state: [[0], [0.1], [0.2]], action: [[0], [0.2], [0.4]] };
    const c = jointChart(data, 0);
    expect(c.follower.map((p) => p.i)).toEqual([0, 1, 2]);
    expect(c.leader[2].v).toBeCloseTo(toDegrees(0.4), 9);
  });
});

describe('format (§J.6 numbers)', () => {
  it('a decimal comma and m:ss,d', () => {
    expect(fmtNum(3.14159, 1)).toBe('3,1');
    expect(fmtTime(3.4)).toBe('0:03,4');
    expect(fmtTime(65.99)).toBe('1:05,9');
    expect(fmtTime(240, false)).toBe('4:00');
    expect(fmtTime(-3)).toBe('0:00,0');
    expect(fmtTime(19.99999999)).toBe('0:19,9');
  });

  it('sizes in MB and GB', () => {
    expect(fmtBytes(312e6)).toBe('312 MB');
    expect(fmtBytes(1.08e9)).toBe('1,1 GB');
    expect(fmtBytes(1)).toBe('1 MB');
    expect(fmtBytes(0)).toBe('0 MB');
    expect(fmtGB(23.4e9)).toBe('23,4 GB');
  });

  it('a progress pair: one unit, done and percent rounded down, never past the total (V2-14)', () => {
    expect(fmtBytesProgress(5e3, 4e6)).toEqual({ done: '0,0 MB', total: '4,0 MB', pct: 0 });
    expect(fmtBytesProgress(3.66e6, 4e6)).toEqual({ done: '3,6 MB', total: '4,0 MB', pct: 90 });
    // the percentage is the SHOWN numbers' (0,09 MB of 4,5 MB is „0,0 MB … 0 %", never „2 %")
    expect(fmtBytesProgress(0.09e6, 4.5e6)).toEqual({ done: '0,0 MB', total: '4,5 MB', pct: 0 });
    // not complete: never 100 %, and done never reads as the total
    expect(fmtBytesProgress(4.46e6, 4.464e6)).toEqual({ done: '4,4 MB', total: '4,5 MB', pct: 97 });
    // complete: both the same
    expect(fmtBytesProgress(120e6, 540e6)).toEqual({ done: '120 MB', total: '540 MB', pct: 22 });
    expect(fmtBytesProgress(0.5e9, 1.08e9)).toEqual({ done: '0,5 GB', total: '1,1 GB', pct: 45 });
    expect(fmtBytesProgress(4.464e6, 4.464e6)).toEqual({ done: '4,5 MB', total: '4,5 MB', pct: 100 });
    expect(fmtBytesProgress(12e9, 12e9)).toEqual({ done: '12 GB', total: '12 GB', pct: 100 });
    expect(fmtBytesProgress(9e9, 4e6)).toEqual({ done: '4,0 MB', total: '4,0 MB', pct: 100 });
    expect(fmtBytesProgress(1, 0)).toEqual({ done: '–', total: '–', pct: 0 });
  });

  it('dates „3. Okt., 14:12" and „30. Sep." in local time', () => {
    expect(fmtDate(new Date(2026, 9, 3, 14, 12).toISOString())).toBe('3. Okt., 14:12');
    expect(fmtDay(new Date(2026, 8, 30, 8, 0))).toBe('30. Sep.');
    expect(fmtDate(null)).toBe('–');
    expect(fmtDate('nonsense')).toBe('–');
  });

  it('fill fills a whole-literal template; unknown placeholders stay', () => {
    expect(fill(COPY.merge.check.videoOk, { codec: 'H.264', w: 640, h: 480 })).toBe('Gleiches Videoformat: H.264 · 640 × 480');
    expect(fill('{a} und {b}', { a: 1 })).toBe('1 und {b}');
    expect(fillParts('a {x} b', { x: { el: 1 } })).toEqual(['a ', { el: 1 }, ' b']);
  });

  it('plural picks one or many', () => {
    expect(plural(1, COPY.count.episodeOne, COPY.count.episodeMany)).toBe('1 Episode');
    expect(plural(3, COPY.count.episodeOne, COPY.count.episodeMany)).toBe('3 Episoden');
    expect(plural(0, COPY.count.episodeOne, COPY.count.episodeMany)).toBe('0 Episoden');
  });

  it('episodeNumbers: a hard end of an older release costs a row of them', () => {
    [[[], ''], [undefined, ''], [[4], '4'], [[1, 5], '1 und 5'], [[1, 2], '1 und 2'], [[4, 5, 6, 9], '4 bis 6 und 9'],
      [[1, 3, 5, 6, 7, 8], '1, 3 und 5 bis 8'], [[2, 3, 3, 4], '2 bis 4']].forEach(([list, text]) => expect(episodeNumbers(list, COPY.count)).toBe(text));
  });

  it('joinAnd and fmtFps', () => {
    expect(joinAnd(['15', '30'], COPY.count.listAnd)).toBe('15 und 30');
    expect(joinAnd(['15', '25', '30'], COPY.count.listAnd)).toBe('15, 25 und 30');
    expect(fmtFps(30)).toBe('30');
    expect(fmtFps(29.97)).toBe('29,97');
  });
});

describe('hintText (§F6, every type)', () => {
  const ctx = { jointNames: ['joint1', 'joint2', 'joint3', 'joint4', 'joint5', 'gripper_joint_1'], durationS: 20 };
  it('still — the N4 sentence with the joint range', () => {
    const h = hintText({ type: 'still', value_deg: 6.4 }, ctx);
    expect(h.title).toBe('Arm bewegt sich kaum');
    expect(h.text).toBe('Kein Gelenk bewegt sich mehr als 6°. Vielleicht wurde die Aufgabe nicht ausgeführt.');
  });
  it('idle_end and idle_start', () => {
    expect(hintText({ type: 'idle_end', from_s: 16.2, to_s: 20 }, ctx)).toMatchObject({
      title: 'Lange Pause am Ende',
      text: '3,8 s ohne Bewegung (ab 0:16,2). Das Modell lernt daraus, still zu stehen. Lösche die Episode oder nimm sie neu auf.',
      t: 16.2,
    });
    expect(hintText({ type: 'idle_start', from_s: 0, to_s: 3.5 }, ctx)).toMatchObject({
      title: 'Lange Pause am Anfang', text: '3,5 s ohne Bewegung bis 0:03,5.', t: 0,
    });
  });
  it('no_grasp and lag (the joint named by the table)', () => {
    expect(hintText({ type: 'no_grasp', value_deg: 3 }, ctx).text).toBe('In dieser Episode greift der Arm nichts. War das Absicht?');
    expect(hintText({ type: 'lag', at_s: 7.3, joint: 1, value_deg: 26.4 }, ctx)).toMatchObject({
      title: 'Der Follower-Arm kommt nicht hinterher',
      text: 'Gelenk 2 liegt bis zu 26° hinter dem Leader-Arm (bei 0:07,3). Bewege den Leader-Arm ruhiger.',
      t: 7.3,
    });
  });
  it('short and long', () => {
    expect(hintText({ type: 'short', ratio: 0.31, median_s: 20 }, { ...ctx, durationS: 6.2 }).text)
      .toBe('Nur 6,2 s statt meist 20,0 s. Vielleicht wurde zu früh gespeichert.');
    expect(hintText({ type: 'long', ratio: 1.7, median_s: 20 }, { ...ctx, durationS: 34 }))
      .toMatchObject({ title: 'Viel länger als die anderen', text: '34,0 s statt meist 20,0 s. Prüfe, ob am Ende noch etwas passiert.' });
  });
  it('bands for idle hints, ticks for lag', () => {
    expect(hintBand({ type: 'idle_end', from_s: 16, to_s: 20 }, 20)).toEqual({ from: 16, to: 20 });
    expect(hintBand({ type: 'lag', at_s: 3 }, 20)).toBeNull();
    expect(hintTick({ type: 'lag', at_s: 3 })).toBe(3);
    expect(hintTick({ type: 'still' })).toBeNull();
  });
});

describe('syncBadge (all seven states, every unknown reason)', () => {
  // A state's badge is a light in its tone (SyncBadge.jsx), so the model
  // names no icon for it: an icon nothing draws would keep a registry entry
  // alive (components/icons/__tests__/registryUsage.test.js).
  it.each([
    ['local', 'Nur hier', 'neutral'],
    ['online', 'Nur online', 'sky'],
    ['current', 'Aktuell', 'ok'],
    ['changed', 'Hier geändert – nicht hochgeladen', 'warn'],
    ['newer', 'Online neuer', 'sky'],
    ['conflict', 'Hier und online verschieden', 'danger'],
    ['unknown', 'Online-Stand unbekannt', 'muted'],
  ])('%s', (state, label, tone) => {
    const b = syncBadge({ state, reason: 'not_asked' });
    expect(b).toMatchObject({ key: state, label, tone, spin: false });
    expect(b.icon).toBeUndefined();
  });

  it('unknown: the link only for not_asked and unreachable; each its own tip', () => {
    const notAsked = syncBadge({ state: 'unknown', reason: 'not_asked' });
    const unreachable = syncBadge({ state: 'unknown', reason: 'unreachable' });
    const notVisible = syncBadge({ state: 'unknown', reason: 'not_visible', ownerName: 'Max Weber' });
    expect(notAsked.link).toBe(true);
    expect(unreachable.link).toBe(true);
    expect(notVisible.link).toBe(false);
    expect(notAsked.tip).toBe(COPY.sync.unknownTip.not_asked);
    expect(unreachable.tip).toBe(COPY.sync.unknownTip.unreachable);
    expect(notVisible.tip).toBe('Ob dieser Datensatz auf Hugging Face liegt, kann nur Max Weber sehen.');
    expect(syncBadge({ state: 'current' }).link).toBe(false);
  });

  it('an overlay wins over the state', () => {
    const record = syncBadge({ state: 'current', overlay: 'record' });
    expect(record).toMatchObject({ label: 'Wird gerade aufgenommen', tone: 'rec', spin: false });
    expect(record.icon).toBeUndefined();
    // Only a spinning overlay names an icon: the loader the badge draws.
    expect(syncBadge({ state: 'current', overlay: 'upload' })).toMatchObject({ label: 'Wird hochgeladen', icon: 'loading', spin: true });
    expect(syncBadge({ state: 'current', overlay: 'keep_both' }).label).toBe('Wird zusammengeführt');
    expect(syncBadge({ state: 'current', overlay: 'refreshing' }).label).toBe('Wird aktualisiert …');
  });

  it('an unknown state reads as unknown', () => {
    expect(syncBadge({ state: 'whatever' }).key).toBe('unknown');
  });
});

describe('mergeChecks (§D5, each check failing alone)', () => {
  const entry = (patch = {}) => ({
    id: 'lena/omx_f_a',
    codebase_version: 'v3.0',
    robot_type: 'omx_f',
    fps: 30,
    cameras: [
      { index: 0, key: 'observation.images.gripper', name: 'gripper', codec: 'h264', pix_fmt: 'yuv420p', width: 640, height: 480, fps: 30 },
      { index: 1, key: 'observation.images.scene', name: 'scene', codec: 'h264', pix_fmt: 'yuv420p', width: 640, height: 480, fps: 30 },
    ],
    joints: {
      state: ['joint1', 'joint2', 'joint3', 'joint4', 'joint5', 'gripper_joint_1'],
      action: ['joint1', 'joint2', 'joint3', 'joint4', 'joint5', 'gripper_joint_1'],
    },
    stat_names: { action: ['count', 'max', 'mean', 'min', 'q01'], 'observation.state': ['count', 'max', 'mean', 'min', 'q01'] },
    ...patch,
  });

  it('two compatible datasets: every row green, the mockup texts', () => {
    const r = mergeChecks([entry(), entry({ id: 'max/omx_f_a' })]);
    expect(r.ok).toBe(true);
    expect(r.checks.map((c) => c.text)).toEqual([
      'Gleicher Roboter: OpenMANIPULATOR-X',
      'Gleiche Bildrate: 30 Bilder/s',
      'Gleiche Kameras: Greifer-Kamera, Szenen-Kamera',
      'Gleiche Gelenke (5 Gelenke + Greifer)',
      'Gleiches Videoformat: H.264 · 640 × 480',
      'Gleiche Statistiken',
    ]);
  });

  it('fewer than two: one row', () => {
    expect(mergeChecks([entry()])).toEqual({ ok: false, checks: [{ id: 'min', ok: false, text: 'Mindestens zwei Datensätze auswählen' }] });
  });

  it.each([
    ['version', { codebase_version: 'v2.1' }, 'Unterschiedliches Datensatz-Format – lässt sich nicht zusammenführen'],
    ['robot', { robot_type: 'v1_studio' }, 'Unterschiedliche Roboter – lässt sich nicht zusammenführen'],
    ['fps', { fps: 15 }, 'Unterschiedliche Bildrate (15 und 30 Bilder/s) – lässt sich nicht zusammenführen'],
    ['cameras', {
      cameras: [{ index: 0, key: 'observation.images.scene', name: 'scene', codec: 'h264', pix_fmt: 'yuv420p', width: 640, height: 480, fps: 30 }],
    }, 'Unterschiedliche Kameras – lässt sich nicht zusammenführen'],
    ['joints', { joints: { state: ['a', 'b'], action: ['a', 'b'] } }, 'Unterschiedliche Gelenke – lässt sich nicht zusammenführen'],
    ['video', {
      cameras: [
        { index: 0, key: 'observation.images.gripper', name: 'gripper', codec: 'av1', pix_fmt: 'yuv420p', width: 640, height: 480, fps: 30 },
        { index: 1, key: 'observation.images.scene', name: 'scene', codec: 'h264', pix_fmt: 'yuv420p', width: 640, height: 480, fps: 30 },
      ],
    }, 'Unterschiedliches Videoformat – lässt sich nicht zusammenführen'],
    ['stats', { stat_names: { action: ['count', 'max', 'mean', 'min'], 'observation.state': ['count', 'max', 'mean', 'min'] } },
      'Unterschiedliche Statistiken – lässt sich nicht zusammenführen'],
  ])('%s fails alone', (id, patch, text) => {
    const r = mergeChecks([entry(), entry({ id: 'x/y', ...patch })]);
    expect(r.ok).toBe(false);
    const failing = r.checks.filter((c) => !c.ok);
    expect(failing.map((c) => c.id)).toEqual([id]);
    expect(failing[0].text).toBe(text);
  });

  // D58: the eighth check, shown only when it fails or a dataset is a tower
  // dataset (the version row's pattern), so a legacy rig's panel is today's.
  describe('scene_camera (D58)', () => {
    const ids = (r) => r.checks.map((c) => c.id);
    const go = (entries) => {
      render(React.createElement(MergePanel, {
        entries, own: 'lena', robotType: 'omx_f', onGo: () => {}, onCancel: () => {},
      }));
      return screen.getByRole('button', { name: /zusammenführen/ });
    };
    afterEach(cleanup);

    it('the contract carries it as the eighth id', () => {
      expect(CONTRACT.MERGE_CHECKS).toEqual(['version', 'robot', 'fps', 'cameras', 'joints', 'video', 'stats', 'scene_camera', 'record_rule']);
    });

    it.each([
      ['two stampless entries', { scene_camera_profile: 'legacy' }, { scene_camera_profile: 'legacy' }],
      ['two entries of an older robot image (no field)', {}, {}],
      ['a stampless entry and one without the field', { scene_camera_profile: 'legacy' }, {}],
    ])('no row for %s', (_name, a, b) => {
      const r = mergeChecks([entry(a), entry({ id: 'max/omx_f_a', ...b })]);
      expect(r.ok).toBe(true);
      expect(ids(r)).not.toContain('scene_camera');
      expect(r.checks).toHaveLength(6);
    });

    it('two tower entries: a passing row', () => {
      const r = mergeChecks([entry({ scene_camera_profile: 'tower_v1' }), entry({ id: 'max/omx_f_a', scene_camera_profile: 'tower_v1' })]);
      expect(r.ok).toBe(true);
      expect(r.checks.at(-1)).toEqual({ id: 'scene_camera', ok: true, text: COPY.merge.check.sceneOk });
      expect(r.checks.at(-1).text).toBe('Gleiche Szenen-Kamera: Turm-Kamera');
      expect(go([entry({ scene_camera_profile: 'tower_v1' }), entry({ id: 'max/omx_f_a', scene_camera_profile: 'tower_v1' })]).disabled).toBe(false);
    });

    it.each([
      ['a tower and a stampless entry', { scene_camera_profile: 'tower_v1' }, { scene_camera_profile: 'legacy' }],
      ['a tower entry and one of an older robot image', { scene_camera_profile: 'tower_v1' }, {}],
    ])('%s fail it alone, the button disabled', (_name, a, b) => {
      const entries = [entry(a), entry({ id: 'max/omx_f_a', ...b })];
      const r = mergeChecks(entries);
      expect(r.ok).toBe(false);
      expect(r.checks.filter((c) => !c.ok)).toEqual([{ id: 'scene_camera', ok: false, text: COPY.merge.check.sceneBad }]);
      expect(COPY.merge.check.sceneBad).toBe('Mit verschiedenen Szenen-Kameras aufgenommen (Turm-Kamera und bisherige Szenen-Kamera) – lässt sich nicht zusammenführen');
      expect(go(entries).disabled).toBe(true);
    });

    it.each([
      ['a tower entry', { scene_camera_profile: 'tower_v1' }],
      ['a stampless entry', { scene_camera_profile: 'legacy' }],
    ])('%s and one whose stamp is unreadable (null): the unreadable text', (_name, a) => {
      const entries = [entry(a), entry({ id: 'max/omx_f_a', scene_camera_profile: null })];
      const r = mergeChecks(entries);
      expect(r.ok).toBe(false);
      expect(r.checks.filter((c) => !c.ok)).toEqual([{ id: 'scene_camera', ok: false, text: COPY.merge.check.sceneUnknown }]);
      expect(COPY.merge.check.sceneUnknown).toBe('Bei einem Datensatz ist nicht lesbar, mit welcher Szenen-Kamera er aufgenommen wurde – lässt sich nicht zusammenführen');
      expect(go(entries).disabled).toBe(true);
    });
  });

  // 2.41.6 (D3/D9): the ninth check, the record rule, shown only when it fails
  // (every new dataset is grid, so a passing row would be noise). An entry
  // without the field (an older robot image) reads 'phase'; null = unreadable.
  describe('record_rule (2.41.6)', () => {
    const ids = (r) => r.checks.map((c) => c.id);
    const go = (entries) => {
      render(React.createElement(MergePanel, {
        entries, own: 'lena', robotType: 'omx_f', onGo: () => {}, onCancel: () => {},
      }));
      return screen.getByRole('button', { name: /zusammenführen/ });
    };
    afterEach(cleanup);

    it('the contract carries it as the ninth id and the page decides nine', () => {
      expect(CONTRACT.MERGE_CHECKS).toHaveLength(9);
      expect(CONTRACT.MERGE_CHECKS.at(-1)).toBe('record_rule');
      expect(CHECK_IDS).toEqual(CONTRACT.MERGE_CHECKS);
      expect(CHECK_IDS).toHaveLength(9);
    });

    it.each([
      ['two phase entries', { record_rule: 'phase' }, { record_rule: 'phase' }],
      ['two grid entries', { record_rule: 'grid' }, { record_rule: 'grid' }],
      ['a phase entry and one without the field', { record_rule: 'phase' }, {}],
      ['two entries without the field', {}, {}],
    ])('no row for %s', (_name, a, b) => {
      const entries = [entry(a), entry({ id: 'max/omx_f_a', ...b })];
      const r = mergeChecks(entries);
      expect(r.ok).toBe(true);
      expect(ids(r)).not.toContain('record_rule');
      expect(r.checks).toHaveLength(6);
      expect(go(entries).disabled).toBe(false);
    });

    it.each([
      ['a grid and a phase entry', { record_rule: 'grid' }, { record_rule: 'phase' }],
      ['a grid entry and one of an older robot image', { record_rule: 'grid' }, {}],
    ])('%s fail it alone, the button disabled', (_name, a, b) => {
      const entries = [entry(a), entry({ id: 'max/omx_f_a', ...b })];
      const r = mergeChecks(entries);
      expect(r.ok).toBe(false);
      expect(r.checks.filter((c) => !c.ok)).toEqual([{ id: 'record_rule', ok: false, text: COPY.merge.check.ruleBad }]);
      expect(COPY.merge.check.ruleBad).toBe('Mit der früheren und der neuen Aufnahmeweise aufgenommen – lässt sich nicht zusammenführen');
      expect(go(entries).disabled).toBe(true);
    });

    it.each([
      ['a grid entry', { record_rule: 'grid' }],
      ['a phase entry', { record_rule: 'phase' }],
      ['an entry without the field', {}],
    ])('%s and one whose stamp is unreadable (null): the unreadable text', (_name, a) => {
      const entries = [entry(a), entry({ id: 'max/omx_f_a', record_rule: null })];
      const r = mergeChecks(entries);
      expect(r.ok).toBe(false);
      expect(r.checks.filter((c) => !c.ok)).toEqual([{ id: 'record_rule', ok: false, text: COPY.merge.check.ruleUnknown }]);
      expect(COPY.merge.check.ruleUnknown).toBe('Bei einem Datensatz ist nicht lesbar, mit welcher Aufnahmeweise er aufgenommen wurde – lässt sich nicht zusammenführen');
      expect(go(entries).disabled).toBe(true);
    });

    it('a tower grid pair shows the scene row and no rule row', () => {
      const r = mergeChecks([entry({ scene_camera_profile: 'tower_v1', record_rule: 'grid' }),
        entry({ id: 'max/omx_f_a', scene_camera_profile: 'tower_v1', record_rule: 'grid' })]);
      expect(r.ok).toBe(true);
      expect(ids(r).at(-1)).toBe('scene_camera');
    });

    it('no new sentence names a version number', () => {
      for (const text of [COPY.merge.check.ruleBad, COPY.merge.check.ruleUnknown]) {
        expect(text).not.toMatch(/\d+\.\d+\.\d+/);
      }
    });
  });
});

describe('labels (§J.6 tables, §F1 order)', () => {
  it('robots, codecs and joints with their fallbacks', () => {
    expect(robotName('omx_f')).toBe('OpenMANIPULATOR-X');
    expect(robotName('v1_studio')).toBe('V1');
    expect(robotName('so100')).toBe('so100');
    expect(codecName('libx264')).toBe('H.264');
    expect(codecName('libsvtav1')).toBe('AV1');
    expect(codecName('vp9')).toBe('VP9');
    expect(jointLabel('joint5')).toBe('Gelenk 5 · Hand drehen');
    expect(jointLabel('wrist_roll')).toBe('wrist_roll');
  });

  it('nameFromRepo: the robot prefix and separators gone, the first letter up', () => {
    expect(nameFromRepo('lehrer-mueller/omx_f_wuerfel-demo', 'omx_f')).toBe('Wuerfel demo');
    expect(nameFromRepo('lerobot/so100_test', 'omx_f')).toBe('So100 test');
    expect(nameFromRepo('a/omx_f_', 'omx_f')).toBe('');
  });

  // V2-11: a name to build on („… gesamt", „… Teil 2") never repeats the
  // folder's robot prefix — „omx_f_deckel gesamt" became omx_f_omx_f_deckel-gesamt.
  it('taskNameOf: the display name, else the task part of the folder name', () => {
    expect(taskNameOf({ id: 'lena/omx_f_deckel', name: 'omx_f_deckel', display_name: 'Deckel auflegen' }, 'omx_f')).toBe('Deckel auflegen');
    expect(taskNameOf({ id: 'lena/omx_f_deckel', name: 'omx_f_deckel', display_name: null }, 'omx_f')).toBe('Deckel');
    expect(taskNameOf({ id: 'lena/omx_f_Wuerfel-in-die-Schale', name: 'omx_f_Wuerfel-in-die-Schale', display_name: '  ' }, 'omx_f'))
      .toBe('Wuerfel in die Schale');
    // the entry's own robot type first (a dataset recorded on another profile)
    expect(taskNameOf({ id: 'lena/v1_studio_becher', name: 'v1_studio_becher', robot_type: 'v1_studio' }, 'omx_f')).toBe('Becher');
    // no prefix to strip: the name as it is
    expect(taskNameOf({ id: 'lena/meine-daten', name: 'meine-daten' }, 'omx_f')).toBe('Meine daten');
    expect(taskNameOf({ id: 'lena/omx_f_', name: 'omx_f_' }, 'omx_f')).toBe('omx_f_');
    expect(taskNameOf(null, 'omx_f')).toBe('');
  });

  it('cameras: Greifer, Szene, then others by key; the scene drives', () => {
    const cams = [
      { index: 0, key: 'observation.images.top', name: 'top' },
      { index: 1, key: 'observation.images.scene', name: 'scene' },
      { index: 2, key: 'observation.images.gripper', name: 'gripper' },
    ];
    expect(orderCameras(cams).map((c) => c.index)).toEqual([2, 1, 0]);
    expect(orderCameras(cams).map(cameraLabel)).toEqual(['Greifer-Kamera', 'Szenen-Kamera', 'top']);
    expect(driverCamera(cams).index).toBe(1);
    expect(driverCamera([{ index: 0, name: 'gripper' }]).index).toBe(0);
  });
});
