/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// Vormachen overlay (hand and leader mode): renders the useTeachSession state machine as a
// full-screen dialog readable from a metre away, uploads kept takes, stores
// captured Positionen/Ziele in the document, and offers the home glide ONCE
// at „Fertig". Every service call and every key rule lives in the hook.
//
// It is ONE focused window per kind (owner decision D1): „Bewegung vormachen"
// (Space records, F frees — and the review), „Position vormachen" (P, F) or
// „Ziel vormachen" (Z, F). The buttons it renders and enables ask the same
// predicate the hook's keys do (teachGates.js::teachKeyOffered), and its list
// only takes its own kind — except the Ziel window's „Als Position speichern"
// answer, which stores a Position (owner decision D3).
//
// „The document" is an asset document (sammlung/assetDocument.js): a Blockly
// workspace or a Python/Java program (owner decision O4). Captures go into its
// Ziele store, automatic names skip the names the program pins itself, a
// rename rewrites the program, and „Als Programm einfügen" builds blocks or
// writes lines directly below the student's cursor line, checked by
// codeInsert.js, with a toast that says where. Without a cursor nothing is
// written: the lines go to the clipboard (owner decision R3-O4), one per line
// and ending with a line break; pasted back into the program as they are,
// they land like „Einfügen" (code/vormachenClipboard.js, owner decision R4-O1).
//
// The window is content-sized and framed orange like the studio's real-robot
// mode (owner decision R0-5); its header carries the static mode badge
// („ECHTER ROBOTER", no run state — ModeBadge.jsx). Per state it shows only what the student
// can do next: the Bewegung window's record button is red, a take shows a
// REC pill with its time to TEACH_RECORD_MAX_S, the review („Bewegung
// prüfen") hides the action row and makes „Behalten" the filled button, and
// the summary's filled button is „Als Programm einfügen". What a key or a
// button does is still decided by teachKeyOffered + teachActionCells alone.
//
// Two rules here carry weight of their own:
//   * No name is ever asked while the arm is limp: a capture/take gets an
//     automatic name on the key press, and ✎ is enabled only while the arm is
//     locked (fest, abschluss, or pruefen with a confirmed re-lock).
//   * Keyboard focus never sits on a mouse-clicked button: every control's
//     pointerup hands focus back to the container, because an unprevented
//     Space re-activates a focused button (measured) — and the hook ignores
//     keys on interactive targets so a Tab-focused button still works.

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useSelector } from 'react-redux';
import toast from 'react-hot-toast';
import ROSLIB from 'roslib';
import rosConnectionManager from '../../../utils/rosConnectionManager';
import { usePiMode } from '../../../utils/piMode';
import * as workflowApi from '../../../services/workflowApi';
import { compactTrajectoryPoints } from '../../../utils/trajectoryCompact';
import { useRosServiceCaller } from '../../../hooks/useRosServiceCaller';
import { selectTrajectoryList } from '../../../features/workshop/studioAssetsSlice';
import { DE, formatDe } from '../blocks/messages_de';
import { CODE_DE, formatCode } from '../code/codeMessagesDe';
import { rememberVormachenCopy, vormachenClipboardText } from '../code/vormachenClipboard';
import { useHomeGlide } from '../HomeGlidePrompt';
import { nextAutoName, sanitizeDestinationNameInput } from '../sammlung/destinationStore';
import { renameRecording } from '../sammlung/assetCommands';
import { assetDocumentOf } from '../sammlung/assetDocument';
import { formatMmDe, formatSecondsDe } from '../sammlung/format';
import { analyzeTake, applyCleanup } from '../../../utils/recordingCleanup';
import useTeachSession, { classifyTeachKey } from './useTeachSession';
import { createTeachSounds } from './teachSounds';
import ReviewStrip from './ReviewStrip';
import LeaderActivationGate from './LeaderActivationGate';
import {
  TEACH_KIND_ICON, TEACH_KIND_LABEL_DE, TEACH_RECORD_MAX_S, isTeachKind, teachKeyOffered, teachLeaderStatus,
  teachLeaderStatusNoticeDe,
} from './teachGates';
import Icon from '../../icons/Icon';
import RobotGlyph from '../../icons/RobotGlyph';
import ModeBadge from '../ModeBadge';
import { formatCmDe, isZielTouchTooHigh, zielTouchHeightAboveTableMm } from './zielTouch';
import {
  buildProgramBlocks, buildProgramSteps, makeGripperStateOf, placeGripperState,
} from './insertProgram';

// Puts a program's lines on the clipboard, one per line and ending with a
// line break (a paste anywhere never joins two statements — review round 4,
// mc2), and remembers them for the editor's paste (vormachenClipboard.js);
// false when the browser offers no clipboard (or refuses it).
async function copyLines(language, lines) {
  try {
    const clip = typeof navigator !== 'undefined' ? navigator.clipboard : null;
    if (!clip || typeof clip.writeText !== 'function') return false;
    await clip.writeText(vormachenClipboardText(lines));
    rememberVormachenCopy(language, lines);
    return true;
  } catch (_) {
    return false;
  }
}

// The cloud keeps at most 16 recording rows per workflow (SQL prune cap).
export const TEACH_TRAJECTORY_SLOTS = 16;
const SLOTS_LOW_FROM = 14;
const NOT_SIGNED_IN_DE = 'Nicht angemeldet — Speichern nicht möglich.';
const INSERT_FAILED_DE = 'Die Blöcke konnten nicht eingefügt werden.';
const COLLISION_BUTTON_SELECTOR =
  '[role="alertdialog"][aria-label="Kollision erkannt"] button:not([disabled])';
const FOCUSABLE_SELECTOR =
  'button:not([disabled]), input:not([disabled]), [href], [tabindex]:not([tabindex="-1"])';

const STATE_LINE = {
  fest: DE.TEACH_STATE_LOCKED,
  frei: DE.TEACH_STATE_FREE,
  aufnahme: DE.TEACH_STATE_REC,
  pruefen: DE.TEACH_STATE_REVIEW,
  vorschau: DE.TEACH_STATE_REVIEW,
  abschluss: DE.TEACH_STATE_DONE,
  bereit: DE.TEACH_STATE_LEADER_READY,
};

// The hint under the state line, per window kind and state. Each names only
// the keys its window offers.
const HINT_LINE = Object.freeze({
  recording: {
    fest: DE.TEACH_HINT_LOCKED,
    frei: DE.TEACH_HINT_FREE,
    aufnahme: DE.TEACH_HINT_REC,
    abschluss: DE.TEACH_HINT_DONE,
  },
  pose: {
    fest: DE.TEACH_HINT_LOCKED_POSE,
    frei: DE.TEACH_HINT_FREE_POSE,
    abschluss: DE.TEACH_HINT_DONE,
  },
  ziel: {
    fest: DE.TEACH_HINT_LOCKED_ZIEL,
    frei: DE.TEACH_HINT_FREE_ZIEL,
    abschluss: DE.TEACH_HINT_DONE,
  },
});

const LEADER_HINT_LINE = Object.freeze({
  recording: {
    bereit: DE.TEACH_HINT_LEADER,
    aufnahme: DE.TEACH_HINT_LEADER_REC,
    abschluss: DE.TEACH_HINT_DONE,
  },
  pose: { bereit: DE.TEACH_HINT_LEADER_POSE, abschluss: DE.TEACH_HINT_DONE },
  ziel: { bereit: DE.TEACH_HINT_LEADER_ZIEL, abschluss: DE.TEACH_HINT_DONE },
});

function mmss(seconds) {
  const s = Math.max(0, Math.floor(Number(seconds) || 0));
  return `${String(Math.floor(s / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`;
}

function messageOf(err) {
  if (!err) return '';
  if (typeof err === 'string') return err;
  return String(err.detail || err.message || '');
}

