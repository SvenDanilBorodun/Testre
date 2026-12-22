// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// The Daten page's player (spec §J.B step 5, §F): the episode list and its
// marks, every key (and none inside an input or under a dialog), the speeds as
// whole literals, an unplayable clip's tile and row, the delete and split tools
// with their previews and the `meta_digest` they send, a stale refusal that
// re-reads the dataset and drops the marks, the progress dialog driven by
// /edubotics/daten_state, the newer warning, the 3D twin's recorded pose — and
// the render invariant: 100 driver frames render none of the player's parts.

/* eslint-disable testing-library/no-node-access, testing-library/no-container */

import React, { useSyncExternalStore } from 'react';
import {
  act, fireEvent, render, screen, waitFor, within,
} from '@testing-library/react';
import toast from 'react-hot-toast';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import DatenPage from '../DatenPage';
import { nextPlayerShown } from '../PlayerView';
import COPY from '../../../features/editDataset/datenCopy';
import { CLIP_RETRY_DELAY_MS } from '../../../features/editDataset/api/datenHttp';
import { fill, fmtDate } from '../../../features/editDataset/model/format';
import { openPlayer } from '../../../features/editDataset/editDatasetSlice';
import { setRenderProbeForTests } from '../../../features/editDataset/renderProbe';
import {
  OWN, PARTNER, hubEntry, installSidecar, local, makeCommand, makeStore, summary, wrap,
} from './datenHarness';

let mockCommand = null;
vi.mock('../../../features/editDataset/hooks/useDatenCommand', () => ({ __esModule: true, default: () => mockCommand }));
const mockDaten = { snap: { received: false, payload: null, receivedAt: null }, listeners: new Set() };
vi.mock('../../../features/editDataset/hooks/useDatenState', async (importOriginal) => {
  const orig = await importOriginal();
  return {
    ...orig,
    __esModule: true,
    default: function useMockDatenState() {
      return useSyncExternalStore(
        (fn) => { mockDaten.listeners.add(fn); return () => mockDaten.listeners.delete(fn); },
        () => mockDaten.snap,
      );
    },
  };
});
let mockGroup = null;
vi.mock('../../../features/editDataset/hooks/useGroupNamespaces', () => ({ __esModule: true, default: () => mockGroup }));
vi.mock('../../../hooks/useSignalStatus', () => ({ __esModule: true, default: () => ({ payload: null, receivedAt: null }) }));
vi.mock('../../../utils/cloudMode', () => ({ __esModule: true, isCloudOnlyMode: () => false }));
const mockTwinProps = [];
vi.mock('../../UrdfTwin', () => ({
  __esModule: true,
  default: (props) => { mockTwinProps.push(props); return null; },
}));
vi.mock('react-hot-toast', () => {
  const fn = vi.fn();
  fn.success = vi.fn();
  fn.error = vi.fn();
  fn.dismiss = vi.fn();
  return { __esModule: true, default: fn, useToasterStore: () => ({ toasts: [] }) };
});
// React's Scheduler posts each of its slices with the setImmediate it finds
// when it loads (in this file nothing else calls it; act() uses the `timers`
// module's own). This hoisted wrapper is in place before any import: it passes
// every call through, and holds them while `slices.holdWhen()` is true, so a
// test can make React's next slice late at will (openPlayerView's fence).
const slices = vi.hoisted(() => {
  const realSetImmediate = globalThis.setImmediate;
  const s = { holdWhen: null, held: [] };
  globalThis.setImmediate = (fn, ...args) => {
    if (s.holdWhen && s.holdWhen()) {
      s.held.push(() => fn(...args));
      return undefined;
    }
    return realSetImmediate(fn, ...args);
  };
  s.release = () => {
    s.holdWhen = null;
    s.held.splice(0).forEach((run) => realSetImmediate(run));
  };
  return s;
});

const W = `${OWN}/omx_f_w`;
let world;

function setDaten(payload) {
  mockDaten.snap = { received: true, payload: { v: 1, seq: 1, busy: [], jobs: [], transfer: null, ...payload }, receivedAt: Date.now() };
  mockDaten.listeners.forEach((fn) => fn());
}

beforeEach(() => {
  mockGroup = { status: 'ready', own: OWN, namespaces: [OWN, PARTNER], names: { [PARTNER]: 'Max Weber' } };
  mockCommand = makeCommand();
  mockDaten.snap = { received: false, payload: null, receivedAt: null };
  mockDaten.listeners.clear();
  mockTwinProps.length = 0;
  const sm = summary(W, 3);
  sm.episodes[1].hints = [{ type: 'lag', at_s: 1.2, joint: 1, value_deg: 26 }];
  sm.episodes[2].playable = false;
  world = {
    local: [local(W, { total_episodes: 3 })],
    hub: [hubEntry(W)],
    sync: { [W]: { state: 'current', head: `head-${W}` } },
    summaries: { [W]: sm },
    hubstate: (id) => ({ v: 1, id, sync: { state: 'current' }, hub: null, local: {} }),
    probe: () => ({ found: false, refusal: 'not_found' }),
  };
  installSidecar(world);
  toast.success.mockClear();
  toast.error.mockClear();
  toast.mockClear();
  HTMLMediaElement.prototype.play = vi.fn(function play() { return Promise.resolve(); });
  HTMLMediaElement.prototype.pause = vi.fn();
  HTMLVideoElement.prototype.requestVideoFrameCallback = function rvfc(cb) { this.__rvfc = cb; return 1; };
  HTMLVideoElement.prototype.cancelVideoFrameCallback = function cvfc() { this.__rvfc = null; };
});
afterEach(() => {
  delete global.fetch;
  delete HTMLVideoElement.prototype.requestVideoFrameCallback;
  delete HTMLVideoElement.prototype.cancelVideoFrameCallback;
  setRenderProbeForTests(false);
  slices.release();
});

