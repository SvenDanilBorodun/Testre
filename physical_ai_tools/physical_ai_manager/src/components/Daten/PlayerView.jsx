// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// „Episoden ansehen" (the approved mockup's player, spec §F): the dataset's
// summary and episode list, the dark stage with every camera and the 3D twin
// on ONE frame-accurate clock, the transport and timeline, the hints, the
// details, the joint charts and the keys. Marks belong to the version of the
// dataset they were made on (R-9): a summary with another `meta_digest` drops
// them and says so once.
//
// The render invariant (§F2, §J.B): this view re-renders on an episode switch,
// play/pause, speed, marks and its own controls — never per video frame; the
// clock moves the DOM through refs (Transport, Scrubber, JointCharts) and the
// twin reads its pose from `poseSource`.
//
// When the open dataset cannot be viewed or edited right now (T2-2) — it is
// being recorded (`live`), a session into it ended unfinished (`crashed`) or it
// turned unreadable (`broken`) — the player shows what its card shows: the
// card's sentence and the card's actions, and neither the tools, the sync
// banners („Hier geändert … Jetzt hochladen"), the episodes nor the keys. It
// asks for no summary meanwhile (the robot answers 409 for such a dataset).

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useDispatch, useSelector, useStore } from 'react-redux';
import Icon from '../icons/Icon';
import { Key } from '../sucher';
import SyncBadge from './SyncBadge';
import ToolsBar from './ToolsBar';
import SyncBanners from './SyncBanners';
import EpisodeList from './EpisodeList';
import Stage from './Stage';
import Transport from './Transport';
import HintsPanel from './HintsPanel';
import DetailsPanel from './DetailsPanel';
import JointCharts from './JointCharts';
import KeysLegend from './KeysLegend';
import { LEADER_COLOR } from './theme';
import { toastWarn } from './datenToasts';
import { releasePointerFocus } from '../Record/ActionBar';
import COPY from '../../features/editDataset/datenCopy';
import { clearMarks, selectMarks, toggleMark } from '../../features/editDataset/editDatasetSlice';
import { countRender } from '../../features/editDataset/renderProbe';
import useEpisodePlayer from '../../features/editDataset/hooks/useEpisodePlayer';
import { driverCamera, orderCameras } from '../../features/editDataset/model/labels';
import { frameAt, lastFrame, shiftTarget, stepTarget } from '../../features/editDataset/model/playerClock';
import { fill } from '../../features/editDataset/model/format';
import { hubLink, keepBothTip, trainingBlock } from '../../features/editDataset/model/cardModel';

const EMPTY = Object.freeze([]);

/** The card kinds the player cannot show its dataset in (T2-2). */
export const PLAYER_BLOCKED_KINDS = Object.freeze(['live', 'crashed', 'broken', 'unreadable']);
const isBlocked = (kind) => PLAYER_BLOCKED_KINDS.includes(kind);
const REFRESHING = Object.freeze({ kind: 'refreshing' });

/**
 * What the player shows next, from what it showed (`shown`: {kind, reread})
 * and the card's kind now (T2-2). A blocked player opens again only after the
 * robot's re-read (the card's „Wird aktualisiert …" phase, T-1 a): the busy
 * change that ends a recording renders once with the reply from BEFORE it,
 * whose entry may still read `ok`. Pure; returns `shown` itself when nothing
 * changes.
 */
export function nextPlayerShown(shown, kind) {
  if (kind === 'refreshing') {
    return isBlocked(shown.kind) && !shown.reread ? { kind: shown.kind, reread: true } : shown;
  }
  if (isBlocked(kind)) return shown.kind === kind && !shown.reread ? shown : { kind, reread: false };
  // (An unreadable dataset's next answer IS the re-read.)
  if (isBlocked(shown.kind) && shown.kind !== 'unreadable' && !shown.reread) return shown;
  return shown.kind === kind && !shown.reread ? shown : { kind, reread: false };
}

const BLOCKED_LOOK = Object.freeze({
  live: { tone: 'dat-sky', icon: 'info', text: () => COPY.player.live },
  unreadable: { tone: 'dat-sky', icon: 'info', text: () => COPY.card.unreadable },
  refreshing: { tone: 'dat-sky', icon: 'loading', spin: true, text: () => COPY.card.refreshing },
});

/**
 * The card's state in place of the player: its sentence and its actions (a
 * live card has none; a blocked player whose card waits for its re-read shows
 * „Wird aktualisiert …" until the robot's answer says what it is now).
 */