/**
 * ✎ is allowed only while the arm is locked — never while it is limp or moving.
 * Leader mode: the follower stays torqued, so every state but `aufnahme`.
 */
export function teachRenameEnabled(state, relock, mode = 'hand') {
  if (mode === 'leader') return state !== 'aufnahme';
  return state === 'fest' || state === 'abschluss' || (state === 'pruefen' && relock !== 'failed');
}

/** The slot line under the review: null, or the German warning. */
export function teachSlotsLine(used) {
  if (used >= TEACH_TRAJECTORY_SLOTS) return DE.TEACH_SLOTS_FULL;
  if (used >= SLOTS_LOW_FROM) return formatDe(DE.TEACH_SLOTS_LOW, TEACH_TRAJECTORY_SLOTS - used);
  return null;
}

/** The German meta line of one „In dieser Runde" row. */
export function teachListMeta(item) {
  if (item.kind === 'recording') {
    const status = item.status === 'saved' ? DE.TEACH_LIST_SAVED
      : item.status === 'failed' ? DE.TEACH_LIST_FAILED
        : DE.TEACH_LIST_SAVING;
    return formatDe(DE.TEACH_LIST_RECORDING_META, formatSecondsDe(Number(item.durationS) || 0), status);
  }
  if (item.kind === 'pose') {
    const meta = formatDe(DE.TEACH_LIST_POSE_META, formatMmDe(item.z));
    // „Greifer merken": the captured gripper state, only when it is known.
    if (item.gripper === 'open') return `${meta} · ${DE.TEACH_GRIPPER_OPEN}`;
    if (item.gripper === 'closed') return `${meta} · ${DE.TEACH_GRIPPER_CLOSED}`;
    return meta;
  }
  return formatDe(DE.TEACH_LIST_PLACE_META, formatMmDe(item.x), formatMmDe(item.y), DE.CARD_SOURCE_TOUCH);
}

/**
 * Which of the four action buttons (Space, F, P, Z) is ENABLED now. Every
 * cell is ANDed with the kind contract (teachGates.js::teachKeyOffered, the
 * session's own gate), so a key the window does not offer is never enabled —
 * even should its button ever be rendered (the grid renders only offered
 * ones). `canStartNew`: online and the leader status known (R7); the stop /
 * cancel / re-lock cells need only `online`.
 */
export function teachActionCells({
  kind, mode, state, relock, online, canStartNew,
}) {
  const offered = (key) => teachKeyOffered({ kind, mode, key });
  const stateCell = mode === 'leader' ? {
    space: (canStartNew && state === 'bereit') || (online && state === 'aufnahme'),
    f: false,
    p: canStartNew && state === 'bereit',
    z: canStartNew && state === 'bereit',
  } : {
    space: (canStartNew && ['fest', 'frei'].includes(state))
      || (online && ['countdown', 'aufnahme'].includes(state)),
    f: (canStartNew && state === 'fest')
      || (online && (['countdown', 'frei', 'aufnahme'].includes(state)
        || (state === 'pruefen' && relock === 'failed'))),
    p: canStartNew && ['fest', 'frei'].includes(state),
    z: canStartNew && ['fest', 'frei'].includes(state),
  };
  return {
    space: offered('space') && stateCell.space,
    f: offered('f') && stateCell.f,
    p: offered('p') && stateCell.p,
    z: offered('z') && stateCell.z,
  };
}

/** A fresh take's clean-up: lead trimmed, the fall-onset end applied, pauses kept. */
export function defaultCleanupChoice(take, analysis) {
  const last = Math.max(0, (Array.isArray(take && take.points) ? take.points.length : 0) - 1);
  const suggested = analysis ? analysis.suggestedEndIndex : null;
  return {
    take, startIndex: 0, endIndex: suggested ?? last, compressPauses: false, fallTrim: suggested !== null,
  };
}

/** The rows a keep stores and a robot preview plays: clean-up BEFORE compaction. */
export function cleanedTakeRows(take, choice) {
  return compactTrajectoryPoints(applyCleanup(take.points, {
    trimLead: true,
    startIndex: choice.startIndex,
    endIndex: choice.endIndex,
    compressPauses: choice.compressPauses,
  }));
}

/** The rows are re-based, so the last time IS the duration. */
export function rowsDurationS(rows) {
  return rows.length ? rows[rows.length - 1][rows[0].length - 1] : 0;
}