async function openPlayerView(storeOpts = {}) {
  const store = makeStore(storeOpts);
  store.dispatch(openPlayer(W));
  const ui = wrap(store, <DatenPage />);
  const utils = render(ui);
  await screen.findByText(COPY.player.eyebrow);
  await waitFor(() => expect(document.querySelectorAll('.dat-ep-row').length).toBe(3));
  // The commit that showed the rows still owes its passive effects (each
  // tile's reset, the frame readout) until React's Scheduler runs its next
  // slice, and on a loaded runner the 0 ms timer that ends Testing Library's
  // waitFor fires first: a test then fired its clip error before the tile's
  // reset, which put the failed clip back to loading for good (CI on PR #154).
  // React flushes the effects a previous render owes before it starts a new
  // one, and act() runs its own, so rendering again leaves nothing owed.
  utils.rerender(ui);
  return { store, ...utils };
}
const frameText = () => document.querySelector('[data-frame]').textContent;
const requestsHubstate = () => global.fetch.mock.calls.filter(([u]) => String(u).endsWith('/hubstate')).length;
const currentRow = () => document.querySelector('.dat-ep-open[aria-current="true"]').closest('[data-episode]').getAttribute('data-episode');
const key = (code, extra = {}) => fireEvent.keyDown(window, { code, ...extra });
const commandCalls = (action) => mockCommand.mock.calls.filter(([a]) => a === action).map(([, args]) => args);
const sceneVideo = () => document.querySelector('[data-camera="scene"] video');
// The render probe's counters (spec §G12), copied.
function probeCounts() {
  return { ...window.__datenRenders };
}
const frame = (el, i, edt) => act(() => { const cb = el.__rvfc; el.__rvfc = null; if (cb) cb(0, { mediaTime: i / 30, expectedDisplayTime: edt }); });

