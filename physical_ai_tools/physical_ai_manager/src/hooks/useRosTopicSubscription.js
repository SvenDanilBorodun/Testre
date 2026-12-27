// Copyright 2025 ROBOTIS CO., LTD.
// Modifications copyright 2026 Sven Danil Borodun (EduBotics)
//
// Licensed under the Apache License, Version 2.0 (the "License");
// you may not use this file except in compliance with the License.
// You may obtain a copy of the License at
//
//     http://www.apache.org/licenses/LICENSE-2.0
//
// Unless required by applicable law or agreed to in writing, software
// distributed under the License is distributed on an "AS IS" BASIS,
// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
// See the License for the specific language governing permissions and
// limitations under the License.
//
// Author: Kiwoong Park

import { useRef, useEffect, useState, useCallback, useMemo } from 'react';
import toast from 'react-hot-toast';
import { useDispatch, useSelector } from 'react-redux';
import TaskPhase from '../constants/taskPhases';
import PageType from '../constants/pageType';
import {
  setTaskStatus,
  setTaskInfo,
  setHeartbeatStatus,
  setLastHeartbeatTime,
  setUseMultiTaskMode,
  setMultiTaskIndex,
  setCollision,
  isValidCapabilities,
  recordNoticeSet,
  recordUploadStatus,
  recordRegisterStatus,
} from '../features/tasks/taskSlice';
import {
  setIsTraining,
  setTopicReceived,
  setTrainingInfo,
  setCurrentStep,
  setLastUpdate,
  setSelectedUser,
  setSelectedDataset,
  setCurrentLoss,
} from '../features/training/trainingSlice';
import {
  setHFStatus,
  setTransferResult,
  removeTransfer,
  setUploadStatus,
} from '../features/editDataset/editDatasetSlice';
import {
  setRunState,
  setWorkflowStatus,
  setDetections,
  setSensorSnapshot,
  setPaused,
  setVariable,
  setCounter,
} from '../features/workshop/workshopSlice';
import HFStatus from '../constants/HFStatus';
import store from '../store/store';
import { subscribeRosTopic } from './useRosTopic';
// The [VAR:name=json] name gate. Shared verbatim with
// `workshopSlice::setVariable`, which is the SECOND gate the same sentinel has
// to pass — see utils/variableName.js for why it lives there and not here.
import { isDisplayableVariableName, VAR_NAME_MAX_LEN } from '../utils/variableName';
import { registerDataset } from '../services/datasetsApi';
import { toastIcon } from '../components/icons/toast';

// Parse `capabilities_json` at most ONCE per distinct string (D10). Every
// /task/status tick spreads a new taskStatus reference in the reducer, so a
// per-tick `JSON.parse` would hand `useSelector` a NEW capabilities object
// identity on every message → the app shell + whole nav re-render at status
// rate (during recording: every record tick). Caching the last string→object
// pair keeps the identity stable across identical ticks. MODULE-scope, NOT a
// `useRef`: every instance of this hook hands out the same object.
let _capsCache = { str: '', obj: null };


// `HFOperationStatus.info_json` (Daten 2.0, spec §H2): '' or a JSON object
// {fps, total_episodes, total_frames, robot_type, display_name, private}. An
// older image sends no such field; anything that does not parse is ignored.
function parseInfoJson(text) {
  if (typeof text !== 'string' || !text) return null;
  try {
    const v = JSON.parse(text);
    return v && typeof v === 'object' && !Array.isArray(v) ? v : null;
  } catch {
    return null;
  }
}

// Does the Aufnahme finish card show `repoId` right now? Only while the card
// is on screen: after „Neue Aufnahme" the upload is still tracked but nothing
// shows it, so a toast does.
function finishCardShowsRepo(state, repoId) {
  const finish = state.tasks?.recordSession?.finish;
  const sessionRepo = finish?.expectedRepoId || finish?.repoId;
  return state.ui?.currentPage === PageType.RECORD
    && !finish?.dismissed && !!repoId && repoId === sessionRepo;
}

/**
 * What the robot says, into the store, as boxes and as sounds. `robotTopics`:
 * the robot's own topics (/task/status, /heartbeat, /training/status,
 * /huggingface/status), subscribed at mount and heard by ONE instance,
 * StudentApp's, for every page: each message toasts, beeps, dispatches and
 * registers an upload where it is heard, so a second listener does it twice.
 * Roboter Studio passes false: its instance has the program's topics alone,
 * which it asks for by the returned functions and which end with the page.
 */