function TeachOverlay({
  mode = 'hand', kind = null, onClose, workspace, assetDoc = null, accessToken, workflowId, robotType, caps = null,
  heartbeatOk, rsBridge, saveWorkflowNow, refetchTrajectories,
}) {
  const containerRef = useRef(null);
  const trajectoryList = useSelector(selectTrajectoryList);
  const collisionActive = useSelector((s) => !!(s.tasks && s.tasks.collision && s.tasks.collision.active));
  // The robot profile id: which robot the mode chip and the badge draw (none while unknown).
  const robotProfile = useSelector((s) => (s.tasks && s.tasks.taskStatus && s.tasks.taskStatus.robotProfile) || '');
  const { offerHomeGlide, homeGlideActive, afterHomeGlide } = useHomeGlide();
  const afterHomeGlideRef = useRef(afterHomeGlide);
  afterHomeGlideRef.current = afterHomeGlide;
  const { handGuide, recordControl, capturePose, replayMotion } = useRosServiceCaller();
  const services = useMemo(
    () => ({ handGuide, recordControl, capturePose, replayMotion }),
    [handGuide, recordControl, capturePose, replayMotion],
  );
  const sounds = useMemo(() => createTeachSounds(), []);
  useEffect(() => () => { try { sounds.dispose(); } catch (_) { /* ignore */ } }, [sounds]);

  // The document Vormachen writes into (sammlung/assetDocument.js): the
  // page's asset document — a Blockly workspace or a Python/Java program — or,
  // for a caller that hands a bare workspace, that workspace's document.
  const doc = useMemo(() => assetDocumentOf(assetDoc, workspace), [assetDoc, workspace]);
  const isCode = !!doc && doc.kind === 'code';

  // Latest values for callbacks that outlive a render (uploads, the hook).
  const latest = useRef({});
  latest.current = {
    accessToken, workflowId, robotType, saveWorkflowNow, refetchTrajectories, doc, onClose, caps, kind,
  };

  // „In dieser Runde". The ref is written synchronously, so two keeps inside
  // one tick still get „Bewegung 1" and „Bewegung 2".
  const [items, setItems] = useState([]);
  const itemsRef = useRef([]);
  const keySeq = useRef(0);
  const updateItems = useCallback((fn) => {
    itemsRef.current = fn(itemsRef.current);
    setItems(itemsRef.current);
  }, []);
  const patchItem = useCallback((key, patch) => {
    updateItems((list) => list.map((it) => (it.key === key ? { ...it, ...patch } : it)));
  }, [updateItems]);

  const cloudItems = useMemo(
    () => ((trajectoryList && Array.isArray(trajectoryList.items)) ? trajectoryList.items : []),
    [trajectoryList],
  );
  const cloudItemsRef = useRef(cloudItems);
  cloudItemsRef.current = cloudItems;

  const recordingNames = useCallback(() => [
    ...cloudItemsRef.current.map((row) => row && row.name),
    ...itemsRef.current.filter((it) => it.kind === 'recording').map((it) => it.name),
  ], []);

  // Names issued for captures still on their way to the server.
  const issuedPlaceNames = useRef(new Set());
  const captureNamer = useCallback((kind) => {
    let taken = [];
    try { taken = latest.current.doc ? latest.current.doc.takenPlaceNames() : []; } catch (_) { taken = []; }
    const all = [...taken, ...issuedPlaceNames.current];
    const template = kind === 'pose' ? DE.TEACH_AUTO_NAME_POSE : DE.TEACH_AUTO_NAME_ZIEL;
    const name = nextAutoName(template, all);
    issuedPlaceNames.current.add(name);
    return name;
  }, []);

  // The clean-up the student chose for the take under review (set by render).
  // A take this ref does not describe gets the defaults.
  const choiceRef = useRef(null);
  const rowsForTake = useCallback((tk) => {
    const cur = choiceRef.current;
    const choice = cur && cur.take === tk
      ? cur : defaultCleanupChoice(tk, analyzeTake(tk.points, latest.current.caps));
    return cleanedTakeRows(tk, choice);
  }, []);

  // `upload`: { fps, rows (cleaned + compacted), durationS (of those rows) }.
  const uploadRecording = useCallback(async (key, name, upload) => {
    patchItem(key, { status: 'saving', error: '' });
    const cur = latest.current;
    const token = cur.accessToken;
    if (!token) {
      patchItem(key, { status: 'failed', error: NOT_SIGNED_IN_DE });
      return;
    }
    let wfId = cur.workflowId;
    if (!wfId) {
      // D5: the first kept take of an unsaved workflow creates it through the
      // page's one save path. A keep arriving during that create gets the
      // coalesced follow-up (an update, created:false), so one toast only.
      let r;
      try {
        r = await cur.saveWorkflowNow({ toastOnSuccess: false });
      } catch (err) {
        r = { ok: false, error: err };
      }
      if (!r || !r.ok || !r.workflowId) {
        patchItem(key, { status: 'failed', error: messageOf(r && r.error) });
        return;
      }
      if (r.created) toast.success(DE.TEACH_AUTOSAVED_WORKFLOW);
      wfId = r.workflowId;
    }
    // duration_s is the CLEANED rows' span: the cloud stores it verbatim, so the
    // server's untrimmed take.durationS would disagree with the stored samples.
    const payload = {
      name,
      fps: upload.fps,
      points: upload.rows,
      duration_s: upload.durationS,
    };
    const profile = String(latest.current.robotType || '').trim();
    if (profile) payload.robot_profile = profile;
    try {
      await workflowApi.createTrajectory(token, wfId, payload);
    } catch (err) {
      patchItem(key, { status: 'failed', error: messageOf(err) });
      return;
    }
    patchItem(key, { status: 'saved', error: '' });
    const refetch = latest.current.refetchTrajectories;
    if (typeof refetch === 'function') refetch();
  }, [patchItem]);

  // Only a Bewegung window keeps takes (the engine never produces one
  // elsewhere; this is the list's own fence).
  const onKeep = useCallback((take) => {
    if (!take || latest.current.kind !== 'recording') return;
    const name = nextAutoName(DE.TEACH_AUTO_NAME_RECORDING, recordingNames());
    keySeq.current += 1;
    const key = `rec-${keySeq.current}`;
    const rows = rowsForTake(take);
    const upload = { fps: take.fps, rows, durationS: rowsDurationS(rows) };
    updateItems((list) => [
      ...list, { key, kind: 'recording', name, status: 'saving', error: '', durationS: upload.durationS, upload },
    ]);
    uploadRecording(key, name, upload);
  }, [recordingNames, rowsForTake, updateItems, uploadRecording]);

  // Store one capture in the document. `kind`: 'pose' | 'ziel'.
  const storePlace = useCallback((kind, name, response) => {
    const input = {
      name,
      kind: kind === 'pose' ? 'pose' : 'pin',
      source: 'capture',
      x: response.world_x,
      y: response.world_y,
      z: response.world_z,
    };
    const profile = String(latest.current.robotType || '').trim();
    if (profile) input.robot_type = profile;
    // S3: the joint snapshot of the same capture (ghost arm, „Greifer merken").
    // An older server sends none — then the entry simply has no joints; the
    // store normalises the pair and drops both if either is malformed.
    if (Array.isArray(response.joint_positions) && response.joint_positions.length > 0
      && Array.isArray(response.joint_names)
      && response.joint_names.length === response.joint_positions.length) {
      input.joints = Array.from(response.joint_positions);
      input.joint_names = Array.from(response.joint_names);
    }
    let result;
    try {
      result = latest.current.doc.getStore().add(input);
    } catch (err) {
      result = { ok: false, error: messageOf(err) || DE.ERR_COORDINATES };
    }
    if (!result || !result.ok) {
      toast.error((result && result.error) || DE.ERR_COORDINATES);
      return;
    }
    const { entry } = result;
    keySeq.current += 1;
    updateItems((list) => [...list, {
      key: `${kind}-${keySeq.current}`,
      kind: kind === 'pose' ? 'pose' : 'ziel',
      name: entry.name,
      entryId: entry.id,
      x: entry.x,
      y: entry.y,
      z: entry.z,
      gripper: placeGripperState(entry, latest.current.caps),
    }]);
  }, [updateItems]);

  // Ziel by touch: a Z whose TCP is too far above the table asks first — a
  // Ziel's height is re-read from the table plane on every run, so a point in
  // the air would silently lose its height. Default (Enter/Esc): a Position,
  // which keeps the measured z. Prompts queue; the first is shown.
  const [zielPrompts, setZielPrompts] = useState([]);
  const zielPromptsRef = useRef([]);
  const updatePrompts = useCallback((fn) => {
    zielPromptsRef.current = fn(zielPromptsRef.current);
    setZielPrompts(zielPromptsRef.current);
  }, []);

  const resolveZielPrompt = useCallback((asPin) => {
    const [first] = zielPromptsRef.current;
    if (!first) return;
    updatePrompts((list) => list.slice(1));
    issuedPlaceNames.current.delete(first.name);
    if (asPin) {
      storePlace('ziel', first.name, first.response);
      return;
    }
    // Stored as a Position, so it is NAMED as one (automatic, never asked).
    const poseName = captureNamer('pose');
    issuedPlaceNames.current.delete(poseName);
    storePlace('pose', poseName, first.response);
  }, [captureNamer, storePlace, updatePrompts]);

  // Only successful captures arrive here; the hook toasts a refusal itself.
  // The list is the feedback, so a stored capture shows no toast.
  // Only a capture of this window's own kind is stored (the engine never sends
  // another; the too-high Ziel's „Als Position speichern" goes through
  // resolveZielPrompt, not here).
  const onCapture = useCallback(({ kind, name, response }) => {
    if (!response || !response.success) return;
    if (kind !== latest.current.kind || !isTeachKind(kind) || kind === 'recording') return;
    if (kind === 'ziel' && isZielTouchTooHigh(response.world_z, latest.current.caps)) {
      // The name stays issued until the student answers.
      keySeq.current += 1;
      updatePrompts((list) => [...list, {
        key: `ziel-prompt-${keySeq.current}`,
        name,
        response,
        heightMm: zielTouchHeightAboveTableMm(response.world_z, latest.current.caps),
      }]);
      return;
    }
    issuedPlaceNames.current.delete(name);
    storePlace(kind, name, response);
  }, [storePlace, updatePrompts]);

  // Closing with a question still open keeps the capture as the default.
  const resolveZielPromptRef = useRef(resolveZielPrompt);
  resolveZielPromptRef.current = resolveZielPrompt;
  useEffect(() => () => {
    while (zielPromptsRef.current.length > 0) resolveZielPromptRef.current(false);
  }, []);

  const onError = useCallback((message) => {
    if (message) toast.error(message);
  }, []);

  // D7: the home glide is offered exactly once, at „Fertig", and only over an
  // arm this session released AND whose last re-lock was confirmed — never
  // offline, never over an arm whose re-lock failed.
  const finishedRef = useRef(false);
  const onFinished = useCallback(({ releasedOnce, relockOk, offline }) => {
    if (finishedRef.current) return;
    finishedRef.current = true;
    if (releasedOnce && relockOk && !offline) offerHomeGlide();
    const close = latest.current.onClose;
    if (typeof close === 'function') close();
  }, [offerHomeGlide]);

  // /joint_states for the real-arm preview; the hook opens it only in `vorschau`.
  const subscribeFollowerJoints = useCallback((cb) => {
    const ros = rosConnectionManager && rosConnectionManager.ros;
    if (!ros) return () => {};
    const topic = new ROSLIB.Topic({
      ros, name: '/joint_states', messageType: 'sensor_msgs/msg/JointState', throttle_rate: 30,
    });
    topic.subscribe((msg) => {
      if (msg && Array.isArray(msg.position)) cb(msg.position);
    });
    return () => {
      try { topic.unsubscribe(); } catch (_) { /* socket already gone */ }
    };
  }, []);

  // Leader mode (D8). leaderGone needs a POSITIVE follower-only answer: a
  // failed bridge probe ({available:false}) must never block stopping a take.
  const isLeaderMode = mode === 'leader';
  const leaderGone = isLeaderMode && !!rsBridge && rsBridge.available === true && rsBridge.followerOnly === true;
  const [activationBlocked, setActivationBlocked] = useState(false);
  // R7: `mode === 'pending'` is a session TeachHost opened before the bridge
  // could pick hand or leader (it remounts this overlay once it can). In either
  // mode an unknown leader status blocks NEW teaching only — stop, re-lock,
  // keep, discard and „Fertig" stay (useTeachSession's header). The notice
  // follows the hook's live polls: pending → unavailable wording → gone.
  const { piMode, systemHost = piMode } = usePiMode();
  const isPendingMode = mode === 'pending';
  const leaderStatus = teachLeaderStatus({ rsBridge, caps });
  const leaderStatusUnknown = isPendingMode || leaderStatus !== 'known';
  // A pending session whose answer just arrived renders once more before
  // TeachHost remounts it: it keeps the „wird geprüft" line, never a blank.
  const leaderStatusNotice = teachLeaderStatusNoticeDe(leaderStatus, systemHost === true)
    || (isPendingMode ? DE.TEACH_LEADER_STATUS_PENDING : null);

  const session = useTeachSession({
    enabled: true,
    mode,
    kind,
    heartbeatOk: heartbeatOk !== false,
    collisionActive,
    leaderGone,
    activationBlocked: isLeaderMode && activationBlocked,
    leaderStatusUnknown,
    leaderLive: !!(rsBridge && rsBridge.leaderOn),
    roundItemCount: items.length,
    services,
    sounds,
    onCapture,
    onKeep,
    onError,
    onFinished,
    subscribeFollowerJoints,
  });
  const {
    state, countdownLeft, elapsedS, busy, take, relock, previewNoMotionHint, actions, onKeyDown,
    setCaptureNamer, staleLeaderTake, keepHeld,
  } = session;

  useEffect(() => { setCaptureNamer(captureNamer); }, [setCaptureNamer, captureNamer]);

  // The hook's keys, in the capture phase, while the overlay is open. An open
  // „too high" question answers Enter/Esc itself (a Position) and swallows Z;
  // Enter on a focused button still activates that button natively.
  const collisionRef = useRef(collisionActive);
  collisionRef.current = collisionActive;
  const refocus = useCallback(() => {
    setTimeout(() => {
      if (containerRef.current) containerRef.current.focus();
    }, 0);
  }, []);
  useEffect(() => {
    const handler = (e) => {
      // The container's own Tab trap only sees keys while focus is INSIDE it. A
      // focused button that unmounted or became disabled on a state change
      // drops focus to <body>, whose Tab would walk to the page behind the
      // dialog — so a Tab from outside (or from a disabled control) comes back.
      if (e.key === 'Tab' && !collisionRef.current) {
        const root = containerRef.current;
        const active = document.activeElement;
        if (root && (!active || !root.contains(active) || active.disabled)) {
          e.preventDefault();
          e.stopPropagation();
          const nodes = Array.from(root.querySelectorAll(FOCUSABLE_SELECTOR));
          const target = e.shiftKey ? nodes[nodes.length - 1] : nodes[0];
          (target || root).focus();
          return;
        }
      }
      if (zielPromptsRef.current.length > 0 && !collisionRef.current) {
        const key = classifyTeachKey(e);
        const onButton = !!e.target && e.target.tagName === 'BUTTON';
        if (key === 'escape' || (key === 'enter' && !onButton) || key === 'z') {
          e.preventDefault();
          e.stopPropagation();
          if (key !== 'z') {
            resolveZielPromptRef.current(false);
            refocus();
          }
          return;
        }
      }
      onKeyDown(e);
    };
    document.addEventListener('keydown', handler, true);
    return () => document.removeEventListener('keydown', handler, true);
  }, [onKeyDown, refocus]);

  // Focus: the container on open, back to where it was on close.
  useEffect(() => {
    const previous = document.activeElement;
    if (containerRef.current) containerRef.current.focus();
    return () => {
      if (previous && typeof previous.focus === 'function' && document.contains(previous)) {
        try { previous.focus(); } catch (_) { /* element gone */ }
      }
    };
  }, []);

  // While the CollisionModal is up the overlay is inert and the modal owns the
  // keyboard; when it clears, focus comes back to the container.
  const collisionSeenRef = useRef(false);
  useEffect(() => {
    if (collisionActive) {
      collisionSeenRef.current = true;
      const focusModal = () => {
        const btn = document.querySelector(COLLISION_BUTTON_SELECTOR);
        if (!btn) return false;
        btn.focus();
        return true;
      };
      if (focusModal()) return undefined;
      // The modal may commit a moment after this effect.
      const t = setTimeout(focusModal, 0);
      return () => clearTimeout(t);
    }
    if (collisionSeenRef.current) {
      collisionSeenRef.current = false;
      if (containerRef.current) containerRef.current.focus();
    }
    return undefined;
  }, [collisionActive]);

  const onContainerKeyDown = (e) => {
    if (e.key !== 'Tab' || collisionActive) return;
    const root = containerRef.current;
    if (!root) return;
    const nodes = Array.from(root.querySelectorAll(FOCUSABLE_SELECTOR));
    if (nodes.length === 0) {
      e.preventDefault();
      root.focus();
      return;
    }
    const first = nodes[0];
    const last = nodes[nodes.length - 1];
    const active = document.activeElement;
    const outside = active === root || !root.contains(active);
    if (e.shiftKey && (active === first || outside)) {
      e.preventDefault();
      last.focus();
    } else if (!e.shiftKey && (active === last || outside)) {
      e.preventDefault();
      first.focus();
    }
  };

  const leaderOn = !!(rsBridge && rsBridge.leaderOn);
  const [leaderTurnedOn, setLeaderTurnedOn] = useState(false);
  // Hand mode only: in leader mode a live leader is the point, and in a pending
  // session it is the answer that resolves the mode.
  useEffect(() => {
    if (leaderOn && !isLeaderMode && !isPendingMode) setLeaderTurnedOn(true);
  }, [leaderOn, isLeaderMode, isPendingMode]);

  const [renaming, setRenaming] = useState(null); // { key, draft }
  const renameOk = teachRenameEnabled(state, relock, mode);
  const commitRename = async () => {
    const cur = renaming;
    const item = cur && itemsRef.current.find((it) => it.key === cur.key);
    if (!item || !renameOk) {
      setRenaming(null);
      return;
    }
    const ctx = latest.current;
    if (item.kind === 'recording') {
      const result = await renameRecording({
        // {workspace} for a Blockly document, {rewrite} for a code program.
        ...(ctx.doc ? ctx.doc.renameRecordingTarget() : {}),
        api: workflowApi,
        accessToken: ctx.accessToken,
        workflowId: ctx.workflowId,
        fromName: item.name,
        toName: cur.draft,
        items: cloudItemsRef.current,
        saveWorkflowNow: ctx.saveWorkflowNow,
        confirmReplace: async (to) => window.confirm(formatDe(DE.CONFIRM_REPLACE_RECORDING, to)),
      });
      if (result.cancelled) return;
      if (!result.ok) {
        toast.error(result.error);
        return;
      }
      patchItem(item.key, { name: String(cur.draft).trim() });
      if (typeof ctx.refetchTrajectories === 'function') ctx.refetchTrajectories();
    } else {
      if (!ctx.doc) {
        setRenaming(null);
        return;
      }
      const result = ctx.doc.renamePlace(item.entryId, cur.draft);
      if (!result.ok) {
        toast.error(result.error);
        return;
      }
      patchItem(item.key, { name: result.entry.name });
    }
    setRenaming(null);
    refocus();
  };

  const online = heartbeatOk !== false && !leaderTurnedOn
    && !(isLeaderMode && (leaderGone || activationBlocked));
  const inReview = !!take && (state === 'pruefen' || state === 'vorschau');
  const pendingUploads = items.filter((it) => it.kind === 'recording' && it.status === 'saving').length;
  const slotsLine = teachSlotsLine(cloudItems.length + pendingUploads);
  const reviewName = inReview
    ? nextAutoName(DE.TEACH_AUTO_NAME_RECORDING, [
      ...cloudItems.map((row) => row && row.name),
      ...items.filter((it) => it.kind === 'recording').map((it) => it.name),
    ])
    : '';
  const hintTable = (isLeaderMode ? LEADER_HINT_LINE : HINT_LINE)[kind] || {};
  const hintLine = isPendingMode ? null : (hintTable[state] || null);
  // Leader mode: the teaching content waits behind the activation gate.
  const maybeGated = (content) => (isLeaderMode
    ? <LeaderActivationGate onBlockedChange={setActivationBlocked}>{content}</LeaderActivationGate>
    : content);
  // A pending session has no mode yet, so no „Arm ist fest" to report.
  const stateLine = isPendingMode ? '' : (state === 'countdown'
    ? formatDe(DE.TEACH_COUNTDOWN, countdownLeft)
    : (STATE_LINE[state] || ''));
  // R7: a cell that STARTS something also needs a known leader status; the
  // stop/cancel/re-lock cells do not (the session hook applies the same split).
  // Every cell is ANDed with the kind contract: a key this window does not
  // offer has no button (teachGates.js::teachKeyOffered, the hook's own gate).
  const canStartNew = online && !leaderStatusUnknown;
  const offered = (key) => teachKeyOffered({ kind, mode, key });
  const cell = teachActionCells({
    kind, mode, state, relock, online, canStartNew,
  });
  const kindLabel = TEACH_KIND_LABEL_DE[kind] || '';
  const kindIcon = TEACH_KIND_ICON[kind] || null;
  const fLocks = state === 'frei' || state === 'aufnahme' || state === 'pruefen';
  // The action row: never in the review (the relock banner carries the F path
  // there) and never in the summary.
  const showActions = state !== 'abschluss' && state !== 'pruefen' && state !== 'vorschau';
  // A pending window has no mode yet: its one (disabled) button is plain.
  const ownVariant = (filled) => (isPendingMode ? 'secondary' : filled);
  const recElapsed = Math.min(TEACH_RECORD_MAX_S, Math.max(0, Math.floor(Number(elapsedS) || 0)));
  const recFraction = Math.min(1, Math.max(0, (Number(elapsedS) || 0) / TEACH_RECORD_MAX_S));
  const showRelockBanner = relock === 'failed' && (state === 'frei' || state === 'pruefen');
  const previewDisabled = state !== 'pruefen' || busy || homeGlideActive || !online || relock === 'failed'
    || leaderStatusUnknown;

  // Review clean-up. The choice belongs to one take (object identity); a new
  // take starts from the defaults.
  const [cleanupState, setCleanupState] = useState(null);
  const analysis = useMemo(
    () => (take && Array.isArray(take.points) ? analyzeTake(take.points, caps) : null),
    [take, caps],
  );
  const choice = take && analysis
    ? (cleanupState && cleanupState.take === take ? cleanupState : defaultCleanupChoice(take, analysis))
    : null;
  choiceRef.current = choice;
  const choiceStart = choice ? choice.startIndex : 0;
  const choiceEnd = choice ? choice.endIndex : 0;
  const choicePauses = choice ? choice.compressPauses : false;
  const reviewRows = useMemo(
    () => (take && Array.isArray(take.points)
      ? cleanedTakeRows(take, { startIndex: choiceStart, endIndex: choiceEnd, compressPauses: choicePauses })
      : []),
    [take, choiceStart, choiceEnd, choicePauses],
  );
  const lastIndex = take && Array.isArray(take.points) ? take.points.length - 1 : 0;
  const cleanupLocked = state !== 'pruefen';

  const handlePreviewOnRobot = () => {
    if (!window.confirm(DE.TEACH_REVIEW_ON_ROBOT_CONFIRM)) return;
    // The same cleaned rows a keep would store (the hook estimates from them).
    actions.previewOnRobot(reviewRows);
  };

  // „Als Programm einfügen": a place counts only while it is still in the store.
  const placeNameOf = useCallback((item) => {
    const store = latest.current.doc ? latest.current.doc.getStore() : null;
    const entry = store && typeof store.getById === 'function' ? store.getById(item.entryId) : null;
    return entry ? entry.name : null;
  }, []);
  // „Greifer merken": gripper blocks where the captured state changed — read
  // from the kept rows and the store entry's S3 joints, never guessed.
  const gripperStateOf = useCallback((item) => makeGripperStateOf({
    caps: latest.current.caps,
    entryOf: (it) => {
      const store = latest.current.doc ? latest.current.doc.getStore() : null;
      return store && typeof store.getById === 'function' ? store.getById(it.entryId) : null;
    },
  })(item), []);
  // A code program counts LINES (one per step), a Blockly one blocks.
  const insertCount = isCode
    ? buildProgramSteps(items, { placeNameOf, gripperStateOf }).length
    : buildProgramBlocks(items, { placeNameOf, gripperStateOf }).count;
  const insertLabel = isCode
    ? (insertCount === 1 ? CODE_DE.TEACH_INSERT_LINE_ONE : formatCode(CODE_DE.TEACH_INSERT_LINES, insertCount))
    : (insertCount === 1 ? DE.TEACH_INSERT_ONE : formatDe(DE.TEACH_INSERT, insertCount));
  // A code document's insertion may load its module first (async); a
  // Blockly document answers at once — `await` takes both. One at a time
  // (review round 3, nb4): a second click while it loaded inserted twice;
  // the button is disabled from the first click on.
  const [inserting, setInserting] = useState(false);
  // What „Als Programm einfügen" wrote last: highlighted once the window has
  // closed (assetDocument.flashInserted), when the editor is visible again —
  // and not under the home-glide warning „Fertig" may have just offered: its
  // countdown and the glide cover the editor longer than the flash lasts, so
  // the flash starts once that prompt is gone (afterHomeGlide).
  const lastInsertionRef = useRef(null);
  useEffect(() => () => {
    const insertion = lastInsertionRef.current;
    const target = latest.current.doc;
    if (!insertion || !target || typeof target.flashInserted !== 'function') return;
    const flash = () => {
      try {
        target.flashInserted(insertion);
      } catch (_) { /* a document already gone: nothing to show */ }
    };
    const after = afterHomeGlideRef.current;
    if (typeof after === 'function') after(flash);
    else flash();
  }, []);
  const handleInsert = async () => {
    setInserting(true);
    try {
      const target = latest.current.doc;
      let result;
      try {
        result = await target.insertProgram(itemsRef.current, { placeNameOf, gripperStateOf });
      } catch (err) {
        console.error('insertProgram failed:', err);
        toast.error(isCode ? CODE_DE.TEACH_INSERT_FAILED : INSERT_FAILED_DE);
        return;
      }
      if (result && result.noCursor && Array.isArray(result.lines)) {
        // The student never clicked into the code (owner decision R3-O4):
        // nothing is written — the lines go to the clipboard, to paste where
        // they belong. No clipboard: the click-first hint.
        if (await copyLines(target.language, result.lines)) toast.success(CODE_DE.COPIED_PASTE_HINT);
        else toast.error(result.error || CODE_DE.CLICK_FIRST_HINT);
        refocus();
        return;
      }
      if (result && result.error) {
        // A spot where the lines cannot stand or never run: the reason.
        toast.error(result.error);
        refocus();
        return;
      }
      if (result && result.count > 0) {
        lastInsertionRef.current = result;
        if (isCode) {
          // Where the lines went: below the cursor's line.
          toast.success(formatCode(CODE_DE.INSERTED_AT, result.file, result.firstLine));
        } else {
          toast.success(result.count === 1
            ? DE.TEACH_INSERT_DONE_ONE : formatDe(DE.TEACH_INSERT_DONE, result.count));
        }
      }
      refocus();
    } finally {
      setInserting(false);
    }
  };

  return (
    <div
      ref={containerRef}
      role="dialog"
      aria-modal={collisionActive ? undefined : 'true'}
      aria-labelledby="teach-title"
      tabIndex={-1}
      inert={collisionActive || undefined}
      onKeyDown={onContainerKeyDown}
      data-testid="teach-overlay"
      className="fixed inset-0 z-[55] flex bg-slate-900/70 p-2 outline-none sm:p-6"
    >
      {/* Content-sized and framed like the studio in real-robot mode: the
          orange border says this window drives the real arm. */}
      <div
        data-testid="teach-card"
        className="mx-auto my-auto flex max-h-full w-full max-w-5xl flex-col overflow-hidden rounded-2xl border-4 border-[#EA580C] bg-white shadow-2xl"
      >
        <header className="flex flex-wrap items-center gap-3 border-b border-[var(--line)] px-4 py-3">
          <h2 id="teach-title" className="flex items-center gap-2 text-xl font-semibold text-[var(--ink)]">
            {kindIcon && <Icon name={kindIcon} className="text-[var(--accent)]" />}
            <span>{kindLabel}</span>
          </h2>
          {!isPendingMode && (
            <span className="inline-flex items-center gap-1.5 rounded-full bg-[var(--bg-sunk)] px-2.5 py-0.5 text-sm text-[var(--ink-3)]">
              {isLeaderMode ? <RobotGlyph profile={robotProfile} part="leader" size="1.25em" /> : <Icon name="hand" />}
              <span>{isLeaderMode ? DE.TEACH_MODE_LEADER : DE.TEACH_MODE_HAND}</span>
            </span>
          )}
          {/* Vormachen is always the REAL robot: the static badge, no run state. */}
          <ModeBadge simMode={false} withRunState={false} profile={robotProfile} />
          <button
            type="button"
            onClick={() => actions.finish()}
            onPointerUp={refocus}
            className="ml-auto rounded-lg border border-[var(--line)] px-4 py-2 text-base hover:bg-[var(--bg-sunk)]"
          >
            {`${DE.TEACH_DONE} (Esc)`}
          </button>
        </header>
        <div className="flex min-h-0 flex-1 flex-col overflow-auto md:grid md:grid-cols-[minmax(0,1fr)_17rem]">
          <section className="flex min-w-0 flex-col gap-3 p-4 sm:p-5">
            {heartbeatOk === false && (
              <p role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-base text-red-800">{DE.TEACH_OFFLINE}</p>
            )}
            {leaderStatusNotice && (
              <p
                role={leaderStatus === 'unavailable' ? 'alert' : 'status'}
                data-testid="teach-leader-status"
                className="rounded-lg bg-amber-50 px-3 py-2 text-base text-amber-900"
              >
                {leaderStatusNotice}
              </p>
            )}
            {leaderGone && (
              <p role="alert" className="rounded-lg bg-amber-50 px-3 py-2 text-base text-amber-900">
                {DE.TEACH_LEADER_GONE}
              </p>
            )}
            {leaderTurnedOn && (
              <p role="alert" className="rounded-lg bg-amber-50 px-3 py-2 text-base text-amber-900">
                {DE.TEACH_LEADER_TURNED_ON}
              </p>
            )}
            {showRelockBanner && (
              <div role="alert" className="flex flex-wrap items-center gap-3 rounded-lg bg-red-50 px-3 py-2 text-base text-red-800">
                <span className="flex-1">{DE.TEACH_RELOCK_FAILED}</span>
                <button
                  type="button"
                  onClick={() => actions.lock()}
                  onPointerUp={refocus}
                  className="rounded-lg bg-red-600 px-4 py-2 font-semibold text-white hover:bg-red-700"
                >
                  {DE.TEACH_KEY_LOCK}
                </button>
              </div>
            )}
            {maybeGated(<>
              {isLeaderMode && staleLeaderTake && state === 'bereit' && (
                <div className="flex flex-wrap items-center gap-3">
                  <SmallKeyButton
                    label={DE.TEACH_LEADER_DISCARD_OLD}
                    disabled={busy || !online}
                    onClick={() => actions.discardStaleLeaderTake()}
                    onPointerUp={refocus}
                  />
                </div>
              )}
              <div>
                {/* Only the state is announced; the ticking clock sits OUTSIDE the
                    live region, or a screen reader would read it every second. */}
                <p className="text-2xl font-semibold text-[var(--ink)]">
                  <span aria-live="assertive" data-testid="teach-state-line">{stateLine}</span>
                  {state === 'aufnahme' && (
                    <span className="ml-3 tabular-nums" data-testid="teach-elapsed">{mmss(elapsedS)}</span>
                  )}
                </p>
                {hintLine && <p className="mt-1 text-lg text-[var(--ink-3)]">{hintLine}</p>}
              </div>
              {state === 'aufnahme' && (
                // A take: the REC pill, its time to the limit and a bar that fills
                // up to TEACH_RECORD_MAX_S (the server ends the take there).
                <div className="flex flex-wrap items-center gap-3" data-testid="teach-rec">
                  <span
                    role="status"
                    className="inline-flex items-center gap-1.5 rounded-full bg-red-600 px-2.5 py-0.5 text-sm font-bold text-white"
                  >
                    <Icon name="liveRecording" className="motion-safe:animate-pulse" />
                    <span>{DE.TEACH_REC_BADGE}</span>
                  </span>
                  <span className="text-base tabular-nums text-[var(--ink)]" data-testid="teach-rec-progress">
                    {formatDe(DE.TEACH_REC_PROGRESS, mmss(elapsedS), mmss(TEACH_RECORD_MAX_S))}
                  </span>
                  <div
                    role="progressbar"
                    aria-label={DE.TEACH_REC_PROGRESS_ARIA}
                    aria-valuemin={0}
                    aria-valuemax={TEACH_RECORD_MAX_S}
                    aria-valuenow={recElapsed}
                    className="h-2 min-w-[8rem] flex-1 overflow-hidden rounded-full bg-red-100"
                  >
                    <div className="h-full rounded-full bg-red-600" style={{ width: `${recFraction * 100}%` }} />
                  </div>
                </div>
              )}
              {zielPrompts.length > 0 && (
                <ZielTooHighPrompt
                  key={zielPrompts[0].key}
                  heightMm={zielPrompts[0].heightMm}
                  onAnswer={(asPin) => { resolveZielPrompt(asPin); refocus(); }}
                />
              )}
              {showActions && (
                <div className="grid grid-cols-1 gap-3 sm:grid-cols-2" data-testid="teach-actions">
                  {offered('space') && (
                    <ActionButton
                      icon={state === 'aufnahme' ? 'stop' : 'record'}
                      label={state === 'aufnahme' ? DE.TEACH_KEY_STOP : DE.TEACH_KEY_REC}
                      keyHint="Leertaste"
                      variant={ownVariant('record')}
                      disabled={!cell.space}
                      onClick={actions.space}
                      onPointerUp={refocus}
                    />
                  )}
                  {offered('p') && (
                    <ActionButton
                      icon="pose"
                      label={DE.TEACH_KEY_POSE}
                      keyHint="P"
                      variant={ownVariant('primary')}
                      disabled={!cell.p}
                      onClick={actions.capturePose}
                      onPointerUp={refocus}
                    />
                  )}
                  {offered('z') && (
                    <ActionButton
                      icon="ziel"
                      label={DE.TEACH_KEY_ZIEL}
                      keyHint="Z"
                      variant={ownVariant('primary')}
                      disabled={!cell.z || zielPrompts.length > 0}
                      onClick={actions.captureZiel}
                      onPointerUp={refocus}
                    />
                  )}
                  {offered('f') && (
                    <ActionButton
                      icon={fLocks ? 'lock' : 'lockOpen'}
                      label={fLocks ? DE.TEACH_KEY_LOCK : DE.TEACH_KEY_FREE}
                      keyHint="F"
                      variant="secondary"
                      disabled={!cell.f}
                      onClick={actions.toggleFree}
                      onPointerUp={refocus}
                    />
                  )}
                </div>
              )}
              {inReview && (
                <div className="flex flex-col gap-3 rounded-xl border border-[var(--line)] p-4" data-testid="teach-review">
                  <p className="text-lg text-[var(--ink)]">
                    {formatDe(DE.TEACH_REVIEW_META, reviewName, formatSecondsDe(Number(rowsDurationS(reviewRows)) || 0))}
                  </p>
                  {analysis && analysis.leadTrimMs > 0 && (
                    <p className="text-base text-[var(--ink-3)]">{DE.TEACH_TRIM_START}</p>
                  )}
                  {choice && choice.fallTrim && (
                    <div className="flex flex-wrap items-center gap-3 text-base text-[var(--ink-3)]">
                      <span>{DE.TEACH_TRIM_END}</span>
                      <SmallKeyButton
                        label={DE.TEACH_TRIM_UNDO}
                        disabled={cleanupLocked}
                        onClick={() => setCleanupState({ ...choice, endIndex: lastIndex, fallTrim: false })}
                        onPointerUp={refocus}
                      />
                    </div>
                  )}
                  {choice && analysis && (
                    <ReviewStrip
                      activity={analysis.activity}
                      timesMs={analysis.timesMs}
                      startIndex={choice.startIndex}
                      endIndex={choice.endIndex}
                      disabled={cleanupLocked}
                      onHandleRelease={refocus}
                      onChange={(next) => setCleanupState({
                        ...choice, ...next, fallTrim: choice.fallTrim && next.endIndex === choice.endIndex,
                      })}
                    />
                  )}
                  {choice && analysis && analysis.pauses.length > 0 && (
                    <label className="flex items-center gap-2 text-base text-[var(--ink)]">
                      <input
                        type="checkbox"
                        checked={choice.compressPauses}
                        disabled={cleanupLocked}
                        onChange={(e) => setCleanupState({ ...choice, compressPauses: e.target.checked })}
                        onPointerUp={refocus}
                        className="h-5 w-5"
                      />
                      {DE.TEACH_PAUSES}
                    </label>
                  )}
                  {state === 'vorschau' && (
                    <div role="status" className="flex flex-wrap items-center gap-3 rounded-lg bg-amber-50 px-3 py-2 text-base text-amber-900">
                      <div className="flex-1">
                        <p>{DE.TEACH_ROBOT_PREVIEW_RUNNING}</p>
                        {previewNoMotionHint && <p>{DE.TEACH_ROBOT_PREVIEW_NO_MOTION}</p>}
                      </div>
                      <button
                        type="button"
                        onClick={() => actions.stopPreview()}
                        onPointerUp={refocus}
                        className="min-h-[64px] rounded-lg bg-red-600 px-6 text-lg font-semibold text-white hover:bg-red-700"
                      >
                        {DE.TEACH_ROBOT_PREVIEW_STOP}
                      </button>
                    </div>
                  )}
                  <div className="flex flex-wrap gap-2">
                    {keepHeld ? (
                      // Leader mode: a trip within the grace window still discards this take.
                      <SmallKeyButton label={DE.TEACH_LIST_REVIEWING} keyHint="Enter" disabled onClick={actions.keep} onPointerUp={refocus} />
                    ) : (
                      <SmallKeyButton icon="check" label={DE.TEACH_REVIEW_KEEP} keyHint="Enter" primary disabled={state !== 'pruefen' || !online} onClick={actions.keep} onPointerUp={refocus} />
                    )}
                    <SmallKeyButton icon="again" label={DE.TEACH_REVIEW_AGAIN} keyHint="R" disabled={state !== 'pruefen' || !canStartNew} onClick={actions.again} onPointerUp={refocus} />
                    <SmallKeyButton label={DE.TEACH_REVIEW_DISCARD} keyHint="Entf" disabled={state !== 'pruefen' || !online} onClick={actions.discard} onPointerUp={refocus} />
                    {!isLeaderMode && (
                      <SmallKeyButton label={DE.TEACH_REVIEW_ON_ROBOT} disabled={previewDisabled} onClick={handlePreviewOnRobot} onPointerUp={refocus} />
                    )}
                  </div>
                  {isLeaderMode && (
                    <p className="text-sm text-[var(--ink-3)]" data-testid="teach-review-on-robot-leader">
                      {`${DE.TEACH_REVIEW_ON_ROBOT}: ${DE.TEACH_REVIEW_ON_ROBOT_LEADER}`}
                    </p>
                  )}
                  {slotsLine && <p className="text-sm text-amber-800">{slotsLine}</p>}
                </div>
              )}
              {state === 'abschluss' && (
                <div className="flex flex-wrap gap-3">
                  <SmallKeyButton label={DE.TEACH_CONTINUE} onClick={actions.continueTeaching} onPointerUp={refocus} />
                  <SmallKeyButton label={DE.TEACH_CLOSE} keyHint="Esc" onClick={actions.finish} onPointerUp={refocus} />
                </div>
              )}
            </>)}
          </section>
          <aside className="flex min-h-0 flex-col gap-2 border-t border-[var(--line)] p-4 md:border-l md:border-t-0">
            <h3 className="text-base font-semibold text-[var(--ink)]">{DE.TEACH_LIST_TITLE}</h3>
            {items.length === 0 && !inReview && (
              <p className="text-sm text-[var(--ink-3)]">{DE.TEACH_LIST_EMPTY}</p>
            )}
            <ul className="flex max-h-64 flex-col gap-1.5 overflow-auto md:max-h-none">
              {items.map((item) => (
                <ListRow
                  key={item.key}
                  item={item}
                  renameOk={renameOk}
                  editing={renameOk && renaming && renaming.key === item.key ? renaming : null}
                  onStartRename={() => setRenaming({ key: item.key, draft: item.name })}
                  onDraft={(draft) => setRenaming((cur) => (cur ? { ...cur, draft } : cur))}
                  onCommit={commitRename}
                  onCancel={() => { setRenaming(null); refocus(); }}
                  onRetry={() => uploadRecording(item.key, item.name, item.upload)}
                  refocus={refocus}
                />
              ))}
              {inReview && (
                <li className="rounded-lg bg-[var(--bg-sunk)] px-2 py-1.5" data-testid="teach-list-reviewing">
                  <p className="truncate text-sm font-medium text-[var(--ink)]">{reviewName}</p>
                  <p className="text-xs text-[var(--ink-3)]">{DE.TEACH_LIST_REVIEWING}</p>
                </li>
              )}
            </ul>
            <div className="mt-auto pt-2">
              <button
                type="button"
                data-variant="primary"
                onClick={handleInsert}
                onPointerUp={refocus}
                disabled={insertCount === 0 || !doc || inserting}
                aria-busy={inserting || undefined}
                className="w-full rounded-lg border border-[var(--accent)] bg-[var(--accent)] px-3 py-2 text-base font-semibold text-white disabled:cursor-not-allowed disabled:opacity-40 hover:opacity-90"
              >
                {insertLabel}
              </button>
            </div>
          </aside>
        </div>
      </div>
    </div>
  );
}