describe('the player (§F)', () => {
  it('the summary, the list with hints and the unplayable flag, the details', async () => {
    await openPlayerView();
    expect(document.querySelectorAll('.dat-ep-row').length).toBe(3);
    expect(currentRow()).toBe('0');
    const rows = document.querySelectorAll('.dat-ep-row');
    expect(rows[1].querySelector('.dat-ep-flag').textContent).toBe('1');
    expect(rows[2].querySelector('[title]').getAttribute('title')).toBe(COPY.player.unplayable);
    expect(screen.getByText(COPY.player.detailsTitle.replace('{n}', '1'))).toBeInTheDocument();
    expect(document.body.textContent).toContain('In den Daten: episode_index 0');
    expect(document.body.textContent).toContain(COPY.player.changedAt);
    expect(document.body.textContent).not.toContain('Aufgenommen');
  });

  it('every key: frame steps, 5 s, episodes, play, mark, first/last frame', async () => {
    await openPlayerView();
    expect(frameText()).toBe('Bild 1 / 60');
    key('ArrowRight');
    expect(frameText()).toBe('Bild 2 / 60');
    key('ArrowLeft');
    expect(frameText()).toBe('Bild 1 / 60');
    key('ArrowRight', { shiftKey: true });
    expect(frameText()).toBe('Bild 60 / 60');
    key('Home');
    expect(frameText()).toBe('Bild 1 / 60');
    key('End');
    expect(frameText()).toBe('Bild 60 / 60');
    key('ArrowDown');
    await waitFor(() => expect(currentRow()).toBe('1'));
    key('ArrowUp');
    await waitFor(() => expect(currentRow()).toBe('0'));
    key('Space');
    await screen.findByRole('button', { name: COPY.player.pause });
    key('Space');
    await screen.findByRole('button', { name: COPY.player.play });
    key('Delete');
    await waitFor(() => expect(document.querySelector('.dat-ep-row[data-episode="0"]').className).toContain('dat-marked'));
    key('Backspace');
    await waitFor(() => expect(document.querySelector('.dat-ep-row[data-episode="0"]').className).not.toContain('dat-marked'));
  });

  it('keys are ignored inside an input, with a modifier, and while a dialog is open', async () => {
    await openPlayerView();
    const input = document.createElement('input');
    document.body.appendChild(input);
    fireEvent.keyDown(input, { code: 'ArrowRight' });
    expect(frameText()).toBe('Bild 1 / 60');
    input.remove();
    key('ArrowRight', { ctrlKey: true });
    expect(frameText()).toBe('Bild 1 / 60');
    fireEvent.click(screen.getByRole('button', { name: new RegExp(COPY.tools.deleteEpisodes) }));
    const dlg = await screen.findByRole('dialog');
    fireEvent.keyDown(dlg, { code: 'ArrowRight' });
    key('ArrowRight');
    expect(frameText()).toBe('Bild 1 / 60');
  });

  it('the speeds are the four whole literals and set playbackRate', async () => {
    await openPlayerView();
    const group = screen.getByRole('group', { name: COPY.player.speedLabel });
    expect(within(group).getAllByRole('button').map((b) => b.textContent)).toEqual(['0,25×', '0,5×', '1×', '2×']);
    fireEvent.click(within(group).getByText('0,5×'));
    expect(within(group).getByText('0,5×').getAttribute('aria-pressed')).toBe('true');
    document.querySelectorAll('video').forEach((v) => expect(v.playbackRate).toBe(0.5));
  });

  // The two clip tests wait up to 3 s for the tile's sentence. Error to
  // sentence is microtasks and one render, no timer, so only a starved CPU
  // makes it slow: on an 18-core Mac with two test files per core it reached
  // p99 893 ms, max 1.2 s in the verifier's run (p99 245 ms, max 312 ms in 360
  // runs of the coder's). CI's runner (Node 22, 4 vCPUs, slower cores) is
  // unmeasured, so the bound is 2.5 times the worst seen. It guards a hang,
  // what this test once had: that still fails, after 3 s.
  const CLIP_SENTENCE_WAIT = { timeout: 3000 };
  it('a clip the cutter refuses shows the unplayable sentence in its tile; the other camera stays', async () => {
    world.clip = (rest) => (rest.endsWith('/video/0.mp4') ? { status: 409, code: 'unplayable' } : null);
    await openPlayerView();
    const grip = document.querySelector('[data-camera="gripper"] video');
    fireEvent.error(grip);
    await waitFor(() => expect(document.querySelector('[data-camera="gripper"]').textContent).toContain(COPY.player.unplayable), CLIP_SENTENCE_WAIT);
    expect(document.querySelector('[data-camera="scene"] video')).not.toBeNull();
  });

  it('a clip that cannot load (not unplayable, not overloaded) offers „Erneut versuchen"', async () => {
    world.clip = () => ({ status: 500, code: 'internal' });
    await openPlayerView();
    fireEvent.error(document.querySelector('[data-camera="scene"] video'));
    await waitFor(() => expect(document.querySelector('[data-camera="scene"]').textContent).toContain(COPY.player.loadFailed), CLIP_SENTENCE_WAIT);
    fireEvent.click(within(document.querySelector('[data-camera="scene"]')).getByText(COPY.player.retry));
    expect(document.querySelector('[data-camera="scene"] video')).not.toBeNull();
  });

  // CI's order, every time: React's slice that runs the effects of the commit
  // that showed the rows is held until the clip's failure has been classified.
  it('openPlayerView leaves no effect owed, even when React\'s next slice comes late', async () => {
    world.clip = () => ({ status: 500, code: 'internal' });
    slices.holdWhen = () => document.querySelectorAll('.dat-ep-row').length === 3;
    await openPlayerView();
    expect(slices.held.length).toBeGreaterThan(0); // the slice was really held: no vacuous pass
    expect(frameText()).toBe('Bild 1 / 60');
    fireEvent.error(sceneVideo());
    // classifyMedia answers from the mocked fetch in microtasks; one timer turn lands it.
    await new Promise((r) => { setTimeout(r, 0); });
    slices.release();
    await waitFor(() => expect(document.querySelector('[data-camera="scene"]').textContent).toContain(COPY.player.loadFailed));
  });

  it('the 3D twin is posed from the recording: follower state as the arm, leader action as a violet ghost', async () => {
    await openPlayerView();
    await waitFor(() => expect(mockTwinProps.length).toBeGreaterThan(0));
    const { poseSource, showChrome, viewPreset } = mockTwinProps[mockTwinProps.length - 1];
    expect(showChrome).toBe(false);
    expect(viewPreset).toBe('persp');
    await waitFor(() => expect(poseSource().pose).not.toBeNull());
    const f = poseSource();
    expect(f.pose.names[0]).toBe('joint1');
    expect(f.ghost.color).toBe('#7A6FE0');
    key('ArrowRight');
    expect(poseSource().version).not.toBe(f.version);
  });

  it('the open dataset turns crashed (a session into it ended unfinished): the player stays, without a sync badge (V2-12)', async () => {
    await openPlayerView();
    expect(document.querySelector('.dat-pl-meta [data-sync]')).not.toBeNull();
    world.local = [local(W, { total_episodes: 3, state: 'in_session' })];
    act(() => setDaten({ busy: [{ id: W, kind: 'record' }] }));
    act(() => setDaten({ busy: [] }));
    await waitFor(() => expect(document.querySelector('.dat-pl-meta [data-sync]')).toBeNull());
    expect(screen.getByText(COPY.player.eyebrow)).toBeInTheDocument();
  });

  // T2-2: the player shows what the card shows when its dataset cannot be
  // viewed or edited right now — never „Hier geändert … Jetzt hochladen" or the
  // edit tools beside a dataset the robot refuses to upload or edit.
  it('the open dataset is recorded, then the session ends unfinished: the card\'s sentence and actions, no tools (T2-2)', async () => {
    world.sync = { [W]: { state: 'changed', head: `head-${W}` } };
    const { store } = await openPlayerView();
    expect(document.querySelector('[data-banner="changed"]')).not.toBeNull();
    expect(screen.getByRole('toolbar', { name: COPY.tools.label })).toBeInTheDocument();
    const summaries = () => global.fetch.mock.calls.filter(([u]) => String(u).endsWith('/summary')).length;
    const asked = summaries();

    // a recording into it starts: the live state
    world.local = [local(W, { total_episodes: 3, state: 'in_session', meta_digest: 'd-rec' })];
    delete world.summaries[W];
    act(() => setDaten({ busy: [{ id: W, kind: 'record' }] }));
    await waitFor(() => expect(document.querySelector('[data-player-state="live"]')).not.toBeNull());
    expect(document.querySelector('[data-player-state="live"]').textContent).toBe(COPY.player.live);
    expect(screen.queryByRole('toolbar', { name: COPY.tools.label })).toBeNull();
    expect(document.querySelector('[data-banner]')).toBeNull();
    expect(document.querySelectorAll('.dat-ep-row').length).toBe(0);

    // the session ends unfinished (the marker stays, no live recording): crashed
    act(() => setDaten({ busy: [] }));
    await waitFor(() => expect(document.querySelector('[data-player-state="crashed"]')).not.toBeNull());
    const state = document.querySelector('[data-player-state="crashed"]');
    expect(state.textContent).toContain(COPY.card.crashed);
    expect(within(state).getAllByRole('button').map((b) => b.textContent)).toEqual([COPY.card.repair, COPY.card.loadOnline, COPY.card.deleteWhole]);
    expect(screen.queryByRole('toolbar', { name: COPY.tools.label })).toBeNull();
    expect(document.querySelector('[data-banner]')).toBeNull();
    expect(document.body.textContent).not.toContain(COPY.banner.changedButton);
    expect(document.body.textContent).not.toContain(COPY.tools.deleteEpisodes);
    expect(document.body.textContent).not.toContain(COPY.http.generic);
    expect(document.querySelector('.dat-pl-meta [data-sync]')).toBeNull();
    expect(screen.getByText(COPY.player.eyebrow)).toBeInTheDocument();
    // no summary was asked for a dataset the robot answers 409 for, and no key marks
    key('Delete');
    key('ArrowDown');
    expect(store.getState().editDataset.marks[W]).toBeUndefined();
    await new Promise((r) => { setTimeout(r, 50); });
    expect(summaries()).toBe(asked);

    // the card's actions: „Ganzen Datensatz löschen" opens the whole-delete confirm
    fireEvent.click(within(state).getByRole('button', { name: COPY.card.deleteWhole }));
    const dlg = await screen.findByRole('dialog');
    expect(within(dlg).getByRole('heading').textContent).toBe(COPY.confirm.deleteDatasetTitle);
  });

  it.each([
    ['no recorded sync (T2-1)', null, COPY.keepBoth.tipNoBase],
    ['a recorded sync', { hub_sha: 'head-base', synced_at: null, source_repo: null, private: false, tag_ok: true }, COPY.keepBoth.tip],
  ])('the conflict banner, %s: „Beide behalten" says what it will do', async (_k, record, tip) => {
    world.local = [local(W, { total_episodes: 3, record })];
    world.sync = { [W]: { state: 'conflict', head: `head-${W}` } };
    await openPlayerView();
    const banner = document.querySelector('[data-banner="conflict"]');
    expect(within(banner).getByRole('button', { name: COPY.keepBoth.button }).getAttribute('title')).toBe(tip);
    expect(banner.textContent).toContain(tip);
  });

  it('a crashed dataset repaired while open („Online-Version laden" landed): the player comes back', async () => {
    await openPlayerView();
    world.local = [local(W, { total_episodes: 3, state: 'in_session' })];
    act(() => setDaten({ busy: [{ id: W, kind: 'record' }] }));
    act(() => setDaten({ busy: [] }));
    await waitFor(() => expect(document.querySelector('[data-player-state="crashed"]')).not.toBeNull());
    world.local = [local(W, { total_episodes: 4, meta_digest: 'd-pulled' })];
    world.summaries[W] = summary(W, 4, { meta_digest: 'd-pulled' });
    act(() => setDaten({ busy: [{ id: W, kind: 'download' }] }));
    act(() => setDaten({ busy: [] }));
    await waitFor(() => expect(document.querySelectorAll('.dat-ep-row').length).toBe(4));
    expect(document.querySelector('[data-player-state]')).toBeNull();
    expect(screen.getByRole('toolbar', { name: COPY.tools.label })).toBeInTheDocument();
  });

  it('the twin is not mounted while the robot link is down', async () => {
    const store = makeStore({ connected: false });
    store.dispatch(openPlayer(W));
    render(wrap(store, <DatenPage />));
    await screen.findByText(COPY.lib.offline);
    expect(mockTwinProps.length).toBe(0);
  });
});