function PlayerBlocked({ model, onAction }) {
  const look = BLOCKED_LOOK[model.kind] || null;
  const actions = look ? EMPTY : (model.actions || EMPTY);
  return (
    <div className={`dat-banner ${look ? look.tone : 'dat-danger'}`} role="status" data-player-state={model.kind}>
      <Icon name={look ? look.icon : 'failed'} size={16} className={look && look.spin ? 'animate-spin' : undefined} />
      <span className="dat-grow">{look ? look.text() : model.hint.text}</span>
      {actions.map((a) => (
        <button
          key={a.id}
          type="button"
          className={a.variant === 'danger' ? 'dat-btn dat-btn-sm dat-btn-danger' : 'dat-btn dat-btn-sm'}
          disabled={!!a.disabled}
          title={a.title || undefined}
          data-action={a.id}
          onClick={(e) => { releasePointerFocus(e); onAction(a.id); }}
        >
          {a.icon ? <Icon name={a.icon} size={16} /> : null}
          {a.label}
        </button>
      ))}
    </div>
  );
}

/** Should a window keydown reach the player (spec §F4)? */
export function playerKeyAllowed(e, blocked) {
  if (blocked) return false;
  if (e.altKey || e.ctrlKey || e.metaKey) return false;
  const t = e.target;
  if (t && t.closest) {
    if (t.closest('input, textarea, select, [contenteditable=""], [contenteditable="true"]')) return false;
    if (t.closest('[role="dialog"], [role="menu"]')) return false;
  }
  return true;
}