// The three looks of an action button (owner decision R0-5): the Bewegung
// window's red record button, the filled accent of „Position merken" / „Ziel
// hier", and the outline of F (and of a pending window's one button).
const ACTION_VARIANT_CLASS = Object.freeze({
  record: 'border-red-600 bg-red-600 text-white hover:bg-red-700',
  primary: 'border-[var(--accent)] bg-[var(--accent)] text-white hover:opacity-90',
  secondary: 'border-[var(--line)] bg-white text-[var(--ink)] hover:bg-[var(--bg-sunk)]',
});

// The label may shrink (and hyphenate, the page is lang="de") so the key hint
// never leaves the button: at 1366×768 and 150 % scaling (910 CSS px) the
// Bewegung window's „Aufnahme" + „Leertaste" did not fit.
function ActionButton({
  icon, label, keyHint, variant = 'secondary', disabled, onClick, onPointerUp,
}) {
  const look = ACTION_VARIANT_CLASS[variant] ? variant : 'secondary';
  return (
    <button
      type="button"
      data-variant={look}
      onClick={onClick}
      onPointerUp={onPointerUp}
      disabled={disabled}
      className={
        'flex min-h-[64px] min-w-0 items-center gap-2 rounded-xl border px-3 text-left text-lg '
        + 'font-semibold disabled:cursor-not-allowed disabled:opacity-40 lg:gap-3 lg:px-4 '
        + ACTION_VARIANT_CLASS[look]
      }
    >
      <Icon name={icon} size="1.35em" />
      <span className="min-w-0 flex-1 break-words hyphens-auto" data-testid="teach-action-label">{label}</span>
      <kbd
        className={
          'shrink-0 rounded border px-1.5 py-0.5 text-xs font-normal lg:px-2 lg:text-sm '
          + (look === 'secondary' ? 'border-[var(--line)] bg-[var(--bg-sunk)]' : 'border-white/50 bg-white/15')
        }
      >
        {keyHint}
      </kbd>
    </button>
  );
}