// A clip's answer chain is microtasks; one timer turn inside act() lands it and its render.
const landed = () => act(async () => { await new Promise((r) => { setTimeout(r, 0); }); });
const sceneText = () => document.querySelector('[data-camera="scene"]').textContent;
const sceneRetry = () => within(document.querySelector('[data-camera="scene"]')).queryByText(COPY.player.retry);
async function moveTo(episode) {
  key(episode > Number(currentRow()) ? 'ArrowDown' : 'ArrowUp');
  await waitFor(() => expect(currentRow()).toBe(String(episode)));
}

// The robot's answer to a clip's check (classifyMedia's ranged GET) can come
// after the student moved on; it belongs to the load it was asked for.
describe('a late answer about a clip belongs to the load it was asked for', () => {
  // Holds the check of one episode's camera clip until `answer(status, code)`.
  function holdClipCheck(episode, cam) {
    let release;
    const held = new Promise((r) => { release = r; });
    const sidecar = global.fetch;
    global.fetch = vi.fn((url, init) => {
      if (init && init.headers && init.headers.Range && String(url).endsWith(`/episode/${episode}/video/${cam}.mp4`)) {
        return held.then(({ status, code }) => ({
          ok: false, status, headers: { get: () => null }, json: () => Promise.resolve({ error: code }),
        }));
      }
      return sidecar(url, init);
    });
    return (status, code) => release({ status, code });
  }
  it('a failure of episode 0\'s clip, answered after the move to episode 1, marks nothing there', async () => {
    await openPlayerView();
    const answer = holdClipCheck(0, 1);
    fireEvent.error(sceneVideo());
    await moveTo(1);
    const next = sceneVideo();
    expect(next.getAttribute('src')).toMatch(/\/episode\/1\/video\/1\.mp4$/);
    answer(500, 'internal');
    await landed();
    expect(sceneText()).not.toContain(COPY.player.loadFailed);
    expect(sceneVideo()).toBe(next);
    key('Space');
    expect(HTMLMediaElement.prototype.play.mock.contexts).toContain(next);
  });

  it('back on episode 0, the late answer about its earlier load leaves the new load alone', async () => {
    await openPlayerView();
    const answer = holdClipCheck(0, 1);
    const first = sceneVideo();
    fireEvent.error(first);
    await moveTo(1);
    await moveTo(0);
    const again = sceneVideo();
    expect(again).not.toBe(first);
    answer(500, 'internal');
    await landed();
    expect(sceneText()).not.toContain(COPY.player.loadFailed);
    expect(sceneVideo()).toBe(again);
    fireEvent.error(again);
    await waitFor(() => expect(sceneText()).toContain(COPY.player.loadFailed));
  });

  it('a late overload answer about episode 0 neither reloads episode 1\'s clip nor spends its retry', async () => {
    await openPlayerView();
    const answer = holdClipCheck(0, 1);
    fireEvent.error(sceneVideo());
    await moveTo(1);
    const next = sceneVideo();
    // The 2 s of a retry pass when the test runs the scheduled callback.
    const timers = vi.spyOn(globalThis, 'setTimeout');
    const retries = () => timers.mock.calls.filter(([, ms]) => ms === CLIP_RETRY_DELAY_MS).map(([run]) => run);
    try {
      answer(503, 'overloaded');
      await landed();
      retries().forEach((run) => act(() => run()));
      expect(sceneVideo()).toBe(next);
      const before = retries().length;
      world.clip = (rest) => (rest === 'episode/1/video/1.mp4' ? { status: 503, code: 'overloaded' } : null);
      fireEvent.error(next);
      await landed();
      expect(sceneText()).not.toContain(COPY.player.loadFailed);
      retries().slice(before).forEach((run) => act(() => run()));
      expect(sceneVideo()).not.toBe(next);
    } finally {
      timers.mockRestore();
    }
  });

  it('a retry still waiting when the student moves on does not reload the next episode\'s clip', async () => {
    world.clip = (rest) => (rest === 'episode/0/video/1.mp4' ? { status: 503, code: 'overloaded' } : null);
    await openPlayerView();
    // A spied setTimeout reads as fake timers to waitFor, so the spy ends before the move.
    const timers = vi.spyOn(globalThis, 'setTimeout');
    let retries;
    try {
      fireEvent.error(sceneVideo());
      await landed();
      retries = timers.mock.calls.filter(([, ms]) => ms === CLIP_RETRY_DELAY_MS);
    } finally {
      timers.mockRestore();
    }
    expect(retries).toHaveLength(1);
    await moveTo(1);
    const next = sceneVideo();
    act(() => retries[0][0]());
    expect(sceneVideo()).toBe(next);
  });

  it('a late token refusal about episode 0 neither re-mints nor touches episode 1\'s clip', async () => {
    await openPlayerView();
    const answer = holdClipCheck(0, 1);
    fireEvent.error(sceneVideo());
    await moveTo(1);
    const next = sceneVideo();
    const mints = commandCalls('link').length;
    answer(403, 'token_expired');
    await landed();
    expect(commandCalls('link').length).toBe(mints);
    expect(sceneVideo()).toBe(next);
  });
});

