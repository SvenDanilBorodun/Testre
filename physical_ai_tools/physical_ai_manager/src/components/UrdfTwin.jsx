// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// Live 3D "digital twin" of the OMX FOLLOWER arm (leLab-comparison PR-7).
//
// READ-ONLY w.r.t. the real arm: this component only SUBSCRIBES to a joint-state
// topic and mirrors the arm onto a three.js URDF model. It never publishes to
// any topic — Rule §2 (no new software control surface onto the arm) is
// untouched.
//
// This module is loaded as a LAZY chunk (React.lazy + dynamic import from
// RecordPage AND from Workshop/SimScene), so three.js (~600 KB) and urdf-loader
// never land in the entry bundle the white-screen CI greps. It mounts only while
// the panel is open, and fully tears down its WebGL context on unmount/collapse.
//
// MOTION IS INTERPOLATED, NOT SNAPPED (2026-09-11). Every JointState goes into
// utils/jointStateInterpolator and the render loop asks it for the pose of the
// CURRENT frame — a blend of the two samples around a render clock that trails
// the data by INTERP_DELAY_MS (100 ms), on the publisher's header stamps. That is
// what makes all four mounts (Startseite, Aufnahme, the Roboter-Studio dock, the
// simulator stage) move at the display's frame rate instead of in 10 Hz steps —
// or, on the old burst-publishing simulator, about two poses a second.
// Consequences to keep:
//   * the FIRST sample of a stream is applied at once (there is nothing to blend
//     from), so a single message still lands on the model synchronously;
//   * a resting arm costs almost nothing: the loop idles once the data stops
//     moving, and a pose mid-blend is re-applied only past RENDER_DEADBAND_RAD
//     (an arm reporting ±1 encoder tick of flicker still redraws a few times a
//     second, against ten unconditionally before) — but the pose is landed
//     EXACTLY the moment the data stops, never a fraction short;
//   * the path trail and onEndEffector follow the pose that is DRAWN, not the
//     newest message, so the trail is the curve the student watched and the local
//     grasp guess judges the gripper where it visibly is.
//
// Props (ALL optional; the default-prop call `<UrdfTwin/>` builds none of the
// sim-stage layers — RecordPage constructs zero of those primitives — though
// since 2026-09-11 it does subscribe at ~30 Hz and draw an interpolated pose
// like every other mount):
//   * jointTopic   — the JointState topic to mirror (default the bare global
//                    /joint_states; SimScene passes the sim-only /sim/joint_states).
//   * jointThrottleMs — rosbridge throttle_rate for that subscription (default
//                    JOINT_THROTTLE_MS, ~30 Hz off the real arm's 100 Hz; SimScene
//                    passes a lower one so the simulator's 30 Hz stream arrives
//                    whole).
//   * objects      — Phase-3 sim objects [{type, tag_id, x, y, yaw}] rendered as
//                    primitive meshes on a virtual table. Empty → nothing built.
//   * showTable    — draw a flat table plane at the base z=0 plane.
//   * heldObjectId — tag_id of the object currently grasped; its mesh is
//                    re-parented to the end-effector link so it follows the
//                    gripper, and dropped back to the table on release.
//   * onEndEffector — callback({x,y,z,gripper}) fired whenever the DRAWN pose
//                    changes, with the end-effector world position in BASE (ROS)
//                    frame + the gripper angle of that same pose, so SimScene can
//                    run the grasp-attach geometry outside this thin renderer.
//                    Default null → never invoked.
//   * zones        — Phase-4 no-go ("Sperrzone") keep-out boxes
//                    [{min:[x,y,z], max:[x,y,z]}] (base-frame metres) rendered as
//                    translucent-red boxes + red wireframes. Empty (the default)
//                    → the zone effect early-returns and builds ZERO meshes, so
//                    RecordPage's `<UrdfTwin/>` is byte-for-byte unchanged.
//   * showPath     — Phase-5 "Bahn anzeigen": trace the end-effector world
//                    position as a cyan polyline. Default false → the path layer
//                    builds ZERO three primitives (no Line/BufferGeometry), so
//                    RecordPage + the jsdom three mock are untouched.
//   * pathClearToken — Phase-5 "Bahn löschen": bump this integer to empty the
//                    accumulated path buffer (setDrawRange(0,0)). Default 0.
//   * showFrames   — Phase-5 "Achsen": parent a small RGB AxesHelper to the base
//                    (link0) and TCP (end_effector_link) links. Default false →
//                    no AxesHelper is constructed (RecordPage + mock untouched).
//   * catalogDims  — Sim-stage catalog render map { [type]: {height_m, width_m,
//                    color} } (color '#rrggbb'). Each sim object is rendered as a
//                    box of width_m × height_m × width_m in the catalog colour,
//                    resting on the table. Default {} → every object falls back to
//                    the fixed SIM_OBJECT_FALLBACK_SIZE_M amber cube (RecordPage +
//                    any type absent from the map are unchanged). The map arrives
//                    ASYNC (a service fetch) after a hydrated scene has already
//                    built its meshes, so it is a dep of the object-diff effect
//                    (a mesh whose resolved dims/type changed is disposed+rebuilt).
//   * showShadows  — Sim-stage soft contact shadows: renderer shadow map + a
//                    shadow-casting key light + robot/object castShadow + the sim
//                    table as receiver. Default false → NO renderer flags are set
//                    and nothing casts (RecordPage + jsdom mock untouched).
//   * showReach    — Sim-stage translucent reach-annulus ring on the 3D table
//                    (the profile-driven annulus or sector — reachAnnulus(caps),
//                    OMX 0.10/0.25, fallback 0.10/0.28, V1 0.10/0.34 over
//                    ±90° — shared with the 2D
//                    editor via ./Workshop/simConstants, not the solver's
//                    wrist-centre span). Default false → the ring builds ZERO
//                    primitives.
//   * fixture      — the tower kit (spec 40 S8): Workshop/simConstants'
//                    fixtureLayout(caps), given only while the arm container
//                    states the tower camera. The arm stands on the kit's base
//                    plate, `liftM` (7.2 mm) higher, and the plate and the
//                    tower's oriented boxes are drawn; with showReach the
//                    printed work zone with its cut replaces the ring. Default
//                    null → the robot is never moved and nothing is built.

import React, { useCallback, useMemo, useEffect, useRef, useState } from 'react';
import { useSelector } from 'react-redux';
import * as THREE from 'three';
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls';
import { STLLoader } from 'three/examples/jsm/loaders/STLLoader';
import URDFLoader from 'urdf-loader';
import { subscribeRosTopic } from '../hooks/useRosTopic';
import { createJointStateInterpolator } from '../utils/jointStateInterpolator';
import {
  reachAnnulus,
  SIM_OBJECT_FALLBACK_SIZE_M,
  SIM_OBJECT_COLOR_HEX,
  SIM_OBJECT_HELD_COLOR_HEX,
} from './Workshop/simConstants';
import { armGeometry } from '../utils/armProfile';
import { MARKER_COLORS } from './Workshop/sammlung/markers';
import {
  resolveChronoTrail, createChronoTrail, chronoTick, isSoftwareRenderer, webglRendererName,
} from './sucher/chronoTrail';
import useReducedMotion from './sucher/useReducedMotion';
import Readout from './sucher/Readout';
import { readTwinPalette } from './sucher/twinPalette';

// The joints applied to the model are profile-driven (armGeometry from the
// capability manifest: the OMX's joint1..joint5 + gripper_joint_1 when there is
// none, the V1's joint1..joint5 + RL_joint). They are matched by NAME in each
// JointState, so unknown names — a URDF <mimic> joint like gripper_joint_2 or
// LF_joint, which urdf-loader drives itself — are ignored, and a name missing
// from a message keeps its last value.

// Per-URDF-asset render config. The capability manifest's
// urdf_asset_id picks the row; joint names come from the manifest itself
// (armGeometry) so /joint_states, the sim publisher and this twin agree.
// gripperJoint is special-cased in emitEndEffector (the grasp-attach gripper
// channel); eeLink is the frame a held mesh re-parents to. The V1's second claw
// blade (LF_joint) is a <mimic> joint urdf-loader animates from RL_joint itself
// (multiplier -18/19: the two claw gears have 18 and 19 teeth).
//
// `yaw` (radians, default 0) is a per-asset rotation about the URDF +Z axis
// applied to the robot model BEFORE the -π/2 up-axis fix (with THREE Euler
// order 'XYZ', rotation.z composes as Rx(-π/2)·Rz(yaw)). The V1's SOFTWARE WORLD
// frame is the URDF base_link rotated 180° about Z (v1_ik.py: front = +x like
// the OMX; the export's reachable half-disc is on -x), while /joint_states + the
// object layer speak WORLD coords — so the URDF-native model must be yawed π to
// render in the world frame, or the arm appears rotated 180° from the sim
// objects it grasps. OMX's
// world frame IS its URDF frame (no yaw key → rotation.z stays 0 → byte-identical).
const URDF_ASSETS = {
  omx_f: {
    url: `${process.env.PUBLIC_URL || ''}/omx-urdf/omx_f.urdf`,
    eeLink: 'end_effector_link',
    baseLink: 'link0',
  },
  v1: {
    url: `${process.env.PUBLIC_URL || ''}/v1-urdf/v1.urdf`,
    // NOTE this link is NOT the solver's TCP: `end_effector` is FIXED to link5
    // at zero offset, while v1_ik's TCP is the CLOSED FINGERTIP 108.6 mm along
    // that frame's +z (`_L_TOOL`). Harmless today: the shipped grasp family is
    // strictly vertical, so the offset is along the tool axis and the XY this
    // frame reports equals the TCP's -- and a held mesh only looks right because
    // attach() preserves the world transform rather than snapping to the link.
    // Re-derive before adding a tilted grasp. NOTE this arm's claw ROTATES, so
    // the fingertip's HEIGHT below this frame also varies with the jaw opening
    // (108.6 mm closed, 82.6 mm at the 0.90 rad open command); the constant is
    // the CLOSED value.
    eeLink: 'end_effector',
    baseLink: 'base_link',
    // URDF·rotZ(pi): this export's reachable half-disc is on -x.
    yaw: Math.PI,
  },
};

// ~30 Hz over rosbridge, newest frame only. The full 100 Hz of the real
// /joint_states would be wasteful for a visual twin; 10 Hz (the old budget) is
// too sparse to interpolate: with samples 100 ms apart the render clock, 100 ms
// behind, keeps catching up with the data and the arm stalls between samples.
// At ~30 Hz there are three samples of margin. A JointState is a few hundred
// bytes of JSON, so this is tens of KB/s on a link that carries MJPEG.
const JOINT_THROTTLE_MS = 30;
const JOINT_QUEUE_LENGTH = 1;
// While the drawn pose is a BLEND of two differing samples it is re-applied (and
// the frame redrawn) only when some joint moved more than this since the last
// applied pose: 1 mrad ≈ 0.06°, ~0.3 mm at the arms' ~0.3 m reach — invisible.
// It trims the slow tails of motion and encoder flicker: one tick (2π/4096 ≈
// 1.53 mrad on both servo families) blended over the ~30-40 ms between samples
// is ~0.8 mrad per 60 Hz frame, so roughly every other flicker frame is skipped.
// As soon as the DATA stops moving (the pose is a sample verbatim, or a blend of
// two samples that agree) the pose is applied EXACTLY, dead-band or not — also on
// a live stream from a resting arm, which never stops sending — so the model
// never rests a fraction of a milliradian short of the data.
const RENDER_DEADBAND_RAD = 1e-3;
// An arm that has stood still for this long (jointStateInterpolator's quietMs: no
// pose further than a servo's flicker from the first of them) is drawn, and the
// loop sleeps until one is. Well past INTERP_DELAY_MS, so the last pose of a
// movement has landed.
const REST_AFTER_MS = 500;
// Where the picture is made by the processor the twin is a guest among the arm's
// own programs: ten pictures a second, and none sharper than the page. It is
// known by the renderer's name, or by the time SLOW_PICTURES pictures took
// (their median): one that takes this long is not drawn more often anyway.
const SOFTWARE_FRAME_MS = 100;
const SLOW_PICTURE_MS = 80;
const SLOW_PICTURES = 5;
// How long without a JointState before the twin admits it is no longer live.
// `hasJointData` used to be a ONE-WAY latch — `setHasJointData(true)` was its
// only setter, with no false path and no timer — so when the feed died (rosbridge
// drop, node respawn, „Umgebung stoppen", the arm container recreated by the
// LeaderToggle) the mesh froze at its last pose while the header chip stayed
// GREEN. The pane positively asserted liveness over a stale picture, which is the
// same "state that only ever advances" shape as the black-pane and stale-sim
// bugs. 3 s clears every real cadence with room to spare: the real /joint_states
// is throttled to ~30 ms and the sim heartbeat runs at 500 ms — during a run too,
// since a paused or waiting program is exactly when nothing else is sent.
const JOINT_STALE_MS = 3000;
const JOINT_STALE_CHECK_MS = 1000;

// The URDFs + their STL meshes are bundled under public/<asset>-urdf/ (the OMX
// copied there by tools/export_omx_urdf_for_web.py; the V1 generated by
// tools/build_v1_urdf_assets.py). Fetched relative to PUBLIC_URL so it works offline with NO CDN
// (classroom requirement) — see URDF_ASSETS above for the per-profile rows.

// The arm's link material (colour + metalness), the hemisphere's ground colour
// and the sim table slab come from `palette` (sucher/twinPalette.js), read once
// at mount: the web build's former constants (0xbfc4cc / 0.25, 0x33373d,
// 0x2a2e34), the student build's cream arm under a warm ground light and the
// --su-scr-3 slab (D26/D27). urdf-loader hands a mesh the URDF's own grey
// <material> inside done(); only the student build replaces it (loadMeshCb).

