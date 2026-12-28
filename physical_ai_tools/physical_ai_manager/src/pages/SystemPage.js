// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// The Orange Pi „System"-Fenster — the in-browser re-implementation of the
// Windows EduBotics.exe setup wizard. Every action drives the pi-agent through
// the manager's SAME-ORIGIN /api/system reverse proxy (nginx strips the prefix,
// so /api/system/scan-arms reaches the agent's /scan-arms). All student-facing
// strings are German with literal umlauts (Rule §1); code/comments are English.
//
// The native app's window shows the same tab (spec C, RC-6): its station answers
// the agent's contract and says more about itself (`station`, read by
// components/System/stationModel.js). Where the two hosts differ, `onWindows`
// chooses; the Pi's page is held to its snapshot (SystemPage.station.test.jsx).

import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import toast from 'react-hot-toast';
import { Card, Btn, Pill, SectionHeader } from '../components/EbUI';
import { Led, RobotIcon, Screen } from '../components/sucher';
import Icon from '../components/icons/Icon';
import '../components/sucher-pages/system.css';
import { usePiMode } from '../utils/piMode';
import { useAgentUpdate } from '../hooks/useAgentUpdate';
import { toastIcon } from '../components/icons/toast';
import {
  noteUnauthorized, PI_AUTH_PHASE, setPiResetCode, usePiAuth,
} from '../features/piAuth/piAuth';
import LegalLinks from '../components/LegalLinks';
import { TowerStopDialog } from '../components/TowerHint/TowerHint';
import ArmFallsDialog, { armMayFall } from '../components/ArmFalls/ArmFallsDialog';
import {
  CONNECT_ANYWAY_DE, RESET_DE, SCAN_ANYWAY_DE, SCAN_DE, SCAN_TITLE_DE, START_ANYWAY_DE, START_DE, START_TITLE_DE,
  STATION_ARM_DE, STATION_ARM_TITLE_DE, STATION_RESET_DE, UPDATE_ANYWAY_DE, UPDATE_DE, UPDATE_TITLE_DE,
} from '../components/ArmFalls/armFallsCopy';
import { armsWordsDe, isSaidByStation, readStation, STATION_DE } from '../components/System/stationModel';
import useTowerState, {
  stopNeedsTowerWarning, TOWER_ARM_PROFILE, towerTierRunning, useOptionalRosbridgeUrl,
  useRunningSceneProfile,
} from '../hooks/useTowerState';

// The typed confirmation a factory reset needs (owner decision 5, the agent's
// _FACTORY_RESET_CONFIRM_WORD): compared case-insensitively, umlaut included.
export const FACTORY_RESET_WORD = 'ZURÜCKSETZEN';
export function factoryResetWordMatches(typed) {
  return typeof typed === 'string'
    && typed.trim().toLocaleLowerCase('de-DE') === FACTORY_RESET_WORD.toLocaleLowerCase('de-DE');
}

// SA-12 (2026-11-13): the agent refuses its maintenance routes (the factory
// reset, the robot type, the scene camera's profile:
// agent.py::_MAINTENANCE_POST_PATHS) to a STUDENT robot session with a German
// 403. The page does not offer them to such a session and says why; everything
// a lesson needs stays.
export const MAINTENANCE_ROLES = Object.freeze(['teacher', 'admin']);
export const MAINTENANCE_ONLY_DE =
  'Das kann nur eine Lehrkraft oder ein Admin ändern. Für den Unterricht wird es nicht gebraucht.';
export function maintenanceLockedFor(piAuth) {
  return Boolean(piAuth)
    && piAuth.phase === PI_AUTH_PHASE.SESSION
    && !MAINTENANCE_ROLES.includes(piAuth.role);
}

// ── same-origin agent fetch helper ───────────────────────────────────────────