// A refused link token (403) is re-minted once per episode of a tile; a
// re-mint that brings no new token, or a new token the robot refuses as well,
// ends in „Erneut versuchen", which allows one more.
describe('a refused token is re-minted once per episode, then „Erneut versuchen"', () => {
  // Every successful mint hands out a NEW token (`ds-<id>~<n>`), as the robot does a second later.
  function freshTokens() {
    let n = 0;
    const robot = mockCommand;
    mockCommand = vi.fn(async (action, args) => {
      const r = await robot(action, args);
      if (action === 'link' && r.ok) {
        n += 1;
        r.result.tokens = Object.fromEntries(Object.entries(r.result.tokens).map(([id, t]) => [id, `${t}~${n}`]));
      }
      return r;
    });
  }
  async function refuseEveryLoad(loads) {
    for (let load = 0; load < loads && sceneVideo(); load += 1) {
      fireEvent.error(sceneVideo());
      await landed(); // the check, the re-mint, the new load
    }
  }

  it('a re-mint that gives back the same token ends in „Erneut versuchen", not an endless loading', async () => {
    world.clip = () => ({ status: 403, code: 'token_expired' });
    await openPlayerView();
    const mints = commandCalls('link').length;
    fireEvent.error(sceneVideo());
    await landed();
    expect(commandCalls('link').length).toBe(mints + 1);
    expect(sceneText()).toContain(COPY.player.loadFailed);
    expect(sceneRetry()).not.toBeNull();
  });

  it('a re-mint that fails keeps the old token and ends in „Erneut versuchen"', async () => {
    world.clip = () => ({ status: 403, code: 'token_invalid' });
    const robot = mockCommand;
    let refuse = false;
    mockCommand = vi.fn((action, args) => (action === 'link' && refuse
      ? Promise.resolve({ ok: false, code: 'unavailable', message: '', result: {}, oldImage: false, unreachable: true })
      : robot(action, args)));
    await openPlayerView();
    refuse = true;
    const mints = commandCalls('link').length;
    fireEvent.error(sceneVideo());
    await landed();
    expect(commandCalls('link').length).toBe(mints + 1);
    expect(sceneText()).toContain(COPY.player.loadFailed);
    expect(sceneRetry()).not.toBeNull();
  });

  it('eight refused loads: one re-mint, then „Erneut versuchen"; the button allows one more', async () => {
    world.clip = () => ({ status: 403, code: 'token_invalid' });
    freshTokens();
    await openPlayerView();
    const mints = commandCalls('link').length;
    await refuseEveryLoad(8);
    expect(commandCalls('link').length).toBe(mints + 1);
    expect(sceneText()).toContain(COPY.player.loadFailed);
    fireEvent.click(sceneRetry());
    await refuseEveryLoad(8);
    expect(commandCalls('link').length).toBe(mints + 2);
    expect(sceneText()).toContain(COPY.player.loadFailed);
  });

  it('a re-mint that ends after the move to episode 1 marks nothing there', async () => {
    world.clip = (rest) => (rest === 'episode/0/video/1.mp4' ? { status: 403, code: 'token_expired' } : null);
    const robot = mockCommand;
    let holdMint = false;
    let release = null;
    mockCommand = vi.fn((action, args) => {
      if (action !== 'link' || !holdMint) return robot(action, args);
      holdMint = false;
      return new Promise((r) => { release = () => r(robot(action, args)); });
    });
    await openPlayerView();
    holdMint = true;
    fireEvent.error(sceneVideo());
    await landed();
    expect(release).not.toBeNull(); // the re-mint is under way
    await moveTo(1);
    const next = sceneVideo();
    release();
    await landed();
    expect(sceneText()).not.toContain(COPY.player.loadFailed);
    key('Space');
    expect(HTMLMediaElement.prototype.play.mock.contexts).toContain(next);
  });

  it('a token renewed by the other camera\'s re-mint: the scene\'s retry still waiting does not reload it again', async () => {
    world.clip = (rest) => (rest === 'episode/0/video/1.mp4' ? { status: 503, code: 'overloaded' } : { status: 403, code: 'token_invalid' });
    freshTokens();
    await openPlayerView();
    // A spied setTimeout reads as fake timers to waitFor; nothing here waits.
    const timers = vi.spyOn(globalThis, 'setTimeout');
    let retries;
    try {
      fireEvent.error(sceneVideo());
      await landed();
      retries = timers.mock.calls.filter(([, ms]) => ms === CLIP_RETRY_DELAY_MS);
    } finally {
      timers.mockRestore();
    }
    expect(retries).toHaveLength(1);
    const before = sceneVideo();
    fireEvent.error(document.querySelector('[data-camera="gripper"] video'));
    await landed();
    const renewed = sceneVideo();
    expect(renewed).not.toBe(before);
    act(() => retries[0][0]());
    expect(sceneVideo()).toBe(renewed);
  });

  it('a new episode gets its own re-mint', async () => {
    world.clip = () => ({ status: 403, code: 'token_expired' });
    await openPlayerView();
    const mints = commandCalls('link').length;
    fireEvent.error(sceneVideo());
    await landed();
    await moveTo(1);
    fireEvent.error(sceneVideo());
    await landed();
    expect(commandCalls('link').length).toBe(mints + 2);
  });
});

describe('nextPlayerShown (T2-2): a blocked player opens again only after the robot\'s re-read', () => {
  const run = (kinds, start = 'ok') => kinds.reduce((s, k) => nextPlayerShown(s, k), { kind: start, reread: false }).kind;
  it.each([
    [['live'], 'live'],
    [['live', 'ok'], 'live'], // the busy change renders once with the reply from before it
    [['live', 'ok', 'refreshing'], 'live'],
    [['live', 'ok', 'refreshing', 'crashed'], 'crashed'],
    [['live', 'refreshing', 'ok'], 'ok'], // a recording that ended cleanly
    [['crashed', 'busy', 'refreshing', 'ok'], 'ok'], // „Online-Version laden" landed
    [['refreshing', 'ok'], 'ok'],
    [['busy', 'ok'], 'ok'],
    [['broken', 'ok'], 'broken'],
    [['unreadable'], 'unreadable'],
    [['unreadable', 'ok'], 'ok'], // its next answer is the re-read itself (C5-05)
    [['unreadable', 'crashed'], 'crashed'],
  ])('%j → %s', (kinds, shown) => {
    expect(run(kinds)).toBe(shown);
  });
  it('the same object when nothing changes (no render loop)', () => {
    const s = { kind: 'ok', reread: false };
    expect(nextPlayerShown(s, 'ok')).toBe(s);
    expect(nextPlayerShown(s, 'refreshing')).toBe(s);
    const b = { kind: 'crashed', reread: false };
    expect(nextPlayerShown(b, 'crashed')).toBe(b);
    expect(nextPlayerShown(b, 'ok')).toBe(b);
  });
});