export function useRosTopicSubscription({ robotTopics = true } = {}) {
  const taskStatusTopicRef = useRef(null);
  const heartbeatTopicRef = useRef(null);
  const trainingStatusTopicRef = useRef(null);
  const workflowStatusTopicRef = useRef(null);
  const workflowSensorsTopicRef = useRef(null);
  const previousPhaseRef = useRef(null);
  const audioContextRef = useRef(null);
  // The timers of beeps scheduled for later: cleanup cancels what has not
  // played, so no beep sounds (and no AudioContext opens) after unmount.
  const beepTimersRef = useRef(new Set());
  // Episode number that already received its 3-seconds-left warning beeps.
  const lastWarnEpisodeRef = useRef(null);
  const hfStatusTopicRef = useRef(null);
  const lastTrainingUpdateRef = useRef(0);

  const dispatch = useDispatch();
  const rosbridgeUrl = useSelector((state) => state.ros.rosbridgeUrl);
  const [connected, setConnected] = useState(false);

  const initializeAudioContext = useCallback(() => {
    if (!audioContextRef.current) {
      audioContextRef.current = new (window.AudioContext || window.webkitAudioContext)();
    }
    return audioContextRef.current;
  }, []);

  const playBeep = useCallback(
    async (frequency = 1000, duration = 400) => {
      const INITIAL_GAIN = 1.0;
      const FINAL_GAIN = 0.01;
      const FALLBACK_VIBRATION_PATTERN = [200, 100, 200];

      try {
        const audioContext = initializeAudioContext();

        if (audioContext.state === 'suspended') {
          await audioContext.resume();
        }

        const oscillator = audioContext.createOscillator();
        const gainNode = audioContext.createGain();

        oscillator.connect(gainNode);
        gainNode.connect(audioContext.destination);

        oscillator.frequency.value = frequency;
        oscillator.type = 'sine';

        gainNode.gain.setValueAtTime(INITIAL_GAIN, audioContext.currentTime);
        gainNode.gain.exponentialRampToValueAtTime(
          FINAL_GAIN,
          audioContext.currentTime + duration / 1000
        );

        oscillator.start(audioContext.currentTime);
        oscillator.stop(audioContext.currentTime + duration / 1000);

        console.log('Beep played successfully');
      } catch (error) {
        console.warn('Audio playback failed:', error);
        try {
          if (window.navigator && window.navigator.vibrate) {
            window.navigator.vibrate(FALLBACK_VIBRATION_PATTERN);
            console.log('Fallback to vibration');
          }
        } catch (vibrationError) {
          console.warn('Vibration fallback also failed:', vibrationError);
        }
      }
    },
    [initializeAudioContext]
  );

  const scheduleBeep = useCallback(
    (delay, frequency, duration) => {
      const id = setTimeout(() => {
        beepTimersRef.current.delete(id);
        playBeep(frequency, duration);
      }, delay);
      beepTimersRef.current.add(id);
    },
    [playBeep]
  );

  // Helper function to unsubscribe from a topic. Every ref holds the
  // subscription hooks/useRosTopic made ({stop, ready}): it follows every new
  // robot link by itself until it is stopped.
  const unsubscribeFromTopic = useCallback((topicRef, topicName) => {
    if (topicRef.current) {
      topicRef.current.stop();
      topicRef.current = null;
      console.log(`${topicName} topic unsubscribed`);
    }
  }, []);

  const cleanup = useCallback(() => {
    console.log('Starting ROS subscriptions cleanup...');

    // Unsubscribe from all topics
    unsubscribeFromTopic(taskStatusTopicRef, 'Task status');
    unsubscribeFromTopic(heartbeatTopicRef, 'Heartbeat');
    unsubscribeFromTopic(trainingStatusTopicRef, 'Training status');
    unsubscribeFromTopic(hfStatusTopicRef, 'HF status');
    // Workshop subscribers added in Phase-2/3 — without these the
    // /workflow/status and /workflow/sensors subscriptions leak onto
    // the dying ros connection and the next reconnect runs with two
    // parallel listeners. Audit round-3 §A / §NF-1.
    unsubscribeFromTopic(workflowStatusTopicRef, 'Workflow status');
    unsubscribeFromTopic(workflowSensorsTopicRef, 'Workflow sensors');

    // Reset previous phase tracking
    previousPhaseRef.current = null;

    beepTimersRef.current.forEach((id) => clearTimeout(id));
    beepTimersRef.current.clear();
    if (audioContextRef.current && audioContextRef.current.state !== 'closed') {
      audioContextRef.current.close();
      audioContextRef.current = null;
    }

    setConnected(false);
    if (robotTopics) dispatch(setHeartbeatStatus('disconnected'));
    console.log('ROS task status cleanup completed');
  }, [dispatch, robotTopics, unsubscribeFromTopic]);

  useEffect(() => {
    const enableAudioOnUserGesture = () => {
      const audioContext = initializeAudioContext();
      if (audioContext.state === 'suspended') {
        audioContext
          .resume()
          .then(() => {
            console.log('Audio enabled by user gesture');
          })
          .catch((error) => {
            console.warn('Failed to resume AudioContext on user gesture:', error);
          });
      }
    };

    const events = ['touchstart', 'touchend', 'mousedown', 'keydown', 'click'];
    events.forEach((event) => {
      document.addEventListener(event, enableAudioOnUserGesture, { once: true, passive: true });
    });

    return () => {
      events.forEach((event) => {
        document.removeEventListener(event, enableAudioOnUserGesture);
      });
    };
  }, [initializeAudioContext]);

  const subscribeToTaskStatus = useCallback(async () => {
    try {
      const RECORDING_BEEP_FREQUENCY = 1000;
      const RECORDING_BEEP_DURATION = 400;
      const BEEP_DELAY = 100;

      // hooks/useRosTopic alone asks for the link; `connected` follows the subscription.
      if (!rosbridgeUrl) return;

      // Skip if already subscribed
      if (taskStatusTopicRef.current) {
        console.log('Task status already subscribed, skipping...');
        return;
      }

      taskStatusTopicRef.current = subscribeRosTopic(rosbridgeUrl, '/task/status',
        'physical_ai_interfaces/msg/TaskStatus', {}, (msg) => {
        console.log('Received task status:', msg);

        let progress = 0;

        // Teleop force/collision e-stop. The server publishes (error kept empty)
        // phase=COLLISION when the follower was forced against an object and halted in
        // place, phase=COLLISION_HOMING while the student-triggered safe-home glide runs,
        // and phase=COLLISION_HOMED once the follower verifiably reached home. Drive the
        // blocking two-step CollisionModal off these, and clear it when a non-collision
        // status arrives (resume publishes phase=READY). Handled BEFORE the error
        // early-return below so it can never be masked by an error toast.
        const collisionStage =
          msg.phase === TaskPhase.COLLISION
            ? 'stopped'
            : msg.phase === TaskPhase.COLLISION_HOMING
              ? 'homing'
              : msg.phase === TaskPhase.COLLISION_HOMED
                ? 'homed'
                : null;
        if (collisionStage !== null) {
          dispatch(
            setCollision({
              active: true,
              stage: collisionStage,
              message: msg.current_task_instruction || '',
              // Per-joint |pos - home| (rad, joint1..joint5) for the homing
              // progress strip. Pre-rebuild server images omit the field —
              // default to [] so the modal simply hides the strip.
              jointDistToHome: Array.from(msg.joint_dist_to_home ?? []),
              // When the trip was seen — the Aufnahme session gives the
              // discarded episode its duration from it (recordSession R12).
              receivedAt: performance.now(),
              receivedWallMs: Date.now(),
            })
          );
          previousPhaseRef.current = msg.phase;
          return;
        }
        if (
          previousPhaseRef.current === TaskPhase.COLLISION ||
          previousPhaseRef.current === TaskPhase.COLLISION_HOMING ||
          previousPhaseRef.current === TaskPhase.COLLISION_HOMED
        ) {
          dispatch(
            setCollision({ active: false, stage: 'stopped', message: '', jointDistToHome: [] })
          );
        }

        // Aufnahme 2.0 (spec §3.3, owner decision F3). A RECORD tick's
        // `[WARNUNG]` is a warning, not a failure: it becomes a page notice and
        // the tick is processed like any other (with `error: ''`), so the page
        // keeps its phase and the terminating READY tick can carry the reason
        // an upload was blocked. Every other error — a hard record error, any
        // Inferenz tick, a warning outside a recording — keeps HEAD's path: red
        // toast and the tick is dropped. On the Aufnahme page a hard error of
        // the page's own session is shown by the page instead of a toast.
        // `taskStatus.error` therefore stays '' for every dispatched tick
        // (H18: the HealthCard reads it).
        const isWarn = msg.error.startsWith('[WARNUNG]');
        const recordTickMsg = msg.task_info?.task_type === 'record';
        const st = store.getState();
        const rs = st.tasks?.recordSession;
        const recordActive = !!(rs?.active || rs?.pendingStart);
        const onRecord = st.ui?.currentPage === PageType.RECORD;
        let recordWarn = '';
        if (msg.error !== '') {
          console.log('error:', msg.error);
          if (isWarn && recordTickMsg) {
            recordWarn = msg.error.replace(/^\[WARNUNG\]\s*/, '');
            dispatch(recordNoticeSet({ kind: 'warn', text: recordWarn, at: Date.now() }));
            if (!onRecord) toast(recordWarn, { icon: toastIcon('warning') });
            // fall through: this tick is processed like any other
          } else {
            if (recordActive) {
              dispatch(recordNoticeSet({ kind: 'error', text: msg.error, at: Date.now() }));
            }
            if (!(recordActive && onRecord)) toast.error(msg.error);
            return;
          }
        }

        const currentPhase = msg.phase;
        const previousPhase = previousPhaseRef.current;

        // Audio cues (leLab-comparison PR-3). A student demonstrating a
        // manipulation task watches the ARM, not the screen — sound is the
        // right channel for phase changes. Muteable via the ControlPanel
        // „Ton"-toggle (localStorage, read fresh each event so the toggle
        // applies without re-subscribing).
        const audioMuted = localStorage.getItem('edubotics_audio_muted') === '1';

        if (currentPhase === TaskPhase.RECORDING && previousPhase !== TaskPhase.RECORDING) {
          console.log('Recording started - playing beep sound');
          // New episode/session entering RECORDING — re-arm the 3-seconds
          // warning (the episode counter restarts per session, and a stale
          // ref from the previous session could suppress one warning).
          lastWarnEpisodeRef.current = null;

          if (!audioMuted) {
            scheduleBeep(BEEP_DELAY, RECORDING_BEEP_FREQUENCY, RECORDING_BEEP_DURATION);
          }

          // The Aufnahme page shows the start itself („Los!"); elsewhere the
          // toast is still the only sign of it.
          if (!onRecord) toast.success('Aufnahme gestartet!', { icon: toastIcon('record') });
        }

        // Falling two-tone when the episode leaves RECORDING (auto-save or
        // reset) — the eyes-on-arm signal that this take is in the can.
        if (
          previousPhase === TaskPhase.RECORDING &&
          (currentPhase === TaskPhase.SAVING || currentPhase === TaskPhase.RESETTING) &&
          !audioMuted
        ) {
          playBeep(660, 180);
          scheduleBeep(200, 440, 220);
        }

        // Triple warning beep in the final 3 s before the episode
        // auto-saves, once per episode (guarded by episode number).
        if (
          currentPhase === TaskPhase.RECORDING &&
          msg.total_time > 0 &&
          msg.total_time - msg.proceed_time <= 3 &&
          lastWarnEpisodeRef.current !== msg.current_episode_number &&
          !audioMuted
        ) {
          lastWarnEpisodeRef.current = msg.current_episode_number;
          [0, 250, 500].forEach((delay) => {
            scheduleBeep(delay, 880, 120);
          });
        }

        previousPhaseRef.current = currentPhase;

        // Calculate progress percentage
        if (msg.phase === TaskPhase.SAVING) {
          // Saving data phase
          progress = msg.encoding_progress || 0;
        } else {
          // all other phases
          progress = msg.total_time > 0 ? (msg.proceed_time / msg.total_time) * 100 : 0;
        }

        const isRunning =
          msg.phase === TaskPhase.WARMING_UP ||
          msg.phase === TaskPhase.RESETTING ||
          msg.phase === TaskPhase.RECORDING ||
          msg.phase === TaskPhase.SAVING ||
          msg.phase === TaskPhase.INFERENCING ||
          msg.phase === TaskPhase.INFERENCE_LOADING;

        // May the ROBOT tell this browser who the student is?
        //
        // `task_info.user_id` is the Hugging Face account a recording uploads
        // under — the one genuinely person-scoped field on this wire. The ROS
        // node keeps its own copy for the life of a task, so it survives BOTH a
        // sign-out and a change of student: nothing unsubscribes and nothing
        // can, because the browser still has to show the running task. Two
        // executed leaks, one adopt:
        //   * after `signOutStudent`, ONE tick put the previous student's id
        //     back into Redux AND into storage (`setTaskInfo` re-persists a
        //     truthy userId), with no user action at all;
        //   * student B signing in while the node still holds A's `user_id`
        //     inherited it the same way — for which "is anybody signed in?" is
        //     no answer at all, since somebody is.
        //
        // So the gate is an IDENTITY comparison, not a session check. The one
        // student-scoped identity in the store is `auth.hfUsername`, and it is
        // the SAME id space as `task_info.user_id` for the student's own
        // account: the cloud sets it from the stored token's own `whoami`
        // (PUT /me/hf-token, put on the robot by useHfTokenSync), and the
        // recorder sends the Benutzer-ID that same token reports. Fail-safe by
        // construction — `hfUsername` is null until `/me` resolves and is
        // cleared by `signedOut`, and a null never equals a non-empty id, so an
        // unknown identity adopts nothing. (A student who uploads under an
        // ORGANISATION from the Benutzer-ID list is not named by it; the task
        // then simply is not re-adopted after a reload.)
        //
        // Accepted cost: a student on the „Ohne Anmeldung fortfahren" offline
        // escape — since the student login gate (utils/authGate) the only way
        // to reach these pages signed out — no longer inherits the id of a task
        // started elsewhere; they keep their own persisted Benutzer-ID in a
        // field that is read-only while a task runs anyway. `taskStatus.userId`
        // is read only by the Aufnahme page for a running session (its locked
        // task card and save name), which then names no account.
        const myHfUsername = store.getState().auth?.hfUsername || '';
        const robotUserId = msg.task_info?.user_id || '';
        const robotNamesMe = Boolean(myHfUsername) && robotUserId === myHfUsername;

        // ROS message to React state
        const statusPayload = {
          robotType: msg.robot_type || '',
          taskName: msg.task_info?.task_name || 'idle',
          running: isRunning,
          phase: msg.phase || 0,
          progress: Math.round(progress),
          totalTime: msg.total_time || 0,
          proceedTime: msg.proceed_time || 0,
          currentEpisodeNumber: msg.current_episode_number || 0,
          currentScenarioNumber: msg.current_scenario_number || 0,
          currentTaskInstruction: msg.current_task_instruction || '',
          // The running task's own instruction list: `current_task_instruction`
          // is '' until the recorder's first frame (a fresh DataManager per
          // start), so the warm-up of every session would show none.
          taskInstruction: msg.task_info?.task_instruction || [],
          userId: robotNamesMe ? robotUserId : '',
          usedStorageSize: msg.used_storage_size || 0,
          totalStorageSize: msg.total_storage_size || 0,
          usedCpu: msg.used_cpu || 0,
          usedRamSize: msg.used_ram_size || 0,
          totalRamSize: msg.total_ram_size || 0,
          // Always '' (H18, F3): a dispatched tick never carries an error; a
          // record warning travels in `recordWarn` and the page notice.
          error: '',
          topicReceived: true,
          // Aufnahme 2.0 (spec §3.2): the running task's plan off the wire and
          // when this tick arrived. Additive — nothing else reads them.
          taskType: msg.task_info?.task_type || '',
          fps: msg.task_info?.fps || 0,
          numEpisodes: msg.task_info?.num_episodes || 0,
          episodeTime: msg.task_info?.episode_time_s || 0,
          warmupTime: msg.task_info?.warmup_time_s || 0,
          resetTime: msg.task_info?.reset_time_s || 0,
          pushToHub: msg.task_info?.push_to_hub === true,
          // The running session's keywords and visibility (`!== false`: absent
          // reads private).
          tags: msg.task_info?.tags || [],
          privateMode: msg.task_info?.private_mode !== false,
          recordWarn,
          receivedAt: performance.now(),
          receivedWallMs: Date.now(),
        };

        // Robot profile id + capability manifest ride the same wire (D2). Add
        // them ONLY when the wire fields are non-empty. Two reasons a tick
        // carries no usable identity:
        //  - PRE-CAPABILITY / old server image (sends ''). The collision monitor
        //    now self-stamps identity (_stamp_identity), so it no longer emits
        //    empty identity — but the degraded-boot path (communicator=None)
        //    still can, and both must never wipe a settled profile/caps.
        // `capabilities_json` is parsed at most once per distinct string via the
        // module cache (D10); a parse error OR an incomplete manifest ('{}',
        // partial) keeps the previous cached object and OMITs the key so a
        // malformed/empty tick can't null it out or fail open.
        if (msg.robot_profile) {
          statusPayload.robotProfile = msg.robot_profile;
        }
        const capsStr = msg.capabilities_json;
        if (capsStr) {
          if (capsStr !== _capsCache.str) {
            try {
              const parsed = JSON.parse(capsStr);
              if (isValidCapabilities(parsed)) {
                _capsCache = { str: capsStr, obj: parsed };
                statusPayload.capabilities = parsed;
              } else {
                // Valid JSON but not a COMPLETE manifest ('{}', partial,
                // non-boolean values). Cache the string so we don't re-validate
                // it every tick, keep the last good object, and OMIT the key so
                // the reducer keeps the settled manifest (no fail-open).
                _capsCache = { str: capsStr, obj: _capsCache.obj };
              }
            } catch (e) {
              // Malformed caps JSON — keep the previous good object (string-key
              // it so we don't re-parse the same bad string every tick) and
              // OMIT the key so the reducer keeps the last good value.
              _capsCache = { str: capsStr, obj: _capsCache.obj };
            }
          } else if (_capsCache.obj) {
            // Same string as last time → reuse the cached object (stable identity).
            statusPayload.capabilities = _capsCache.obj;
          }
        }

        dispatch(setTaskStatus(statusPayload));

        // The form is the student's own (E2E-08): a task the robot holds is
        // adopted into it ONLY when it names the signed-in student
        // (`robotNamesMe`, above), only a recording (the form is the Aufnahme
        // form: a „In der Cloud" run is started from it with the model's task
        // type, policy and trained fps over it, and its echo wrote the model's
        // fps into the student's next recording, which D4's resume check then
        // refuses for the same dataset), and only a real task (D8 companion #1:
        // the idle identity tick and the collision monitor's bare ticks carry a
        // default-constructed task_info with no task_name, which would wipe
        // the form every ~3 s while the student types). The node keeps
        // `task_info` for the life of a task, so a tick still carries a task
        // another student started (a shared robot, a PC handed over); copied
        // field by field, its name, fps and episode plan became this
        // student's next Start, and its Benutzer-ID and visibility had to be
        // gated one by one. One gate now, for every field; a not-mine running
        // task is shown from `taskStatus` instead (statusPayload above). The
        // student's own task, after a reload, is adopted as before.
        // `pushToHub` is adopted for nobody, the own task included: the
        // wire's push_to_hub is the RECORDER's decision (the starter's
        // switch, turned off when the robot's token is missing or refused),
        // not a choice; the Aufnahme page reads the running session's from
        // taskStatus.pushToHub.
        if (msg.task_info && robotNamesMe && msg.task_info.task_type === 'record'
          && (isRunning || msg.task_info.task_name)) {
          const infoUpdate = {
            taskName: msg.task_info.task_name || '',
            taskType: msg.task_info.task_type || '',
            taskInstruction: msg.task_info.task_instruction || [],
            policyPath: msg.task_info.policy_path || '',
            recordInferenceMode: msg.task_info.record_inference_mode || false,
            fps: msg.task_info.fps || 0,
            episodeTime: msg.task_info.episode_time_s || 0,
            resetTime: msg.task_info.reset_time_s || 0,
            numEpisodes: msg.task_info.num_episodes || 0,
            useOptimizedSave: msg.task_info.use_optimized_save_mode || false,
            recordRosBag2: msg.task_info.record_rosbag2 || false,
            userId: robotUserId,
            // `!== false`, not `|| false`: an absent or garbled flag reads as
            // private instead of failing open to public, like TaskInfo.msg's
            // own `bool private_mode true`.
            privateMode: msg.task_info.private_mode !== false,
          };
          // In a session this page started the form has the student's choice; the wire has what the recorder made of it
          // for this one dataset (earlier private lessons keep it private), and the next task is another one.
          const { pendingStart, startedHere } = store.getState().tasks.recordSession || {};
          if (pendingStart || startedHere) delete infoUpdate.privateMode;

          // Only overwrite user-editable fields (tags, warmupTime) when a task is actively running,
          // so the server's values don't erase what the student typed in the UI.
          if (isRunning) {
            infoUpdate.tags = msg.task_info.tags || [];
            infoUpdate.warmupTime = msg.task_info.warmup_time_s || 0;
          }

          dispatch(setTaskInfo(infoUpdate));

          // Set multi-task index safely with null checks and optimized search
          if (msg.task_info.task_instruction && msg.current_task_instruction) {
            const taskIndex = msg.task_info.task_instruction.indexOf(msg.current_task_instruction);
            if (taskIndex !== -1) {
              dispatch(setMultiTaskIndex(taskIndex));
            } else {
              dispatch(setMultiTaskIndex(undefined));
            }
          }

          if (msg.task_info.task_instruction.length > 1) {
            dispatch(setUseMultiTaskMode(true));
          } else {
            dispatch(setUseMultiTaskMode(false));
          }
        }
      }, () => setConnected(true));
      await taskStatusTopicRef.current.ready;
    } catch (error) {
      console.error('Failed to subscribe to task status topic:', error);
    }
  }, [dispatch, rosbridgeUrl, playBeep, scheduleBeep]);

  const subscribeToHeartbeat = useCallback(async () => {
    try {
      // hooks/useRosTopic alone asks for the link; `connected` follows the subscription.
      if (!rosbridgeUrl) return;

      // Skip if already subscribed
      if (heartbeatTopicRef.current) {
        console.log('Heartbeat already subscribed, skipping...');
        return;
      }

      heartbeatTopicRef.current = subscribeRosTopic(rosbridgeUrl, '/heartbeat', 'std_msgs/msg/Empty', {}, () => {
        dispatch(setHeartbeatStatus('connected'));
        dispatch(setLastHeartbeatTime(Date.now()));
      }, () => setConnected(true));
      await heartbeatTopicRef.current.ready;

      console.log('Heartbeat subscription established');
    } catch (error) {
      console.error('Failed to subscribe to heartbeat topic:', error);
    }
  }, [dispatch, rosbridgeUrl]);

  // Start connection and subscription
  useEffect(() => {
    if (!rosbridgeUrl) return;

    const initializeSubscriptions = async () => {
      // Cleanup previous subscriptions before creating new ones
      cleanup();

      try {
        await subscribeToTaskStatus();
        await subscribeToHeartbeat();
        await subscribeToTrainingStatus();
        await subscribeHFStatus();
      } catch (error) {
        console.error('Failed to initialize ROS subscriptions:', error);
      }
    };

    if (robotTopics) initializeSubscriptions();

    return cleanup;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rosbridgeUrl]); // Only rosbridgeUrl as dependency to prevent unnecessary re-subscriptions

  // Helper function to get phase name
  const getPhaseName = useCallback((phase) => {
    const phaseNames = {
      [TaskPhase.READY]: 'NONE',
      [TaskPhase.WARMING_UP]: 'WARMING_UP',
      [TaskPhase.RESETTING]: 'RESETTING',
      [TaskPhase.RECORDING]: 'RECORDING',
      [TaskPhase.SAVING]: 'SAVING',
      [TaskPhase.STOPPED]: 'STOPPED',
      [TaskPhase.INFERENCING]: 'INFERENCING',
    };
    return phaseNames[phase] || 'UNKNOWN';
  }, []);

  const subscribeToTrainingStatus = useCallback(async () => {
    try {
      // hooks/useRosTopic alone asks for the link; `connected` follows the subscription.
      if (!rosbridgeUrl) return;

      // Skip if already subscribed
      if (trainingStatusTopicRef.current) {
        console.log('Training status already subscribed, skipping...');
        return;
      }

      trainingStatusTopicRef.current = subscribeRosTopic(rosbridgeUrl, '/training/status',
        'physical_ai_interfaces/msg/TrainingStatus', {}, (msg) => {
        // Errors always pass through immediately
        if (msg.error !== '') {
          console.log('error:', msg.error);
          toast.error(msg.error);
          return;
        }

        // Throttle progress updates to max 1/sec to avoid excessive re-renders
        const now = Date.now();
        if (now - lastTrainingUpdateRef.current < 1000) return;
        lastTrainingUpdateRef.current = now;

        console.log('Received training status:', msg);

        // ROS message to React state
        dispatch(
          setTrainingInfo({
            datasetRepoId: msg.training_info.dataset || '',
            policyType: msg.training_info.policy_type || '',
            outputFolderName: msg.training_info.output_folder_name || '',
            seed: msg.training_info.seed || 0,
            numWorkers: msg.training_info.num_workers || 0,
            batchSize: msg.training_info.batch_size || 0,
            steps: msg.training_info.steps || 0,
            evalFreq: msg.training_info.eval_freq || 0,
            logFreq: msg.training_info.log_freq || 0,
            saveFreq: msg.training_info.save_freq || 0,
          })
        );

        const datasetParts = msg.training_info.dataset.split('/');
        dispatch(setSelectedUser(datasetParts[0] || ''));
        dispatch(setSelectedDataset(datasetParts[1] || ''));
        dispatch(setIsTraining(msg.is_training));
        dispatch(setCurrentStep(msg.current_step || 0));
        dispatch(setCurrentLoss(msg.current_loss));
        dispatch(setTopicReceived(true));
        dispatch(setLastUpdate(now));
      }, () => setConnected(true));
      await trainingStatusTopicRef.current.ready;
    } catch (error) {
      console.error('Failed to subscribe to training status topic:', error);
    }
  }, [dispatch, rosbridgeUrl]);

  // Register a freshly-uploaded HF dataset in the cloud registry, with one
  // retry on a transient failure and a German warning toast on final
  // failure. Reads the access token + task context from the store at call
  // time (this runs inside a ROS topic callback, not a render), so it has no
  // reactive deps. Best-effort by contract — never throws into the caller.
  //
  // Daten 2.0 (spec §E5): the metadata comes from the upload itself
  // (`HFOperationStatus.info_json`: fps, episodes, frames, robot type, display
  // name, the repo's real visibility). The Aufnahme form's task name is used
  // only for the repo the record session itself expects — a Daten upload is
  // named by its own `display_name` (else the repo leaf), never by whatever the
  // Aufnahme form holds.
  // The repos this page's own record sessions upload, remembered past the
  // finish card (a new session replaces it while the previous upload may still
  // run): only an upload this page started is registered (RV2D-2, below).
  const ownUploadsRef = useRef(new Set());

  const registerUploadedDataset = useCallback((repoId, msg = {}) => {
    // The Aufnahme finish card's third step follows this registration
    // (recordSession R15): pending → done | failed | skipped.
    const at = () => Date.now();
    dispatch(recordRegisterStatus({ repoId, state: 'pending', at: at() }));
    const accessToken = store.getState().auth.session?.access_token;
    if (!accessToken) {
      dispatch(recordRegisterStatus({ repoId, state: 'skipped', at: at() }));
      // No cloud session. Since the student login gate (utils/authGate) this
      // branch is reachable ONLY through the „Ohne Anmeldung fortfahren"
      // offline escape — which is also the behaviour change worth stating: with
      // a login enforced, EVERY ordinary recording now auto-registers in the
      // cloud dataset registry, where before this skip was the common case.
      // (That registry is what makes GDPR erasure enumerable, so the change is
      // a good one.) The student can still sync later from the Training tab;
      // nothing to warn about here.
      console.warn('[datasets] skip auto-register: not signed in');
      return;
    }
    const st = store.getState();
    const taskInfo = st.tasks?.taskInfo || {};
    const finish = st.tasks?.recordSession?.finish;
    const isRecordSession = !!repoId && !!finish?.expectedRepoId && repoId === finish.expectedRepoId;
    const info = parseInfoJson(msg.info_json);
    const repoLeaf = repoId.split('/').slice(1).join('/') || repoId;
    const name = isRecordSession
      ? (taskInfo.taskName || repoLeaf)
      : ((info && info.display_name) || repoLeaf);
    const positive = (v) => (Number.isFinite(Number(v)) && Number(v) > 0 ? Number(v) : undefined);
    const payload = {
      hf_repo_id: repoId,
      name,
      description: '',
      fps: positive(info && info.fps) ?? (taskInfo.fps || undefined),
      robot_type: (info && info.robot_type) || st.tasks?.taskStatus?.robotType || undefined,
    };
    const episodes = positive(info && info.total_episodes);
    const frames = positive(info && info.total_frames);
    if (episodes !== undefined) payload.episode_count = episodes;
    if (frames !== undefined) payload.total_frames = frames;

    const RETRY_DELAY_MS = 1500;
    const attempt = (retriesLeft) => {
      registerDataset(accessToken, payload).then(() => {
        dispatch(recordRegisterStatus({ repoId, state: 'done', at: at() }));
      }).catch((err) => {
        const status = err?.status;
        // A 4xx (already-registered 409, auth 401/403, validation 422) won't
        // be fixed by retrying — only retry transient (5xx / network) once.
        const transient = !status || status >= 500;
        if (retriesLeft > 0 && transient) {
          console.warn(
            '[datasets] register failed, retrying once:',
            err?.message || err
          );
          setTimeout(() => attempt(retriesLeft - 1), RETRY_DELAY_MS);
          return;
        }
        // A 409 (already known) is a success from the student's POV — the
        // dataset IS in the registry. Don't alarm them.
        if (status === 409) {
          console.warn('[datasets] already registered (409) — treating as ok');
          dispatch(recordRegisterStatus({ repoId, state: 'done', at: at() }));
          return;
        }
        console.warn(
          '[datasets] register failed (final):',
          err?.message || err
        );
        dispatch(recordRegisterStatus({ repoId, state: 'failed', at: at() }));
        // While the Aufnahme finish card shows this repo, its third step
        // already says the registration failed (and how to fix it): no second
        // voice (spec §E5, the round-7 KNOWN-ISSUES item).
        if (finishCardShowsRepo(store.getState(), repoId)) return;
        toast.error(
          'Datensatz konnte nicht automatisch registriert werden – im ' +
            'Training-Tab „Datensätze synchronisieren" klicken.',
          { duration: 7000 }
        );
      });
    };
    attempt(1);
  }, [dispatch]);

  const subscribeHFStatus = useCallback(async () => {
    try {
      // hooks/useRosTopic alone asks for the link; `connected` follows the subscription.
      if (!rosbridgeUrl) return;

      // Skip if already subscribed
      if (hfStatusTopicRef.current) {
        console.log('HF status already subscribed, skipping...');
        return;
      }

      hfStatusTopicRef.current = subscribeRosTopic(rosbridgeUrl, '/huggingface/status',
        'physical_ai_interfaces/msg/HFOperationStatus', {}, (msg) => {
        console.log('Received HF status:', msg);

        const status = msg.status;
        const operation = msg.operation;
        const repoId = msg.repo_id;
        // const localPath = msg.local_path;
        const message = msg.message;
        const progressCurrent = msg.progress_current;
        const progressTotal = msg.progress_total;
        const progressPercentage = msg.progress_percentage;
        // Daten 2.0 (spec §H2): an old image sends neither field.
        const repoType = msg.repo_type || '';

        // The Aufnahme finish card follows its own upload (recordSession
        // R14) and says what a toast would; on that page the toast for the
        // session's repo is skipped. Every other upload/download still toasts.
        let finishShowsIt = false;
        if (operation === 'upload') {
          const expected = store.getState().tasks?.recordSession?.finish?.expectedRepoId;
          if (expected && repoId === expected) ownUploadsRef.current.add(repoId);
          dispatch(recordUploadStatus({
            repoId,
            status,
            percentage: Number(progressPercentage) || 0,
            message: message || '',
            isPrivate: parseInfoJson(msg.info_json)?.private,
            at: Date.now(),
          }));
          finishShowsIt = finishCardShowsRepo(store.getState(), repoId);
        }

        // A transfer the Daten page started: that page shows the mockup's
        // toast, so this hook does not (spec §E5). Its terminal result is
        // left for the page; off the page nothing would show it, so the hook
        // toasts the robot's sentence then and forgets the transfer.
        const hfState = store.getState();
        const datenTransfer = repoId ? hfState.editDataset?.transfers?.[repoId] : null;
        const terminal = status === 'Failed' || status === 'Success';
        let quiet = finishShowsIt;
        if (datenTransfer && terminal && operation === datenTransfer.kind) {
          dispatch(setTransferResult({ repoId, status, message }));
          if (hfState.ui?.currentPage === PageType.EDIT_DATASET) quiet = true;
          else dispatch(removeTransfer(repoId));
        }

        // Only an upload THIS page started is registered (below): its own
        // record session's repo (`expectedRepoId` is set only for a session
        // started here, `ownUploadsRef`) or its own Daten transfer.
        const startedHere = ownUploadsRef.current.has(repoId)
          || (!!datenTransfer && datenTransfer.kind === 'upload');
        if (terminal) ownUploadsRef.current.delete(repoId);
        if (status === 'Failed') {
          if (!quiet) toast.error(message);
        } else if (status === 'Success') {
          if (!quiet) toast.success(message);
          // Register the freshly-uploaded HF dataset in the cloud
          // registry so group siblings can discover it. Best-effort:
          // failure here doesn't break recording. Hardened (vs the old
          // silent single-shot `.catch`): require the access token,
          // retry once on a transient failure, and on FINAL failure show
          // a German warning toast pointing at the manual sync button —
          // so a dropped registration is visible, not silently lost.
          // A MODEL upload is never a dataset (spec §E5), and a PRIVATE
          // Daten upload is not registered: the registry's reads are
          // anonymous and cannot see it, so the registration would always
          // fail with „nicht gefunden".
          // Only an upload THIS page started is registered (`startedHere`):
          // the registration marks a dataset as the student's own upload for a
          // confirmed erasure (owner OQ-RV1), so a page that merely sees
          // another device's upload finish on a shared robot registers nothing
          // (owner OQ-RV2-1 = (a), RV2D-2).
          const info = parseInfoJson(msg.info_json);
          const privateDaten = !!datenTransfer && !!info && info.private === true;
          if (operation === 'upload' && repoId && repoId.includes('/')
              && repoType !== 'model' && !privateDaten && startedHere) {
            registerUploadedDataset(repoId, msg);
          }
        }

        console.log('status:', status);

        // Check the current status from the store
        const currentStatus = store.getState().editDataset.hfStatus;

        if (
          (currentStatus === HFStatus.SUCCESS || currentStatus === HFStatus.FAILED) &&
          status === HFStatus.IDLE
        ) {
          console.log('Maintaining SUCCESS status, skipping IDLE update');
          // Skip updating the status
        } else {
          console.log('Updating HF status to:', status);
          dispatch(setHFStatus(status));
        }

        if (operation === 'upload') {
          dispatch(
            setUploadStatus({
              current: progressCurrent,
              total: progressTotal,
              percentage: Number(progressPercentage || 0).toFixed(2),
            })
          );
        }
      }, () => setConnected(true));
      await hfStatusTopicRef.current.ready;

      console.log('HF status subscription established');
    } catch (error) {
      console.error('Failed to subscribe to HF status topic:', error);
    }
  }, [dispatch, rosbridgeUrl, registerUploadedDataset]);

  // Manual initialization function
  const initializeSubscriptions = useCallback(async () => {
    if (!rosbridgeUrl) {
      console.warn('Cannot initialize subscriptions: rosbridgeUrl is not set');
      return;
    }

    console.log('Manually initializing ROS subscriptions...');

    // Cleanup previous subscriptions before creating new ones
    cleanup();

    try {
      await subscribeToTaskStatus();
      await subscribeToHeartbeat();
      await subscribeToTrainingStatus();
      await subscribeHFStatus();
      console.log('ROS subscriptions initialized successfully');
    } catch (error) {
      console.error('Failed to initialize ROS subscriptions:', error);
    }
  }, [
    rosbridgeUrl,
    cleanup,
    subscribeToTaskStatus,
    subscribeToHeartbeat,
    subscribeToTrainingStatus,
    subscribeHFStatus,
  ]);

  // Intercept inline output tokens emitted by the workflow runtime via
  // ctx.log. We use a single text channel for all auxiliary outputs:
  //   "[SOUND]"             — play the default 880 Hz beep
  //   "[TONE:F:S]"          — play a tone of F Hz for S seconds
  //   "[SPEAK:text]"        — speak `text` via window.speechSynthesis (de-DE)
  //   "[TOAST:level:sec:t]" — on-screen react-hot-toast popup (level →
  //                           info/success/warning/error, sec = duration)
  //   "[VAR:name=json]"     — variable inspector update
  //   "[CNT:name=int]"      — Zähler inspector update (own section, own map)
  // None of the tokens leak into the user-visible log strip.
  const interceptToken = useCallback((message) => {
    if (typeof message !== 'string') return { intercepted: false };
    if (message === '[SOUND]') {
      playBeep(880, 250);
      return { intercepted: true };
    }
    let m = /^\[TONE:([\d.]+):([\d.]+)\]$/.exec(message);
    if (m) {
      const freq = Math.max(50, Math.min(8000, Number(m[1])));
      const seconds = Math.max(0.05, Math.min(5, Number(m[2])));
      playBeep(freq, Math.round(seconds * 1000));
      return { intercepted: true };
    }
    m = /^\[SPEAK:(.*)\]$/s.exec(message);
    if (m) {
      try {
        if (window.speechSynthesis && window.SpeechSynthesisUtterance) {
          // Cap the spoken text — a workflow that logs a 50 kB
          // sentinel shouldn't queue an audio book.
          const spokenText = String(m[1] ?? '').slice(0, 500);
          const u = new window.SpeechSynthesisUtterance(spokenText);
          u.lang = 'de-DE';
          // Cancel any in-flight utterance so a tight loop of speak
          // blocks doesn't queue dozens of seconds of audio.
          window.speechSynthesis.cancel();
          window.speechSynthesis.speak(u);
        }
      } catch (e) {
        console.warn('SpeechSynthesis failed', e);
      }
      return { intercepted: true };
    }
    // [TOAST:level:sec:text] — on-screen popup via the existing react-hot-toast
    // instance (already imported above). The level alternation in the regex
    // restricts it to the 4 known severities, so a malformed token is NOT
    // intercepted (it falls through and stays visible in the log strip). The
    // text is the last capture, so it may itself contain ':' (the backend
    // strips ']' so it can't break the closing bracket).
    m = /^\[TOAST:(info|success|warning|error):([\d.]+):(.*)\]$/s.exec(message);
    if (m) {
      const level = m[1];
      const seconds = Math.max(1, Math.min(15, Number(m[2]) || 3));
      const text = String(m[3] ?? '').slice(0, 240);
      try {
        const opts = { duration: seconds * 1000 };
        if (level === 'success') {
          toast.success(text, opts);
        } else if (level === 'error') {
          toast.error(text, opts);
        } else if (level === 'warning') {
          toast(text, { ...opts, icon: toastIcon('warning') });
        } else {
          toast(text, opts);
        }
      } catch (e) {
        // toast unavailable in a non-DOM test env — never break the feed.
        console.warn('TOAST token failed', e);
      }
      return { intercepted: true };
    }
    m = /^\[VAR:([^=]+)=(.*)\]$/s.exec(message);
    if (m) {
      try {
        // Harden against prototype-pollution and unbounded growth.
        // Audit round-3 §B / §38 — the JSON payload is capped so a runaway
        // workflow can't balloon Redux state. The NAME is judged by
        // `isDisplayableVariableName`, which is deliberately NOT an identifier
        // shape (RS-49: „meine Zahl" is a name Blockly really hands back); its
        // job here is to keep control characters off an unauthenticated wire.
        const rawName = String(m[1] ?? '');
        const rawValue = String(m[2] ?? '');
        if (rawName.length > VAR_NAME_MAX_LEN || rawValue.length > 4096) {
          return { intercepted: true };
        }
        if (!isDisplayableVariableName(rawName)) {
          return { intercepted: true };
        }
        if (rawName === '__proto__' || rawName === 'constructor' || rawName === 'prototype') {
          return { intercepted: true };
        }
        let value = null;
        try {
          value = JSON.parse(rawValue);
        } catch (e) {
          value = rawValue;
        }
        store.dispatch(setVariable({ name: rawName, value }));
      } catch (e) {
        console.warn('VAR token parse failed', e);
      }
      return { intercepted: true };
    }
    // [CNT:name=int] — the „Zähler" half of the Debug-Panel. A SEPARATE token
    // and a separate map from [VAR:], because „Punkte" is pre-filled in all
    // three Zähler blocks and is just as plausible a variable name: one shared
    // store would have a student's variable and their counter overwrite each
    // other silently.
    //
    // The NAME capture is GREEDY where [VAR:]'s is `[^=]+`, and that is not a
    // stylistic difference. `blocks/counters.js::counterNameValidator` forbids
    // only `[\r\n\0[\]]`, so „Punkte=2" is a counter name a student can type
    // today — and it may NOT be forbidden retroactively, because a Blockly
    // field validator also runs during deserialization and would rewrite names
    // inside already-saved workflows. Greedy + a digits-only value splits on
    // the LAST `=`, which is unambiguous (a value can contain none), so such a
    // sentinel still FRAMES, is refused by the name gate below, and is
    // CONSUMED. With `[^=]+` the frame would simply fail to match and the raw
    // `[CNT:Punkte=2=5]` would print itself into the student's Protokoll on
    // every single increment.
    m = /^\[CNT:(.+)=(-?\d+)\]$/s.exec(message);
    if (m) {
      try {
        const rawName = String(m[1] ?? '');
        const rawDigits = String(m[2] ?? '');
        // 15 digits keeps parseInt exact (< 2^53) with 5 to spare over the
        // server's own 1e9 clamp in handlers/counters.py::_COUNTER_MAX.
        if (rawName.length > VAR_NAME_MAX_LEN || rawDigits.replace('-', '').length > 15) {
          return { intercepted: true };
        }
        // The SAME predicate the [VAR:] gate and both reducers use.
        if (!isDisplayableVariableName(rawName)) {
          return { intercepted: true };
        }
        if (rawName === '__proto__' || rawName === 'constructor' || rawName === 'prototype') {
          return { intercepted: true };
        }
        store.dispatch(setCounter({ name: rawName, value: Number.parseInt(rawDigits, 10) }));
      } catch (e) {
        console.warn('CNT token parse failed', e);
      }
      return { intercepted: true };
    }
    return { intercepted: false };
  }, [playBeep]);

  const subscribeToWorkflowSensors = useCallback(async () => {
    if (!rosbridgeUrl) return;
    // Subscribed already: hooks/useRosTopic keeps it on every new robot link.
    if (workflowSensorsTopicRef.current) return;
    try {
      // Audit §A.r3: `connected` here too, so a caller that mounts only
      // /workflow/sensors gets an accurate flag — set by the subscription
      // itself once it is on a connection (hooks/useRosTopic alone asks).
      const sub = subscribeRosTopic(rosbridgeUrl, '/workflow/sensors',
        'physical_ai_interfaces/msg/SensorSnapshot', {}, (msg) => {
        dispatch(setSensorSnapshot({
          follower_joints: Array.from(msg.follower_joints || []),
          gripper_opening: Number(msg.gripper_opening || 0),
          visible_apriltag_ids: Array.from(msg.visible_apriltag_ids || []),
        }));
      }, () => setConnected(true));
      workflowSensorsTopicRef.current = sub;
      await sub.ready;
    } catch (e) {
      console.error('subscribeToWorkflowSensors failed:', e);
    }
  }, [dispatch, rosbridgeUrl]);

  const subscribeToWorkflowStatus = useCallback(async () => {
    if (!rosbridgeUrl) return;
    // Subscribed already: hooks/useRosTopic keeps it on every new robot link
    // (audit §3.8: the v1 ship subscribed once and the feed went dark after a
    // reconnect; release 2.41.12: so did its own rebind, which listened on the
    // dead Ros the manager had replaced).
    if (workflowStatusTopicRef.current) return;
    try {
      // Audit §A.r3: `connected` on every subscribe path, set by the
      // subscription itself once it is on a connection.
      const sub = subscribeRosTopic(rosbridgeUrl, '/workflow/status',
        'physical_ai_interfaces/msg/WorkflowStatus', {}, (msg) => {
        // Inline token interception for [SOUND], [TONE:..], [SPEAK:..],
        // [VAR:..]. None of these should appear in the user-visible
        // log strip — they are control channels for browser-side audio
        // and the variable inspector.
        const tokenResult = interceptToken(msg.log_message);
        dispatch(setWorkflowStatus({
          current_block_id: msg.current_block_id,
          phase: msg.phase,
          progress: msg.progress,
          error: msg.error || '',
          log_message: tokenResult.intercepted ? '' : msg.log_message,
          // Which run this status belongs to. workshopSlice ignores it; the
          // studioAssets preview finalizes only on its OWN id, so a previous
          // run's late terminal can never record a preview's result.
          workflow_id: msg.workflow_id || '',
        }));
        if (msg.phase === 'finished' || msg.phase === 'stopped' || msg.phase === 'error') {
          dispatch(setRunState(msg.phase));
          dispatch(setPaused(false));
          // Audit F34: surface workflow errors as a toast in addition
          // to the inline WorkflowStatus banner. Previously a cloud-
          // burst error wrote `error` into Redux but only appeared in
          // the run-controls strip, easy to miss.
          if (msg.phase === 'error' && msg.error) {
            try {
              toast.error(msg.error);
            } catch (_) {
              /* toast unavailable in non-DOM test env */
            }
          }
        } else if (msg.phase === 'running') {
          dispatch(setRunState('running'));
          dispatch(setPaused(false));
        } else if (msg.phase === 'paused') {
          dispatch(setPaused(true));
        }
        // Always dispatch detections — including an empty list — so
        // the editor clears stale bbox overlays once the workflow
        // moves past a perception block. Detection[] now carries
        // (cx, cy, w, h, label, confidence) directly; the v1 parallel
        // arrays (Point[] + string[]) were replaced after audit §1.6.
        if (Array.isArray(msg.active_detections)) {
          dispatch(setDetections({
            detections: msg.active_detections.map((d) => ({
              cx: d.cx,
              cy: d.cy,
              w: d.w,
              h: d.h,
              label: d.label,
              confidence: d.confidence,
              // Grasp-orientation overlay (named-object grasping): a pinch-axis
              // angle (image space, rad) + a flag for whether it's meaningful.
              // This mapper cherry-picks Detection fields, so an unmapped field
              // is silently dropped — keep these two in sync with Detection.msg.
              graspAngleRad: d.grasp_angle_rad,
              hasGraspAngle: d.has_grasp_angle,
            })),
          }));
        }
      }, () => setConnected(true));
      workflowStatusTopicRef.current = sub;
      await sub.ready;
    } catch (e) {
      console.error('subscribeToWorkflowStatus failed:', e);
    }
  }, [dispatch, rosbridgeUrl, interceptToken]);

  // Memoize the returned object so callers' useEffect(..., [subscriptions])
  // doesn't fire every render. Every callback above is already wrapped in
  // useCallback with stable deps; this wrapper is the final piece — without
  // it, the new object reference each render would invalidate downstream
  // effects (e.g. WorkshopPage.js's re-subscribe useEffect at line ~80).
  return useMemo(
    () => ({
      connected,
      subscribeToTaskStatus,
      cleanup,
      getPhaseName,
      subscribeToTrainingStatus,
      subscribeHFStatus,
      subscribeToWorkflowStatus,
      subscribeToWorkflowSensors,
      initializeSubscriptions, // Manual initialization function
    }),
    [
      connected,
      subscribeToTaskStatus,
      cleanup,
      getPhaseName,
      subscribeToTrainingStatus,
      subscribeHFStatus,
      subscribeToWorkflowStatus,
      subscribeToWorkflowSensors,
      initializeSubscriptions,
    ]
  );
}