// Ghost arm: the Positionen teal (sammlung/markers.js MARKER_COLORS.pose).
const GHOST_COLOR = 0x14b8a6;

// Chronophotography trail (M6, „Sucher" §6.6): warm screen ink (#C9C1B5).
const CHRONO_COLOR = 0xc9c1b5;

// `{names, positions}` with equal-length arrays of non-empty strings and finite
// numbers, else null — an invalid ghost draws nothing rather than a half pose.
function validGhostJoints(g) {
  if (!g || typeof g !== 'object') return null;
  const { names, positions } = g;
  if (!Array.isArray(names) || !Array.isArray(positions)) return null;
  if (names.length === 0 || names.length !== positions.length) return null;
  if (!names.every((n) => typeof n === 'string' && n)) return null;
  if (!positions.every((v) => typeof v === 'number' && Number.isFinite(v))) return null;
  return { names, positions };
}

// A translucent clone of the LOADED robot for a ghost layer, or null when the
// robot cannot be cloned. `robot.clone(true)` runs urdf-loader's URDFRobot.copy,
// which rebuilds the clone's joints/links/mimic maps, so setJointValue drives the
// clone alone. The clone SHARES every geometry with the live robot: whoever
// removes it disposes ONLY the one material returned here, never a geometry.
// Used by every ghost layer — the `ghostJoints` prop, the `poseSource` ghost
// (Daten 2.0, spec §G5) and the chronophotography trail (each of its clones
// with a material of its own, starting at `opacity` 0) — so they can never
// build it differently.
function buildGhostClone(robot, color, opacity = 0.35) {
  if (!robot || typeof robot.clone !== 'function') return null;
  const ghost = robot.clone(true);
  const material = new THREE.MeshStandardMaterial({
    color, transparent: true, opacity, depthWrite: false,
  });
  const strays = [];
  if (typeof ghost.traverse === 'function') {
    ghost.traverse((obj) => {
      if (!obj || obj === ghost) return;
      // A held sim object and the „Achsen" triads hang under the live robot's
      // links; the clone copied them, but they are not part of the arm.
      if (obj.userData && obj.userData.simId !== undefined) {
        strays.push(obj);
      } else if (obj.isMesh) {
        obj.material = material;
        obj.castShadow = false;
        obj.receiveShadow = false;
      } else if (obj.isLine || obj.isLineSegments || obj.isPoints || obj.isSprite) {
        strays.push(obj);
      }
    });
  }
  strays.forEach((obj) => { if (obj.parent) obj.parent.remove(obj); });
  ghost.rotation.x = robot.rotation.x;
  ghost.rotation.z = robot.rotation.z;
  // A robot standing on the tower kit's plate: the ghost stands there too.
  if (ghost.position && robot.position) ghost.position.y = robot.position.y;
  return { ghost, material };
}

// `{names, positions}` of equal-length arrays (names non-empty strings,
// positions finite numbers), else null — the poseSource's pose and ghost.
function validPose(p) {
  return validGhostJoints(p);
}

// The robot's current joint values by name (urdf-loader URDFJoint.angle), only
// the profile's joints, or null when it has none yet — whatever drove the model
// (the live stream or a poseSource), which is what the chronophotography trail
// follows.
function readModelPose(robot, jointSet) {
  const joints = robot && robot.joints;
  if (!joints || !jointSet) return null;
  const pose = new Map();
  jointSet.forEach((name) => {
    const j = joints[name];
    const value = j ? j.angle : undefined;
    if (typeof value === 'number' && Number.isFinite(value)) pose.set(name, value);
  });
  return pose.size ? pose : null;
}

// ── Sim-object render constants ──────────────────────────────────────────────
// Objects are sized/coloured PER TYPE from the `catalogDims` prop (the sim-stage
// catalog seam); a type absent from the map falls back to a fixed amber cube. The
// fallback size + rest/held colours are shared with the 2D editor via
// ./Workshop/simConstants (SIM_OBJECT_FALLBACK_SIZE_M / *_COLOR_HEX) so the two
// panes never disagree. Held meshes turn green while carried, restore their own
// per-type rest colour on release.
const SIM_TABLE_SIZE_M = 0.7;
// The table slab's colour is `palette.simTable` (web 0x2a2e34; Sucher
// `--su-scr-3`, D27), read once at mount like the rest of the palette.
// Phase-4 no-go ("Sperrzone") box rendering: a translucent red volume + a
// brighter red wireframe, distinct from the amber sim objects.
const ZONE_COLOR = 0xef4444;
const ZONE_EDGE_COLOR = 0xf87171;
const ZONE_OPACITY = 0.22;
// The URDF link the gripper closes around — the verified grasp frame (a fixed
// child of link5 via the URDF `end_effector_joint`). A held mesh is re-parented
// here so it follows the gripper exactly.
const EE_LINK_NAME = 'end_effector_link';

// ── Phase-5 (3D-twin upgrade) path-trail + frame-triad constants ─────────────
// "Bahn anzeigen": a cyan polyline tracing the end-effector world position over
// time. Points are appended into a PREALLOCATED Float32Array (no per-frame GC);
// the draw range grows as the arm moves. Capped so a long session can't grow the
// buffer unbounded — once full, the trail simply freezes.
const PATH_COLOR = 0x22d3ee; // cyan-400
// Sized for the INTERPOLATED pose: points are appended per drawn frame (not per
// message), at up to PATH_MIN_INTERVAL_MS apart and ≥ 1 mm apart, so a moving
// tool tip adds up to ~60 points a second. 30 000 is ~8 min of continuous motion
// (360 KB) — at the old 4000 the trail froze after ~70 s, i.e. a looping program
// stopped drawing its path after a handful of passes. Only the appended vertex is
// uploaded (addUpdateRange), so a big buffer costs nothing per frame.
const PATH_MAX_POINTS = 30000;
const PATH_MIN_MOVE_M = 0.001; // append only when the TCP moved ≥ ~1 mm
// …and at most one point per ~60 Hz frame, so a 120/144 Hz display does not
// fill the trail two or three times faster than a 60 Hz one.
const PATH_MIN_INTERVAL_MS = 15;
// Base/TCP coordinate-frame triads ("Achsen"): a small RGB AxesHelper parented to
// link0 (base) and end_effector_link (TCP). Parented under the robot so they
// inherit its -π/2 viewer rotation automatically — no manual frame math.
const BASE_LINK_NAME = 'link0';
const FRAME_AXIS_SIZE_M = 0.07;

// ── Sim-stage reach-annulus ring ("showReach") ───────────────────────────────
// A translucent green ring on the table marking the graspable annulus. Its radii
// (and, for the V1, its ±90° sector) are the profile-driven shape
// (reachAnnulus(caps); OMX 0.10/0.25, fallback 0.10/0.28, V1 0.10/0.34)
// shared with the 2D editor via simConstants, so the two panes
// never desync. Green matches the 2D SVG annulus stroke (#22c55e). Sits just
// above the table (y=0.001) to avoid z-fighting; rendered only while showReach.
const REACH_RING_COLOR = 0x22c55e;
const REACH_RING_Y = 0.001;
// ── The tower kit ("fixture") ───────────────────────────────────────────────
// The base plate and the tower: a light printed-plastic grey, the tower a little
// darker, both solid — they are obstacles the arm keeps clear of, not zones.
const FIXTURE_PLATE_COLOR = 0xb8b2a8;
const FIXTURE_TOWER_COLOR = 0x8d877d;
// ── Sim-stage soft-shadow tuning ("showShadows") ─────────────────────────────
// Modest shadow map so the sim stays smooth on integrated GPUs.
const SHADOW_MAP_SIZE = 1024;