function SmallKeyButton({ icon, label, keyHint, disabled, primary, onClick, onPointerUp }) {
  return (
    <button
      type="button"
      data-variant={primary ? 'primary' : 'secondary'}
      onClick={onClick}
      onPointerUp={onPointerUp}
      disabled={disabled}
      className={
        'flex items-center gap-2 rounded-lg border px-4 py-2 text-base disabled:cursor-not-allowed disabled:opacity-40 '
        + (primary
          ? 'border-[var(--accent)] bg-[var(--accent)] text-white hover:opacity-90'
          : 'border-[var(--line)] hover:bg-[var(--bg-sunk)]')
      }
    >
      {icon && <Icon name={icon} />}
      <span>{label}</span>
      {keyHint && <kbd className="rounded border border-current/30 px-1.5 text-xs">{keyHint}</kbd>}
    </button>
  );
}

function ListRow({ item, renameOk, editing, onStartRename, onDraft, onCommit, onCancel, onRetry, refocus }) {
  const isRecording = item.kind === 'recording';
  // A recording is renamed in the cloud, so only once it is saved there.
  const canRename = renameOk && (!isRecording || item.status === 'saved');
  if (editing) {
    return (
      <li className="rounded-lg border border-[var(--accent)] px-2 py-1.5">
        <form className="flex flex-wrap items-center gap-1.5" onSubmit={(e) => { e.preventDefault(); onCommit(); }}>
          <input
            type="text"
            aria-label={DE.DRAWER_NAME}
            value={editing.draft}
            maxLength={isRecording ? 40 : 24}
            onChange={(e) => onDraft(isRecording ? e.target.value : sanitizeDestinationNameInput(e.target.value))}
            // The ✎ click hands focus here on purpose (never back to the container).
            // eslint-disable-next-line jsx-a11y/no-autofocus
            autoFocus
            className="min-w-0 flex-1 rounded border border-[var(--line)] px-2 py-1 text-sm"
          />
          <button type="submit" onPointerUp={refocus} className="rounded border border-[var(--line)] px-2 py-1 text-sm">
            {DE.DRAWER_SAVE_NAME}
          </button>
          <button type="button" onClick={onCancel} className="rounded border border-[var(--line)] px-2 py-1 text-sm">
            {DE.DRAWER_CANCEL}
          </button>
        </form>
      </li>
    );
  }
  return (
    <li className="rounded-lg px-2 py-1.5 hover:bg-[var(--bg-sunk)]" data-testid={`teach-item-${item.kind}`}>
      <div className="flex items-center gap-2">
        <p className="min-w-0 flex-1 truncate text-sm font-medium text-[var(--ink)]" title={item.name}>{item.name}</p>
        <button
          type="button"
          onClick={onStartRename}
          disabled={!canRename}
          title={renameOk ? DE.DRAWER_RENAME : DE.TEACH_RENAME_LOCKED}
          aria-label={`${DE.DRAWER_RENAME}: ${item.name}`}
          className="rounded px-1.5 py-1 text-sm disabled:cursor-not-allowed disabled:opacity-40 hover:bg-white"
        >
          <Icon name="pencil" />
        </button>
      </div>
      <p className="text-xs text-[var(--ink-3)]">{teachListMeta(item)}</p>
      {isRecording && item.status === 'failed' && (
        <div className="mt-1 flex flex-wrap items-center gap-2">
          {item.error && <span className="text-xs text-red-700">{item.error}</span>}
          <button
            type="button"
            onClick={onRetry}
            onPointerUp={refocus}
            className="rounded border border-[var(--line)] px-2 py-0.5 text-xs hover:bg-white"
          >
            {DE.TEACH_LIST_RETRY}
          </button>
        </div>
      )}
    </li>
  );
}