describe('the tools (§G6, §J.3, R-9)', () => {
  it('delete by numbers: errors per token, the all-episodes refusal, the preview, the digest sent', async () => {
    await openPlayerView();
    fireEvent.click(screen.getByRole('button', { name: new RegExp(COPY.tools.deleteEpisodes) }));
    const dlg = await screen.findByRole('dialog');
    const input = within(dlg).getByPlaceholderText(COPY.tool.placeholder);
    const t0 = performance.now();
    fireEvent.change(input, { target: { value: '0-1000000' } });
    expect(performance.now() - t0).toBeLessThan(200);
    expect(dlg.textContent).toContain('0-1000000: Es gibt nur Episode 1 bis 3.');
    fireEvent.change(input, { target: { value: 'x' } });
    expect(dlg.textContent).toContain('„x“ ist keine Episodennummer.');
    fireEvent.change(input, { target: { value: '1-3' } });
    expect(dlg.textContent).toContain(COPY.tool.errAll);
    expect(within(dlg).getByRole('button', { name: COPY.tool.deleteButton })).toBeDisabled();
    fireEvent.change(input, { target: { value: '1, 3' } });
    expect(dlg.textContent).toContain('2 von 3 Episoden werden gelöscht, 1 bleiben und heißen danach Episode 1 bis 1.');
    fireEvent.click(within(dlg).getByRole('button', { name: '2 Episoden löschen' }));
    await waitFor(() => expect(commandCalls('edit')).toEqual([{ op: 'delete', dataset: W, meta_digest: `d-${W}`, episodes: [0, 2] }]));
  });

  it('the quick pick „Alle mit Hinweisen" fills the hinted episodes', async () => {
    await openPlayerView();
    fireEvent.click(screen.getByRole('button', { name: new RegExp(COPY.tools.deleteEpisodes) }));
    const dlg = await screen.findByRole('dialog');
    fireEvent.click(within(dlg).getByText('Alle mit Hinweisen (1)'));
    expect(within(dlg).getByPlaceholderText(COPY.tool.placeholder).value).toBe('2');
  });

  it('split: the preview of both parts, the name checks, the split sent with its name and namespace', async () => {
    world.local.push(local(`${OWN}/omx_f_besetzt`));
    world.sync[`${OWN}/omx_f_besetzt`] = { state: 'local' };
    await openPlayerView();
    fireEvent.click(screen.getByRole('button', { name: new RegExp(COPY.tools.split) }));
    const dlg = await screen.findByRole('dialog');
    fireEvent.change(within(dlg).getByPlaceholderText(COPY.tool.placeholder), { target: { value: '2' } });
    // V2-11: no display name → the task part („W"), never „omx_f_w Teil 2" (omx_f_omx_f_…)
    const nameInput = within(dlg).getByDisplayValue('W Teil 2');
    expect(dlg.textContent).toContain(COPY.tool.splitKeeps);
    expect(dlg.textContent).toContain('1 Episode: 2');
    fireEvent.change(nameInput, { target: { value: '' } });
    expect(dlg.textContent).toContain(COPY.tool.errNoName);
    fireEvent.change(nameInput, { target: { value: 'besetzt' } });
    expect(dlg.textContent).toContain(COPY.tool.errNameExists);
    fireEvent.change(nameInput, { target: { value: 'Würfel Teil 2' } });
    fireEvent.click(within(dlg).getByRole('button', { name: COPY.tool.splitButton }));
    await waitFor(() => expect(commandCalls('edit')).toEqual([{
      op: 'split', dataset: W, meta_digest: `d-${W}`, episodes: [1], new_name: 'Würfel Teil 2', owner_ns: OWN,
    }]));
  });

  it('the progress dialog follows the job on daten_state (pending steps are an outline circle) and ends with a toast', async () => {
    await openPlayerView();
    key('Delete');
    await waitFor(() => expect(document.querySelector('.dat-ep-row[data-episode="0"]').className).toContain('dat-marked'));
    fireEvent.click(screen.getByRole('button', { name: COPY.player.deleteMarked }));
    const confirm = await screen.findByRole('dialog');
    expect(confirm.textContent).toContain('Bild und Daten der übrigen Episoden bleiben unverändert.');
    fireEvent.click(within(confirm).getByRole('button', { name: '1 Episode löschen' }));
    await waitFor(() => expect(commandCalls('edit')).toHaveLength(1));
    act(() => setDaten({ jobs: [{ job_id: 'job-1', op: 'delete', state: 'running', datasets: [W], outputs: [W], stage: 'copy', done: 1, total: 3, unit: 'steps' }] }));
    const prog = await screen.findByTestId('dat-progress');
    expect(prog.textContent).toContain(COPY.progress.deleteTitle);
    expect([...prog.querySelectorAll('[data-step-state]')].map((li) => li.getAttribute('data-step-state'))).toEqual(['done', 'now', 'pending']);
    expect(prog.querySelector('[data-step-state="pending"] [data-icon="stepPending"]')).not.toBeNull();
    // locked: Esc does not close it
    expect(prog.getAttribute('role')).toBe('dialog');
    fireEvent.keyDown(prog, { key: 'Escape' });
    expect(screen.getByTestId('dat-progress')).toBeInTheDocument();
    act(() => setDaten({ jobs: [{ job_id: 'job-1', op: 'delete', state: 'done', datasets: [W], outputs: [W], stage: null, done: 3, total: 3, unit: 'steps' }] }));
    await waitFor(() => expect(screen.queryByTestId('dat-progress')).toBeNull());
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith('1 Episode gelöscht.', expect.anything()));
  });

  // V2-5: the toast is decided by the state AFTER the edit — the mockup's
  // „… Lade den Datensatz hoch, damit das Training die neue Version nutzt." with
  // „Jetzt hochladen" for a dataset whose hub copy is now behind.
  async function deleteFirstEpisode() {
    key('Delete');
    fireEvent.click(await screen.findByRole('button', { name: COPY.player.deleteMarked }));
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: '1 Episode löschen' }));
    await waitFor(() => expect(commandCalls('edit')).toHaveLength(1));
  }
  const finishJob = () => act(() => setDaten({ jobs: [{ job_id: 'job-1', op: 'delete', state: 'done', datasets: [W], outputs: [W], stage: null, done: 3, total: 3, unit: 'steps' }] }));
  const actionToast = () => toast.success.mock.calls.find(([body]) => typeof body === 'function');
  const UPLOAD_TOAST = '1 Episode gelöscht. Lade den Datensatz hoch, damit das Training die neue Version nutzt.';

  it('an uploaded (current) dataset: the robot re-reads it as changed → the upload toast with „Jetzt hochladen" (V2-5)', async () => {
    await openPlayerView();
    await deleteFirstEpisode();
    // what the robot answers once the edit is done
    world.local = [local(W, { total_episodes: 2, meta_digest: 'd-after' })];
    world.sync = { [W]: { state: 'changed', head: `head-${W}` } };
    world.summaries[W] = summary(W, 2, { meta_digest: 'd-after' });
    finishJob();
    await waitFor(() => expect(actionToast()).toBeDefined());
    const [body, opts] = actionToast();
    const view = render(body({ id: 't1' }));
    expect(view.container.textContent).toContain(UPLOAD_TOAST);
    expect(within(view.container).getByRole('button', { name: COPY.toast.uploadAction })).toBeInTheDocument();
    expect(opts).toEqual({ duration: 8000 });
    fireEvent.click(within(view.container).getByRole('button', { name: COPY.toast.uploadAction }));
    const dlg = await screen.findByRole('dialog');
    await within(dlg).findByText(fill(COPY.upload.newTitle, { name: 'omx_f_w' }));
  });

  it('the re-read did not land: an uploaded dataset is still judged changed (an edit always changes it here)', async () => {
    await openPlayerView();
    await deleteFirstEpisode();
    const realFetch = global.fetch;
    global.fetch = vi.fn((url) => (String(url).includes('/library')
      ? Promise.resolve({ ok: false, status: 502, headers: { get: () => null }, json: () => Promise.reject(new Error('x')) })
      : realFetch(url)));
    finishJob();
    await waitFor(() => expect(actionToast()).toBeDefined());
    const view = render(actionToast()[0]({ id: 't2' }));
    expect(view.container.textContent).toContain(UPLOAD_TOAST);
  });

  async function plainToastAfter(after, head) {
    world.local = [local(W, { total_episodes: 2, meta_digest: 'd-after' })];
    world.sync = { [W]: { state: after, head } };
    world.summaries[W] = summary(W, 2, { meta_digest: 'd-after' });
    finishJob();
    await waitFor(() => expect(toast.success).toHaveBeenCalledWith('1 Episode gelöscht.', expect.anything()));
    expect(actionToast()).toBeUndefined();
  }

  it('only here (local): the plain toast', async () => {
    world.sync = { [W]: { state: 'local', head: null } };
    await openPlayerView();
    await deleteFirstEpisode();
    await plainToastAfter('local', null);
  });

  it('a newer hub copy edited anyway (now both sides changed): the plain toast — nothing invites a plain upload', async () => {
    world.sync = { [W]: { state: 'newer', head: 'h' } };
    const { store } = await openPlayerView();
    key('Delete');
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: COPY.newer.anyway }));
    await waitFor(() => expect(store.getState().editDataset.marks[W].indices).toEqual([0]));
    fireEvent.click(await screen.findByRole('button', { name: COPY.player.deleteMarked }));
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: '1 Episode löschen' }));
    await waitFor(() => expect(commandCalls('edit')).toHaveLength(1));
    await plainToastAfter('conflict', 'h');
  });

  it('a failed job: its German message, the dialog closes', async () => {
    await openPlayerView();
    key('Delete');
    fireEvent.click(await screen.findByRole('button', { name: COPY.player.deleteMarked }));
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: '1 Episode löschen' }));
    await waitFor(() => expect(commandCalls('edit')).toHaveLength(1));
    act(() => setDaten({ jobs: [{ job_id: 'job-1', op: 'delete', state: 'failed', datasets: [W], outputs: [], stage: null, done: 0, total: 3, unit: 'steps', code: 'verify_failed', message: 'Das Ergebnis der Bearbeitung war nicht in Ordnung. Der Datensatz wurde nicht verändert.' }] }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith('Das Ergebnis der Bearbeitung war nicht in Ordnung. Der Datensatz wurde nicht verändert.'));
    expect(screen.queryByTestId('dat-progress')).toBeNull();
  });

  it('stale (R-9): the robot\'s sentence, the dataset re-read, the marks dropped with marks.cleared', async () => {
    const STALE = 'Der Datensatz hat sich inzwischen geändert. Lade ihn neu und markiere erneut.';
    mockCommand = makeCommand({ edit: () => ({ ok: false, code: 'stale', message: STALE, result: {} }) });
    const { store } = await openPlayerView();
    key('Delete');
    await waitFor(() => expect(store.getState().editDataset.marks[W].indices).toEqual([0]));
    // another browser deleted an episode meanwhile: a new version
    world.local = [local(W, { total_episodes: 2, meta_digest: 'd-new' })];
    world.summaries[W] = summary(W, 2, { meta_digest: 'd-new' });
    fireEvent.click(screen.getByRole('button', { name: COPY.player.deleteMarked }));
    fireEvent.click(within(await screen.findByRole('dialog')).getByRole('button', { name: '1 Episode löschen' }));
    await waitFor(() => expect(toast.error).toHaveBeenCalledWith(STALE));
    await waitFor(() => expect(document.querySelectorAll('.dat-ep-row').length).toBe(2));
    await waitFor(() => expect(store.getState().editDataset.marks[W]).toBeUndefined());
    expect(toast).toHaveBeenCalledWith(COPY.marks.cleared, expect.anything());
  });

  // V2-15: the banners and the newerWarn dialog name the counts and dates the
  // mockup shows — from the robot's hubstate (the library lists a local
  // dataset's hub entry without numbers); without it, the sentence without them.
  const HUB_AT = '2026-10-05T08:15:00Z';
  const withHubState = (state, n = 11) => {
    world.hubstate = (hid) => ({
      v: 1, id: hid, sync: { state, reason: null },
      hub: { exists: true, private: false, head: 'h', last_modified: HUB_AT, total_episodes: n, duration_s: 220 },
      local: { total_episodes: 3 }, new_repo_private: false,
    });
  };

  it('the newer banner: „(11 Episoden, <date>)"; the newerWarn dialog: the bold count, its date, „Hier sind es 3."', async () => {
    world.sync = { [W]: { state: 'newer', head: 'h' } };
    world.local = [local(W, { total_episodes: 3, display_name: 'Würfel' })];
    withHubState('newer');
    await openPlayerView();
    const banner = document.querySelector('[data-banner="newer"]');
    await waitFor(() => expect(banner.textContent).toContain(fill(COPY.banner.newer, { n: 11, date: fmtDate(HUB_AT) })));
    key('Delete');
    const dlg = await screen.findByRole('dialog');
    expect(dlg.textContent).toContain(`Auf Hugging Face liegt eine neuere Version von „Würfel“: 11 Episoden (${fmtDate(HUB_AT)}). Hier sind es 3.`);
    expect(within(dlg).getByText('11 Episoden').tagName).toBe('B');
  });

  it('the changed banner: „Das Training nutzt noch die alte Version (10 Episoden)."', async () => {
    world.sync = { [W]: { state: 'changed', head: 'h' } };
    withHubState('changed', 10);
    await openPlayerView();
    await waitFor(() => expect(document.querySelector('[data-banner="changed"]').textContent).toContain(fill(COPY.banner.changed, { n: 10 })));
  });

  it('hubstate unavailable: the banner without numbers, never „–"', async () => {
    world.sync = { [W]: { state: 'newer', head: 'h' } };
    world.hubstate = () => ({ v: 1, sync: { state: 'unknown', reason: 'unreachable' }, hub: null, local: {} });
    await openPlayerView();
    const banner = document.querySelector('[data-banner="newer"]');
    await waitFor(() => expect(requestsHubstate()).toBeGreaterThan(0));
    await act(async () => { await Promise.resolve(); });
    expect(banner.textContent).toContain(COPY.banner.newerShort);
    expect(banner.textContent).not.toMatch(/\(–|– Episoden|Episoden, –/);
  });

  it('a NEWER hub copy: marking asks first („Trotzdem hier bearbeiten" goes on, once)', async () => {
    world.sync = { [W]: { state: 'newer', head: 'h' } };
    const { store } = await openPlayerView();
    expect(document.querySelector('[data-banner="newer"]')).not.toBeNull();
    key('Delete');
    const dlg = await screen.findByRole('dialog');
    expect(dlg.textContent).toContain(COPY.newer.title);
    fireEvent.click(within(dlg).getByRole('button', { name: COPY.newer.anyway }));
    await waitFor(() => expect(store.getState().editDataset.marks[W].indices).toEqual([0]));
    key('Delete');
    await waitFor(() => expect(store.getState().editDataset.marks[W].indices).toEqual([]));
    expect(screen.queryByRole('dialog')).toBeNull();
  });

  it('a partner\'s dataset: „Hochladen" in the tools is aria-disabled and explains itself', async () => {
    const P = `${PARTNER}/omx_f_p`;
    world.local = [local(P)];
    world.sync = { [P]: { state: 'unknown', reason: 'not_visible' } };
    world.summaries[P] = summary(P, 2);
    const store = makeStore();
    store.dispatch(openPlayer(P));
    render(wrap(store, <DatenPage />));
    await screen.findByText(COPY.player.eyebrow);
    const up = within(screen.getByRole('toolbar', { name: COPY.tools.label })).getByRole('button', { name: new RegExp(COPY.tools.upload) });
    expect(up.getAttribute('aria-disabled')).toBe('true');
    fireEvent.click(up);
    expect(toast).toHaveBeenCalledWith('Nur Max Weber kann diesen Datensatz hochladen: Er gehört zum Hugging-Face-Konto von Max Weber.', expect.anything());
  });

  it('„Zusammenführen" in the tools hands the dataset to the library\'s merge mode (§G13)', async () => {
    await openPlayerView();
    fireEvent.click(within(screen.getByRole('toolbar', { name: COPY.tools.label })).getByRole('button', { name: new RegExp(COPY.tools.merge) }));
    await screen.findByRole('region', { name: COPY.merge.title });
    expect(document.querySelector(`[data-id="${W}"] .dat-selbox`).getAttribute('aria-pressed')).toBe('true');
  });
});