async function sysFetch(path, { method = 'GET', body } = {}) {
  const opts = { method, cache: 'no-store' };
  if (body !== undefined) {
    opts.headers = { 'Content-Type': 'application/json' };
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(`/api/system${path}`, opts);
  // The robot login: a 401 means the session is gone — re-check it.
  if (res.status === 401) noteUnauthorized();
  let data = {};
  try {
    data = await res.json();
  } catch {
    data = {};
  }
  return { ok: res.ok, status: res.status, data };
}

function fmtAge(images) {
  if (!images || images.age_days == null) return 'Noch nie aktualisiert';
  const d = images.age_days;
  if (d < 1) return 'Heute aktualisiert';
  const days = Math.round(d);
  return `Vor ${days} Tag${days === 1 ? '' : 'en'} aktualisiert`;
}

// Every camera role the wizard knows how to render, in DISPLAY order. The
// agent's per-profile allowlist decides which of these are offered; it never
// decides their order, because `pi_agent/constants.py::ROBOT_PROFILES` orders
// `camera_roles` for the WINDOWS GUI's lone-camera default (`camera_roles[0]`)
// — `omx_follower` carries ('scene', 'gripper') — and rendering in registry
// order would flip the dropdown between two profiles that offer the same two
// roles. `value` is the wire role; `label` is the student's word for it and
// must stay in step with `pi_agent/constants.py::CAMERA_ROLE_LABELS_DE`, which
// is what the agent's refusal message says back.
const CAMERA_ROLE_OPTIONS = [
  { value: 'gripper', label: 'Greifer' },
  { value: 'scene', label: 'Szene' },
];

// The scene camera's profile (spec 40 S1): the agent's /status
// `scene_camera_profile`, stored by POST /scene-camera-profile.
const SCENE_PROFILE_TOWER = 'tower_v1';
const SCENE_PROFILE_LEGACY = 'legacy';

// A labelled step card so the wizard reads top-to-bottom like the .exe.
// Sucher: a serif title; a lettered step gets its letter in a dark disc
// (decorative — the title keeps the whole „Schritt A — …" text).
function Step({ n, title, children, right }) {
  return (
    <Card
      title={n ? (
        <span className="su-sys-step">
          <span className="su-sys-step__disc" aria-hidden="true">{n}</span>
          <span>{`Schritt ${n} — ${title}`}</span>
        </span>
      ) : title}
      titleStyle="serif"
      right={right}
      className="su-sys-card"
    >
      {children}
    </Card>
  );
}

// A status chip with a light: green wash when true, the well and an off light otherwise.
function StatusChip({ tone, led, children }) {
  return (
    <Pill tone={tone}>
      <Led tone={led} size={7} />
      {children}
    </Pill>
  );
}

// What the native app's station refused, or how something ended, in the card it
// is about: these sentences name what the IT has to do, so no toast takes them away.
// `ago` changes every minute and is no news: a screen reader is not told of it.
function Refusal({ children, ago = '', calm = false }) {
  return (
    <div
      className={`mt-3 rounded-[14px] p-3 text-sm whitespace-pre-line [overflow-wrap:anywhere] ${
        calm ? 'bg-[var(--bg-sunk)] text-[var(--ink-2)]' : 'bg-[var(--danger-wash)] text-[color:var(--danger)]'}`}
    >
      {ago}
      <span role={calm ? 'status' : 'alert'}>{children}</span>
    </div>
  );
}

// One arm of a station: its port, or that it is there, and the arm link's own sentence.
function StationArm({ label, arm, says }) {
  return (
    <div className="su-sys-well">
      <div className="su-sys-well__lab">{label}</div>
      <div className="font-mono text-sm text-[var(--ink)] break-all">{arm.label || (arm.usable ? 'erkannt' : '—')}</div>
      {says && <p className="mt-1 text-[13px] text-[var(--ink-2)] whitespace-pre-line">{says}</p>}
    </div>
  );
}

export default function SystemPage() {
  const { stationMode, agentStatus, agentReachable, refreshAgentStatus } = usePiMode();
  // Whose page this is: the marker knows before the first answer of /status, and
  // on a page of another device the station's answer does.
  const onWindows = !!stationMode || agentStatus?.host_kind === 'windows';
  const unreachableDe = onWindows ? STATION_DE.unreachable : 'Der Agent ist nicht erreichbar.';
  const maintenanceLocked = maintenanceLockedFor(usePiAuth());

  // ── local UI state ─────────────────────────────────────────────────────────
  const [cloudOnly, setCloudOnly] = useState(false);

  // Robot type (ArmProfile). The AGENT's /status is the authority — this pair
  // only holds the optimistic value across the POST so the <select> does not
  // snap back to the old id while the round-trip is in flight, and (crucially)
  // so a REFUSED change (409 „nur wenn die Umgebung gestoppt ist") reverts to
  // what the rig actually is instead of leaving the wizard showing a type the
  // Pi never adopted.
  const [savingRobotType, setSavingRobotType] = useState(false);
  const [pendingRobotType, setPendingRobotType] = useState(null);

  const [scanning, setScanning] = useState(false);
  const [scanMsg, setScanMsg] = useState('');
  const [scanFailed, setScanFailed] = useState(false);

  const [camScanning, setCamScanning] = useState(false);
  const [scanCameras, setScanCameras] = useState([]);
  const [roles, setRoles] = useState({}); // path -> 'gripper'|'scene'|''
  const [savingRoles, setSavingRoles] = useState(false);
  const [previewDevice, setPreviewDevice] = useState(null);
  // „Turm-Kamera (Turm-Kit)": the optimistic value across its POST, as for the
  // robot type; the agent's /status stays the authority.
  const [savingSceneProfile, setSavingSceneProfile] = useState(false);
  const [pendingSceneProfile, setPendingSceneProfile] = useState(null);
  const [pendingWristCamera, setPendingWristCamera] = useState(null);
  const [checkingLeader, setCheckingLeader] = useState(false);
  const [savingNotice, setSavingNotice] = useState(false);

  const [startingEnv, setStartingEnv] = useState(false);
  const [stoppingEnv, setStoppingEnv] = useState(false);

  // Update (ACK-early job + 404-tolerant poll) is driven by a shared hook, so
  // this System card and the forced PiUpdateGate use one identical driver.
  const onUpdateSettled = useCallback(
    (job) => {
      if (job.status === 'succeeded') toast.success(job.message || 'Aktualisierung abgeschlossen.');
      else toast.error(job.message || 'Aktualisierung fehlgeschlagen.');
      refreshAgentStatus();
    },
    [refreshAgentStatus]
  );
  const { updating, updateJob, startUpdate } = useAgentUpdate({ onSettled: onUpdateSettled });

  const [resetStep, setResetStep] = useState(0); // 0 idle · 1 confirm · 2 final
  const [resetting, setResetting] = useState(false);
  const [resetWord, setResetWord] = useState('');

  const [protokollOpen, setProtokollOpen] = useState(false);
  const [logLines, setLogLines] = useState([]);

  const [netCheck, setNetCheck] = useState(null);
  const [netChecking, setNetChecking] = useState(false);

  const previewRef = useRef(null);
  const [previewFailed, setPreviewFailed] = useState(false);

  // What a press came to that was refused: a toast as ever, and on a station the
  // sentence in the card named `where` (Refusal), until the next press. How a start,
  // a stop, a reset or the tower's camera ended, the station says itself in /status,
  // to every window and after every change of the tab: that is never kept here.
  const [refusal, setRefusal] = useState(null);
  const refuse = useCallback(async (where, text) => {
    if (!onWindows) {
      toast.error(text);
      return;
    }
    const says = typeof text === 'string' ? text : STATION_DE.unreachable;
    if (says !== STATION_DE.unreachable && isSaidByStation(await refreshAgentStatus(), says)) return;
    setRefusal({ where, text: says });
  }, [onWindows, refreshAgentStatus]);
  // The text of an answer, or this page's own.
  const saidBy = useCallback((data, own) => (
    onWindows && typeof data.message !== 'string' ? own : data.message || own), [onWindows]);

  // ── robot profile (declared HERE, above the callbacks that close over it) ───
  //
  // Every profile-shaped question the wizard asks is answered from the AGENT's
  // /status: the selectable list, which id is live, and whether that id needs a
  // leader arm. Nothing is derived from an id LITERAL — a new profile in
  // `pi_agent/constants.py::ROBOT_PROFILES` reaches this page with no edit here.
  //
  // GRACEFUL DEGRADE is the load-bearing property: an agent from before WP-3
  // sends none of these keys, and that Pi must keep behaving EXACTLY as it did.
  // Hence an absent/malformed `robot_profiles` yields [] (selector hidden, not
  // crashed), an absent `hardware_ready` falls back to `arms.both` (the old
  // gate), and `scan_requires_leader` is read as `!== false` so only an
  // EXPLICIT false hides the Leader tile — the same doctrine the nav's
  // capability gating uses.
  //
  // Rows are filtered rather than trusted: `{row.display_de}` on a non-string
  // throws „Objects are not valid as a React child", which white-screens the
  // Pi's ONLY repair surface.
  const robotProfiles = Array.isArray(agentStatus?.robot_profiles)
    ? agentStatus.robot_profiles.filter(
        (p) =>
          p
          && typeof p.id === 'string'
          && p.id !== ''
          && typeof p.display_de === 'string'
          && p.display_de !== ''
      )
    : [];
  const selectedRobotType =
    pendingRobotType
    ?? (typeof agentStatus?.robot_type === 'string' ? agentStatus.robot_type : '');
  const selectedProfile = robotProfiles.find((p) => p.id === selectedRobotType) || null;
  const scanRequiresLeader = selectedProfile
    ? selectedProfile.scan_requires_leader !== false
    : true;

  // Which camera roles this rig may use. `v1_studio` allows „Szene" ONLY —
  // its server config declares a single `scene:` topic, so a camera named
  // `gripper` publishes a topic nothing subscribes to while the opi compose
  // healthcheck (which greps the STUDENT-NAMED topic) still goes green. The
  // agent refuses such a role with a German 400; this filter is the other half
  // of that pair, so the wizard stops OFFERING it in the first place.
  //
  // GRACEFUL DEGRADE, same doctrine as `robotProfiles` above: an agent from
  // before this key — or a malformed/unknown/empty list — yields BOTH roles,
  // i.e. exactly the pre-change dropdown. Never an empty <select>: the roles
  // step would become unusable, and on a Pi this page is the only repair
  // surface there is.
  const allowedCameraRoles = useMemo(() => {
    const known = CAMERA_ROLE_OPTIONS.map((o) => o.value);
    const declared = Array.isArray(selectedProfile?.camera_roles)
      ? selectedProfile.camera_roles.filter((r) => known.includes(r))
      : [];
    return declared.length > 0 ? declared : known;
  }, [selectedProfile]);

  // „Turm-Kamera (Turm-Kit)" (the Pi's half of the Windows setup box): drawn
  // only when the agent reports the key (an older agent has neither the key
  // nor the route) and the profile has a scene camera. The legacy start's
  // hint is shown whenever /status carries one.
  const sceneCameraProfile =
    typeof agentStatus?.scene_camera_profile === 'string' ? agentStatus.scene_camera_profile : null;
  const showTowerBox = sceneCameraProfile !== null && allowedCameraRoles.includes('scene');
  const towerChecked = (pendingSceneProfile ?? sceneCameraProfile) === SCENE_PROFILE_TOWER;
  const sceneCameraHint =
    typeof agentStatus?.scene_camera_hint === 'string' && agentStatus.scene_camera_hint !== ''
      ? agentStatus.scene_camera_hint
      : null;

  // „Handgelenk-Kamera": a setting of a station's kit (spec C, C5-01, RC-6). Only a
  // station names it; while it is off, the camera's role is not offered above.
  const wristCamera = typeof agentStatus?.wrist_camera === 'boolean' ? agentStatus.wrist_camera : null;

  // „Stoppen" on the V1 under the camera tower (spec 40 WP-HINT, 52 §5.3 (c),
  // §6): stopping takes the torque off the arm, so the page asks first unless
  // the driver says the limp arm falls forward. Only while the robot tier (and
  // so the driver) runs, on `v1_studio` with the tower; every other rig stops
  // as today. No answer from the robot (no session, no topic) asks too (§6.3).
  // The tower is the RUNNING tier's (X-C5): the stored `scene_camera_profile`
  // counts from the next start, so a V1 tier listens to what it runs with
  // (towerTierRunning). The robot type cannot change while the tier runs
  // (POST /robot-type refuses then); an agent without the key has no tower.
  const v1TierRunning = !!agentStatus?.robot_tier_up
    && agentStatus?.robot_type === TOWER_ARM_PROFILE
    && sceneCameraProfile !== null;
  const rosbridgeUrl = useOptionalRosbridgeUrl();
  const towerState = useTowerState({ enabled: v1TierRunning, rosbridgeUrl });
  const runningSceneProfile = useRunningSceneProfile({ enabled: v1TierRunning, rosbridgeUrl });
  const towerStopApplies = v1TierRunning && towerTierRunning({
    towerState, statement: runningSceneProfile, stored: sceneCameraProfile,
  });
  const [towerStopOpen, setTowerStopOpen] = useState(false);
  // A scan (its `force` while asked), an update or a start that waits for the
  // answer to „the arm falls" (owner REL-Q1): each stops or recreates the arm
  // container.
  const [scanFalls, setScanFalls] = useState(null);
  const [updateFallsOpen, setUpdateFallsOpen] = useState(false);
  const [startFallsOpen, setStartFallsOpen] = useState(false);

  useEffect(() => {
    previewRef.current = previewDevice;
    setPreviewFailed(false);
  }, [previewDevice]);

  // ── live status: refresh on mount + every 5 s while the page is open ────────
  useEffect(() => {
    refreshAgentStatus();
    const id = setInterval(refreshAgentStatus, 5000);
    return () => clearInterval(id);
  }, [refreshAgentStatus]);

  // Best-effort teardown: release the camera when leaving. (The update poll
  // timer is owned + cleaned up by useAgentUpdate.)
  useEffect(() => {
    return () => {
      if (previewRef.current) {
        try {
          fetch('/api/system/cameras/preview/stop', { method: 'POST' });
        } catch {
          /* leaving the page anyway */
        }
      }
    };
  }, []);

  // ── camera preview control ─────────────────────────────────────────────────
  const stopPreview = useCallback(async () => {
    setPreviewDevice(null);
    try {
      await sysFetch('/cameras/preview/stop', { method: 'POST' });
    } catch {
      /* non-fatal */
    }
  }, []);

  // ── Modus — Robotertyp ─────────────────────────────────────────────────────
  const handleRobotTypeChange = useCallback(
    async (next) => {
      setPendingRobotType(next);
      setSavingRobotType(true);
      setRefusal(null);
      try {
        const { ok, data } = await sysFetch('/robot-type', {
          method: 'POST',
          body: { robot_type: next },
        });
        if (ok) toast.success(saidBy(data, 'Robotertyp gespeichert.'));
        else refuse('type', data.message || 'Robotertyp konnte nicht gespeichert werden.');
      } catch {
        refuse('type', unreachableDe);
      } finally {
        setSavingRobotType(false);
        // Drop the optimistic value only AFTER the refreshed truth has landed:
        // clearing it first would flash the old id on a successful change, and
        // keeping it would leave a refused change showing a type this Pi is
        // not. Either outcome then renders the agent's own answer.
        try {
          await refreshAgentStatus();
        } catch {
          /* the 5 s poll retries — the agent stays the authority */
        }
        setPendingRobotType(null);
      }
    },
    [refreshAgentStatus, refuse, saidBy, unreachableDe]
  );

  // ── Schritt C — Turm-Kamera ────────────────────────────────────────────────
  const handleTowerCameraChange = useCallback(
    async (checked) => {
      const next = checked ? SCENE_PROFILE_TOWER : SCENE_PROFILE_LEGACY;
      setPendingSceneProfile(next);
      setSavingSceneProfile(true);
      setRefusal(null);
      try {
        const { ok, data } = await sysFetch('/scene-camera-profile', {
          method: 'POST',
          body: { profile: next },
        });
        if (ok) toast.success(saidBy(data, 'Turm-Kamera gespeichert.'));
        else refuse('cameras', data.message || 'Die Turm-Kamera-Einstellung konnte nicht gespeichert werden.');
      } catch {
        refuse('cameras', unreachableDe);
      } finally {
        setSavingSceneProfile(false);
        // As for the robot type: drop the optimistic value only once the
        // agent's answer has landed, so a refused change shows the stored one.
        try {
          await refreshAgentStatus();
        } catch {
          /* the 5 s poll retries — the agent stays the authority */
        }
        setPendingSceneProfile(null);
      }
    },
    [refreshAgentStatus, refuse, saidBy, unreachableDe]
  );

  const handleWristCameraChange = useCallback(
    async (enabled) => {
      setPendingWristCamera(enabled);
      setRefusal(null);
      try {
        const { ok, data } = await sysFetch('/wrist-camera', { method: 'POST', body: { enabled } });
        if (ok) toast.success(saidBy(data, 'Handgelenk-Kamera gespeichert.'));
        else refuse('cameras', data.message || 'Die Einstellung zur Handgelenk-Kamera konnte nicht gespeichert werden.');
      } catch {
        refuse('cameras', unreachableDe);
      } finally {
        try {
          await refreshAgentStatus();
        } catch {
          /* the 5 s poll retries — the station stays the authority */
        }
        setPendingWristCamera(null);
      }
    },
    [refreshAgentStatus, refuse, saidBy, unreachableDe]
  );

  // ── Schritt A — „Leader prüfen“ (a station's, C5-02): reads, and moves nothing ──
  const handleCheckLeader = useCallback(async () => {
    setCheckingLeader(true);
    setRefusal(null);
    try {
      const { ok, data } = await sysFetch('/leader/check', { method: 'POST' });
      if (ok) toast.success(saidBy(data, 'Der Leader-Arm ist richtig eingestellt.'));
      else refuse('leader', data.message || STATION_DE.unreachable);
    } catch {
      refuse('leader', unreachableDe);
    } finally {
      setCheckingLeader(false);
    }
  }, [refuse, saidBy, unreachableDe]);

  // „Verstanden“ on what the station tells of the earlier product (C7-05): the
  // station keeps it for this Windows account, and the next /status takes the card away.
  const handleNoticeRead = useCallback(async () => {
    setSavingNotice(true);
    setRefusal(null);
    try {
      const { ok, data } = await sysFetch('/legacy-product/ack', { method: 'POST', body: {} });
      if (ok) await refreshAgentStatus();
      else refuse('earlier', saidBy(data, STATION_DE.unreachable));
    } catch {
      refuse('earlier', STATION_DE.unreachable);
    } finally {
      setSavingNotice(false);
    }
  }, [refreshAgentStatus, refuse, saidBy]);

  // ── Schritt A/B — Arme scannen ─────────────────────────────────────────────
  const handleScanArms = useCallback(
    async (force) => {
      setScanning(true);
      setScanMsg('');
      setScanFailed(false);
      setRefusal(null);
      await stopPreview();
      const foundMsg = scanRequiresLeader ? 'Beide Arme erkannt.' : 'Roboterarm erkannt.';
      try {
        const { ok, data } = await sysFetch('/scan-arms', {
          method: 'POST',
          body: force ? { force: true } : {},
        });
        const says = saidBy(data, ok ? foundMsg : 'Arm-Scan fehlgeschlagen.');
        if (ok || !onWindows) setScanMsg(says);
        setScanFailed(!ok);
        if (ok) toast.success(says);
        else refuse('arms', says);
      } catch {
        if (!onWindows) setScanMsg('Der Agent ist nicht erreichbar. Bitte kurz warten und erneut versuchen.');
        setScanFailed(true);
        refuse('arms', unreachableDe);
      } finally {
        setScanning(false);
        refreshAgentStatus();
      }
    },
    [stopPreview, refreshAgentStatus, scanRequiresLeader, onWindows, refuse, saidBy, unreachableDe]
  );

  // ── Schritt C — Kameras ────────────────────────────────────────────────────
  const handleScanCameras = useCallback(async () => {
    setCamScanning(true);
    setRefusal(null);
    await stopPreview();
    try {
      const { ok, data } = await sysFetch('/cameras/scan');
      if (ok && Array.isArray(data.cameras)) {
        // At a station a new list begins with what it knows now: a camera that was moved has another link, and
        // under a link that stayed there may be another camera. What was picked before was picked of an old list.
        // Without its word there is no new list.
        const known = onWindows ? await refreshAgentStatus() : agentStatus;
        if (onWindows && !known) {
          refuse('cameras', unreachableDe);
          return;
        }
        setScanCameras(data.cameras);
        // Seed the role dropdowns from any roles already persisted in the .env.
        const seed = {};
        (known?.cameras || []).forEach((c) => {
          if (c.path) seed[c.path] = c.role || '';
        });
        setRoles((prev) => (onWindows ? seed : { ...seed, ...prev }));
        if (data.cameras.length === 0) toast('Keine Kamera gefunden.', { icon: toastIcon('info') });
      } else {
        const says = 'Kameras konnten nicht gesucht werden.';
        refuse('cameras', onWindows ? data.message || says : says);
      }
    } catch {
      refuse('cameras', unreachableDe);
    } finally {
      setCamScanning(false);
    }
  }, [stopPreview, agentStatus, refreshAgentStatus, onWindows, refuse, unreachableDe]);

  const handleSaveRoles = useCallback(async () => {
    // Drop anything the profile does not allow, which on a both-role profile is
    // the identical `r === 'gripper' || r === 'scene'` filter this replaced. It
    // matters when the student changes Robotertyp AFTER assigning roles: the
    // now-invalid selection is dropped exactly like an unassigned camera (and
    // the <select> below already shows it as unassigned), rather than being
    // POSTed for the agent to refuse. A station's camera that is not in the list keeps its role
    // unless one in the list has taken it: each role is given once.
    // Which plugging-in of the camera the list showed goes along (a station's list has its time, a Pi's none): the
    // station refuses one that is not there any more, whatever is under its link by now.
    const listed = scanCameras.map(({ path }) => path);
    const arrivals = Object.fromEntries(scanCameras.map(({ path, arrived }) => [path, arrived]));
    const cameras = Object.entries(roles)
      .filter(([path, r]) => allowedCameraRoles.includes(r)
        && (!onWindows || listed.includes(path) || !listed.some((other) => roles[other] === r)))
      .map(([path, role]) => ({ path, role, arrived: arrivals[path] }));
    setSavingRoles(true);
    setRefusal(null);
    await stopPreview();
    try {
      const { ok, data } = await sysFetch('/cameras/roles', { method: 'POST', body: { cameras } });
      if (ok) toast.success(saidBy(data, 'Kameras zugeordnet.'));
      else refuse('cameras', data.message || 'Zuordnung fehlgeschlagen.');
    } catch {
      refuse('cameras', unreachableDe);
    } finally {
      setSavingRoles(false);
      refreshAgentStatus();
    }
  }, [roles, scanCameras, allowedCameraRoles, stopPreview, refreshAgentStatus, onWindows, refuse, saidBy, unreachableDe]);

  // ── Umgebung starten / stoppen ─────────────────────────────────────────────
  // `armFallsConfirmed`: the student confirmed that the start recreates the
  // running arm container, which the agent needs before it does (RV2P-3); a
  // page whose status did not know the arm runs learns it from the agent's 409.
  const handleStartEnv = useCallback(async (armFallsConfirmed = false) => {
    setStartingEnv(true);
    setRefusal(null);
    await stopPreview();
    try {
      const { ok, data } = await sysFetch('/environment/start', {
        method: 'POST',
        body: armFallsConfirmed ? { cloud_only: cloudOnly, arm_falls_confirmed: true } : { cloud_only: cloudOnly },
      });
      if (ok) toast.success(saidBy(data, 'Roboter-Umgebung gestartet.'));
      else if (data.code === 'arm_running' && !armFallsConfirmed) setStartFallsOpen(true);
      else refuse('start', data.message || 'Start fehlgeschlagen.');
    } catch {
      refuse('start', unreachableDe);
    } finally {
      setStartingEnv(false);
      refreshAgentStatus();
    }
  }, [cloudOnly, stopPreview, refreshAgentStatus, refuse, saidBy, unreachableDe]);

  const stopEnvironment = useCallback(async () => {
    setStoppingEnv(true);
    setRefusal(null);
    try {
      const { ok, data } = await sysFetch('/environment/stop', { method: 'POST' });
      if (ok) toast.success(saidBy(data, 'Roboter-Umgebung gestoppt.'));
      else refuse('stop', data.message || 'Stopp fehlgeschlagen.');
    } catch {
      refuse('stop', unreachableDe);
    } finally {
      setStoppingEnv(false);
      refreshAgentStatus();
    }
  }, [refreshAgentStatus, refuse, saidBy, unreachableDe]);

  // The pressed button is shut while it works, and the keyboard would begin again
  // at the page's top: it goes on where the state is said.
  const envStateRef = useRef(null);
  useEffect(() => {
    const { activeElement } = document;
    if (onWindows && (startingEnv || stoppingEnv) && (activeElement === document.body || activeElement?.disabled)) {
      envStateRef.current?.focus({ preventScroll: true });
    }
  }, [onWindows, startingEnv, stoppingEnv]);

  // A station says when the arm lies limp already: then no stop lets it fall.
  const armLiesLimp = agentStatus?.arm?.torqued === false;
  const handleStopEnv = useCallback(() => {
    if (towerStopApplies && !armLiesLimp && stopNeedsTowerWarning(towerState)) {
      setTowerStopOpen(true);
      return;
    }
    stopEnvironment();
  }, [towerStopApplies, armLiesLimp, towerState, stopEnvironment]);

  const cancelTowerStop = useCallback(() => setTowerStopOpen(false), []);
  const confirmTowerStop = useCallback(() => {
    setTowerStopOpen(false);
    stopEnvironment();
  }, [stopEnvironment]);

  // ── Update (ACK-early job + poll, via the shared useAgentUpdate hook) ───────
  const handleUpdate = useCallback(async () => {
    const res = await startUpdate();
    if (!res.ok) {
      toast.error(res.message || 'Aktualisierung konnte nicht gestartet werden.');
    }
  }, [startUpdate]);

  // ── Factory reset (double confirm) ─────────────────────────────────────────
  const handleReset = useCallback(async () => {
    setResetting(true);
    setRefusal(null);
    try {
      const { ok, data } = await sysFetch('/factory-reset', {
        method: 'POST',
        body: { confirm: true, confirm_again: true, confirm_text: resetWord },
      });
      if (ok) {
        toast.success(saidBy(data, 'Daten zurückgesetzt.'), { duration: 8000 });
        // The reset returned the Pi to UNCLAIMED and answered its new setup
        // code once: hand it to the claim screen (memory only), which the page
        // shows next, prefilled.
        if (typeof data.setup_code === 'string' && data.setup_code) {
          setPiResetCode(data.setup_code);
        }
      } else {
        refuse('reset', data.message || 'Zurücksetzen fehlgeschlagen.');
      }
    } catch {
      refuse('reset', unreachableDe);
    } finally {
      setResetting(false);
      setResetStep(0);
      setResetWord('');
      refreshAgentStatus();
    }
  }, [refreshAgentStatus, resetWord, refuse, saidBy, unreachableDe]);

  // ── Netzwerk-Check ─────────────────────────────────────────────────────────
  const handleNetCheck = useCallback(async () => {
    setNetChecking(true);
    setRefusal(null);
    try {
      const { ok, data } = await sysFetch('/netzwerk-check');
      if (ok) setNetCheck(data);
      else {
        const says = 'Netzwerk-Check fehlgeschlagen.';
        setNetCheck(null);
        refuse('network', onWindows ? data.message || says : says);
      }
    } catch {
      setNetCheck(null);
      refuse('network', unreachableDe);
    } finally {
      setNetChecking(false);
    }
  }, [onWindows, refuse, unreachableDe]);

  // ── Protokoll (SSE) ────────────────────────────────────────────────────────
  useEffect(() => {
    if (!protokollOpen) return undefined;
    if (typeof EventSource === 'undefined') return undefined;
    const es = new EventSource('/api/system/protokoll');
    es.onmessage = (e) => {
      setLogLines((prev) => {
        const next = [...prev, e.data];
        return next.length > 500 ? next.slice(next.length - 500) : next;
      });
    };
    es.onerror = () => {
      /* EventSource auto-reconnects; the proxy blip during an update is expected */
    };
    return () => es.close();
  }, [protokollOpen]);

  // ── derived flags ──────────────────────────────────────────────────────────
  const arms = agentStatus?.arms_identified || {};
  const armsBoth = !!arms.both;
  const robotTierUp = !!agentStatus?.robot_tier_up;
  const managerUp = !!agentStatus?.manager_up;
  const station = onWindows
    ? readStation(agentStatus, { starting: startingEnv && !cloudOnly, stopping: stoppingEnv, silent: agentReachable === false })
    : null;
  const silent = !!station && agentReachable === false;
  const underWay = !silent && (startingEnv || stoppingEnv || (!!station?.environment.line && station.active));
  const envRuns = station ? station.up : robotTierUp;
  // The answer to a press stands in the refusal; the same sentence is not said twice.
  const followerSays = station && !(station.looking && station.follower.code === 'not_asked')
    && !(refusal?.where === 'arms' && refusal.text === station.follower.message)
    ? station.follower.message : '';
  const captureSays = station && !(refusal?.where === 'cameras' && refusal.text === station.captureLine) ? station.captureLine : '';
  // „Arm(e) scannen", „Jetzt aktualisieren" and „Daten zurücksetzen" stop the
  // robot tier and „Umgebung starten" recreates what of it runs, which takes
  // the arm's torque off: while the ARM container runs they ask first
  // (ArmFallsDialog; warning only, Rule §2), also when the rest of the tier is
  // down (RV2P-2). With no arm container there is no torque to lose, so no
  // question. A station asks by its own word for the arm (armMayFall), and not
  // before a scan while the environment runs: it refuses that and stops nothing.
  const armRunning = armMayFall(agentStatus);
  const askScanArms = (force) => (armRunning && !station?.active ? setScanFalls({ force }) : handleScanArms(force));
  const askUpdate = () => (armRunning ? setUpdateFallsOpen(true) : handleUpdate());
  const askStartEnv = () => (!cloudOnly && armRunning ? setStartFallsOpen(true) : handleStartEnv());
  // PROFILE-AWARE readiness, computed by the agent against the selected
  // ArmProfile (`agent.py::_hardware_ready`). `arms_identified.both` answers a
  // DIFFERENT question — are two arms present — and a follower-only rig is
  // fully ready with it false, which is why the follower-only profiles were
  // once unstartable on a Pi. Falls back to the old both-arms gate when the
  // agent predates the key, so an un-updated Pi is byte-unchanged.
  const hardwareReady =
    typeof agentStatus?.hardware_ready === 'boolean' ? agentStatus.hardware_ready : armsBoth;
  const canStart = cloudOnly || (hardwareReady && !!agentStatus?.agent_ready);
  const lanIp = agentStatus?.lan_ip || null;
  const hostname = agentStatus?.hostname || null;

  // Origin version for the system-files drift banner below, or null to omit it.
  // Derived rather than inlined so the JSX cannot leak: `{value && <p/>}` renders
  // a BARE `0` or `NaN` (measured), and a non-string throws „Objects are not
  // valid as a React child", which white-screens the System tab — the Pi's ONLY
  // repair surface, i.e. the one page that must survive a malformed payload.
  // The agent's stamp is `Optional[str]` (agent.py::_read_system_files_stamp
  // degrades blank/unreadable to None), so anything else is a contract
  // violation and is simply not shown. Suppressed when it equals the agent
  // version too: naming the same number twice reads as a contradiction — the
  // same rule agent.py applies to its Protokoll lines.
  //
  // The contract is non-empty-string-or-null, and the consumer below tests
  // `!== null` rather than truthiness ON PURPOSE. Truthiness would make the
  // empty-string clause here redundant — i.e. a clause no mutation can kill,
  // which this repo treats as worse than no clause — and would silently start
  // rendering „… stammen aus Version ." the day someone tightens the JSX.
  const driftOriginVersion =
    typeof agentStatus?.system_files_version === 'string'
    && agentStatus.system_files_version !== ''
    && agentStatus.system_files_version !== agentStatus.agent_version
      ? agentStatus.system_files_version
      : null;

  const previewSrc = previewDevice
    ? `/api/system/cameras/preview?device=${encodeURIComponent(previewDevice)}`
    : null;

  const refusedAt = (where) => refusal?.where === where && <Refusal>{refusal.text}</Refusal>;
  // On a station the arms' card shows what the arm link found, whatever the
  // profile's row says of a leader: it always offers one (owner R6).
  const armsTitle = onWindows ? 'Arme verbinden' : (scanRequiresLeader ? 'Arme scannen' : 'Arm scannen');
  const startNeeds = station
    ? station.startNeeds
    : scanRequiresLeader
    ? 'Bitte zuerst beide Arme scannen (oder Cloud-Modus wählen).'
    : 'Bitte zuerst den Roboterarm scannen (oder Cloud-Modus wählen).';

  return (
    <div className="h-full w-full overflow-y-auto">
      <div className="eb-shell">
        <SectionHeader
          size="md"
          eyebrow={<span className="su-sys-eyebrow">{onWindows ? 'Windows-PC' : 'Orange Pi'}</span>}
          title="System"
          description={onWindows
            ? 'Richte deinen Roboter ein: Arme verbinden, Kameras zuordnen, Umgebung starten.'
            : 'Richte deinen Roboter ein: Arme und Kameras scannen, Umgebung starten, aktualisieren.'}
          className="mb-6 md:mb-8"
        />

        {silent && (
          <p role="status" className="mb-4 rounded-[var(--radius-sm)] bg-[var(--bg-sunk)] p-3 text-sm text-[var(--ink-2)]">
            {STATION_DE.silent}
          </p>
        )}

        {/* System-files drift the agent could NOT repair. `system_files_stale`
            is set at exactly ONE place in agent.py — the branch where a repair
            FAILED. At boot the agent byte-compares the installed systemd units,
            udev rules and docker-compose.opi.yml against the copies it ships
            inside pi_agent/, and installs the shipped bytes atomically on
            drift; this banner is therefore the REMAINDER only (a read-only
            filesystem, missing permissions, or a shipped compose the
            `docker compose config` gate refused).

            It is deliberately INFORMATIONAL, not an alarm, and that is a
            correctness point rather than a style preference: a refused or
            failed repair leaves the previous, working file byte-intact, so the
            Pi keeps running on its last-known-good configuration and the agent
            retries on the next boot. Telling a teacher something is broken
            while the rig works is the warning-fatigue pattern this repo has
            been burned by twice (`_APPROACH_WARN_FRAC`,
            `EDUBOTICS_HOME_SELFCOLL_WARN_M`). Hence `role="status"` (polite
            live region) over `role="alert"` (assertive), and the file's own
            neutral --bg-sunk treatment over amber.

            Two sentences that used to be here are GONE on purpose.
            „Aktualisierungen erneuern nur den Agenten und die Images — nicht
            diese Dateien" became FALSE when the units/udev/compose joined the
            self-updated set. And „sudo ./setup.sh aus dem EduBotics-Quellordner"
            is a remedy no classroom can perform (it needs a source checkout) and
            is no longer the primary one — the agent's own retry is. NEVER tell
            anyone here to re-flash the SD card (an earlier draft did, at ~100 %
            false positives).

            The origin version is resolved by `driftOriginVersion` above (null
            = omit): suppressed when it equals `agent_version` or is absent, and
            type-gated so a malformed payload cannot leak or throw. */}
        {!onWindows && agentStatus?.system_files_stale && (
          <div
            role="status"
            className="mb-4 rounded-[var(--radius-sm)] bg-[var(--bg-sunk)] p-3 text-sm text-[var(--ink-2)]"
          >
            <div className="font-semibold">
              Eine Systemdatei-Aktualisierung wurde nicht übernommen
            </div>
            <p className="mt-1">
              Der Pi läuft normal weiter — mit der zuletzt funktionierenden
              Konfiguration. Eine Änderung aus einer neueren Version konnte nicht
              übernommen werden; den Grund nennt das Protokoll. Beim nächsten
              Neustart versucht der Pi es automatisch erneut.
            </p>
            {driftOriginVersion !== null && (
              <p className="mt-1 text-xs text-[var(--ink-3)]">
                Die installierten Systemdateien stammen aus Version{' '}
                <span className="font-mono">{driftOriginVersion}</span>.
              </p>
            )}
          </div>
        )}

        {/* Above every card: whoever uninstalls the earlier product first loses the way to what was recorded there. */}
        {station?.earlier && (
          <Card title={STATION_DE.earlierTitle} titleStyle="serif" className="su-sys-card mb-5">
            <div className="mb-4 max-w-prose space-y-2 text-sm text-[var(--ink)]">
              {station.earlier.split('\n').map((line, i) => <p key={i}>{line}</p>)}
            </div>
            <Btn variant="secondary" onClick={handleNoticeRead} disabled={savingNotice}>{STATION_DE.earlierRead}</Btn>
            {refusedAt('earlier')}
          </Card>
        )}

        <div className="su-sys-grid">
        {/* Pi-IP-Anzeige + Verbindungszustand. A grid item of its own (D29):
            below 1500 px it takes the full row above both columns, so the
            address stays large; from 1500 px it heads the first column. The
            Pi's alone: a station's window is on the PC it speaks of. */}
        {!onWindows && (
        <Card className="su-sys-card su-sys-addr" padded={false}>
          <div className="su-sys-addr__main">
            <div className="su-lab">
              Adresse dieses Roboters
            </div>
            <Screen className="su-sys-addr__screen">
              <span className="su-sys-addr__disc" aria-hidden="true"><Led tone="sig" size={10} /></span>
              <span className="min-w-0">
                <span
                  className="su-sys-addr__ip su-dot"
                  style={{ '--su-ip-len': (lanIp || '—').length }}
                >
                  {lanIp || '—'}
                </span>
                {hostname && (
                  <span className="su-sys-addr__host">
                    {hostname}.local
                  </span>
                )}
              </span>
            </Screen>
            <p className="su-sys-addr__desc">
              Diese Adresse steht auf dem Etikett am Gerät. Ruf sie im Browser auf,
              um von einem anderen PC auf den Roboter zuzugreifen.
            </p>
          </div>
          <div className="su-sys-addr__chips">
            {agentReachable ? (
              <StatusChip tone="success" led="ok">Agent bereit</StatusChip>
            ) : (
              <StatusChip tone="amber" led="warn">Agent wird gestartet …</StatusChip>
            )}
            <StatusChip tone={managerUp ? 'success' : 'neutral'} led={managerUp ? 'ok' : 'off'}>
              Weboberfläche {managerUp ? 'läuft' : '—'}
            </StatusChip>
            <StatusChip tone={robotTierUp ? 'success' : 'neutral'} led={robotTierUp ? 'ok' : 'off'}>
              Roboter {robotTierUp ? 'läuft' : 'gestoppt'}
            </StatusChip>
          </div>
        </Card>
        )}

        {/* Without the address plate the first column takes its row too. */}
        <div className="su-sys-col su-sys-col--a" style={onWindows ? { gridRow: '1 / span 2' } : undefined}>

        {/* Modus — Robotertyp + Cloud-Modus.
            ONE card, deliberately: the Windows twin puts both in a single
            „Modus" LabelFrame (gui_app.py::mode_frame), and a second card
            called Modus would read as two competing mode switches.

            The selector sits ABOVE the cloud checkbox because it is the
            decision the rest of the wizard depends on — the arm family the scan
            looks for, whether a Leader tile exists at all, and what
            „Umgebung starten" requires. It renders only when the agent offers a
            list (an older agent → no selector, no crash), and is frozen exactly
            where the GUI grays its combobox: while the robot tier RUNS (the
            type is hardset at start and the arm container branches on it) and
            in cloud-only mode (no robot, so the type is irrelevant). */}
        <Step title="Modus">
          {robotProfiles.length > (onWindows ? 1 : 0) && (
            <div className="mb-4">
              <label
                htmlFor="eb-robot-type"
                className="su-lab block"
              >
                Robotertyp
              </label>
              <div className="su-sys-type">
              <select
                id="eb-robot-type"
                value={selectedRobotType}
                disabled={maintenanceLocked || robotTierUp || cloudOnly || savingRobotType}
                onChange={(e) => handleRobotTypeChange(e.target.value)}
                // Every disabled reason gets its own sentence. The help text
                // below explains the tier case only, so in Cloud-Modus the
                // control was grey while the one explanation on screen named a
                // condition that was already satisfied — a contradiction.
                title={
                  maintenanceLocked
                    ? MAINTENANCE_ONLY_DE
                    : robotTierUp
                    ? 'Zum Wechseln zuerst die Roboter-Umgebung stoppen.'
                    : cloudOnly
                    ? 'Im Cloud-Modus wird kein Roboter verwendet — der Robotertyp spielt keine Rolle.'
                    : undefined
                }
                className="su-field mt-1 h-11 w-full max-w-md px-3"
              >
                {/* Only while the agent's id is not (yet) in the list — a
                    hand-edited .env, or a status that has not landed. Without
                    it the <select> would silently display the FIRST profile
                    while the rig runs another. `disabled` because it is a
                    REPORT of the current state, not an offer: choosing it would
                    POST an id the agent must reject. */}
                {selectedProfile === null && (
                  <option value={selectedRobotType} disabled>
                    {selectedRobotType || '— Robotertyp —'}
                  </option>
                )}
                {robotProfiles.map((p) => (
                  <option key={p.id} value={p.id}>
                    {p.display_de}
                  </option>
                ))}
              </select>
              {/* The selected type's sprite (D8: the dropdown stays; it plays on hover). */}
              <span className="su-sys-type__robot">
                <RobotIcon
                  profile={selectedRobotType}
                  size={72}
                  title={selectedProfile ? selectedProfile.display_de : undefined}
                />
              </span>
              </div>
              <p className="mt-2 text-[13px] text-[var(--ink-2)]">
                {onWindows
                  ? 'Wähle, welcher Roboter an diesem PC angeschlossen ist.'
                  : 'Wähle, welcher Roboter an diesem Pi angeschlossen ist.'}{' '}
                {scanRequiresLeader
                  ? 'Dieser Typ braucht beide Arme — Leader und Follower.'
                  : 'Dieser Typ braucht nur einen Arm — ein Leader-Arm wird nicht benötigt.'}{' '}
                Der Typ lässt sich nur ändern, solange die Roboter-Umgebung
                gestoppt ist.
              </p>
              {refusedAt('type')}
              {maintenanceLocked && (
                <p className="mt-1 text-[13px] text-[var(--ink-2)]" data-testid="maintenance-only-type">
                  {MAINTENANCE_ONLY_DE}
                </p>
              )}
            </div>
          )}
          <label className="su-sys-cloud flex items-start gap-4 cursor-pointer">
            <input
              type="checkbox"
              checked={cloudOnly}
              onChange={(e) => setCloudOnly(e.target.checked)}
              className="su-switch"
            />
            <span className="text-sm text-[var(--ink-2)]">
              <span className="font-medium text-[var(--ink)]">Cloud-Modus (ohne Roboter)</span>
              <br />
              Überspringt Arme und Kameras — nur Training und Datensätze. Die
              Weboberfläche läuft dann trotzdem.
            </span>
          </label>
        </Step>

        {!cloudOnly && (
          <>
            {/* Schritt A/B — Arme.
                DELIBERATE DIVERGENCE from the Windows GUI, whose Schritt-A
                frame says „Arme scannen" on every profile. On the Pi this card
                sits beside labels the Windows card does not have — a
                „Roboterarm" tile and an „Arm erkannt" pill — so on a
                follower-only profile, where there is exactly ONE arm, the
                plural read as a bug. Heading + button go singular there;
                `omx_full` is unchanged. Do not "re-sync" this with the GUI. */}
            <Step
              n="A"
              title={armsTitle}
              right={
                <Pill tone={hardwareReady && !silent ? 'success' : 'neutral'}>
                  <Led tone={hardwareReady && !silent ? 'ok' : 'off'} size={7} />
                  {station
                    ? (silent ? 'Unbekannt' : armsWordsDe(station))
                    : hardwareReady
                    ? (scanRequiresLeader ? 'Beide Arme erkannt' : 'Arm erkannt')
                    : 'Nicht erkannt'}
                </Pill>
              }
            >
              {/* The Leader tile is HIDDEN, not disabled, on a profile that has
                  no leader: showing a permanently empty „Leader —" is what made
                  a Roboter-Studio kit look half-broken. The remaining tile is
                  then named „Roboterarm" (the agent's own German for it), since
                  „Follower" only means anything opposite a leader. */}
              <div className="su-sys-scan">
              {/* The radar (decorative): it sweeps while scanning; a found arm is a blip. */}
              <Screen className={`su-sys-radar${scanning || station?.looking ? ' su-sys-radar--on' : ''}`} aria-hidden="true">
                <span className="su-sys-radar__sweep" />
                {(station ? station.leader.usable : scanRequiresLeader && arms.leader) ? <span className="su-sys-radar__blip su-sys-radar__blip--l" /> : null}
                {(station ? station.follower.usable : arms.follower) ? <span className="su-sys-radar__blip su-sys-radar__blip--f" /> : null}
              </Screen>
              <div className="su-sys-scan__side">
              {station ? (
                <div className="grid grid-cols-1 gap-3 mb-3">
                  <StationArm label="Leader" arm={station.leader} says={station.leader.message} />
                  <StationArm label="Follower" arm={station.follower} says={followerSays} />
                </div>
              ) : (
              <div className={`grid grid-cols-1 ${scanRequiresLeader ? 'lg:grid-cols-1' : ''} gap-3 mb-3`}>
                {scanRequiresLeader && (
                  <div className="su-sys-well">
                    <div className="su-sys-well__lab">Leader</div>
                    <div className="font-mono text-sm text-[var(--ink)] break-all">
                      {arms.leader || '—'}
                    </div>
                  </div>
                )}
                <div className="su-sys-well">
                  <div className="su-sys-well__lab">
                    {scanRequiresLeader ? 'Follower' : 'Roboterarm'}
                  </div>
                  <div className="font-mono text-sm text-[var(--ink)] break-all">
                    {arms.follower || '—'}
                  </div>
                </div>
              </div>
              )}
              <div className="flex flex-wrap items-center gap-2">
                <Btn variant="primary" onClick={() => askScanArms(false)} disabled={scanning}>
                  {scanning ? (onWindows ? 'Wird verbunden …' : 'Wird gescannt …') : armsTitle}
                </Btn>
                <Btn variant="secondary" onClick={() => askScanArms(true)} disabled={scanning}>
                  {onWindows ? 'Vollständig neu suchen' : 'Vollständig neu scannen'}
                </Btn>
              </div>
              </div>
              </div>
              {scanMsg && (
                <p className={`mt-3 text-sm ${scanFailed ? 'text-[color:var(--danger)]' : 'text-[var(--ink-2)]'}`}>
                  {scanMsg}
                </p>
              )}
              {station?.leader.connected && (
                <div className="mt-3 flex flex-wrap items-center gap-2">
                  <p className="min-w-0 flex-1 text-sm text-[var(--ink-2)]">
                    {station.up ? STATION_DE.leaderCheck : `${STATION_DE.leaderCheck} ${STATION_DE.leaderCheckNeeds}`}
                  </p>
                  <Btn size="sm" variant="secondary" onClick={handleCheckLeader} disabled={!station.up || checkingLeader}>
                    {checkingLeader ? STATION_DE.leaderChecking : STATION_DE.leaderCheckButton}
                  </Btn>
                </div>
              )}
              {refusal?.text !== station?.leader.message && refusedAt('leader')}
              {!(station?.swapped && refusal?.text === station.swapped) && refusedAt('arms')}
              {station?.swapped && (
                <Refusal>{station.active ? station.swapped : `${station.swapped}\n${STATION_DE.swappedAgain}`}</Refusal>
              )}
              {station && (
                <div className="mt-3 space-y-1 text-sm text-[var(--ink-2)] empty:hidden">
                  {station.looking && <p>{STATION_DE.looking}</p>}
                  {station.follower.usable && !station.leader.usable && <p>{STATION_DE.withoutLeader}</p>}
                  {!station.leader.usable && <p>{STATION_DE.leaderSupply}</p>}
                  {station.kitLine && (
                    <p data-testid="kit-line" className={station.kitLine.skipped ? 'text-[color:var(--amber)]' : undefined}>
                      {station.kitLine.text}
                    </p>
                  )}
                  {station.kitLine?.more && <p data-testid="kit-more">{station.kitLine.more}</p>}
                  {station.untrustedLine && <p className="text-[color:var(--amber)]">{station.untrustedLine}</p>}
                </div>
              )}
              {scanFailed && (!station || station.cablesHelp) && (
                <div className="mt-3 rounded-[14px] bg-[var(--amber-wash)] p-3 text-sm text-[color:var(--amber)]">
                  <div className="font-medium mb-1">Hilfe bei Problemen</div>
                  <ul className="list-disc pl-5 space-y-1">
                    {station ? (
                      <>
                        <li>USB-Kabel und 12-V-Netzteil des Follower-Arms prüfen.</li>
                        <li>Danach „Arme verbinden“ noch einmal klicken.</li>
                      </>
                    ) : (
                      <>
                    <li>
                      {/* The OMX's leader „works with just a single USB-C connection" (ROBOTIS); 12 V destroys its motors. */}
                      {scanRequiresLeader
                        ? 'Beide Arme über USB anschließen und das 12-V-Netzteil des Follower-Arms einschalten. Der '
                          + 'Leader-Arm bekommt seinen Strom über USB: Nie ein Netzteil an ihn anschließen.'
                        : 'Den Roboterarm über USB anschließen und einschalten (12-V-Netzteil).'}
                    </li>
                    <li>
                      Rechte fehlen? Der Benutzer muss in den Gruppen
                      {' '}<span className="font-mono">dialout</span> und
                      {' '}<span className="font-mono">video</span> sein.
                    </li>
                    <li>USB-Kabel neu einstecken und erneut scannen.</li>
                      </>
                    )}
                  </ul>
                </div>
              )}
            </Step>

            {/* Schritt C — Kameras */}
            <Step
              n={onWindows ? 'B' : 'C'}
              title="Kameras"
              right={
                <Btn size="sm" variant="secondary" onClick={handleScanCameras} disabled={camScanning || (onWindows && savingRoles)}>
                  {camScanning ? 'Suche …' : 'Kameras suchen'}
                </Btn>
              }
            >
              {scanCameras.length === 0 ? (
                <p className="text-sm text-[var(--ink-2)]">
                  {onWindows
                    ? 'Noch keine Kameras gesucht. „Kameras suchen“ klicken.'
                    : 'Noch keine Kameras gesucht. „Kameras suchen" klicken.'}
                </p>
              ) : (
                <div className="space-y-3">
                  {scanCameras.map((cam) => (
                    <div
                      key={cam.path}
                      className="su-sys-well flex flex-wrap items-center gap-3"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="text-sm font-medium text-[var(--ink)] truncate">
                          {cam.name || cam.path}
                        </div>
                        <div className="font-mono text-[11.5px] text-[var(--ink-2)] break-all">
                          {cam.path}
                        </div>
                      </div>
                      <select
                        aria-label={`Rolle für ${cam.name || cam.path}`}
                        // Deliberately NOT narrowed to `allowedCameraRoles`. A
                        // role the profile lost (change Robotertyp after
                        // assigning) leaves a value with no matching <option>,
                        // and HTML's own selectedness algorithm then selects
                        // the first one — „— Rolle —" — so the box already
                        // reads UNASSIGNED. MEASURED: a normalising expression
                        // here is indistinguishable from this one (both give
                        // value '' / selectedIndex 0), i.e. it would be an
                        // unfenceable no-op. `handleSaveRoles` is the real
                        // fence, and it drops the stale role.
                        value={roles[cam.path] || ''}
                        disabled={onWindows && camScanning}
                        onChange={(e) =>
                          setRoles((prev) => ({ ...prev, [cam.path]: e.target.value }))
                        }
                        className="su-field su-sys-rolesel h-10 px-3"
                      >
                        <option value="">— Rolle —</option>
                        {CAMERA_ROLE_OPTIONS.filter((o) =>
                          allowedCameraRoles.includes(o.value)
                        ).map((o) => (
                          <option key={o.value} value={o.value}>
                            {o.label}
                          </option>
                        ))}
                      </select>
                      <Btn
                        size="sm"
                        variant="secondary"
                        onClick={() =>
                          previewDevice === cam.path ? stopPreview() : setPreviewDevice(cam.path)
                        }
                      >
                        {previewDevice === cam.path ? 'Vorschau stoppen' : 'Vorschau'}
                      </Btn>
                    </div>
                  ))}
                  <div className="flex items-center gap-2">
                    <Btn variant="primary" onClick={handleSaveRoles} disabled={savingRoles || (onWindows && camScanning)}>
                      {savingRoles ? 'Wird gespeichert …' : 'Zuordnung speichern'}
                    </Btn>
                  </div>
                </div>
              )}

              {previewSrc && (
                <div className="mt-4">
                  <div className="su-lab mb-1">
                    Vorschau
                  </div>
                  {previewFailed ? (
                    <p className="text-sm text-[var(--ink-2)]">{STATION_DE.noPreview}</p>
                  ) : (
                  <img
                    src={previewSrc}
                    alt="Kameravorschau"
                    className="max-w-full rounded-[var(--radius-sm)] border border-[var(--line)] bg-black"
                    style={{ maxHeight: 320 }}
                    onError={onWindows ? () => setPreviewFailed(true) : undefined}
                  />
                  )}
                </div>
              )}

              {showTowerBox && (
                <div className="mt-4">
                  <label className="flex items-start gap-4 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={towerChecked}
                      disabled={maintenanceLocked || savingSceneProfile}
                      title={maintenanceLocked ? MAINTENANCE_ONLY_DE : undefined}
                      onChange={(e) => handleTowerCameraChange(e.target.checked)}
                      className="su-switch"
                    />
                    <span className="text-sm text-[var(--ink-2)]">
                      <span className="font-medium text-[var(--ink)]">Turm-Kamera (Turm-Kit)</span>
                      <br />
                      Die Szenen-Kamera ist die Kamera auf dem Turm (1920 × 1080 MJPEG).
                      Gilt ab dem nächsten „Umgebung starten“.
                    </span>
                  </label>
                  {maintenanceLocked && (
                    <p
                      className="mt-1 text-[13px] text-[var(--ink-2)]"
                      data-testid="maintenance-only-scene-camera"
                    >
                      {MAINTENANCE_ONLY_DE}
                    </p>
                  )}
                </div>
              )}

              {wristCamera !== null && (
                <div className="mt-4">
                  <label className="flex items-start gap-4 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={pendingWristCamera ?? wristCamera}
                      disabled={maintenanceLocked || pendingWristCamera !== null}
                      title={maintenanceLocked ? MAINTENANCE_ONLY_DE : undefined}
                      onChange={(e) => handleWristCameraChange(e.target.checked)}
                      className="su-switch"
                    />
                    <span className="text-sm text-[var(--ink-2)]">
                      <span className="font-medium text-[var(--ink)]">Handgelenk-Kamera</span>
                      <br />
                      Am Greifer des Roboterarms sitzt eine zweite Kamera. Schalte das nur ein, wenn es so ist, und
                      gib ihr danach oben die Rolle „Greifer“. Gilt ab dem nächsten „Umgebung starten“.
                    </span>
                  </label>
                </div>
              )}

              {sceneCameraHint !== null && (
                <div
                  role="status"
                  data-testid="scene-camera-hint"
                  className="mt-3 rounded-[14px] bg-[var(--amber-wash)] p-3 text-sm text-[color:var(--amber)]"
                >
                  {sceneCameraHint}
                </div>
              )}
              {captureSays && <p className="mt-3 text-sm text-[color:var(--amber)]">{captureSays}</p>}
              {refusedAt('cameras')}
            </Step>
          </>
        )}

        </div>
        <div className="su-sys-col su-sys-col--b">
        {/* Umgebung starten / stoppen */}
        <Card title="Roboter-Umgebung" titleStyle="serif" className="su-sys-card">
          <p ref={envStateRef} tabIndex={station ? -1 : undefined} className="text-sm text-[var(--ink-2)] mb-3" aria-live={station ? 'polite' : undefined}>
            {cloudOnly
              ? 'Im Cloud-Modus läuft die Weboberfläche bereits — Roboter-Start nicht nötig.'
              : station
              ? (station.environment.line || (station.up
                ? `Die Roboter-Umgebung läuft.${station.leader.usable ? ' Zum Aufnehmen wechsle zur Aufnahme.' : ''}`
                : 'Startet den Roboterarm und die Kameras. Voraussetzung: Follower-Arm erkannt.'))
              : robotTierUp
              ? 'Die Roboter-Umgebung läuft. Zum Aufnehmen wechsle zur Aufnahme.'
              : scanRequiresLeader
              ? 'Startet Arme und Kameras. Voraussetzung: beide Arme erkannt.'
              : 'Startet den Roboterarm und die Kameras. Voraussetzung: Arm erkannt.'}
          </p>
          {/* The state as a screen bar: a light, the state word, activity dots
              while it starts or stops. Words from the page's own chips. */}
          <Screen className="su-sys-env" aria-hidden="true">
            <Led
              tone={underWay ? 'sig' : envRuns ? 'ok' : 'off'}
              pulse={underWay || envRuns ? 'breathe' : 'none'}
              size={12}
            />
            <span className="su-sys-env__word su-dot">
              {station ? station.environment.word : robotTierUp ? 'läuft' : 'gestoppt'}
            </span>
            <span className={`su-sys-env__dots${underWay ? ' su-sys-env__dots--on' : ''}`}>
              {[0, 1, 2, 3, 4, 5, 6, 7].map((i) => <i key={i} style={{ '--i': i }} />)}
            </span>
          </Screen>
          <div className="flex flex-wrap items-center gap-2">
            <Btn
              variant="primary"
              onClick={askStartEnv}
              disabled={startingEnv || (!cloudOnly && (station ? station.active : robotTierUp)) || !canStart}
              title={!canStart ? startNeeds : undefined}
            >
              {startingEnv || station?.starting ? 'Wird gestartet …' : 'Umgebung starten'}
            </Btn>
            <Btn
              variant="secondary"
              onClick={handleStopEnv}
              disabled={stoppingEnv || (!(station ? station.canStop : robotTierUp) && !cloudOnly)}
            >
              {stoppingEnv ? 'Wird gestoppt …' : 'Stoppen'}
            </Btn>
          </div>
          <TowerStopDialog
            open={towerStopOpen}
            profile={TOWER_ARM_PROFILE}
            towerState={towerState}
            station={onWindows}
            onCancel={cancelTowerStop}
            onConfirm={confirmTowerStop}
          />
          <ArmFallsDialog
            open={!!scanFalls}
            idPrefix="scan-falls"
            title={onWindows ? STATION_ARM_TITLE_DE : SCAN_TITLE_DE}
            text={onWindows ? STATION_ARM_DE : SCAN_DE}
            confirmLabel={onWindows ? CONNECT_ANYWAY_DE : SCAN_ANYWAY_DE}
            onCancel={() => setScanFalls(null)}
            onConfirm={() => { const { force } = scanFalls; setScanFalls(null); handleScanArms(force); }}
          />
          <ArmFallsDialog
            open={updateFallsOpen}
            idPrefix="update-falls"
            title={UPDATE_TITLE_DE}
            text={UPDATE_DE}
            confirmLabel={UPDATE_ANYWAY_DE}
            onCancel={() => setUpdateFallsOpen(false)}
            onConfirm={() => { setUpdateFallsOpen(false); handleUpdate(); }}
          />
          <ArmFallsDialog
            open={startFallsOpen}
            idPrefix="start-falls"
            title={onWindows ? STATION_ARM_TITLE_DE : START_TITLE_DE}
            text={onWindows ? STATION_ARM_DE : START_DE}
            confirmLabel={START_ANYWAY_DE}
            onCancel={() => setStartFallsOpen(false)}
            onConfirm={() => { setStartFallsOpen(false); handleStartEnv(!onWindows); }}
          />
          {!cloudOnly && !canStart && (
            <p className="mt-2 text-[13px] text-[var(--ink-2)]">
              {station
                ? station.startNeeds
                : scanRequiresLeader
                ? 'Bitte zuerst beide Arme scannen (Schritt A) oder oben „Cloud-Modus" wählen.'
                : 'Bitte zuerst den Roboterarm scannen (Schritt A) oder oben „Cloud-Modus" wählen.'}
            </p>
          )}
          {station?.ended && <Refusal ago={station.ended.ago} calm={station.endedAsAsked}>{station.ended.message}</Refusal>}
          {/* A start that was refused is history once the environment runs. */}
          {!station?.up && refusedAt('start')}
          {refusedAt('stop')}
          {station && (
            <div className="mt-3 space-y-1 text-[13px] text-[var(--ink-2)] [overflow-wrap:anywhere] empty:hidden">
              {station.proxyNotes.map((line, i) => <p key={i}>{line}</p>)}
              {station.sandboxLine && <p>{station.sandboxLine}</p>}
            </div>
          )}
        </Card>

        {/* Update */}
        <Card
          title="Aktualisierung"
          titleStyle="serif"
          right={
            <span className="text-[13px] text-[var(--ink-2)]">
              {station ? station.version && `Version ${station.version}` : fmtAge(agentStatus?.images)}
            </span>
          }
          className="su-sys-card"
        >
          {station ? <p className="text-sm text-[var(--ink-2)]">{station.updateLine}</p> : (
          <>
          <p className="text-sm text-[var(--ink-2)] mb-3">
            Lädt die neuesten Container-Images. Die Weboberfläche wird zuletzt neu
            gestartet — die Seite lädt sich danach kurz selbst neu.
          </p>
          <Btn variant="secondary" onClick={askUpdate} disabled={updating}>
            {updating ? 'Aktualisierung läuft …' : 'Jetzt aktualisieren'}
          </Btn>
          </>
          )}
          {updateJob && (
            <div className="su-sys-well mt-3 text-sm">
              <div className="text-[var(--ink)]">{updateJob.message}</div>
              {typeof updateJob.progress === 'number' && updateJob.status === 'running' && (
                <div className="mt-2 h-1.5 w-full bg-[var(--line)] rounded-full overflow-hidden">
                  <div
                    className="h-full bg-[var(--su-sig)] transition-[width] duration-500"
                    style={{ width: `${Math.max(0, Math.min(100, updateJob.progress))}%` }}
                  />
                </div>
              )}
            </div>
          )}
        </Card>

        {/* Netzwerk-Check */}
        <Card
          title="Netzwerk-Check"
          titleStyle="serif"
          right={
            <Btn size="sm" variant="secondary" onClick={handleNetCheck} disabled={netChecking}>
              {netChecking ? 'Prüfe …' : 'Netzwerk prüfen'}
            </Btn>
          }
          className="su-sys-card"
        >
          <p className="text-sm text-[var(--ink-2)] mb-3">
            {onWindows
              ? 'Prüft, ob der Cloud-Dienst, die Anmeldung, Hugging Face und die Cloud-Inferenz erreichbar sind und ob die Uhrzeit stimmt — die häufigsten Ursachen für Fehler im Schulnetz.'
              : 'Prüft, ob Cloud, Registry und Hugging Face erreichbar sind und ob die Uhrzeit stimmt — die häufigsten Ursachen für Fehler im Schulnetz.'}
          </p>
          {refusedAt('network')}
          {netCheck && Array.isArray(netCheck.checks) ? (
            <ul className="space-y-2">
              {netCheck.checks.map((c) => (
                <li key={c.key} className="flex items-start gap-2.5">
                  <Led tone={c.ok ? 'ok' : 'rec'} className="mt-1.5" />
                  <div className="min-w-0">
                    <div
                      className={`text-sm font-medium ${
                        c.ok ? 'text-[color:var(--success)]' : 'text-[color:var(--danger)]'
                      }`}
                    >
                      {c.label}
                    </div>
                    {!c.ok && c.hint && (
                      <div className="text-[13px] text-[var(--ink-2)]">{c.hint}</div>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-[var(--ink-2)]">Noch nicht geprüft.</p>
          )}
        </Card>

        {/* Protokoll */}
        <Card
          title="Protokoll"
          titleStyle="serif"
          right={
            <Btn size="sm" variant="secondary" onClick={() => setProtokollOpen((v) => !v)}>
              {protokollOpen ? 'Ausblenden' : 'Anzeigen'}
            </Btn>
          }
          className="su-sys-card"
        >
          {protokollOpen ? (
            <Screen className="su-sys-log">
              {logLines.length === 0 ? (
                <p className="su-sys-log__line su-sys-log__line--last">Warte auf Meldungen …<span className="su-sys-log__caret" aria-hidden="true" /></p>
              ) : (
                logLines.map((line, i) => (
                  <div
                    key={i}
                    className={`su-sys-log__line whitespace-pre-wrap break-words${i === logLines.length - 1 ? ' su-sys-log__line--last' : ''}`}
                  >
                    {line}
                    {i === logLines.length - 1 && <span className="su-sys-log__caret" aria-hidden="true" />}
                  </div>
                ))
              )}
            </Screen>
          ) : (
            <p className="text-sm text-[var(--ink-2)]">
              Live-Meldungen des Roboters (mit ausgeblendeten Passwörtern).
            </p>
          )}
        </Card>

        {/* Daten zurücksetzen */}
        <Card title="Daten zurücksetzen" titleStyle="serif" className="su-sys-card">
          <p className="text-sm text-[var(--ink-2)] mb-3">
            {onWindows
              ? 'Löscht die Datensätze, den Hugging-Face-Zwischenspeicher und die Kalibrierung dieses Windows-Kontos sowie die Einstellungen des Roboters. Das kann nicht rückgängig gemacht werden.'
              : 'Löscht Datensätze, den Hugging-Face-Zwischenspeicher und die Roboter-Studio-Kalibrierung. Das kann nicht rückgängig gemacht werden.'}
          </p>
          {station?.reset && <Refusal ago={station.reset.ago} calm={!station.resetFailed}>{station.reset.message}</Refusal>}
          {refusedAt('reset')}
          {maintenanceLocked && (
            <p className="text-sm text-[var(--ink-2)]" data-testid="maintenance-only-reset">
              {MAINTENANCE_ONLY_DE}
            </p>
          )}
          {!maintenanceLocked && resetStep === 0 && (
            <div className="su-sys-hazard">
              <Btn variant="ghost" className="su-sys-hazard__btn" onClick={() => setResetStep(1)}>
                <Icon name="trash" size={16} />
                Daten zurücksetzen
              </Btn>
            </div>
          )}
          {!maintenanceLocked && resetStep === 1 && (
            <div className="rounded-[14px] bg-[var(--danger-wash)] p-3">
              <p className="text-sm text-[color:var(--danger)] mb-2">
                {onWindows
                  ? 'Wirklich alle EduBotics-Daten dieses Windows-Kontos löschen? Datensätze und Kalibrierung gehen verloren.'
                  : 'Wirklich alle Daten löschen? Datensätze und Kalibrierung gehen verloren.'}
              </p>
              {armRunning && (
                <p className="text-sm font-semibold text-[color:var(--danger)] mb-2" data-testid="reset-arm-falls">
                  {onWindows ? STATION_RESET_DE : RESET_DE}
                </p>
              )}
              <div className="flex items-center gap-2">
                <Btn variant="secondary" onClick={() => setResetStep(0)}>Abbrechen</Btn>
                <Btn variant="danger" onClick={() => setResetStep(2)}>Fortfahren</Btn>
              </div>
            </div>
          )}
          {!maintenanceLocked && resetStep === 2 && (
            <div className="rounded-[14px] bg-[var(--danger-wash)] p-3 shadow-[inset_0_0_0_1px_#F1C4C4]">
              <p className="text-sm font-medium text-[color:var(--danger)] mb-2">
                {onWindows
                  ? 'Letzte Bestätigung: Dies löscht endgültig alle EduBotics-Daten dieses Windows-Kontos. Danach müssen die Kameras neu zugeordnet werden.'
                  : 'Letzte Bestätigung: Dies löscht endgültig alle lokalen Daten. Danach ist der Roboter nicht mehr eingerichtet und braucht den neuen Einrichtungscode, den du gleich siehst.'}
              </p>
              <label className="block mb-2">
                <span className="text-xs text-[var(--ink-2)] block mb-1">
                  Zur Bestätigung „{FACTORY_RESET_WORD}“ eintippen
                </span>
                <input
                  type="text"
                  aria-label={`Zur Bestätigung ${FACTORY_RESET_WORD} eintippen`}
                  className="w-full h-9 px-2 bg-white border border-[var(--line)] rounded-[8px] text-sm text-[var(--ink)]"
                  value={resetWord}
                  onChange={(e) => setResetWord(e.target.value)}
                  autoComplete="off"
                  spellCheck={false}
                  disabled={resetting}
                />
              </label>
              <div className="flex items-center gap-2">
                <Btn
                  variant="secondary"
                  onClick={() => { setResetStep(0); setResetWord(''); }}
                  disabled={resetting}
                >
                  Abbrechen
                </Btn>
                <Btn
                  variant="danger"
                  onClick={handleReset}
                  disabled={resetting || !factoryResetWordMatches(resetWord)}
                >
                  {resetting ? 'Wird gelöscht …' : 'Endgültig löschen'}
                </Btn>
              </div>
            </div>
          )}
        </Card>
        </div>
        </div>

        {/* Impressum · Datenschutz · Nutzungsbedingungen, read from the cloud
            API (launch plan step 4); nothing while it names none or the Pi is
            offline. */}
        <LegalLinks className="mt-8 mb-2 flex justify-center" />
      </div>
    </div>
  );
}