// „Die Greiferspitze ist … cm über dem Tisch." — default focus on the Position
// answer, so Enter (and Esc, handled by the overlay's key listener) keep the
// measured height.
function ZielTooHighPrompt({ heightMm, onAnswer }) {
  const poseRef = useRef(null);
  useEffect(() => {
    if (poseRef.current) poseRef.current.focus();
  }, []);
  return (
    <div
      role="alertdialog"
      aria-labelledby="teach-ziel-too-high"
      data-testid="teach-ziel-too-high"
      className="flex flex-col gap-3 rounded-xl border border-amber-300 bg-amber-50 p-4 text-amber-900"
    >
      <p id="teach-ziel-too-high" className="text-lg">{formatDe(DE.TEACH_ZIEL_TOO_HIGH, formatCmDe(heightMm))}</p>
      <div className="flex flex-wrap gap-2">
        <button
          ref={poseRef}
          type="button"
          onClick={() => onAnswer(false)}
          className="flex items-center gap-2 rounded-lg border border-[var(--accent)] bg-[var(--accent)] px-4 py-2 text-base text-white hover:opacity-90"
        >
          <span>{DE.TEACH_ZIEL_AS_POSE}</span>
          <kbd className="rounded border border-current/30 px-1.5 text-xs">Enter</kbd>
        </button>
        <button
          type="button"
          onClick={() => onAnswer(true)}
          className="rounded-lg border border-[var(--line)] bg-white px-4 py-2 text-base hover:bg-[var(--bg-sunk)]"
        >
          {DE.TEACH_ZIEL_AS_PIN}
        </button>
      </div>
    </div>
  );
}

export default TeachOverlay;