describe('the render invariant (§F2, §G12, AC-B3)', () => {
  it('100 driver frames: the time and frame move, PlayerView, Stage, Transport, JointCharts and EpisodeList render 0 times', async () => {
    setRenderProbeForTests(true);
    await openPlayerView();
    await waitFor(() => expect(sceneVideo()).not.toBeNull());
    await waitFor(() => expect(sceneVideo().__rvfc).toBeTruthy());
    key('Space');
    await screen.findByRole('button', { name: COPY.player.pause });
    // let the effects after play settle
    await act(async () => { await Promise.resolve(); });
    const before = probeCounts();
    for (let k = 1; k <= 100; k += 1) frame(sceneVideo(), k % 50, 1000 + k * 16);
    expect(frameText()).toBe(`Bild ${(100 % 50) + 1} / 60`);
    frame(sceneVideo(), 37, 9999);
    expect(frameText()).toBe('Bild 38 / 60');
    const counts = probeCounts();
    ['PlayerView', 'Stage', 'Transport', 'JointCharts', 'EpisodeList'].forEach((name) => {
      expect(`${name}: ${counts[name] - before[name]}`).toBe(`${name}: 0`);
    });
  });

  it('daten_state messages for other datasets do not re-render the player', async () => {
    setRenderProbeForTests(true);
    await openPlayerView();
    await act(async () => { await Promise.resolve(); });
    act(() => setDaten({ busy: [] }));
    await act(async () => { await Promise.resolve(); });
    const before = probeCounts();
    for (let k = 0; k < 10; k += 1) {
      act(() => setDaten({ busy: [{ id: `${OWN}/omx_f_other`, kind: 'upload' }], seq: k }));
    }
    const counts = probeCounts();
    ['PlayerView', 'Stage', 'Transport', 'JointCharts', 'EpisodeList'].forEach((name) => {
      expect(`${name}: ${counts[name] - before[name]}`).toBe(`${name}: 0`);
    });
  });
});