function PlayerView({
  card, hubFacts = null, model, api, connected, hfOff, keysBlocked, newerAcked, actions,
}) {
  countRender('PlayerView');
  const dispatch = useDispatch();
  const store = useStore();
  const id = card.id;
  const entry = card.local;
  const digest = entry ? entry.meta_digest : '';
  const [shownState, setShownState] = useState(() => ({ kind: model.kind, reread: false }));
  const shown = nextPlayerShown(shownState, model.kind);
  if (shown !== shownState) setShownState(shown);
  const blocked = isBlocked(shown.kind);
  // Only a whole dataset has a summary; the robot answers 409 for one that is
  // recorded or was left unfinished — also while the card still waits for its
  // re-read („Wird aktualisiert …"), so nothing asks before the state is known.
  const summarizable = !blocked && !!entry && entry.state === 'ok';

  // ---- the summary (reloaded whenever the dataset's version changes) -------
  const [summary, setSummary] = useState({ status: 'loading', data: null, digest: null });
  const [reload, setReload] = useState(0);
  useEffect(() => {
    if (!summarizable) return undefined;
    let cancelled = false;
    setSummary((s) => (s.digest === digest && s.status === 'ready' ? s : { status: 'loading', data: null, digest }));
    api.fetchSummary(id).then((data) => {
      if (!cancelled) setSummary({ status: 'ready', data, digest });
    }).catch(() => {
      if (!cancelled) setSummary({ status: 'error', data: null, digest });
    });
    return () => { cancelled = true; };
  }, [api, id, digest, reload, summarizable]);
  const sum = summary.data;
  const sumDigest = sum ? sum.meta_digest : null;

  // R-9: marks made on another version of the dataset are dropped, once.
  useEffect(() => {
    if (!sumDigest) return;
    const stored = store.getState().editDataset?.marks?.[id];
    if (stored && stored.digest !== sumDigest && stored.indices.length) {
      dispatch(clearMarks(id));
      toastWarn(COPY.marks.cleared);
    }
  }, [sumDigest, id, store, dispatch]);
  const marks = useSelector(selectMarks(id, sumDigest)) || EMPTY;

  // ---- the open episode ----------------------------------------------------
  const episodes = (sum && sum.episodes) || EMPTY;
  const [ep, setEp] = useState(0);
  useEffect(() => { setEp((e) => Math.min(e, Math.max(0, episodes.length - 1))); }, [episodes.length]);
  const epInfo = episodes[ep] || null;
  const fps = Number((sum && sum.fps) || (entry && entry.fps) || 30);
  const length = epInfo ? Math.max(1, Number(epInfo.length) || 1) : 1;
  const durationS = epInfo ? Number(epInfo.duration_s) || length / fps : 0;
  const episodeKey = `${sumDigest}:${ep}`;
  const { engine, playing, speed, setSpeed, videoRef } = useEpisodePlayer({ fps, length, episodeKey });

  const [view, setView] = useState('both');
  const [preset, setPreset] = useState('persp');
  const [onlyHints, setOnlyHints] = useState(false);

  // ---- the clip token ------------------------------------------------------
  const [token, setToken] = useState(() => api.peekDsToken(id));
  useEffect(() => {
    let cancelled = false;
    api.dsToken(id).then((t) => { if (!cancelled && t) setToken((cur) => cur || t); });
    return () => { cancelled = true; };
  }, [api, id]);
  // A refused token is re-minted; resolves whether that gave a new one (a
  // failed mint keeps the old, and a mint in the same second repeats it).
  const onTokenError = useCallback((used) => api.dsToken(id, true).then((t) => {
    if (!t || t === used) return false;
    setToken(t);
    return true;
  }), [api, id]);

  // ---- the episode's state/action (charts and the 3D twin) ----------------
  const [epData, setEpData] = useState(null);
  const dataRef = useRef({ data: null, key: '' });
  useEffect(() => {
    if (!sumDigest || !epInfo) return undefined;
    let cancelled = false;
    setEpData(null);
    dataRef.current = { data: null, key: '' };
    api.fetchEpisodeData(id, ep).then((data) => {
      if (cancelled) return;
      dataRef.current = { data, key: episodeKey };
      setEpData(data);
    }).catch(() => { /* the charts stay empty; the videos still play */ });
    return () => { cancelled = true; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [api, id, ep, sumDigest]);

  const poseSource = useCallback(() => {
    const { data, key } = dataRef.current;
    if (!data || !Array.isArray(data.state) || !data.state.length) return { version: 'none', pose: null, ghost: null };
    const i = Math.min(engine.getIdx(), data.state.length - 1);
    const names = data.names || {};
    return {
      version: `${key}:${i}`,
      pose: { names: names.state || [], positions: data.state[i] || [] },
      ghost: Array.isArray(data.action) && data.action[i]
        ? { names: names.action || [], positions: data.action[i], color: LEADER_COLOR }
        : null,
    };
  }, [engine]);

  // ---- cameras ---------------------------------------------------------------
  const cameras = useMemo(() => orderCameras(sum && sum.cameras), [sum]);
  const driver = useMemo(() => driverCamera(sum && sum.cameras), [sum]);
  const jointNames = (sum && sum.joints && sum.joints.state) || EMPTY;

  // ---- actions -----------------------------------------------------------------
  const selectEp = useCallback((i) => {
    setEp(() => Math.max(0, Math.min(episodes.length - 1, i)));
  }, [episodes.length]);
  const markToggle = useCallback((i) => {
    if (!sumDigest) return;
    actions.guardEdit(card, () => dispatch(toggleMark({ id, digest: sumDigest, index: i })));
  }, [actions, card, dispatch, id, sumDigest]);
  const hintIndices = useMemo(
    () => episodes.map((e, i) => ((e.hints || []).length ? i : -1)).filter((i) => i >= 0),
    [episodes],
  );
  const onTool = useCallback((what) => {
    switch (what) {
      case 'delete_tool':
      case 'split_tool':
        if (!sum) return;
        actions.guardEdit(card, () => actions.openTool(what === 'split_tool' ? 'split' : 'delete', {
          card, summary: sum, marks, hintIndices,
        }));
        return;
      case 'merge_with':
        actions.startMerge(id);
        return;
      default:
        actions.cardAction(what, card);
    }
  }, [actions, card, sum, marks, hintIndices, id]);
  const onBanner = useCallback((what) => actions.cardAction(what, card), [actions, card]);
  const onDeleteMarked = useCallback(() => {
    if (!sum || !marks.length) return;
    actions.guardEdit(card, () => actions.confirmDeleteMarked({ card, summary: sum, marks }));
  }, [actions, card, sum, marks]);

  const onToggleCurrentMark = useCallback(() => markToggle(ep), [markToggle, ep]);
  const onPrevEpisode = useCallback(() => selectEp(ep - 1), [selectEp, ep]);
  const onNextEpisode = useCallback(() => selectEp(ep + 1), [selectEp, ep]);
  const onToggleOnlyHints = useCallback(() => setOnlyHints((v) => !v), []);
  const onClearMarks = useCallback(() => dispatch(clearMarks(id)), [dispatch, id]);
  const onSeekSeconds = useCallback((t) => engine.seekFrame(frameAt(t, fps, length)), [engine, fps, length]);

  // ---- keys (spec §F4) -------------------------------------------------------
  const keyState = useRef({});
  keyState.current = {
    keysBlocked: keysBlocked || blocked, ep, episodes: episodes.length, fps, length, markToggle, selectEp,
  };
  useEffect(() => {
    const onKey = (e) => {
      const k = keyState.current;
      if (!playerKeyAllowed(e, k.keysBlocked)) return;
      let handled = true;
      switch (e.code) {
        case 'Space': engine.toggle(); break;
        case 'ArrowLeft':
          engine.seekFrame(e.shiftKey ? shiftTarget(engine.getIdx(), -5, k.fps, k.length) : stepTarget(engine.getIdx(), -1, k.length));
          break;
        case 'ArrowRight':
          engine.seekFrame(e.shiftKey ? shiftTarget(engine.getIdx(), 5, k.fps, k.length) : stepTarget(engine.getIdx(), 1, k.length));
          break;
        case 'ArrowUp': k.selectEp(k.ep - 1); break;
        case 'ArrowDown': k.selectEp(k.ep + 1); break;
        case 'Home': engine.seekFrame(0); break;
        case 'End': engine.seekFrame(lastFrame(k.length)); break;
        case 'Delete':
        case 'Backspace': k.markToggle(k.ep); break;
        default: handled = false;
      }
      if (handled) e.preventDefault();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [engine]);

  const syncState = card.sync ? card.sync.state : 'unknown';
  const link = hubLink(card);
  const ownerName = model.ownerName;

  return (
    <div className="dat-main" data-view="player">
      <div className="dat-pl-head">
        {/* A white key (§11, D31); Key gives a mouse click's focus back. */}
        <Key icon="back" className="dat-pl-back" onClick={() => actions.back()}>
          {COPY.player.back}
        </Key>
        <div className="dat-pl-title">
          <div className="dat-eyebrow">{COPY.player.eyebrow}</div>
          <h1 className="dat-title">{model.title}</h1>
          <div className="dat-pl-meta">
            <span className="dat-mono">{id}</span>
            {model.badge ? (
              <SyncBadge state={model.badge.state} reason={model.badge.reason} overlay={model.badge.overlay} ownerName={model.badge.ownerName} />
            ) : null}
            {ownerName ? <span className="dat-owner"><Icon name="users" size={13} />{fill(COPY.player.groupOwner, { name: ownerName })}</span> : null}
          </div>
        </div>
      </div>

      {blocked ? <PlayerBlocked model={isBlocked(model.kind) ? model : REFRESHING} onAction={onBanner} /> : (
        <>
          <ToolsBar
            markCount={marks.length}
            own={model.own}
            ownerName={ownerName}
            syncState={syncState}
            trainingBlock={trainingBlock(card)}
            hfOff={hfOff}
            onAction={onTool}
          />
          <SyncBanners
            syncState={syncState}
            hub={hubFacts}
            newerAcked={newerAcked}
            own={model.own}
            partnerNote={model.own ? null : fill(COPY.card.partnerNote, { name: ownerName })}
            hfOff={hfOff}
            keepBothTip={keepBothTip(card)}
            onAction={onBanner}
          />
        </>
      )}

      {!blocked && summary.status === 'error' ? (
        <div className="dat-state">
          <span>{COPY.http.generic}</span>
          <button type="button" className="dat-btn dat-btn-sm" onClick={(e) => { releasePointerFocus(e); setReload((r) => r + 1); }}>
            <Icon name="refresh" size={14} />
            {COPY.player.retry}
          </button>
        </div>
      ) : null}
      {!blocked && summary.status === 'loading' && !sum ? (
        <div className="dat-state"><Icon name="loading" className="animate-spin" />{COPY.player.loading}</div>
      ) : null}

      {!blocked && sum ? (
        <div className="dat-pl-grid">
          <EpisodeList
            summary={sum}
            entry={entry}
            current={ep}
            marks={marks}
            onlyHints={onlyHints}
            onToggleOnlyHints={onToggleOnlyHints}
            onSelect={selectEp}
            onToggleMark={markToggle}
            onClearMarks={onClearMarks}
            onDeleteMarked={onDeleteMarked}
            jointNames={jointNames}
          />
          <section className="dat-pl-main">
            <Stage
              engine={engine}
              videoRef={videoRef}
              cameras={cameras}
              driverIndex={driver ? driver.index : -1}
              token={token}
              episode={ep}
              onTokenError={onTokenError}
              view={view}
              onView={setView}
              preset={preset}
              onPreset={setPreset}
              connected={connected}
              poseSource={poseSource}
            >
              <Transport
                engine={engine}
                playing={playing}
                speed={speed}
                onSpeed={setSpeed}
                fps={fps}
                length={length}
                durationS={durationS}
                hints={epInfo ? epInfo.hints : EMPTY}
                jointNames={jointNames}
                marked={marks.includes(ep)}
                onToggleMark={onToggleCurrentMark}
                onPrevEpisode={onPrevEpisode}
                onNextEpisode={onNextEpisode}
              />
            </Stage>
            <div className="dat-info-row">
              <HintsPanel
                episode={ep}
                hints={epInfo ? epInfo.hints : EMPTY}
                jointNames={jointNames}
                durationS={durationS}
                onSeekSeconds={onSeekSeconds}
              />
              <DetailsPanel summary={sum} episode={ep} link={link} />
            </div>
            <JointCharts
              engine={engine}
              data={epData}
              names={jointNames}
              length={length}
              fps={fps}
              durationS={durationS}
              hints={epInfo ? epInfo.hints : EMPTY}
            />
            <KeysLegend />
          </section>
        </div>
      ) : null}
    </div>
  );
}

export default React.memo(PlayerView);