export default function UrdfTwin({
  jointTopic = '/joint_states',
  jointThrottleMs = JOINT_THROTTLE_MS,
  objects = [],
  showTable = false,
  heldObjectId = null,
  // Live positions from the SERVER's virtual scene (/sim/objects), keyed by the
  // editor's tag_id: { [tag_id]: {x, y, yaw} }. Null while the topic is silent
  // (or on an older server image), in which case the placement coordinates from
  // `objects` are used exactly as before.
  simPositions = null,
  // Bumped by the server at every sim run start. A change force-resets every mesh
  // to the scene's current truth, so run N+1 never inherits run N's drop points
  // or a stale held colour.
  simEpoch = 0,
  onEndEffector = null,
  zones = [],
  showPath = false,
  pathClearToken = 0,
  showFrames = false,
  catalogDims = {},
  showShadows = false,
  showReach = false,
  // Sammlung markers (sammlung/markers.js::buildTwinMarkers): the document's
  // Ziele/Positionen and variable points, in BASE coordinates
  // [{id, label, kind: 'pin'|'pose'|'variable', x, y, z, highlighted}]. Drawn on
  // THIS twin (never a second WebGL context) and diffed by id. The default []
  // constructs nothing.
  markers = [],
  // Ghost arm („Position" preview): `{names, positions}` — a translucent clone
  // of the LOADED robot posed at these joints, on THIS twin. null (the default)
  // constructs nothing; an invalid value is treated as null.
  ghostJoints = null,
  // Start-page hero seam. `showChrome = false` suppresses this component's
  // own header chip and „Wartet auf Gelenkdaten …" hint so a parent can
  // draw its own overlay; the default keeps RecordPage and SimScene
  // byte-for-byte unchanged. The load-error card is deliberately NOT
  // suppressed — a missing URDF asset must stay visible wherever the twin
  // is mounted, and no parent can render it (loadError is internal state).
  //
  // Liveness is NOT exposed here on purpose: the Start page needs it even
  // while this component is unmounted (the student switched to the camera
  // view), so it owns hooks/useJointLiveness instead. See that file.
  showChrome = true,
  // Aufnahme 2.0 (owner decision Q6): a named camera preset — 'persp' |
  // 'front' | 'side' | 'top' (VIEW_PRESET_DIRECTIONS). The camera goes onto the
  // framed centre at the framed distance along that direction. null (the
  // default) never touches the camera, so every other page is unchanged.
  viewPreset = null,
  // Daten 2.0 (spec §F7, §G5): a RECORDED pose instead of the live stream —
  // a function returning `{ version, pose: {names, positions}, ghost:
  // {names, positions, color} | null }`. While it is a function this twin opens
  // no rosbridge subscription; the render loop calls it once per frame and
  // applies `pose` (and the translucent `ghost`, in `color`, default the teal
  // GHOST_COLOR) whenever `version` changed. null (the default) changes nothing.
  poseSource = null,
  // „Sucher" (M6, D15): the chronophotography trail — up to `count` fading
  // clones of the arm left behind while it moves (one per `stepMs`, each fading
  // over `fadeMs`). `true` = { count: 8, stepMs: 120, fadeMs: 1200 }; an object
  // overrides. Built once the robot is fully loaded, driven by the existing
  // render loop (no React state), off under reduced motion. false (the default)
  // constructs nothing.
  chronoTrail = false,
  // The tower kit (see the file-top note): `fixtureLayout(caps)` or null.
  fixture = null,
}) {
  const rosbridgeUrl = useSelector((state) => state.ros.rosbridgeUrl);
  // Read by the release handler, which must land a mesh on the SERVER's released
  // coordinates rather than wherever the carry happened to leave it.
  const simPositionsRef = useRef(simPositions);
  useEffect(() => { simPositionsRef.current = simPositions; }, [simPositions]);
  // Profile geometry: which URDF asset to load, which joint names to apply,
  // which link is the grasp frame, and the reach-ring radii. A null/OMX
  // manifest resolves to the OMX values exactly.
  const caps = useSelector((state) => (state.tasks && state.tasks.taskStatus ? state.tasks.taskStatus.capabilities : null));
  const armGeo = useMemo(() => armGeometry(caps), [caps]);
  const asset = URDF_ASSETS[armGeo.urdfAssetId] || URDF_ASSETS.omx_f;
  const jointSet = useMemo(() => new Set(armGeo.jointNames), [armGeo]);
  const annulus = useMemo(() => reachAnnulus(caps), [caps]);
  const jointSetRef = useRef(jointSet);
  const gripperJointRef = useRef(armGeo.gripperJointName);
  useEffect(() => { gripperJointRef.current = armGeo.gripperJointName; }, [armGeo]);

  const mountRef = useRef(null);
  // German hint chip until the first /joint_states message lands. The twin
  // still renders the static URDF rest pose immediately (works with NO arm
  // powered), so this is a "is the data flowing yet?" indicator, not a blocker.
  const [hasJointData, setHasJointData] = useState(false);
  // Wall-clock of the last JointState, for the staleness watchdog below. 0 means
  // "none yet", which the watchdog treats as nothing to expire.
  const lastJointAtRef = useRef(0);
  const [loadError, setLoadError] = useState(false);

  // ---- three.js scene lifecycle (independent of the rosbridge effect) ----
  // Kept in a ref so the rosbridge effect can call robot.setJointValue without
  // re-running when the scene rebuilds.
  const robotRef = useRef(null);
  const requestRenderRef = useRef(() => {}); // draws the next frame
  const wakeRef = useRef(() => {}); // looks at the next frame whether there is something to draw
  useEffect(() => {
    jointSetRef.current = jointSet;
    wakeRef.current();
  }, [jointSet]);
  // viewPreset: the live camera + controls (set by the mount effect, null after
  // its teardown), the last framing (centre + camera distance; before the first
  // framing, the mount's own default view), whether the student has orbited
  // since, and which preset was last applied.
  const cameraRef = useRef(null);
  const controlsRef = useRef(null);
  const viewFrameRef = useRef(DEFAULT_VIEW_FRAME);
  const userTookCameraRef = useRef(false);
  const appliedPresetRef = useRef(null);

  // Phase-3 sim layer refs. All stay empty/unused for the default-prop call, so
  // RecordPage (no objects / no table / no held / no onEndEffector) constructs
  // ZERO of the extra three.js primitives — the jsdom three mock never sees
  // Group/BoxGeometry/PlaneGeometry either.
  const sceneRef = useRef(null);
  const objectsGroupRef = useRef(null);
  const objectMeshMapRef = useRef(new Map()); // tag_id -> THREE.Mesh
  const tableMeshRef = useRef(null);
  const prevHeldIdRef = useRef(null);
  // Phase-4 no-go zone layer (stays null/unused for the default zones=[] call).
  const zonesGroupRef = useRef(null);
  // Sammlung marker layer: a lazily created group + id → {object, key}.
  const markersGroupRef = useRef(null);
  const markerMapRef = useRef(new Map());
  // Ghost arm layer. `robotReadyRef` is the robot whose meshes have ALL landed
  // (the mount effect's finishLoad) — cloning earlier would copy a geometry-less URDF
  // skeleton, and the ghost is built once. `robotReadyTick` re-runs the ghost
  // effect at that moment; it changes nothing else.
  const [robotReadyTick, setRobotReadyTick] = useState(0);
  const robotReadyRef = useRef(null);
  const ghostRef = useRef(null);
  const ghostMaterialRef = useRef(null);
  // The poseSource layer: the latest source function (read by the render
  // loop), what it last applied ({robot, version}), and its OWN ghost clone —
  // kept apart from the ghostJoints clone, so neither layer's cleanup can remove
  // the other's (G-17).
  const poseDriven = typeof poseSource === 'function';
  const poseSourceRef = useRef(poseSource);
  poseSourceRef.current = poseDriven ? poseSource : null;
  // The tower kit: read by the URDF load, so a robot that arrives after the
  // prop stands on the plate at once.
  const fixtureRef = useRef(fixture);
  fixtureRef.current = fixture;
  const sourceAppliedRef = useRef({ robot: null, version: undefined });
  const sourceGhostRef = useRef(null);
  const sourceGhostMaterialRef = useRef(null);
  const sourceGhostColorRef = useRef(null);
  const sourceSeenRef = useRef(false);
  // The chronophotography trail: `{ robot, trail, ghosts: [{ghost, material}] }`
  // or null. Its clones share the live robot's geometries like every ghost.
  const chronoRef = useRef(null);
  const chronoKey = JSON.stringify(resolveChronoTrail(chronoTrail));
  // D30: decided once when the renderer is created — a software WebGL
  // renderer (SwiftShader, llvmpipe, Basic Render Driver) gets no trail.
  const softwareGlRef = useRef(false);
  const reducedMotion = useReducedMotion();
  const reducedMotionRef = useRef(reducedMotion);
  reducedMotionRef.current = reducedMotion;
  // „Sucher" screen colours + glass chips (student build only), decided ONCE
  // at mount from <html data-ui> (sucher/twinPalette.js). Without
  // data-ui="sucher" (the web build) the colours and the chip markup are the
  // ones this twin always had.
  const paletteRef = useRef(null);
  if (paletteRef.current === null) paletteRef.current = readTwinPalette();
  const sucherChrome = paletteRef.current.sucher;
  // Latest onEndEffector callback, read by the (stable) subscription closure.
  const onEndEffectorRef = useRef(onEndEffector);
  useEffect(() => {
    onEndEffectorRef.current = onEndEffector;
  }, [onEndEffector]);

  // ---- Phase-5 (3D-twin upgrade) optional-layer refs ----
  // All stay null/unused for the default-prop call (showPath/showFrames false), so
  // RecordPage constructs ZERO of the path/axes primitives and the jsdom three
  // mock (which lacks Line/BufferGeometry/AxesHelper) is never exercised.
  const pathGroupRef = useRef(null);
  const pathLineRef = useRef(null);
  const pathPositionsRef = useRef(null); // Float32Array(PATH_MAX_POINTS * 3)
  const pathStateRef = useRef({ count: 0, last: null }); // last: THREE.Vector3
  const pathTmpRef = useRef(null); // reusable Vector3 for getWorldPosition
  const axesBaseRef = useRef(null);
  const axesTcpRef = useRef(null);
  // Sim-stage reach-annulus ring (stays null/unused for the default showReach=false
  // call — the ring effect early-returns and constructs no primitive).
  const reachRingRef = useRef(null);
  // Latest toggle values read by the (stable) subscription closure + the URDF
  // load-success path + the [] -deps mount effect (none re-runs on a prop change).
  const showPathRef = useRef(showPath);
  const showFramesRef = useRef(showFrames);
  const showShadowsRef = useRef(showShadows);
  // Live catalogDims for the release snap/recolor: the held effect is keyed on
  // [heldObjectId] ONLY (adding the prop as a dep would re-run the grab/release
  // logic on every catalog arrival), so it reads the freshest map through this
  // ref instead of a stale closure.
  const catalogDimsRef = useRef(catalogDims);
  useEffect(() => {
    catalogDimsRef.current = catalogDims;
  }, [catalogDims]);
  useEffect(() => {
    showPathRef.current = showPath;
  }, [showPath]);
  useEffect(() => {
    showFramesRef.current = showFrames;
  }, [showFrames]);
  useEffect(() => {
    showShadowsRef.current = showShadows;
  }, [showShadows]);

  // ---- joint stream → robot model (the interpolated pose) ----
  // The live interpolator for the CURRENT subscription (replaced with it).
  const interpRef = useRef(null);
  // What was last written onto the model, so an unchanged pose is not re-applied
  // and a rebuilt robot / changed joint set gets the pose again at once.
  const appliedRef = useRef({ robot: null, jointSet: null, pose: new Map() });
  // Which interpolator was last asked, its version then, and whether it had
  // nothing left to show — so an idle stream costs the render loop one comparison
  // per frame. Keyed on the interpolator's IDENTITY, not just its version: a
  // replaced stream starts counting at zero again, and the animation loop is not
  // guaranteed to have run in between (a hidden tab's frames are paused), so a
  // version match alone could mistake a new stream's first sample for one already
  // drawn.
  const stepStateRef = useRef({ interp: null, version: -1, settled: false });

  // Advance the model to the pose of time `nowMs`. Called by the render loop
  // every frame and by the subscription on every message; returns true when it
  // changed the model (i.e. the frame must be redrawn). Reads refs only, hence
  // stable.
  const stepPose = useCallback((nowMs) => {
    const robot = robotRef.current;
    const interp = interpRef.current;
    if (!robot || !interp) return false;
    const jointSet = jointSetRef.current;
    const applied = appliedRef.current;
    const fresh = applied.robot !== robot || applied.jointSet !== jointSet;
    const step = stepStateRef.current;
    if (!fresh && step.interp === interp && step.settled
        && step.version === interp.version) {
      return false;
    }
    if (!fresh && step.interp === interp && interp.quietMs(nowMs) >= REST_AFTER_MS) return false;
    const { pose, pending, moving } = interp.frame(nowMs);
    step.interp = interp;
    step.version = interp.version;
    step.settled = !pending;
    if (!pose) return false;
    if (fresh) applied.pose.clear();
    else if (!poseMovedBeyond(pose, applied.pose, jointSet,
      moving ? RENDER_DEADBAND_RAD : 0)) {
      return false;
    }
    pose.forEach((value, name) => {
      if (!jointSet.has(name)) return;
      robot.setJointValue(name, value);
      applied.pose.set(name, value);
    });
    applied.robot = robot;
    applied.jointSet = jointSet;
    // Phase-5: accumulate the end-effector world position into the path trail
    // — only while „Bahn anzeigen" is on (showPathRef). RecordPage's default
    // showPath=false skips this entirely (no getWorldPosition, no allocation).
    if (showPathRef.current) {
      if (!pathTmpRef.current) pathTmpRef.current = new THREE.Vector3();
      appendPathPoint(
        robot,
        pathLineRef.current,
        pathPositionsRef.current,
        pathStateRef.current,
        pathTmpRef.current,
        nowMs,
      );
    }
    // Surface the end-effector pose + gripper for the sim grasp geometry —
    // only when a consumer is wired (RecordPage passes none → zero cost, and
    // the robot.links/getWorldPosition reads never run).
    const cb = onEndEffectorRef.current;
    if (cb) emitEndEffector(robot, pose.get(gripperJointRef.current), cb);
    return true;
  }, []);

  // Remove the poseSource ghost (detached first, then its one material freed).
  const dropSourceGhost = useCallback((scene) => {
    if (sourceGhostRef.current && scene) scene.remove(sourceGhostRef.current);
    if (sourceGhostMaterialRef.current) sourceGhostMaterialRef.current.dispose();
    sourceGhostRef.current = null;
    sourceGhostMaterialRef.current = null;
    sourceGhostColorRef.current = null;
  }, []);

  // Remove the chronophotography trail (each clone detached first, then only
  // its own material freed — the geometries are the live robot's).
  const dropChrono = useCallback((scene) => {
    const chrono = chronoRef.current;
    if (!chrono) return;
    chrono.ghosts.forEach(({ ghost, material }) => {
      if (scene) scene.remove(ghost);
      material.dispose();
    });
    chronoRef.current = null;
  }, []);

  // Advance the trail to `nowMs` (render loop, every frame while it exists):
  // a new snapshot poses the oldest clone, every clone takes its fading
  // opacity. Returns whether the frame must be painted. Reads refs only.
  const stepChrono = useCallback((nowMs) => {
    const chrono = chronoRef.current;
    const robot = robotRef.current;
    if (!chrono || !robot || chrono.robot !== robot) return false;
    const { snap, opacities, needsRender } = chronoTick(
      chrono.trail,
      nowMs,
      () => readModelPose(robot, jointSetRef.current),
      { reduced: reducedMotionRef.current },
    );
    if (snap >= 0 && chrono.ghosts[snap]) {
      const { ghost } = chrono.ghosts[snap];
      chrono.trail.slots[snap].pose.forEach((value, name) => ghost.setJointValue(name, value));
    }
    chrono.ghosts.forEach(({ ghost, material }, i) => {
      const op = opacities[i] || 0;
      material.opacity = op;
      ghost.visible = op > 0;
    });
    return needsRender;
  }, []);

  // The source went away: its ghost goes with it, and a later source starts
  // from scratch.
  useEffect(() => {
    if (poseDriven) {
      wakeRef.current();
      return;
    }
    if (sourceGhostRef.current) {
      dropSourceGhost(sceneRef.current);
      requestRenderRef.current();
    }
    sourceAppliedRef.current = { robot: null, version: undefined };
  }, [poseDriven, dropSourceGhost]);

  // Advance the model to the poseSource's pose (spec §G5): called by the render
  // loop every frame while a source is set; returns true when it changed the
  // model. Reads refs only, hence stable.
  const stepSource = useCallback(() => {
    const source = poseSourceRef.current;
    const robot = robotRef.current;
    if (!source || !robot) return false;
    let frame;
    try {
      frame = source();
    } catch (err) {
      return false;
    }
    if (!frame) return false;
    const applied = sourceAppliedRef.current;
    if (applied.robot === robot && applied.version === frame.version) return false;
    const jointSet = jointSetRef.current;
    const pose = validPose(frame.pose);
    if (pose) {
      pose.names.forEach((name, i) => {
        if (jointSet.has(name)) robot.setJointValue(name, pose.positions[i]);
      });
      if (!sourceSeenRef.current) {
        sourceSeenRef.current = true;
        setHasJointData(true);
      }
    }
    const scene = sceneRef.current;
    const ghostPose = frame.ghost ? validPose(frame.ghost) : null;
    if (!ghostPose) {
      dropSourceGhost(scene);
    } else if (scene && robotReadyRef.current === robot) {
      const color = (frame.ghost && frame.ghost.color) || GHOST_COLOR;
      if (sourceGhostRef.current && sourceGhostColorRef.current !== color) dropSourceGhost(scene);
      if (!sourceGhostRef.current) {
        const built = buildGhostClone(robot, color);
        if (built) {
          scene.add(built.ghost);
          sourceGhostRef.current = built.ghost;
          sourceGhostMaterialRef.current = built.material;
          sourceGhostColorRef.current = color;
        }
      }
      const ghost = sourceGhostRef.current;
      if (ghost) {
        ghostPose.names.forEach((name, i) => {
          if (jointSet.has(name)) ghost.setJointValue(name, ghostPose.positions[i]);
        });
      }
    } else {
      // The meshes have not all landed: no clone yet, and the version is not
      // marked applied, so the next frame tries again.
      return !!pose;
    }
    sourceAppliedRef.current = { robot, version: frame.version };
    return true;
  }, [dropSourceGhost]);

  useEffect(() => {
    const mount = mountRef.current;
    if (!mount) return undefined;

    // Capture the (stable, never-reassigned) sim-object map for use in the
    // cleanup, so the lint's "ref may have changed by cleanup" guard is happy.
    const objectMeshMap = objectMeshMapRef.current;
    const markerMap = markerMapRef.current;

    let disposed = false;
    let animationId = null;
    let animate = () => {};
    // The loop runs only while something moves (stillMoves below) and is woken by
    // whoever changes the scene: every such place asks for a picture.
    const wake = () => {
      if (!disposed && animationId === null) animationId = window.requestAnimationFrame(() => animate());
    };
    let needsRender = true; // render-on-demand: only paint when something moved
    const requestRender = () => {
      needsRender = true;
      wake();
    };

    const width = mount.clientWidth || 480;
    const height = mount.clientHeight || 360;

    const palette = paletteRef.current;
    const scene = new THREE.Scene();
    scene.background = new THREE.Color(palette.background);
    sceneRef.current = scene;

    const camera = new THREE.PerspectiveCamera(45, width / height, 0.01, 100);
    camera.position.set(0.45, 0.35, 0.45);

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    try {
      softwareGlRef.current = isSoftwareRenderer(
        webglRendererName(typeof renderer.getContext === 'function' ? renderer.getContext() : null),
      );
    } catch {
      softwareGlRef.current = false;
    }
    const setSharpness = () => renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, softwareGlRef.current ? 1 : 2));
    setSharpness();
    renderer.setSize(width, height);
    mount.appendChild(renderer.domElement);

    // Soft lighting: a hemisphere fill + one key directional light.
    const hemi = new THREE.HemisphereLight(0xffffff, palette.hemiGround, 1.1);
    scene.add(hemi);
    const key = new THREE.DirectionalLight(0xffffff, 1.4);
    key.position.set(1, 2, 1.5);
    scene.add(key);

    // Sim-stage soft contact shadows (showShadows). RecordPage's default
    // showShadows=false sets NO renderer flags and configures no shadow camera —
    // the twin is byte-for-byte unchanged. Read through the ref so the [] -deps
    // mount effect never lists the prop (a toggle would otherwise rebuild the
    // whole scene). The sim table is the receiver (see the objects/table layer);
    // robot + object meshes cast (URDF load path + buildSimObjectMesh).
    if (showShadowsRef.current) {
      renderer.shadowMap.enabled = true;
      renderer.shadowMap.type = THREE.PCFSoftShadowMap;
      key.castShadow = true;
      if (key.shadow) {
        if (key.shadow.mapSize && typeof key.shadow.mapSize.set === 'function') {
          key.shadow.mapSize.set(SHADOW_MAP_SIZE, SHADOW_MAP_SIZE);
        }
        const sc = key.shadow.camera;
        if (sc) {
          sc.near = 0.05;
          sc.far = 6;
          sc.left = -0.5;
          sc.right = 0.5;
          sc.top = 0.5;
          sc.bottom = -0.5;
          if (typeof sc.updateProjectionMatrix === 'function') {
            sc.updateProjectionMatrix();
          }
        }
        key.shadow.bias = -0.0005;
      }
    }

    // Ground grid for spatial reference (1 m, 20 divisions).
    const grid = new THREE.GridHelper(1, 20, palette.gridCenter, palette.gridLines);
    scene.add(grid);

    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.dampingFactor = 0.12;
    controls.target.set(0, 0.12, 0);
    controls.addEventListener('change', requestRender);
    cameraRef.current = camera;
    controlsRef.current = controls;
    viewFrameRef.current = DEFAULT_VIEW_FRAME;
    // Has the student taken the camera themselves? OrbitControls fires 'start'
    // on pointer-down, i.e. only on a real gesture — 'change' is no good here
    // because frameRobot's own controls.update() dispatches one. With the arm
    // now painting progressively DURING the load (see loadMeshCb), there is a
    // real window in which a student on a slow link can orbit before the last
    // STL lands, and the load-end re-frame would yank their view back. Measured:
    // hold the STLs at the network layer, orbit, release — the student's view is
    // replaced. So the re-frame yields to them.
    // (A ref, not a local: the viewPreset effect below must see it too.)
    userTookCameraRef.current = false;
    controls.addEventListener('start', () => { userTookCameraRef.current = true; });

    requestRenderRef.current = requestRender;
    wakeRef.current = wake;

    // Mesh loader: urdf-loader hands us each resolved STL path; we load it with
    // three's STLLoader and wrap the geometry in a lit Mesh (urdf-loader does
    // not ship a mesh loader of its own — STL support is supplied here).
    //
    // BOTH loaders share ONE LoadingManager, and that is load-bearing, not
    // tidiness. URDFLoader.load() calls its onComplete the instant `parse()`
    // returns — i.e. right after the XML is read, while every <mesh> is still an
    // in-flight STL fetch. (Mesh COUNT is not tag count: urdf-loader ships
    // `parseCollision = false` and we never set it, so only <visual> meshes are
    // fetched — 8 for the OMX and 9 for the V1 (whose 18 <mesh> tags are
    // 9 visual + 9 collision over 9 files); 5.4 MB and 3.6 MB respectively.)
    // So the robot handed to onComplete below has NO mesh geometry, and three
    // things that used to run there ran against a robot that was not there yet.
    // All three were MEASURED against a real Chromium + real WebGL, and the
    // first two are not what you would guess:
    //   1. `needsRender = true` was consumed by the very next animation frame.
    //      The meshes then landed with NOTHING marking the frame dirty again,
    //      and this renderer paints ON DEMAND (OrbitControls.update() returns
    //      false at rest), so the draw count froze ~1.3 s in and stayed frozen
    //      until the student dragged the canvas or pressed a toolbar button
    //      whose effect calls requestRenderRef. On the SIM twin that is
    //      terminal: /sim/joint_states does not exist until the first simulation
    //      run, so there is no other render pump at all.
    //   2. frameRobot() did NOT simply early-return. It does on the V1 (all
    //      geometry is meshes, so the Box3 really is empty) — but omx_f.urdf
    //      declares a 1 cm red <box> on end_effector_link, a PRIMITIVE that
    //      exists from parse time. So on the OMX the Box3 was non-empty and
    //      frameRobot framed THAT: maxDim 0.0100 instead of the true 0.3779, a
    //      37.8x over-zoom. The measured pre-fix OMX pane is not a black pane,
    //      it is a giant red cube. Hence the frameRobot call was REMOVED from
    //      onComplete rather than left as harmless: framing before the geometry
    //      exists is not a no-op, it is the bug.
    //   3. the showShadows traverse found no meshes, so the robot never cast a
    //      shadow even with the sim stage's literal showShadows.
    // All three belong to the moment the URDF is parsed AND every mesh THIS twin
    // asked for has called back — counted here, by the twin itself
    // (`pendingMeshes`), never read off the shared LoadingManager. The manager is
    // NOT that signal (R0-9): three's FileLoader coalesces a request for a URL
    // that is already in flight into the first request WITHOUT calling the
    // manager's itemStart. So when another twin (the Startseite hero) is still
    // fetching the same STLs, this twin's manager never counts them, its onLoad
    // fires as soon as the URDF text ends, and the framing measured a mesh-less
    // arm — the OMX's 1 cm end-effector box, the 37.8x close-up again.
    const loadingManager = new THREE.LoadingManager();
    const stlLoader = new STLLoader(loadingManager);
    const material = new THREE.MeshStandardMaterial({
      color: palette.link,
      metalness: palette.linkMetalness,
      roughness: 0.6,
    });

    // The twin's own load accounting: the URDF parsed (onComplete ran), every
    // mesh requested through loadMeshCb called back (success or error), and the
    // one-time finish ran.
    let urdfParsed = false;
    let pendingMeshes = 0;
    let loadFinished = false;
    // Everything THIS twin asked for has landed. Only NOW does the robot have
    // geometry. Runs once.
    const finishLoad = () => {
      if (disposed || loadFinished || !urdfParsed || pendingMeshes > 0) return;
      loadFinished = true;
      const robot = robotRef.current;
      if (robot) {
        // The ONLY framing pass. Skipped once the student has grabbed the
        // camera — their view wins over ours, and on the OMX the pre-load view
        // they would be stuck with is now the sane default rather than the 1 cm
        // over-zoom, because onComplete no longer frames anything.
        if (!userTookCameraRef.current) {
          const framed = frameRobot(camera, controls, robot);
          if (framed) viewFrameRef.current = framed;
        }
        if (showShadowsRef.current && typeof robot.traverse === 'function') {
          robot.traverse((obj) => {
            if (obj && obj.isMesh) obj.castShadow = true;
          });
        }
        // The ghost layer may clone this robot from now on.
        robotReadyRef.current = robot;
        setRobotReadyTick((t) => t + 1);
      }
      requestRender();
    };

    const loader = new URDFLoader(loadingManager);
    loader.loadMeshCb = (path, _manager, done) => {
      pendingMeshes += 1;
      let settled = false;
      // Exactly once per mesh, after urdf-loader has the mesh (or the error).
      const settle = () => {
        if (settled) return;
        settled = true;
        pendingMeshes -= 1;
        finishLoad();
      };
      stlLoader.load(
        path,
        (geometry) => {
          const mesh = new THREE.Mesh(geometry, material);
          // Per-mesh, because the onComplete traverse below cannot see a mesh
          // that does not exist yet. Read through the ref for the same reason
          // the mount effect does (a [] -deps effect must not list the prop).
          if (showShadowsRef.current) mesh.castShadow = true;
          done(mesh);
          // urdf-loader gives the mesh the URDF's own <material> inside done()
          // (the OMX/edu links: a flat grey), so the link material above only
          // ever showed on a visual without one. The student build (D26) puts
          // its cream back after that; the web build keeps what it always drew.
          if (palette.sucher) mesh.material = material;
          // THE fix for (1): mark the frame dirty as each link lands, so the arm
          // also paints PROGRESSIVELY instead of all at once.
          requestRender();
          settle();
        },
        undefined,
        (err) => {
          done(null, err);
          settle();
        },
      );
    };

    // Belt only: a repaint when the manager's batch ends. It can no longer
    // frame early — finishLoad waits for this twin's own meshes.
    loadingManager.onLoad = () => {
      requestRender();
      finishLoad();
    };

    loader.load(
      asset.url,
      (robot) => {
        if (disposed) {
          // Effect already cleaned up while the URDF was in flight — dispose
          // the freshly built robot so its geometries don't leak.
          disposeObject(robot);
          return;
        }
        // Per-asset link names for every module-level helper (reparent,
        // triads, path trail, emitEndEffector) — the OMX constants stay the
        // fallback so a stashless robot behaves exactly as before. (A THREE
        // Object3D always has userData; the jsdom test mock may not.)
        if (!robot.userData) robot.userData = {};
        robot.userData.eeLinkName = asset.eeLink;
        robot.userData.baseLinkName = asset.baseLink;
        // URDF +Z is "up"; rotate so the arm stands upright in the viewer. A
        // per-asset `yaw` (about the URDF +Z axis) renders a model whose URDF
        // frame differs from the software WORLD frame in the world frame — the
        // V1 is URDF·rotZ(π), so its yaw is π; OMX has no yaw key (rotation.z stays
        // 0 → byte-identical). Order 'XYZ' composes these as Rx(-π/2)·Rz(yaw),
        // i.e. the yaw is applied in the URDF frame BEFORE the up-axis fix, so
        // getWorldPosition (and every mesh parented under the robot) now reports
        // world-frame geometry by construction — see emitEndEffector.
        robot.rotation.x = -Math.PI / 2;
        robot.rotation.z = asset.yaw || 0;
        // On the tower kit the arm stands on its base plate (viewer +Y is up).
        if (fixtureRef.current && robot.position) robot.position.y = fixtureRef.current.liftM;
        scene.add(robot);
        robotRef.current = robot;
        // NO framing and NO shadow traverse here: at this instant the robot has
        // no mesh geometry, so framing measures whatever PRIMITIVE the URDF
        // happens to declare (the OMX's 1 cm end-effector box → a 37.8x
        // over-zoom, measured) and the traverse visits nothing. finishLoad owns
        // both, once every mesh this twin requested has landed — one microtask
        // later, so meshes the loader requests in the same synchronous parse
        // are counted whichever order it reports them (the real loader
        // requests them BEFORE onComplete).
        urdfParsed = true;
        Promise.resolve().then(finishLoad);
        // Phase-5: if the „Achsen" toggle was already on before the URDF
        // finished loading, attach the base/TCP triads now (the frames effect
        // bailed earlier because robotRef was still null).
        if (showFramesRef.current) {
          buildFrameTriads(robot, axesBaseRef, axesTcpRef);
        }
        requestRender();
      },
      undefined,
      () => {
        if (!disposed) setLoadError(true);
      },
    );

    const onResize = () => {
      if (disposed || !mount) return;
      const w = mount.clientWidth || width;
      const h = mount.clientHeight || height;
      renderer.setSize(w, h);
      camera.aspect = w / h;
      camera.updateProjectionMatrix();
      requestRender();
    };
    window.addEventListener('resize', onResize);
    // Also re-fit on CONTAINER resize (the dock/panel divider drag, or the whole
    // dock being widened) — a window-resize listener alone leaves the canvas at
    // its old size when only the panel changes width/height.
    let resizeObserver = null;
    if (typeof ResizeObserver !== 'undefined') {
      resizeObserver = new ResizeObserver(() => onResize());
      resizeObserver.observe(mount);
    }

    // How long the first pictures of the whole arm took, each waited for: a
    // picture is only ordered by render(), and reading a pixel waits for it.
    const pictures = [];
    const draw = () => {
      const measured = loadFinished && !softwareGlRef.current && pictures.length < SLOW_PICTURES;
      const began = performance.now();
      renderer.render(scene, camera);
      needsRender = false;
      if (!measured) return;
      try {
        const gl = renderer.getContext();
        gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(4));
      } catch {
        // No pixel to read: the picture counts as a quick one.
      }
      pictures.push(performance.now() - began);
      if (pictures.length < SLOW_PICTURES) return;
      if ([...pictures].sort((a, b) => a - b)[SLOW_PICTURES >> 1] < SLOW_PICTURE_MS) return;
      softwareGlRef.current = true;
      dropChrono(scene);
      setSharpness();
      onResize();
    };

    // Whether the next frame can differ although nobody asks for one.
    const stillMoves = (nowMs) => {
      // A recorded pose is asked for: it has no other way to say that it moved.
      if (poseSourceRef.current) return true;
      const interp = interpRef.current;
      const step = stepStateRef.current;
      if (!interp || (step.interp === interp && step.settled && step.version === interp.version)) return false;
      return interp.quietMs(nowMs) < REST_AFTER_MS;
    };

    let lookedAt = -Infinity;
    animate = () => {
      animationId = null;
      const nowMs = performance.now();
      if (softwareGlRef.current && nowMs - lookedAt < SOFTWARE_FRAME_MS) {
        wake();
        return;
      }
      lookedAt = nowMs;
      // OrbitControls damping keeps the scene "alive" for a few frames after a
      // drag — controlsUpdated is true while damping settles, so we keep
      // rendering until it stops, then idle.
      const controlsUpdated = controls.update();
      // Move the arm to THIS frame's interpolated pose. While the stream carries
      // motion this dirties every frame (60 fps motion from ~30 Hz data); at rest
      // it returns false and the loop sleeps.
      if (stepPose(nowMs)) needsRender = true;
      if (poseSourceRef.current && stepSource()) needsRender = true;
      const fades = !!chronoRef.current && stepChrono(nowMs);
      const moved = needsRender || controlsUpdated || fades;
      if (moved) draw();
      if (moved || stillMoves(nowMs)) wake();
    };
    wake();

    return () => {
      disposed = true;
      requestRenderRef.current = () => {};
      wakeRef.current = () => {};
      robotRef.current = null;
      cameraRef.current = null;
      controlsRef.current = null;
      window.removeEventListener('resize', onResize);
      if (resizeObserver) resizeObserver.disconnect();
      if (animationId !== null) window.cancelAnimationFrame(animationId);
      controls.dispose();
      // Markers carry a CanvasTexture label, which the generic traverse below
      // does not reach (disposeObject frees geometry + material only), so they
      // are detached and disposed whole first.
      if (markersGroupRef.current) scene.remove(markersGroupRef.current);
      markerMap.forEach(({ object }) => disposeMarker(object));
      markerMap.clear();
      markersGroupRef.current = null;
      // The ghost SHARES the live robot's geometries: detach it BEFORE the
      // traverse below (which would reach it and free them a second time) and
      // free only its own material.
      if (ghostRef.current) scene.remove(ghostRef.current);
      if (ghostMaterialRef.current) ghostMaterialRef.current.dispose();
      ghostRef.current = null;
      ghostMaterialRef.current = null;
      dropSourceGhost(scene);
      dropChrono(scene);
      sourceAppliedRef.current = { robot: null, version: undefined };
      robotReadyRef.current = null;
      // Dispose every geometry/material reachable from the scene (three leaks
      // GPU memory otherwise), then the shared link material + renderer. This
      // also reaches the sim-object meshes (under objectsGroup → scene) and a
      // held mesh (under the robot → scene), so no separate dispose is needed.
      scene.traverse((obj) => disposeObject(obj));
      material.dispose();
      renderer.dispose();
      if (renderer.domElement && renderer.domElement.parentNode === mount) {
        mount.removeChild(renderer.domElement);
      }
      // Drop the sim-layer bookkeeping (the meshes themselves were disposed by
      // the traverse above).
      sceneRef.current = null;
      objectsGroupRef.current = null;
      objectMeshMap.clear();
      tableMeshRef.current = null;
      prevHeldIdRef.current = null;
      zonesGroupRef.current = null;
      // The reach ring (under scene) was disposed by the traverse above; drop the ref.
      reachRingRef.current = null;
      // Phase-5: the path line (under pathGroup → scene) and the frame triads
      // (under robot links → scene) were already disposed by the traverse above;
      // just drop the bookkeeping refs + the accumulator state.
      pathGroupRef.current = null;
      pathLineRef.current = null;
      pathPositionsRef.current = null;
      pathStateRef.current = { count: 0, last: null };
      pathTmpRef.current = null;
      axesBaseRef.current = null;
      axesTcpRef.current = null;
    };
    // asset: a profile change (the capability manifest naming a different
    // urdf_asset_id) rebuilds the whole viewer with the right URDF — rare
    // (caps normally settle before the twin first opens) and the cleanup
    // above already disposes everything. stepPose, stepSource, stepChrono,
    // dropSourceGhost and dropChrono are stable (refs only).
  }, [asset, stepPose, stepSource, dropSourceGhost, stepChrono, dropChrono]);

  // ---- viewPreset (Aufnahme 2.0) --------------------------------------------
  // Declared AFTER the mount effect so the camera exists on the first run. A
  // NEW preset is the student's explicit choice and always applies. The same
  // preset re-runs when the arm has just been framed (robotReadyTick): the
  // framing pass put the camera on the default view, so the chosen preset is
  // put back — unless the student orbited, in which case finishLoad did not frame
  // and their view wins, exactly as it does without a preset.
  useEffect(() => {
    if (!viewPreset) {
      appliedPresetRef.current = null;
      return;
    }
    const dir = VIEW_PRESET_DIRECTIONS[viewPreset];
    const camera = cameraRef.current;
    const controls = controlsRef.current;
    if (!dir || !camera || !controls) return;
    const isNewChoice = appliedPresetRef.current !== viewPreset;
    if (!isNewChoice && userTookCameraRef.current) return;
    appliedPresetRef.current = viewPreset;
    userTookCameraRef.current = false;
    applyViewPreset(camera, controls, viewFrameRef.current, dir);
    // needsRender is local to the mount effect; the stored requestRender is
    // the only way to wake this paint-on-demand loop from here.
    requestRenderRef.current();
  }, [viewPreset, robotReadyTick]);

  // ---- Phase-3: sim objects + table layer (built/diffed on demand) ----------
  // Lazily creates a THREE.Group the first time there is something to show, then
  // builds/updates/removes primitive meshes to match `objects` and toggles the
  // table plane. Held meshes are skipped here (the held effect owns their
  // transform). For the default `<UrdfTwin/>` call (objects=[], showTable=false)
  // this returns before constructing any primitive — RecordPage pays nothing.
  useEffect(() => {
    const scene = sceneRef.current;
    if (!scene) return;
    const map = objectMeshMapRef.current;
    // Nothing to build and nothing built yet → no-op (keeps Group/geometry
    // constructors out of the default path + the jsdom three mock).
    if (objects.length === 0 && !showTable && !objectsGroupRef.current) return;

    let group = objectsGroupRef.current;
    if (!group) {
      group = new THREE.Group();
      scene.add(group);
      objectsGroupRef.current = group;
    }

    // Table plane at the base z=0 plane (viewer y=0 after the robot's
    // -π/2 X-rotation, which the object layer mirrors).
    if (showTable && !tableMeshRef.current) {
      const tableGeo = new THREE.PlaneGeometry(SIM_TABLE_SIZE_M, SIM_TABLE_SIZE_M);
      const tableMat = new THREE.MeshStandardMaterial({
        color: paletteRef.current.simTable,
        metalness: 0.05,
        roughness: 0.95,
        side: THREE.DoubleSide,
      });
      const table = new THREE.Mesh(tableGeo, tableMat);
      table.rotation.x = -Math.PI / 2;
      table.position.set(0, 0, 0);
      // Sim-stage shadows: the opaque sim table is the shadow receiver (cleaner
      // than a separate ShadowMaterial plane — it is already the visible ground).
      if (showShadowsRef.current) table.receiveShadow = true;
      group.add(table);
      tableMeshRef.current = table;
    } else if (!showTable && tableMeshRef.current) {
      const table = tableMeshRef.current;
      if (table.parent) table.parent.remove(table);
      disposeObject(table);
      tableMeshRef.current = null;
    }

    // Diff the object meshes by tag_id. Each object is sized/coloured from the
    // catalog by TYPE; the resolved dims + type are stashed on mesh.userData so
    // the snap/recolor helpers read per-mesh dims and the diff can detect a stale
    // mesh (catalogDims arrives async after a hydrated scene builds meshes, and a
    // tag_id can be reused across workflows with a different type — both must
    // dispose+rebuild). A currently-held mesh is left untouched (never yank a
    // carried mesh); it reconciles on the NEXT objects/catalogDims change, not on
    // release itself — so a mesh built before the catalog fetch resolved and then
    // grasped mid-fetch keeps its fallback look until the next scene edit
    // (cosmetic, near-unreachable: the local service resolves in ~100 ms while a
    // grasp takes seconds to reach).
    const seen = new Set();
    objects.forEach((o) => {
      const id = simObjectKey(o);
      if (id === null) return;
      seen.add(id);
      const dims = resolveDims(catalogDims, o.type);
      let mesh = map.get(id);
      if (mesh && id !== heldObjectId && !simDimsMatch(mesh.userData, o.type, dims)) {
        if (mesh.parent) mesh.parent.remove(mesh);
        disposeObject(mesh);
        map.delete(id);
        mesh = null;
      }
      if (!mesh) {
        mesh = buildSimObjectMesh(dims, o.type, id, showShadowsRef.current);
        group.add(mesh);
        map.set(id, mesh);
      }
      // A held mesh follows the gripper (held effect owns it) — don't yank it
      // back to the table while the objects list is edited mid-carry.
      // Prefer the SERVER's live position: after a pick-and-place the placement
      // coordinates in `o` are stale, and rendering them is what made the twin
      // and the 2D editor disagree.
      if (id !== heldObjectId) positionSimObject(mesh, simPosOf(simPositions, id, o));
    });
    // Remove meshes whose object is gone.
    Array.from(map.keys()).forEach((id) => {
      if (seen.has(id)) return;
      const mesh = map.get(id);
      if (mesh) {
        if (mesh.parent) mesh.parent.remove(mesh);
        disposeObject(mesh);
      }
      map.delete(id);
    });

    requestRenderRef.current();
    // catalogDims IS a dep (its async arrival must re-size existing meshes).
    // heldObjectId is read (to skip a carried mesh) but intentionally NOT a dep:
    // the held effect re-parents on its own; re-running this on every grab would
    // be wasteful. One-shot/diff effect idiom.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [objects, showTable, catalogDims, simPositions, simEpoch]);

  // ---- Phase-3: grasp re-parenting (mesh follows the gripper) ---------------
  // On grab, re-parent the matching mesh under the end-effector link (attach()
  // preserves world transform). On release, re-attach to the scene and snap it
  // straight down onto the table. No-op for the default null heldObjectId.
  useEffect(() => {
    const robot = robotRef.current;
    const scene = sceneRef.current;
    const map = objectMeshMapRef.current;
    const prev = prevHeldIdRef.current;

    if (prev !== null && prev !== heldObjectId) {
      const prevMesh = map.get(prev);
      if (prevMesh && scene && typeof scene.attach === 'function') {
        scene.attach(prevMesh);
        // Snap/recolor from the LIVE catalogDims when the map describes this
        // type: the mesh's build-time userData.simDims is frozen, and a catalog
        // fetch resolving MID-CARRY (a held mesh is deliberately skipped by the
        // objects-diff rebuild) would otherwise snap and recolor with stale
        // fallback values. userData is NOT overwritten — the geometry was built
        // with the old dims, and the objects-diff effect must still see the
        // mismatch to dispose+rebuild the mesh on its next run.
        const type = prevMesh.userData ? prevMesh.userData.simType : null;
        const liveMap = catalogDimsRef.current;
        const live = liveMap && type && liveMap[type]
          ? resolveDims(liveMap, type) : null;
        snapMeshToTable(prevMesh, live);
        // S-2: snapMeshToTable only fixes the HEIGHT. Without this the mesh kept
        // whatever x/z the carry left it at — a position the server never knew
        // about — so the twin and the 2D editor told two different stories from
        // the first place onwards. Land it on the server's released coordinates.
        positionSimObjectXZ(prevMesh, simPositionsRef.current, prev);
        // Restore the mesh's OWN per-type rest colour (not a global amber — a
        // catalog-coloured object would otherwise turn amber after being carried).
        setMeshColor(prevMesh, live ? live.color : restColorOf(prevMesh));
        requestRenderRef.current();
      }
    }
    if (heldObjectId !== null) {
      const mesh = map.get(heldObjectId);
      const link = robot && robot.links
        ? (robot.links[robot.userData?.eeLinkName || EE_LINK_NAME]
           || robot.links[EE_LINK_NAME]) : null;
      if (mesh && link && typeof link.attach === 'function') {
        // S-2b: attach() PRESERVES the world transform and the grab path writes no
        // position, so a RE-grasp inherited whatever offset the mesh happened to
        // carry — the cube visibly flew ~10 cm off the jaws. Re-seat it on the
        // server's current position first; the attach then locks in a sane offset.
        positionSimObjectXZ(mesh, simPositionsRef.current, heldObjectId);
        link.attach(mesh);
        setMeshColor(mesh, SIM_OBJECT_HELD_COLOR_HEX);
        requestRenderRef.current();
      }
    }
    prevHeldIdRef.current = heldObjectId;
  }, [heldObjectId]);

  // ---- Phase-4: no-go zone layer (rebuilt on change) ------------------------
  // Mirrors the objects-diff effect, but zones have no stable id (keyed by index
  // in the editor), so a full rebuild on every change is simpler than a diff and
  // cheap (zones ≤ 16). For the default zones=[] call this returns BEFORE
  // constructing any THREE primitive — RecordPage's `<UrdfTwin/>` pays nothing and
  // the jsdom three mock (which lacks Group/BoxGeometry/EdgesGeometry/LineSegments)
  // is never exercised.
  useEffect(() => {
    const scene = sceneRef.current;
    if (!scene) return;
    const list = Array.isArray(zones) ? zones : [];
    if (list.length === 0 && !zonesGroupRef.current) return;

    let group = zonesGroupRef.current;
    if (!group) {
      group = new THREE.Group();
      scene.add(group);
      zonesGroupRef.current = group;
    }

    // Dispose + remove every existing zone child, then build fresh. Each child is
    // a flat mesh or LineSegments, so a one-level disposeObject per child frees
    // its geometry + material.
    for (let i = group.children.length - 1; i >= 0; i -= 1) {
      const child = group.children[i];
      group.remove(child);
      disposeObject(child);
    }

    list.forEach((z) => {
      const built = buildZoneObjects(z);
      if (built) built.forEach((obj) => group.add(obj));
    });

    requestRenderRef.current();
  }, [zones]);

  // ---- Sammlung markers (Ziele / Positionen / variable points) --------------
  // Diffed by id: a marker is REBUILT only when its kind, label or highlight
  // changed (the label is a baked canvas texture) — or, for a highlighted
  // Position, its height (its drop line to the table is baked from z) — and
  // merely MOVED otherwise;
  // one no longer listed is removed and disposed. `asset` is a dep because a
  // profile change rebuilds the whole scene and the mount teardown has already
  // dropped this layer. Every mutation dirties the on-demand render loop. For
  // the default markers=[] call this returns BEFORE constructing any primitive.
  useEffect(() => {
    const scene = sceneRef.current;
    if (!scene) return;
    const list = Array.isArray(markers) ? markers : [];
    if (list.length === 0 && !markersGroupRef.current) return;

    let group = markersGroupRef.current;
    if (!group) {
      group = new THREE.Group();
      scene.add(group);
      markersGroupRef.current = group;
    }
    const map = markerMapRef.current;
    const seen = new Set();
    list.forEach((m) => {
      if (!m || m.id === undefined || m.id === null || seen.has(m.id)) return;
      if (![m.x, m.y, m.z].every((v) => typeof v === 'number' && Number.isFinite(v))) return;
      seen.add(m.id);
      const key = `${m.kind}|${m.label}|${m.highlighted ? 1 : 0}|${
        m.highlighted && m.kind === 'pose' ? m.z.toFixed(3) : ''}`;
      let entry = map.get(m.id);
      if (entry && entry.key !== key) {
        group.remove(entry.object);
        disposeMarker(entry.object);
        entry = null;
      }
      if (!entry) {
        entry = { object: buildMarkerObject(m), key };
        group.add(entry.object);
        map.set(m.id, entry);
      }
      // Base (ROS) frame → viewer frame, exactly as the zone layer: (x, z, −y).
      entry.object.position.set(m.x, m.z, -m.y);
    });
    map.forEach((entry, id) => {
      if (seen.has(id)) return;
      group.remove(entry.object);
      disposeMarker(entry.object);
      map.delete(id);
    });
    requestRenderRef.current();
  }, [markers, asset]);

  // ---- Ghost arm (a Position's captured joints) ------------------------------
  // A translucent clone of the LOADED robot, built ONCE per robot and re-posed on
  // every change. `robot.clone(true)` runs urdf-loader's URDFRobot.copy, which
  // rebuilds the clone's joints/links/mimic maps, so setJointValue drives the
  // clone alone. The clone SHARES every geometry with the live robot: removing
  // the ghost disposes ONLY its one material, never a geometry. For the default
  // ghostJoints=null call nothing is constructed.
  useEffect(() => {
    const scene = sceneRef.current;
    const ghostPose = validGhostJoints(ghostJoints);
    if (!ghostPose) {
      if (!ghostRef.current && !ghostMaterialRef.current) return;
      if (ghostRef.current && scene) scene.remove(ghostRef.current);
      if (ghostMaterialRef.current) ghostMaterialRef.current.dispose();
      ghostRef.current = null;
      ghostMaterialRef.current = null;
      requestRenderRef.current();
      return;
    }
    const robot = robotRef.current;
    // Not yet loaded (or loaded meshes still in flight): the finishLoad tick re-runs this.
    if (!scene || !robot || robotReadyRef.current !== robot) return;
    let ghost = ghostRef.current;
    if (!ghost) {
      // Only THIS layer's clone lives in ghostRef; the poseSource ghost is
      // another clone in its own ref, which this effect never touches (G-17).
      const built = buildGhostClone(robot, GHOST_COLOR);
      if (!built) return;
      ghost = built.ghost;
      scene.add(ghost);
      ghostRef.current = ghost;
      ghostMaterialRef.current = built.material;
    }
    const jointNames = jointSetRef.current;
    ghostPose.names.forEach((name, i) => {
      if (jointNames.has(name)) ghost.setJointValue(name, ghostPose.positions[i]);
    });
    requestRenderRef.current();
  }, [ghostJoints, robotReadyTick]);

  // ---- Chronophotography trail („Sucher" M6) ---------------------------------
  // `count` clones of the LOADED robot (built at the finish-load tick, never at
  // URDF parse), each with its own material at opacity 0 and drawn before the
  // live arm. The render loop poses and fades them (stepChrono). A changed
  // config or a new robot rebuilds them; the default chronoTrail=false builds
  // nothing, and neither does a software WebGL renderer (D30).
  useEffect(() => {
    const cfg = chronoKey === 'null' ? null : JSON.parse(chronoKey);
    if (chronoRef.current) {
      dropChrono(sceneRef.current);
      requestRenderRef.current();
    }
    const scene = sceneRef.current;
    const robot = robotRef.current;
    if (!cfg || !scene || !robot || robotReadyRef.current !== robot) return undefined;
    if (softwareGlRef.current) return undefined; // D30: no ghosts on a software renderer
    const ghosts = [];
    for (let i = 0; i < cfg.count; i += 1) {
      const built = buildGhostClone(robot, CHRONO_COLOR, 0);
      if (!built) break;
      if (typeof built.ghost.traverse === 'function') {
        built.ghost.traverse((obj) => { if (obj && obj.isMesh) obj.renderOrder = -1; });
      }
      built.ghost.visible = false;
      scene.add(built.ghost);
      ghosts.push(built);
    }
    if (ghosts.length === 0) return undefined;
    chronoRef.current = { robot, trail: createChronoTrail({ ...cfg, count: ghosts.length }), ghosts };
    return () => dropChrono(sceneRef.current);
  }, [chronoKey, robotReadyTick, dropChrono]);

  // ---- Phase-5: end-effector path trail ("Bahn anzeigen") -------------------
  // Lazily builds a cyan THREE.Line over a PREALLOCATED Float32Array the first
  // time the trail is enabled, then just toggles its visibility. Points are
  // appended whenever the drawn pose changes (stepPose, guarded by showPathRef),
  // so the trail is the interpolated curve the student watched. For the
  // default showPath=false call this returns BEFORE constructing any THREE
  // primitive — RecordPage's `<UrdfTwin/>` and the jsdom three mock (no Line/
  // BufferGeometry/LineBasicMaterial) are never exercised.
  useEffect(() => {
    const scene = sceneRef.current;
    if (!scene) return;
    if (!showPath && !pathGroupRef.current) return;

    let group = pathGroupRef.current;
    if (!group) {
      group = new THREE.Group();
      const positions = new Float32Array(PATH_MAX_POINTS * 3);
      const geo = new THREE.BufferGeometry();
      geo.setAttribute('position', new THREE.BufferAttribute(positions, 3));
      geo.setDrawRange(0, 0);
      const mat = new THREE.LineBasicMaterial({ color: PATH_COLOR });
      const line = new THREE.Line(geo, mat);
      // The preallocated (mostly-zero) buffer makes the auto bounding sphere
      // wrong until it fills, so skip culling — the trail must never be hidden
      // when the camera frames a sub-region of the scene.
      line.frustumCulled = false;
      group.add(line);
      scene.add(group);
      pathGroupRef.current = group;
      pathLineRef.current = line;
      pathPositionsRef.current = positions;
      pathStateRef.current.count = 0;
      pathStateRef.current.last = null;
    }
    group.visible = showPath;
    requestRenderRef.current();
  }, [showPath]);

  // ---- Phase-5: clear the path trail ("Bahn löschen") -----------------------
  // A bumped pathClearToken empties the preallocated buffer's draw range and
  // resets the accumulator. Runs once on mount with the default token 0 (the line
  // isn't built yet → refs-only no-op, constructs nothing).
  useEffect(() => {
    const line = pathLineRef.current;
    pathStateRef.current.count = 0;
    pathStateRef.current.last = null;
    if (line && line.geometry) {
      line.geometry.setDrawRange(0, 0);
      if (line.geometry.attributes && line.geometry.attributes.position) {
        line.geometry.attributes.position.needsUpdate = true;
      }
    }
    requestRenderRef.current();
  }, [pathClearToken]);

  // ---- Phase-5: base/TCP coordinate-frame triads ("Achsen") -----------------
  // Attaches/removes an AxesHelper on link0 (base) + end_effector_link (TCP).
  // When the robot hasn't loaded yet this returns; the URDF load-success path
  // re-attaches if the toggle is already on (showFramesRef). For the default
  // showFrames=false call no AxesHelper is constructed — RecordPage + the jsdom
  // three mock (no AxesHelper) are untouched.
  useEffect(() => {
    const robot = robotRef.current;
    if (!robot || !robot.links) return;
    if (showFrames) buildFrameTriads(robot, axesBaseRef, axesTcpRef);
    else disposeFrameTriads(axesBaseRef, axesTcpRef);
    requestRenderRef.current();
  }, [showFrames]);

  // ---- Sim-stage: reach-annulus ring ("showReach") --------------------------
  // Lazily builds a translucent green ring on the table (the profile's graspable
  // annulus or sector, shared with the 2D editor) the first time it is enabled, then just
  // toggles its visibility. For the default showReach=false call this returns
  // BEFORE constructing any THREE primitive — RecordPage's `<UrdfTwin/>` and the
  // jsdom three mock (no RingGeometry/MeshBasicMaterial) are never exercised.
  useEffect(() => {
    const scene = sceneRef.current;
    if (!scene) return;
    if (!showReach && !reachRingRef.current) return;

    let ring = reachRingRef.current;
    // An arm that reaches only part of the circle (the V1's ±90°, N6/N11 of
    // the 2026-10-18 semantics round) draws only that sector. RingGeometry's
    // angles run in its own XY plane from +x towards +y; laid flat by the
    // -π/2 X-rotation below, local (x, y) IS the base frame's (x, y), so the
    // bearing atan2(y, x) of the manifest is the geometry's theta unchanged.
    // On the tower kit the printed work zone with its cut is drawn instead
    // (its outline already in the base frame, the 2D table's shape).
    const zone = fixture && Array.isArray(fixture.zone) && fixture.zone.length > 2 ? fixture.zone : null;
    const sector = annulus.sector || null;
    const annulusKey = zone
      ? `zone:${fixture.id}:${fixture.baseAxisX}:${zone.length}`
      : `${annulus.inner}:${annulus.outer}` + (sector ? `:${sector.minDeg}:${sector.maxDeg}` : '');
    // Profile change (annulus radii or sector) → rebuild the ring geometry.
    if (ring && ring.userData && ring.userData.annulusKey !== annulusKey) {
      sceneRef.current.remove(ring);
      if (ring.geometry) ring.geometry.dispose();
      if (ring.material) ring.material.dispose();
      reachRingRef.current = null;
      ring = null;
    }
    if (!ring) {
      let geo;
      if (zone) {
        const shape = new THREE.Shape();
        shape.moveTo(zone[0][0], zone[0][1]);
        zone.slice(1).forEach(([x, y]) => shape.lineTo(x, y));
        shape.closePath();
        geo = new THREE.ShapeGeometry(shape);
      } else if (sector) {
        geo = new THREE.RingGeometry(
          annulus.inner, annulus.outer, 64, 1,
          (sector.minDeg * Math.PI) / 180, ((sector.maxDeg - sector.minDeg) * Math.PI) / 180,
        );
      } else {
        geo = new THREE.RingGeometry(annulus.inner, annulus.outer, 64);
      }
      const mat = new THREE.MeshBasicMaterial({
        color: REACH_RING_COLOR,
        transparent: true,
        opacity: 0.15,
        side: THREE.DoubleSide,
        depthWrite: false,
      });
      ring = new THREE.Mesh(geo, mat);
      ring.userData.annulusKey = annulusKey;
      ring.rotation.x = -Math.PI / 2; // flat on the table (viewer y=0 plane)
      ring.position.set(0, REACH_RING_Y, 0);
      scene.add(ring);
      reachRingRef.current = ring;
    }
    ring.visible = showReach;
    requestRenderRef.current();
  }, [showReach, annulus, fixture]);

  // ---- The tower kit ("fixture") ---------------------------------------------
  // The lift: the arm (and every ghost of it) stands `liftM` higher on the
  // plate. Without the prop the robot is never touched — a robot that was
  // raised goes back to the table.
  useEffect(() => {
    const y = fixture ? fixture.liftM : 0;
    const robot = robotRef.current;
    if (!robot || !robot.position || robot.position.y === y) return;
    robot.position.y = y;
    const chrono = chronoRef.current;
    [ghostRef.current, sourceGhostRef.current, ...(chrono ? chrono.ghosts.map((g) => g.ghost) : [])]
      .forEach((g) => { if (g && g.position) g.position.y = y; });
    requestRenderRef.current();
  }, [fixture]);

  // The plate and the tower's oriented boxes, in a group laid into the arm's
  // base frame by the same -π/2 X-rotation as the robot (so a box's centre and
  // its rows are written as the contract states them). Built per fixture and
  // per scene (`asset` rebuilds the scene); without the prop this returns
  // BEFORE constructing any primitive.
  useEffect(() => {
    const scene = sceneRef.current;
    if (!scene || !fixture) return undefined;
    const group = new THREE.Group();
    group.userData.fixtureKit = true;
    group.rotation.x = -Math.PI / 2;
    const plateMaterial = new THREE.MeshStandardMaterial({ color: FIXTURE_PLATE_COLOR, metalness: 0.05, roughness: 0.85 });
    const towerMaterial = new THREE.MeshStandardMaterial({ color: FIXTURE_TOWER_COLOR, metalness: 0.05, roughness: 0.8 });
    const [[px0, py0], [px1, py1]] = fixture.plate;
    const plate = new THREE.Mesh(new THREE.BoxGeometry(px1 - px0, py1 - py0, fixture.liftM), plateMaterial);
    plate.position.set((px0 + px1) / 2, (py0 + py1) / 2, fixture.liftM / 2);
    plate.userData.fixturePart = 'plate';
    group.add(plate);
    fixture.boxes.forEach(({ name, centre, rows, half }) => {
      const mesh = new THREE.Mesh(new THREE.BoxGeometry(2 * half[0], 2 * half[1], 2 * half[2]), towerMaterial);
      mesh.position.set(centre[0], centre[1], centre[2]);
      mesh.quaternion.setFromRotationMatrix(new THREE.Matrix4().set(
        rows[0][0], rows[0][1], rows[0][2], 0,
        rows[1][0], rows[1][1], rows[1][2], 0,
        rows[2][0], rows[2][1], rows[2][2], 0,
        0, 0, 0, 1,
      ));
      mesh.userData.fixturePart = name;
      group.add(mesh);
    });
    scene.add(group);
    requestRenderRef.current();
    return () => {
      scene.remove(group);
      group.traverse((obj) => { if (obj && obj.geometry) obj.geometry.dispose(); });
      plateMaterial.dispose();
      towerMaterial.dispose();
      requestRenderRef.current();
    };
  }, [fixture, asset]);

  // ---- rosbridge joint-state subscription (ImageGridCell idiom) ----
  // `jointTopic` defaults to the bare global /joint_states (RecordPage); SimScene
  // passes the sim-only /sim/joint_states so the virtual arm never collides with
  // the real joint_state_broadcaster.
  useEffect(() => {
    // A recorded pose drives this twin (Daten 2.0): no live subscription.
    if (!rosbridgeUrl || poseDriven) return undefined;

    let cancelled = false;
    // A fresh timeline per subscription: a different topic (or a reconnect to a
    // different bridge) must not be blended with the previous one's samples.
    const interp = createJointStateInterpolator();
    interpRef.current = interp;
    // The staleness watchdog. Deliberately a plain interval rather than a
    // per-message timeout: at ~30 Hz that would re-arm a timer thirty times a
    // second for the life of the session.
    const staleTimer = window.setInterval(() => {
      if (cancelled) return;
      const last = lastJointAtRef.current;
      if (last && Date.now() - last > JOINT_STALE_MS) {
        lastJointAtRef.current = 0;
        setHasJointData(false);
      }
    }, JOINT_STALE_CHECK_MS);

    // hooks/useRosTopic subscribes it again on every new robot link.
    const { stop } = subscribeRosTopic(rosbridgeUrl, jointTopic, 'sensor_msgs/msg/JointState',
      { throttle_rate: jointThrottleMs, queue_length: JOINT_QUEUE_LENGTH },
      (msg) => {
        if (cancelled) return;
        const now = performance.now();
        interp.push(msg, now);
        lastJointAtRef.current = Date.now();
        setHasJointData(true);
        // The render loop picks the pose up on its next frame anyway; stepping
        // here as well lands the FIRST sample of a stream on the model at once
        // (nothing to blend from), which is also what a hidden tab — whose
        // animation frames are paused — keeps doing.
        if (stepPose(now)) requestRenderRef.current();
        else if (interp.quietMs(now) < REST_AFTER_MS) wakeRef.current();
      });

    return () => {
      cancelled = true;
      if (interpRef.current === interp) interpRef.current = null;
      window.clearInterval(staleTimer);
      stop();
    };
  }, [rosbridgeUrl, jointTopic, jointThrottleMs, stepPose, poseDriven]);

  // Student build („Sucher"): the same chrome, same texts and conditions, as
  // glass Readout-sm chips on the Screen colour (sucher.css `.su-twin`). The
  // web build keeps its markup exactly (sucherChrome is false there).
  const liveTone = typeof jointTopic === 'string' && jointTopic.startsWith('/sim/') ? 'info' : 'ok';
  return (
    <div
      className={sucherChrome
        ? 'su-twin relative w-full h-full rounded-[var(--radius-lg)] overflow-hidden'
        : 'relative w-full h-full rounded-[var(--radius-lg)] overflow-hidden bg-[#1a1d23]'}
    >
      <div ref={mountRef} className="absolute inset-0" />

      {/* Header chip */}
      {showChrome && sucherChrome && (
        <Readout size="sm" led={hasJointData ? liveTone : 'off'} className="su-read--glass su-twin__chip">
          Follower-Modell
        </Readout>
      )}
      {showChrome && !sucherChrome && (
      <div className="absolute top-2 left-2 z-10 h-7 px-2.5 rounded-full bg-white/[0.08] border border-white/15 backdrop-blur-md flex items-center gap-1.5 text-[11px] text-white/80 font-mono">
        <span
          className="w-1.5 h-1.5 rounded-full"
          style={{ background: hasJointData ? 'var(--accent)' : '#9aa0a6' }}
        />
        Follower-Modell
      </div>
      )}

      {/* German "waiting for joint data" hint until the first message. */}
      {showChrome && !hasJointData && !loadError && (sucherChrome ? (
        <div className="su-twin__hint">
          <Readout size="sm" className="su-read--glass">Wartet auf Gelenkdaten …</Readout>
        </div>
      ) : (
        <div className="absolute bottom-2 left-2 right-2 z-10 flex justify-center">
          <div className="px-3 py-1.5 rounded-full bg-black/55 border border-white/15 backdrop-blur-md text-[12px] text-white/85">
            Wartet auf Gelenkdaten …
          </div>
        </div>
      ))}

      {/* Asset load failure (bundled asset missing/corrupt — should not happen). */}
      {loadError && (
        <div className="absolute inset-0 z-10 flex items-center justify-center p-4">
          <div className="px-3 py-2 rounded-xl bg-black/65 border border-white/15 text-[12px] text-white/85 text-center">
            3D-Modell konnte nicht geladen werden.
          </div>
        </div>
      )}
    </div>
  );
}

// Has any applicable joint of `pose` moved more than `eps` from what the model
// was last given? A joint the model has never been given counts as moved.
function poseMovedBeyond(pose, applied, jointSet, eps) {
  let moved = false;
  pose.forEach((value, name) => {
    if (moved || !jointSet.has(name)) return;
    const prev = applied.get(name);
    if (prev === undefined || Math.abs(value - prev) > eps) moved = true;
  });
  return moved;
}

// Stable id for a sim object: its (globally unique) tag_id. Returns null for a
// malformed entry so the diff skips it.
function simObjectKey(o) {
  return o && o.tag_id !== undefined && o.tag_id !== null ? o.tag_id : null;
}

// Resolve a sim object's render dims from the catalog map by TYPE, with fallbacks
// to the fixed amber cube for any type the catalog does not describe (a missing/
// late catalog fetch, or an unknown type). Returns a plain {height, width, color}
// stashed on the mesh's userData so positionSimObject / snapMeshToTable / the
// release-recolor read the per-object dims without re-consulting the map.
function resolveDims(catalogDims, type) {
  const d = catalogDims && type ? catalogDims[type] : null;
  const height = d && typeof d.height_m === 'number' && d.height_m > 0
    ? d.height_m : SIM_OBJECT_FALLBACK_SIZE_M;
  const width = d && typeof d.width_m === 'number' && d.width_m > 0
    ? d.width_m : SIM_OBJECT_FALLBACK_SIZE_M;
  const color = d && typeof d.color === 'string' && d.color
    ? d.color : SIM_OBJECT_COLOR_HEX;
  return { height, width, color };
}

// True when an existing mesh's stashed type + dims still match the freshly
// resolved catalog dims — a mismatch (type reused across workflows, or catalogDims
// arriving/changing) forces a dispose+rebuild so size/colour never go stale.
function simDimsMatch(userData, type, dims) {
  if (!userData || userData.simType !== type) return false;
  const prev = userData.simDims;
  if (!prev) return false;
  return prev.height === dims.height
    && prev.width === dims.width
    && prev.color === dims.color;
}

// Build one sim-object box (width × height × width) in the catalog colour, with
// its type + resolved dims stashed on userData. Casts a shadow when the sim-stage
// shadow layer is on.
function buildSimObjectMesh(dims, type, id, castShadow) {
  const geo = new THREE.BoxGeometry(dims.width, dims.height, dims.width);
  const mat = new THREE.MeshStandardMaterial({
    color: dims.color,
    metalness: 0.2,
    roughness: 0.6,
  });
  const mesh = new THREE.Mesh(geo, mat);
  mesh.userData.simId = id;
  mesh.userData.simType = type;
  mesh.userData.simDims = dims;
  if (castShadow) mesh.castShadow = true;
  return mesh;
}

// The per-type rest colour a released mesh restores (its own catalog colour, or
// the amber fallback for an object built without catalog dims).
function restColorOf(mesh) {
  const dims = mesh && mesh.userData && mesh.userData.simDims;
  return dims && typeof dims.color === 'string' && dims.color
    ? dims.color : SIM_OBJECT_COLOR_HEX;
}

// Place a resting sim-object mesh from its base-frame (x, y, yaw). The robot is
// added with rotation.x = -π/2 (URDF +Z up → viewer +Y up); the object layer
// mirrors that mapping: base (x, y, z) → viewer (x, z, -y). A box of edge
// height_m (its own resolved dims) rests with its bottom on the table (base z=0)
// at half-height. A base-z yaw maps to a viewer-y rotation (base +Z → viewer +Y).
// Merge the SERVER's live position for one object over the editor's placement.
// `simPositions` is null while /sim/objects is silent (or on an older server
// image), in which case the placement is returned untouched — the pre-existing
// behaviour, byte-identical.
function simPosOf(simPositions, id, o) {
  if (!simPositions || id === null || id === undefined) return o;
  const live = simPositions[id];
  if (!live) return o;
  return {
    ...o,
    x: live.x,
    y: live.y,
    yaw: typeof live.yaw === 'number' ? live.yaw : o.yaw,
  };
}

// Move a mesh's TABLE-PLANE position (x/z in viewer space) to the server's live
// coordinates for `id`, leaving its height alone (snapMeshToTable owns that).
// A no-op without a server scene, so the pre-/sim/objects behaviour is unchanged.
function positionSimObjectXZ(mesh, simPositions, id) {
  if (!mesh || !mesh.position || !simPositions) return;
  if (id === null || id === undefined) return;
  const live = simPositions[id];
  if (!live || !Number.isFinite(live.x) || !Number.isFinite(live.y)) return;
  mesh.position.x = live.x;
  mesh.position.z = -live.y;
  if (typeof live.yaw === 'number' && mesh.rotation) mesh.rotation.y = live.yaw;
}

function positionSimObject(mesh, o) {
  const dims = mesh && mesh.userData ? mesh.userData.simDims : null;
  const height = dims && typeof dims.height === 'number' && dims.height > 0
    ? dims.height : SIM_OBJECT_FALLBACK_SIZE_M;
  const half = height / 2;
  const x = typeof o.x === 'number' ? o.x : 0;
  const y = typeof o.y === 'number' ? o.y : 0;
  const yaw = typeof o.yaw === 'number' ? o.yaw : 0;
  mesh.position.set(x, half, -y);
  mesh.rotation.set(0, yaw, 0);
}

// Build a translucent-red box + a red wireframe for one no-go ("Sperrzone") box.
// Base (ROS) frame → viewer frame: the robot is added with rotation.x = -π/2
// (URDF +Z up → viewer +Y up), and the zone layer mirrors that mapping, so base
// (x, y, z) → viewer (x, z, -y). For a box [x0,y0,z0]..[x1,y1,z1] the viewer
// center is ((x0+x1)/2, (z0+z1)/2, -(y0+y1)/2) and the size is (x1-x0, z1-z0,
// y1-y0). Returns [boxMesh, edges] or null for a malformed/degenerate zone (the
// server treats ctx.zones defensively too).
function buildZoneObjects(z) {
  if (!z || !Array.isArray(z.min) || !Array.isArray(z.max)) return null;
  const [x0, y0, z0] = z.min;
  const [x1, y1, z1] = z.max;
  const finite = [x0, y0, z0, x1, y1, z1].every(
    (v) => typeof v === 'number' && Number.isFinite(v),
  );
  if (!finite) return null;
  const sx = Math.abs(x1 - x0);
  const sy = Math.abs(z1 - z0); // viewer +Y is the zone HEIGHT (base +Z)
  const sz = Math.abs(y1 - y0);
  if (sx <= 0 || sy <= 0 || sz <= 0) return null;

  const cx = (x0 + x1) / 2;
  const cy = (z0 + z1) / 2;
  const cz = -(y0 + y1) / 2;

  const geo = new THREE.BoxGeometry(sx, sy, sz);
  const mat = new THREE.MeshStandardMaterial({
    color: ZONE_COLOR,
    transparent: true,
    opacity: ZONE_OPACITY,
    metalness: 0.0,
    roughness: 0.9,
    depthWrite: false,
  });
  const mesh = new THREE.Mesh(geo, mat);
  mesh.position.set(cx, cy, cz);

  // EdgesGeometry derives its own geometry from the box; both the box geo (via
  // the mesh) and the edges geo (via the LineSegments) are disposed on rebuild.
  const edgesGeo = new THREE.EdgesGeometry(geo);
  const edgesMat = new THREE.LineBasicMaterial({ color: ZONE_EDGE_COLOR });
  const edges = new THREE.LineSegments(edgesGeo, edgesMat);
  edges.position.set(cx, cy, cz);

  return [mesh, edges];
}

// On release, the mesh is re-attached to the scene with its carried world
// transform; snap it straight down so it rests on the table (viewer y=half of its
// OWN height), keeping its current x/z and yaw. `liveDims` (optional) carries the
// freshly resolved catalog dims when the live map knows the type — it wins over
// the mesh's frozen build-time userData (which can be stale for a mesh grasped
// before the async catalog fetch resolved).
function snapMeshToTable(mesh, liveDims = null) {
  if (mesh && mesh.position && typeof mesh.position.y === 'number') {
    const dims = liveDims || (mesh.userData && mesh.userData.simDims);
    const height = dims && typeof dims.height === 'number' && dims.height > 0
      ? dims.height : SIM_OBJECT_FALLBACK_SIZE_M;
    mesh.position.y = height / 2;
  }
}

// Recolour a sim-object mesh (amber resting / green grasped). Tolerant of a
// missing material.color so a primitive without a standard material is a no-op.
function setMeshColor(mesh, color) {
  const mat = mesh && mesh.material;
  if (mat && mat.color && typeof mat.color.set === 'function') {
    mat.color.set(color);
  }
}

// Read the end-effector link's world position and convert it back out of the
// viewer frame by undoing the robot's -π/2 X-rotation: viewer (X,Y,Z) →
// (X, -Z, Y). getWorldPosition already folds in the FULL robot transform, so on
// a YAWED asset (the V1, rotation.z = π) this undo yields Rz(π)·(URDF TCP) = the
// software WORLD frame — exactly what the world-space object layer + IK expect,
// by construction (a URDF TCP at (x, y) surfaces as (-x, -y)). On an un-yawed
// asset (OMX, rotation.z = 0) it yields the URDF/base frame unchanged. No
// per-asset branch is needed here — the yaw lives in matrixWorld. The gripper
// angle is the one just APPLIED to the model (the profile's gripper joint), so
// the position and the jaw opening the consumer sees belong to the same frame.
function emitEndEffector(robot, gripperValue, cb) {
  const link = robot && robot.links
    ? (robot.links[robot.userData?.eeLinkName || EE_LINK_NAME]
       || robot.links[EE_LINK_NAME]) : null;
  if (!link || typeof link.getWorldPosition !== 'function') return;
  const world = link.getWorldPosition(new THREE.Vector3());
  const gripper = typeof gripperValue === 'number' && Number.isFinite(gripperValue)
    ? gripperValue : null;
  cb({ x: world.x, y: -world.z, z: world.y, gripper });
}

// Frame the camera + orbit target on the robot's bounding box so the whole arm
// is visible regardless of mesh extents. Returns the framing it applied
// (`{cx, cy, cz, dist}`, dist = the camera's distance from the centre) for the
// viewPreset effect, or null when there was nothing to frame.
function frameRobot(camera, controls, robot) {
  const box = new THREE.Box3().setFromObject(robot);
  if (box.isEmpty()) return null;
  const center = box.getCenter(new THREE.Vector3());
  const size = box.getSize(new THREE.Vector3());
  const maxDim = Math.max(size.x, size.y, size.z) || 0.3;
  controls.target.copy(center);
  const dist = maxDim * 2.0;
  camera.position.set(center.x + dist, center.y + dist * 0.7, center.z + dist);
  camera.near = Math.max(maxDim / 100, 0.001);
  camera.far = maxDim * 100;
  camera.updateProjectionMatrix();
  controls.update();
  return { cx: center.x, cy: center.y, cz: center.z, dist: dist * Math.hypot(1, 0.7, 1) };
}

// Aufnahme 2.0 viewPreset directions, in three.js space (+y up; the arm faces
// +x after the URDF up-axis fix). 'persp' is frameRobot's own view, so the
// preset and the automatic framing agree. 'top' keeps a hair of +x so the
// orbit camera's up vector is never parallel to the view direction.
const VIEW_PRESET_DIRECTIONS = Object.freeze({
  persp: [1, 0.7, 1],
  front: [1, 0.25, 0],
  side: [0, 0.25, 1],
  top: [0.001, 1, 0],
});

// The mount's own default view (camera (0.45, 0.35, 0.45) looking at
// (0, 0.12, 0)), used until the first framing pass has measured the arm.
const DEFAULT_VIEW_FRAME = Object.freeze({
  cx: 0, cy: 0.12, cz: 0, dist: Math.hypot(0.45, 0.35 - 0.12, 0.45),
});

// Put the camera on `frame`'s centre at its distance along direction `dir`.
function applyViewPreset(camera, controls, frame, dir) {
  const n = Math.hypot(dir[0], dir[1], dir[2]) || 1;
  const k = frame.dist / n;
  camera.position.set(frame.cx + dir[0] * k, frame.cy + dir[1] * k, frame.cz + dir[2] * k);
  controls.target.copy({ x: frame.cx, y: frame.cy, z: frame.cz });
  controls.update();
}

// Phase-5: append the end-effector world position to the preallocated path
// buffer when the arm has moved at least PATH_MIN_MOVE_M since the last recorded
// point and at least PATH_MIN_INTERVAL_MS has passed (`nowMs` omitted → no time
// gate). The stored coordinates are VIEWER-frame (the line is added straight to
// the scene, so it draws where the TCP visibly is — no base-frame conversion).
// Returns true when a point was added so the caller can request a render. Caps at
// PATH_MAX_POINTS — once full, further points are dropped (the trail freezes).
function appendPathPoint(robot, line, positions, state, tmp, nowMs) {
  const link = robot && robot.links
    ? (robot.links[robot.userData?.eeLinkName || EE_LINK_NAME]
       || robot.links[EE_LINK_NAME]) : null;
  if (!link || typeof link.getWorldPosition !== 'function' || !line || !positions) {
    return false;
  }
  if (typeof nowMs === 'number' && typeof state.lastAt === 'number'
      && nowMs - state.lastAt < PATH_MIN_INTERVAL_MS) {
    return false;
  }
  const world = link.getWorldPosition(tmp);
  if (!world || typeof world.x !== 'number') return false;
  if (state.last) {
    const dx = world.x - state.last.x;
    const dy = world.y - state.last.y;
    const dz = world.z - state.last.z;
    if (dx * dx + dy * dy + dz * dz < PATH_MIN_MOVE_M * PATH_MIN_MOVE_M) {
      return false;
    }
  }
  if (state.count >= PATH_MAX_POINTS) return false;
  const i = state.count * 3;
  positions[i] = world.x;
  positions[i + 1] = world.y;
  positions[i + 2] = world.z;
  state.count += 1;
  if (typeof nowMs === 'number') state.lastAt = nowMs;
  if (!state.last) state.last = new THREE.Vector3();
  state.last.set(world.x, world.y, world.z);
  const geo = line.geometry;
  if (geo) {
    geo.setDrawRange(0, state.count);
    const attr = geo.attributes && geo.attributes.position;
    if (attr) {
      // Upload only the vertex just written, not the whole 30 000-point buffer.
      if (typeof attr.addUpdateRange === 'function') attr.addUpdateRange(i, 3);
      attr.needsUpdate = true;
    }
  }
  return true;
}

// Phase-5: parent a small RGB AxesHelper to the base (link0) and TCP
// (end_effector_link) links so each frame's orientation is shown. Idempotent (a
// triad already attached for a link is left in place) and safe when the robot/
// links aren't ready (returns without building). Parented UNDER the robot, so the
// triads inherit its -π/2 viewer rotation automatically — no manual frame math.
function buildFrameTriads(robot, baseRef, tcpRef) {
  if (!robot || !robot.links) return false;
  let built = false;
  const base = robot.links[robot.userData?.baseLinkName || BASE_LINK_NAME]
    || robot.links[BASE_LINK_NAME];
  if (base && typeof base.add === 'function' && !baseRef.current) {
    const ax = new THREE.AxesHelper(FRAME_AXIS_SIZE_M);
    base.add(ax);
    baseRef.current = ax;
    built = true;
  }
  const tcp = robot.links[robot.userData?.eeLinkName || EE_LINK_NAME]
    || robot.links[EE_LINK_NAME];
  if (tcp && typeof tcp.add === 'function' && !tcpRef.current) {
    const ax = new THREE.AxesHelper(FRAME_AXIS_SIZE_M);
    tcp.add(ax);
    tcpRef.current = ax;
    built = true;
  }
  return built;
}

// Phase-5: remove + dispose both frame triads (no-op for an unattached ref).
// AxesHelper is a LineSegments with its own geometry + LineBasicMaterial, both
// freed by disposeObject.
function disposeFrameTriads(baseRef, tcpRef) {
  [baseRef, tcpRef].forEach((ref) => {
    const ax = ref.current;
    if (ax) {
      if (ax.parent) ax.parent.remove(ax);
      disposeObject(ax);
      ref.current = null;
    }
  });
}

// The marker the student highlighted (a drawer focus, a card hover) is drawn
// 1.8x, ON TOP of the arm (depthTest off, a later render order), with a flat
// halo ring on the table and its label in the kind colour; a highlighted
// Position also drops a line to the table, so its height reads at a glance.
const MARKER_HIGHLIGHT_SCALE = 1.8;
const MARKER_ON_TOP_ORDER = 10;

// One Sammlung marker: a group at the marker's point (the caller positions it)
// holding the glyph — pin = a cone standing tip-down on the point with a ball on
// top, pose = an octahedron, variable = a flat ring — plus a German name label.
// Everything is a child of the root, so disposeMarker frees all of it.
function buildMarkerObject(m) {
  const root = new THREE.Group();
  const highlighted = !!m.highlighted;
  const color = MARKER_COLORS[m.kind] || MARKER_COLORS.pin;
  const material = new THREE.MeshBasicMaterial(highlighted ? { color, depthTest: false } : { color });
  const glyph = (mesh) => {
    if (highlighted) mesh.renderOrder = MARKER_ON_TOP_ORDER; // eslint-disable-line no-param-reassign
    root.add(mesh);
    return mesh;
  };
  if (m.kind === 'pose') {
    const gem = glyph(new THREE.Mesh(new THREE.OctahedronGeometry(0.012), material));
    gem.position.set(0, 0.012, 0);
  } else if (m.kind === 'variable') {
    const ring = glyph(new THREE.Mesh(new THREE.TorusGeometry(0.012, 0.003, 8, 24), material));
    ring.rotation.x = Math.PI / 2; // lie flat on the point
    ring.position.set(0, 0.002, 0);
  } else {
    const cone = glyph(new THREE.Mesh(new THREE.ConeGeometry(0.008, 0.03, 16), material));
    cone.rotation.x = Math.PI; // tip DOWN, touching the point
    cone.position.set(0, 0.015, 0);
    // The head shares the cone's material; disposeMarker disposes it once per mesh
    // (three's dispose is idempotent).
    const head = glyph(new THREE.Mesh(new THREE.SphereGeometry(0.008, 16, 12), material));
    head.position.set(0, 0.034, 0);
  }
  if (highlighted) {
    root.scale.set(MARKER_HIGHLIGHT_SCALE, MARKER_HIGHLIGHT_SCALE, MARKER_HIGHLIGHT_SCALE);
    const halo = new THREE.Mesh(
      new THREE.RingGeometry(0.016, 0.022, 32),
      new THREE.MeshBasicMaterial({
        color, transparent: true, opacity: 0.55, side: THREE.DoubleSide, depthTest: false,
      }),
    );
    halo.rotation.x = -Math.PI / 2; // flat on the table
    halo.position.y = 0.001;
    halo.renderOrder = MARKER_ON_TOP_ORDER;
    root.add(halo);
    if (m.kind === 'pose' && Number.isFinite(m.z) && m.z > 0.005) {
      // To the table: the root is scaled, so the local length is z / scale.
      const line = new THREE.Line(
        new THREE.BufferGeometry().setFromPoints([
          new THREE.Vector3(0, 0, 0),
          new THREE.Vector3(0, -m.z / MARKER_HIGHLIGHT_SCALE, 0),
        ]),
        new THREE.LineBasicMaterial({
          color, transparent: true, opacity: 0.7, depthTest: false,
        }),
      );
      line.renderOrder = MARKER_ON_TOP_ORDER;
      root.add(line);
    }
  }
  const label = buildMarkerLabel(typeof m.label === 'string' ? m.label : '', highlighted ? color : null);
  if (label) root.add(label);
  return root;
}

// A camera-facing name sprite. Skipped (glyph only) where there is no 2D canvas.
// `textColor` draws the name in the marker's kind colour (a highlighted one).
function buildMarkerLabel(text, textColor = null) {
  let ctx = null;
  let canvas = null;
  try {
    canvas = document.createElement('canvas');
    ctx = canvas.getContext('2d');
  } catch (_) {
    ctx = null;
  }
  if (!ctx) return null;
  canvas.width = 256;
  canvas.height = 64;
  ctx.font = 'bold 28px sans-serif';
  ctx.fillStyle = 'rgba(0,0,0,0.55)';
  const r = 14;
  ctx.beginPath();
  ctx.moveTo(r, 0);
  ctx.lineTo(256 - r, 0);
  ctx.quadraticCurveTo(256, 0, 256, r);
  ctx.lineTo(256, 64 - r);
  ctx.quadraticCurveTo(256, 64, 256 - r, 64);
  ctx.lineTo(r, 64);
  ctx.quadraticCurveTo(0, 64, 0, 64 - r);
  ctx.lineTo(0, r);
  ctx.quadraticCurveTo(0, 0, r, 0);
  ctx.closePath();
  ctx.fill();
  ctx.fillStyle = textColor || '#ffffff';
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(text, 128, 32, 240);
  const map = new THREE.CanvasTexture(canvas);
  const sprite = new THREE.Sprite(new THREE.SpriteMaterial({ map, depthTest: false }));
  sprite.scale.set(0.12, 0.03, 1);
  sprite.position.set(0, 0.065, 0);
  return sprite;
}

// Free everything a marker owns, including the label's canvas texture.
function disposeMarker(obj) {
  if (!obj || typeof obj.traverse !== 'function') return;
  obj.traverse((o) => {
    if (o.material && o.material.map && typeof o.material.map.dispose === 'function') {
      o.material.map.dispose();
    }
    disposeObject(o);
  });
}

// Recursively dispose three geometries/materials under an object (GPU memory).
function disposeObject(obj) {
  if (!obj) return;
  if (obj.geometry && typeof obj.geometry.dispose === 'function') {
    obj.geometry.dispose();
  }
  const mat = obj.material;
  if (mat) {
    if (Array.isArray(mat)) {
      mat.forEach((m) => m && typeof m.dispose === 'function' && m.dispose());
    } else if (typeof mat.dispose === 'function') {
      mat.dispose();
    }
  }
}
