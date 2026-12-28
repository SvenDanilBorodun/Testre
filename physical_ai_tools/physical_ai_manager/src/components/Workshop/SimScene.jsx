/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

// Roboter Studio — "Test im Simulator" view.
//
// Owns the whole simulator surface while the student is in simulator mode. Two
// halves, ONE UrdfTwin instance:
//   * a 2D top-down TABLE EDITOR — drag catalog objects onto the arm's reach
//     annulus (x,y base-frame plane), set each object's yaw, auto-assign a unique
//     tag_id; emits the Sim-Szene `{version:1, objects:[{type,tag_id,x,y,yaw}]}`
//     up to WorkshopPage via onChange (persisted in workflows.sim_scene on save,
//     sent in the /workflow/start payload's `sim` sibling by RunControls). Objects
//     size + colour PER TYPE from the `catalogDims` map (fallback amber cube), and
//     placement is CAPPED per type at `max_instances` (each object needs its own
//     tag_id — the sim silently skips extras server-side).
//   * a LAZY 3D preview (UrdfTwin) of the virtual follower replaying the
//     server's /sim/joint_states, with the placed objects on a virtual table.
//
// Layout: `layout="stack"` (default) is the original single-column view (the 3D
// pane in an aspect-video box below the editor) — byte-identical for any caller
// that does not opt in. `layout="split"` is the integrated sim stage: the 3D arm
// pane fills the top, the 2D editor scrolls below. Both render the SAME single
// UrdfTwin element (one WebGL context, one /sim/joint_states sub).
//
// Grasp-attach is computed HERE on the front end (the thin UrdfTwin renderer only
// surfaces the end-effector pose + gripper angle via onEndEffector): when the
// gripper crosses CLOSED and the end-effector is within a capture radius of an
// un-held object → that object is held (its mesh follows the gripper); on OPEN →
// released. No backend signal — the sim is logic+geometry, not physics.
//
// three.js is pulled in ONLY through the React.lazy import below, so this module
// (statically imported by the eagerly-loaded WorkshopPage) keeps three out of the
// entry bundle the white-screen CI greps. simConstants.js (the shared reach/colour
// constants) is dependency-free for the same reason.

import React, {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  Suspense,
  lazy,
} from 'react';
import toast from 'react-hot-toast';
import { useSelector } from 'react-redux';
import ROSLIB from 'roslib';
import {
  boxFootprint,
  clampIntoReach,
  fixtureLayout,
  reachAnnulus,
  reachContains,
  SIM_OBJECT_FALLBACK_SIZE_M,
  SIM_OBJECT_COLOR_HEX,
  SIM_OBJECT_HELD_COLOR_HEX,
  resolveMaxInstances,
  towerView,
} from './simConstants';
import { clampIntoZone, inZone } from './fixture/inZone';
import { gripperBand } from '../../utils/armProfile';
import { INTERP_DELAY_MS } from '../../utils/jointStateInterpolator';
import useSimObjects from '../../hooks/useSimObjects';
import rosConnectionManager from '../../utils/rosConnectionManager';
import { DE } from './blocks/messages_de';
import { MARKER_COLORS } from './sammlung/markers';
import { toastIcon } from '../icons/toast';
import Icon from '../icons/Icon';
import ResizeHandle from './layout/ResizeHandle';
import { SIM_SPLIT, readSimSplit, writeSimSplit } from './layout/layoutPrefs';
import { LAYOUT_DE, fillLayout } from './layout/layoutCopy';

const UrdfTwin = lazy(() => import('../UrdfTwin'));

// A stable empty marker list, so the twin's marker effect keeps one identity.
const NO_MARKERS = Object.freeze([]);

// The split stage's 3D ↔ table divider bounds, in px of the stage's height:
// the 3D view keeps at least 160 px, the table area at least 140 px.
const SPLIT_3D_MIN_PX = 160;
const SPLIT_2D_MIN_PX = 140;

// From md up the split stage FITS the 2D table into its area; below md the
// stage is a 50 %-high scroll box where the full-width table reads better. No
// `matchMedia` (jsdom) counts as below md.
function isMdUp() {
  return typeof window !== 'undefined'
    && typeof window.matchMedia === 'function'
    && window.matchMedia('(min-width: 768px)').matches;
}

// isMdUp() as state that follows the viewport, for the split stage's wide
// arrangement (below). Off for every other layout.
function useMdUp(enabled) {
  const [mdUp, setMdUp] = useState(() => enabled && isMdUp());
  useEffect(() => {
    if (!enabled) {
      setMdUp(false);
      return undefined;
    }
    setMdUp(isMdUp());
    if (typeof window === 'undefined' || typeof window.matchMedia !== 'function') return undefined;
    const query = window.matchMedia('(min-width: 768px)');
    if (!query || typeof query.addEventListener !== 'function') return undefined;
    const onChange = () => setMdUp(isMdUp());
    query.addEventListener('change', onChange);
    return () => query.removeEventListener('change', onChange);
  }, [enabled]);
  return mdUp;
}

// Sim-only virtual joint stream (never the bare /joint_states — see plan §C).
const SIM_JOINT_TOPIC = '/sim/joint_states';
// The simulator plays each waypoint at its own time (~30 Hz, SimArm's real-time
// player), so the twin subscribes with a throttle BELOW that spacing: every pose
// arrives, and the 20 ms floor only matters if a stream ever ran faster. The real
// arm's twins keep UrdfTwin's default (~30 Hz out of 100 Hz).
const SIM_JOINT_THROTTLE_MS = 20;

// Strict-vertical reach shape SHOWN TO THE STUDENT (the graspable table-top
// ring, or the sector of an arm that reaches only part of the circle).
// PROFILE-DRIVEN (N6/N11) via reachAnnulus(caps): OMX 0.10–0.25 m (fallback
// without a manifest 0.10–0.28 m), V1 0.10–0.34 m within ±90°. Objects must sit
// inside it to be graspable.
// The radii come from ./simConstants so the 2D SVG ring and the 3D twin's ring
// never desync — and so this is NOT the solver's wrist-centre span (module note).

// Base-frame view window (metres): x = forward (away from base), y = left.
const VIEW_MAX_X = 0.32;
const VIEW_MIN_X = -0.05;
const VIEW_MAX_Y = 0.30;
const VIEW_MIN_Y = -0.30;
// The table's window everywhere but on the tower kit, whose window
// (simConstants.towerView) also holds the mat and the tower behind the arm.
const TODAY_VIEW = Object.freeze({ minX: VIEW_MIN_X, maxX: VIEW_MAX_X, minY: VIEW_MIN_Y, maxY: VIEW_MAX_Y });
// Uniform metres→pixels so the reach annulus draws as a true circle. The SVG
// box is sized to the metre ranges at this scale (today 300 × 185).
const PX_PER_M = 500;
// Fallback marker-square edge in px for a type WITHOUT catalog dims
// (SIM_OBJECT_FALLBACK_SIZE_M at PX_PER_M = 15 px). A type known to catalogDims
// sizes its square from width_m × PX_PER_M instead, so the 2D + 3D panes agree.
const OBJECT_PX = SIM_OBJECT_FALLBACK_SIZE_M * PX_PER_M;

// Grasp-attach geometry (front-end, idealized). The published /sim/joint_states
// stream is the COMMANDED gripper; the hysteresis band (OMX 0.2 / 0.5, or the
// profile's sim_close_threshold_rad) lives in utils/armProfile.js::gripperBand,
// shared with „Greifer merken" in inserted programs. The distance is the
// server's (sim_arm.py::_GRASP_CAPTURE_RADIUS_M): what the real claws forgive.
const CAPTURE_RADIUS_M = 0.02;

// „Simulator zurücksetzen" rides the EXISTING /workflow/stop service — no new
// .srv, no interfaces rebuild, no enum churn. The server treats a stop with NO
// RUN IN FLIGHT as the explicit reset request: it puts the virtual world back to
// the placed objects and the virtual arm back to the Grundstellung (see
// physical_ai_server.py::_reset_sim_scene). An older server image simply answers
// „Es läuft kein Workflow." and changes nothing — the LOCAL half of the reset
// below still runs, which is the half the student actually sees.
//
// Riding that branch is exactly why the button is DISABLED while a program runs.
// /workflow/stop resolves the ACTIVE manager, and on this page that can be the
// REAL one: a student who starts a normal program and then presses „Test im
// Simulator" gets the sim editor while the physical arm is still executing
// (WorkshopPage's simMode toggle does not gate on a running REAL workflow — it
// never had to, because nothing in the sim editor could reach the running
// program until this button existed). Enabled, the button would halt that arm
// and then report „Simulator zurückgesetzt." — a true action described by a
// false sentence. „Stopp" is the control for stopping; this one only resets.
const SIM_RESET_SERVICE = '/workflow/stop';
const SIM_RESET_SERVICE_TYPE = 'physical_ai_interfaces/srv/StopWorkflow';
const SIM_RESET_TIMEOUT_MS = 6000;

// Ask the server to put its virtual scene back to the start state. Resolves with
// the service response; rejects on a dead connection or a timeout. Deliberately
// NOT routed through useRosServiceCaller: that hook reads state.tasks/.training/
// .ui/.ros unguarded, and SimScene is mounted (in tests and in the split stage)
// against stores that carry only some of those. useSimObjects reaches rosbridge
// the same direct way for the same reason.
function callSimReset(rosbridgeUrl) {
  return rosConnectionManager.getConnection(rosbridgeUrl).then(
    (ros) => new Promise((resolve, reject) => {
      const service = new ROSLIB.Service({
        ros,
        name: SIM_RESET_SERVICE,
        serviceType: SIM_RESET_SERVICE_TYPE,
      });
      const timer = setTimeout(
        () => reject(new Error('Zeitüberschreitung')), SIM_RESET_TIMEOUT_MS,
      );
      service.callService(
        new ROSLIB.ServiceRequest({}),
        (res) => { clearTimeout(timer); resolve(res); },
        (err) => { clearTimeout(timer); reject(new Error(String(err))); },
      );
    }),
  );
}

// No-go ("Sperrzone") keep-out boxes (Phase-4). The editor draws an axis-aligned
// table rectangle and assigns a base-frame height band z0..z1 (metres). Rendered
// red (distinct from the amber objects). A drag with < MIN_ZONE_M extent on
// either axis is ignored (no accidental zero-size zone). Zone corners are NOT
// clamped to the reach annulus — a keep-out box need not be reachable.
const ZONE_Z0_DEFAULT = 0;
const ZONE_Z1_DEFAULT = 0.12;
const MIN_ZONE_M = 0.01;
// Sucher (§12): the device's red, translucent and dashed.
const ZONE_FILL = 'rgba(255,59,48,0.15)';
const ZONE_DRAFT_FILL = 'rgba(255,59,48,0.12)';
const ZONE_STROKE = '#FF3B30';

// The mark on a saved object that lies outside the reach shape (N6/N11).
const UNREACHABLE_LABEL_DE = '(nicht erreichbar)';
const UNREACHABLE_TITLE_DE = 'Hier kann der Arm nicht greifen — verschiebe das Objekt in den grünen Greifbereich.';

// Fallback palette when the catalog service momentarily returns nothing — keeps
// the simulator usable. The key MUST be a real type in the server's FIXED object
// set (`wuerfel`, object_catalog.py::_FIXED_CATALOG), else the server's
// recipe_for_type() raises and silently drops every placed object (the run then
// "finds nothing" with no explanation). `wuerfel` is always present.
const DEFAULT_CATALOG = [['Würfel', 'wuerfel']];

// base (x,y) → SVG pixels. +x (forward) points UP, +y (left) points LEFT.
function baseToSvg(x, y, view = TODAY_VIEW) {
  return {
    px: PX_PER_M * (view.maxY - y),
    py: PX_PER_M * (view.maxX - x),
  };
}
// SVG pixels → base (x,y).
function svgToBase(px, py, view = TODAY_VIEW) {
  return {
    x: view.maxX - py / PX_PER_M,
    y: view.maxY - px / PX_PER_M,
  };
}
// Clamp a base point into the reach shape so every placement is reachable:
// the radius SNAPS onto the ring and — for an arm that reaches only a sector,
// the V1's ±90° (N6/N11 of the 2026-10-18 semantics round) — the bearing
// onto the nearest sector edge. The shape is PROFILE-DRIVEN:
// callers pass reachAnnulus(caps); without one the OMX constants apply.
function clampToAnnulus(x, y, annulus) {
  return clampIntoReach(x, y, annulus);
}

// The annular sector of the reach shape as one SVG path: the outer arc from the
// min to the max bearing, then back along the inner arc. Bearing θ (base frame,
// x forward, y left) is drawn at baseToSvg(r cos θ, r sin θ).
function sectorPath(annulus) {
  const lo = (annulus.sector.minDeg * Math.PI) / 180;
  const hi = (annulus.sector.maxDeg * Math.PI) / 180;
  const at = (r, t) => baseToSvg(r * Math.cos(t), r * Math.sin(t));
  const large = hi - lo > Math.PI ? 1 : 0;
  const o0 = at(annulus.outer, lo);
  const o1 = at(annulus.outer, hi);
  const i1 = at(annulus.inner, hi);
  const i0 = at(annulus.inner, lo);
  const ro = annulus.outer * PX_PER_M;
  const ri = annulus.inner * PX_PER_M;
  // Increasing bearing turns counter-clockwise in the base frame, which is
  // clockwise on screen (+x up, +y left): sweep 0 out, sweep 1 back.
  return [
    `M ${o0.px} ${o0.py}`,
    `A ${ro} ${ro} 0 ${large} 0 ${o1.px} ${o1.py}`,
    `L ${i1.px} ${i1.py}`,
    `A ${ri} ${ri} 0 ${large} 1 ${i0.px} ${i0.py}`,
    'Z',
  ].join(' ');
}
// Clamp a scalar into [lo, hi]. Zone corners are clamped into the VIEW window
// (not the reach annulus) so a drawn rectangle stays on the visible table.
function clampRange(v, lo, hi) {
  return Math.min(hi, Math.max(lo, v));
}
function round3(v) {
  return Math.round(v * 1000) / 1000;
}
// The tower kit (spec 40 S8, D66): a base point snapped into the printed work
// zone (inZone.clampIntoZone, in the fixture frame F about the joint-1 axis),
// returned ON the editor's millimetre grid — the grid point inside the zone
// nearest the snap, so the rounding of a point on the cut can never leave the
// object just outside it. `moved` says whether the tap was outside the zone.
function snapIntoZone(kit, x, y) {
  const b = kit.baseAxisX;
  const inside = inZone(kit.spec, x - b, y);
  const f = inside ? { x: x - b, y } : clampIntoZone(kit.spec, x - b, y);
  const ex = f.x + b;
  const ey = f.y;
  let best = null;
  for (const dx of [0, -1, 1]) {
    for (const dy of [0, -1, 1]) {
      const cx = round3(round3(ex) + dx / 1000);
      const cy = round3(round3(ey) + dy / 1000);
      const d = Math.hypot(cx - ex, cy - ey);
      if (inZone(kit.spec, cx - b, cy) && (!best || d < best.d)) best = { x: cx, y: cy, d };
    }
  }
  return { x: best ? best.x : round3(ex), y: best ? best.y : round3(ey), moved: !inside };
}
// An SVG path through base points, closed.
function polygonPath(points, view) {
  return points.map(([x, y], i) => {
    const { px, py } = baseToSvg(x, y, view);
    return `${i ? 'L' : 'M'} ${px} ${py}`;
  }).join(' ') + ' Z';
}
// The kit's colours on the table: the mat a light sheet, the plate a printed
// part, the tower darker — obstacles, never zones.
const FIXTURE_MAT_FILL = 'rgba(255,255,255,0.6)';
const FIXTURE_MAT_STROKE = '#A39E95';
const FIXTURE_PLATE_FILL = '#D9D4CB';
const FIXTURE_TOWER_FILL = 'rgba(77,75,71,0.55)';
const FIXTURE_STROKE = '#4D4B47';
// A „Ziel setzen" point at the destination store's own precision (4 decimals).
function round4(v) {
  const r = Math.round(v * 1e4) / 1e4;
  return r === 0 ? 0 : r; // never -0
}

function SimScene({
  scene,
  onChange,
  catalog,
  catalogDims = {},
  layout = 'stack',
  showPath = false,
  pathClearToken = 0,
  showShadows = false,
  showReach = false,
  // Sammlung markers (sammlung/markers.js), drawn on the 2D table AND handed to
  // the one UrdfTwin: [{id, label, kind: 'pin'|'pose'|'variable', x, y, z, highlighted}].
  markers = NO_MARKERS,
  // Ghost arm of the highlighted Position ({names, positions} | null), handed
  // to the one UrdfTwin — the 2D table draws no ghost.
  ghostJoints = null,
  // {mode: 'ziel', token} from the page (the flyout's „Ziel auf den Sim-Tisch
  // setzen"): each new token switches the editor into „Ziel setzen".
  requestedMode = null,
  // ({x, y}) → the page adds a `source: 'sim'` pin. The „Ziel setzen" mode is
  // offered only when this is a function.
  onCreateDestination = null,
  // Split layout only: the „Test im Simulator." notice was closed on this PC
  // (SimStage owns that state); `onDismissIntro` is its close button.
  introDismissed = false,
  onDismissIntro = null,
}) {
  const objects = useMemo(
    () => (scene && Array.isArray(scene.objects) ? scene.objects : []),
    [scene],
  );
  // Profile geometry: annulus radii + the grasp-classifier band.
  // caps==null / an OMX manifest resolve to the OMX literals exactly.
  const caps = useSelector((st) => (st.tasks && st.tasks.taskStatus ? st.tasks.taskStatus.capabilities : null));
  // Defensive like the caps selector above: several tests mount SimScene with a
  // partial store, and an absent slice must degrade to "no subscription", not throw.
  const rosbridgeUrl = useSelector((st) => (st.ros ? st.ros.rosbridgeUrl : null));
  // The tower kit is drawn — and its cut zone is the reach shape — only while
  // the arm container STATES the tower camera (D63; revision 5, 58 m-8): under
  // `legacy` and with no statement the table is today's, byte for byte.
  const towerStated = useSelector((st) => (st.workshop ? st.workshop.sceneCameraProfile === 'tower_v1' : false));
  // IS A PROGRAM ACTUALLY DRIVING THE VIRTUAL ARM RIGHT NOW? This is the
  // authority question, and getting it wrong is what made the simulator go
  // stale after „Stopp": the server's SimWorld is only MEANINGFUL while a run is
  // moving things in it, but `_sim_idle_republish` re-broadcasts the last world
  // with force=True every 0.5 s FOREVER, and the world is only ever reset at the
  // NEXT run start (SimArm.set_objects). /workflow/stop did not touch it at all.
  // So after a run the twin was pinned to wherever the run left the cubes, and a
  // drag in the 2D editor moved the square while the 3D mesh snapped back within
  // half a second — two panes telling two stories, which is exactly the failure
  // /sim/objects was introduced to end.
  //
  // Between runs the EDITOR is the truth. Mirrors selectWorkflowRunning
  // (features/workshop/workshopSlice) — inlined rather than imported so a store
  // without the workshop slice degrades to "not running" instead of throwing;
  // `paused` counts, because a debugger breakpoint still holds the run.
  const workflowRunning = useSelector((st) => (
    st.workshop
      ? (st.workshop.runState === 'running' || st.workshop.paused === true)
      : false
  ));
  const annulus = useMemo(() => reachAnnulus(caps), [caps]);
  // The kit: fixtureLayout(caps) (null for an arm the contract does not know) or null.
  const kit = useMemo(() => (towerStated ? fixtureLayout(caps) : null), [towerStated, caps]);
  const kitRef = useRef(kit);
  useEffect(() => { kitRef.current = kit; }, [kit]);
  const view = useMemo(() => (kit ? towerView(kit) : TODAY_VIEW), [kit]);
  const svgW = PX_PER_M * (view.maxY - view.minY);
  const svgH = PX_PER_M * (view.maxX - view.minX);
  // Base origin (robot base, x=0 y=0) in SVG pixels.
  const originPx = PX_PER_M * view.maxY;
  const originPy = PX_PER_M * view.maxX;
  const graspBand = useMemo(() => gripperBand(caps), [caps]);
  const graspBandRef = useRef(graspBand);
  useEffect(() => { graspBandRef.current = graspBand; }, [graspBand]);
  const annulusRef = useRef(annulus);
  useEffect(() => { annulusRef.current = annulus; }, [annulus]);
  const zones = useMemo(
    () => (scene && Array.isArray(scene.zones) ? scene.zones : []),
    [scene],
  );
  const cat = Array.isArray(catalog) && catalog.length ? catalog : DEFAULT_CATALOG;

  // German label for a type key (declared BEFORE handlePlace so its placement-cap
  // toast can reference it — a useCallback deps entry is read at render time, so a
  // later `const` would be in the TDZ).
  const typeLabel = useMemo(() => {
    const m = new Map(cat.map(([label, value]) => [value, label]));
    return (value) => m.get(value) || value;
  }, [cat]);

  const [selectedType, setSelectedType] = useState(cat[0][1]);
  const [selectedId, setSelectedId] = useState(null);
  const [heldObjectId, setHeldObjectId] = useState(null);
  // The SERVER's live scene (/sim/objects). Null until the first message — and
  // null forever on an older server image that does not publish it, which is why
  // the local grasp guess below is KEPT as a fallback rather than deleted.
  // Held back by the twin's own interpolation delay, so a grasp or a drop lands on
  // the arm pose it belongs to rather than 100 ms ahead of the drawn jaws.
  const simScene = useSimObjects(rosbridgeUrl, true, { delayMs: INTERP_DELAY_MS });
  // The server scene, but ONLY while it is authoritative. Null between runs →
  // `simPositions` is null → UrdfTwin's simPosOf falls back to the editor's own
  // placement coordinates, byte-identically to the pre-/sim/objects behaviour.
  const serverScene = workflowRunning ? simScene : null;
  // Read by the STABLE onEndEffector callback, which must not re-create itself
  // every time the run state flips.
  const runningRef = useRef(workflowRunning);
  useEffect(() => { runningRef.current = workflowRunning; }, [workflowRunning]);
  // Editor mode: place objects, draw a no-go Sperrzone rectangle, or tap a Ziel.
  const [mode, setMode] = useState('object'); // 'object' | 'zone' | 'ziel'
  const canCreateZiel = typeof onCreateDestination === 'function';
  const markerList = Array.isArray(markers) ? markers : NO_MARKERS;
  const requestToken = requestedMode ? requestedMode.token : null;
  useEffect(() => {
    if (requestToken !== null && requestToken !== undefined && canCreateZiel) setMode('ziel');
  }, [requestToken, canCreateZiel]);
  // A page that stops offering Ziele must not strand the editor in that mode.
  useEffect(() => {
    if (!canCreateZiel) setMode((m) => (m === 'ziel' ? 'object' : m));
  }, [canCreateZiel]);
  // „Simulation zurücksetzen" in flight (the service call can take a moment when
  // it has to stop a running program first).
  const [resetting, setResetting] = useState(false);
  // Live drag-rectangle while drawing a zone, in base coords {x0,y0,x1,y1}.
  const [zoneDraft, setZoneDraft] = useState(null);
  // Split layout: the committed 3D share of the stage (its ResizeHandle writes
  // `--sim-split`), and the 2D table's fitted box from md up ({w, h} | null).
  const isSplit = layout === 'split';
  // From md up the split stage's editor column is short and wide, and the
  // fitted table gets only the height its siblings leave: there the controls
  // share rows (see editorBody) instead of each taking a row of its own.
  const wideSplit = useMdUp(isSplit);
  const [simSplit, setSimSplit] = useState(readSimSplit);
  // The table's wrap is held as STATE, set by a callback ref, and the fitting
  // observer is keyed on that node. Crossing md re-arranges editorBody's
  // pieces and React reuses DOM nodes by position, so the wrap becomes ANOTHER
  // node (the 4th child below md, the 3rd from md up); an observer bound once
  // stayed on the old node and fitted the table to the 31-px help row
  // (verification round 2, G1). Keyed on the node, the observer follows the
  // wrap whatever makes React hand it a different node, not only a md crossing.
  const [tableWrapEl, setTableWrapEl] = useState(null);
  const [fit, setFit] = useState(null);
  useEffect(() => {
    if (!isSplit) return undefined;
    const el = tableWrapEl;
    if (!el || typeof ResizeObserver === 'undefined') return undefined;
    // The table keeps its viewBox ratio inside the area it is given, so
    // eventToBase (which scales by the drawn box) stays exact.
    const measure = (entry) => {
      if (!isMdUp()) {
        setFit((prev) => (prev === null ? prev : null));
        return;
      }
      const box = entry && entry.contentRect ? entry.contentRect : null;
      const availW = box ? box.width : el.clientWidth;
      const availH = box ? box.height : el.clientHeight;
      if (!(availW > 0) || !(availH > 0)) {
        setFit((prev) => (prev === null ? prev : null));
        return;
      }
      const w = Math.floor(Math.min(availW, (availH * svgW) / svgH));
      const h = Math.min(Math.floor(availH), Math.round((w * svgH) / svgW));
      setFit((prev) => (prev && prev.w === w && prev.h === h ? prev : { w, h }));
    };
    const observer = new ResizeObserver((entries) => measure(entries && entries[0]));
    observer.observe(el);
    return () => observer.disconnect();
  }, [isSplit, tableWrapEl, svgW, svgH]);

  const svgRef = useRef(null);
  const draggingIdRef = useRef(null);
  // Start corner of the in-progress zone draw (base coords) — a ref so the move
  // handler doesn't need to re-bind on every pointermove.
  const zoneStartRef = useRef(null);
  // Grasp state machine + latest pose, read by the (stable) onEndEffector cb.
  const graspRef = useRef({ closed: false });
  const heldRef = useRef(null);
  const objectsRef = useRef(objects);
  // Latest server scene, read by the stable onEndEffector callback.
  const simSceneRef = useRef(null);

  // Keep the selected type valid as the catalog arrives/changes.
  useEffect(() => {
    if (!cat.some(([, value]) => value === selectedType)) {
      setSelectedType(cat[0][1]);
    }
  }, [cat, selectedType]);

  // Mirror objects into a ref for the grasp callback, and drop a held id whose
  // object was deleted.
  useEffect(() => {
    objectsRef.current = objects;
    if (heldObjectId !== null && !objects.some((o) => o.tag_id === heldObjectId)) {
      heldRef.current = null;
      setHeldObjectId(null);
    }
  }, [objects, heldObjectId]);

  // Mirror the server scene for the (stable) grasp callback below. This mirrors
  // the RAW `simScene`, NOT the run-gated `serverScene`: the callback reads it to
  // answer a CAPABILITY question — "does this server image publish /sim/objects
  // at all?" — which is a property of the IMAGE, not of whether a run is in
  // flight. Whether the scene is AUTHORITATIVE is `runningRef`'s job, one line
  // earlier in that callback.
  //
  // Being precise about the ordering, because an earlier draft of this comment
  // was not: gating this ref too would NOT re-enable the local fallback between
  // runs, since `runningRef` already returns first. The two are belt and braces,
  // and raw is simply the honest answer to the question actually being asked.
  useEffect(() => {
    simSceneRef.current = simScene;
  }, [simScene]);

  // THE SERVER'S GRASP WINS whenever /sim/objects is live AND a run is actually
  // in flight. The local geometric guess cannot know which object the runtime
  // actually captured — the radius and the nearest-wins rule are the server's —
  // and a disagreement between the two is precisely what let the twin and the
  // editor tell two different stories. `held` is the object's KEY, i.e. its index
  // in the list the editor sent.
  //
  // The three branches are NOT interchangeable:
  //   * NOT RUNNING → drop the grasp. The server keeps re-broadcasting `held`
  //     from the run that just ended, so without this a cube the student stopped
  //     mid-carry stayed glued to the gripper and could never be repositioned.
  //     `graspRef` is reset too, so the next run starts from a known state.
  //   * RUNNING, no server scene → LEAVE the local guess alone. That is the
  //     older-server-image path (no /sim/objects at all); clearing here would
  //     delete the only grasp signal it has.
  //   * RUNNING with a server scene → the server wins, as before.
  useEffect(() => {
    if (!workflowRunning) {
      if (heldRef.current !== null) {
        heldRef.current = null;
        setHeldObjectId(null);
      }
      graspRef.current.closed = false;
      return;
    }
    if (!serverScene) return;
    const key = serverScene.held;
    let id = null;
    if (key !== null && key !== undefined) {
      const o = objects[key];
      id = o && o.tag_id !== undefined && o.tag_id !== null ? o.tag_id : null;
    }
    heldRef.current = id;
    setHeldObjectId(id);
  }, [workflowRunning, serverScene, objects]);

  // Server positions keyed by the EDITOR's tag_id, which is what UrdfTwin keys its
  // mesh map on. Null while the topic is silent, so the twin falls back to the
  // placement coordinates exactly as before.
  const simPositions = useMemo(() => {
    if (!serverScene) return null;
    const out = {};
    serverScene.objects.forEach((o) => {
      const editor = objects[o.key];
      if (!editor || editor.tag_id === undefined || editor.tag_id === null) return;
      out[editor.tag_id] = { x: o.x, y: o.y, yaw: o.yaw };
    });
    return out;
  }, [serverScene, objects]);

  // Emit a MERGED scene: keep the current objects + zones and apply only the
  // given patch (`{objects}` or `{zones}`). Merging is required so an object edit
  // never clobbers the zones and vice-versa (Phase-4).
  const emit = useCallback(
    (patch) => {
      if (typeof onChange === 'function') {
        onChange({ version: 1, objects, zones, ...patch });
      }
    },
    [onChange, objects, zones],
  );

  // Pointer → base coords inside the SVG (handles CSS scaling).
  const eventToBase = useCallback((e) => {
    const svg = svgRef.current;
    if (!svg) return null;
    const rect = svg.getBoundingClientRect();
    if (!rect.width || !rect.height) return null;
    const px = ((e.clientX - rect.left) / rect.width) * svgW;
    const py = ((e.clientY - rect.top) / rect.height) * svgH;
    return svgToBase(px, py, view);
  }, [svgW, svgH, view]);

  // Pointer-DOWN on the empty table → place the selected type (clamped into the
  // annulus). Bound to pointerdown, NOT click: an object's <g> stops its own
  // pointerdown from bubbling here, so pressing an existing object selects/drags
  // it and never reaches this handler — fixes the duplicate-on-select bug where
  // pointerup cleared draggingIdRef before the synthesized click ran (#B1).
  const handlePlace = useCallback(
    (e) => {
      // Object-placement is gated to object mode (zone mode draws a rectangle).
      if (mode !== 'object') return;
      if (draggingIdRef.current !== null) return;
      const base = eventToBase(e);
      if (!base) return;
      // Placement cap: the sim can only detect as many objects of a type as it
      // has tag_ids (catalogDims[type].max_instances); placing more would render
      // objects the program silently never finds (the server skips extras with a
      // container-log-only warning). Refuse in German instead.
      //
      // DEFAULT_MAX_INSTANCES is the floor for the DEGRADED path — an old server
      // image, or a GetObjectCatalog that failed, leaves catalogDims empty, and
      // that is precisely when the cap is needed most. A real max_instances from
      // the service always wins. (This fell back to `null` = no cap at all until
      // 2026-07-28, which made the constant dead and the guard absent exactly
      // when the information it needed was missing.)
      const max = resolveMaxInstances(catalogDims, selectedType);
      if (Number.isFinite(max)) {
        const count = objects.filter((o) => o.type === selectedType).length;
        if (count >= max) {
          toast.error(
            `Höchstens ${max} × „${typeLabel(selectedType)}" im Simulator — `
            + 'jedes Objekt braucht eine eigene Tag-ID.',
          );
          return;
        }
      }
      // On the tower kit the printed zone with its cut is the reach shape.
      const zoned = kitRef.current ? snapIntoZone(kitRef.current, base.x, base.y) : null;
      const { x, y } = zoned || clampToAnnulus(base.x, base.y, annulusRef.current);
      // The clamp SNAPS an out-of-ring tap onto the ring boundary instead of
      // refusing it, which silently relocates the object the student aimed at --
      // and the boundary is exactly where the server's approach-clearance floor
      // refuses to grasp. Say it happened.
      if (zoned ? zoned.moved : (Math.abs(x - base.x) > 1e-6 || Math.abs(y - base.y) > 1e-6)) {
        toast('Objekt in den Greifbereich verschoben.', { icon: toastIcon('info') });
      }
      const nextTag = objects.length
        ? Math.max(...objects.map((o) => (typeof o.tag_id === 'number' ? o.tag_id : -1))) + 1
        : 0;
      const next = [
        ...objects,
        { type: selectedType, tag_id: nextTag, x: round3(x), y: round3(y), yaw: 0 },
      ];
      emit({ objects: next });
      setSelectedId(nextTag);
    },
    [mode, eventToBase, objects, selectedType, emit, catalogDims, typeLabel],
  );

  const startDrag = useCallback((e, id) => {
    // In zone mode let the pointerdown bubble to the SVG so a zone can be drawn
    // starting from on top of an object (don't grab/move the object).
    if (mode !== 'object') return;
    e.stopPropagation();
    draggingIdRef.current = id;
    setSelectedId(id);
    if (svgRef.current && typeof svgRef.current.setPointerCapture === 'function') {
      try { svgRef.current.setPointerCapture(e.pointerId); } catch (_) { /* ignore */ }
    }
  }, [mode]);

  const handlePointerMove = useCallback(
    (e) => {
      const id = draggingIdRef.current;
      if (id === null) return;
      const base = eventToBase(e);
      if (!base) return;
      const { x, y } = kitRef.current
        ? snapIntoZone(kitRef.current, base.x, base.y)
        : clampToAnnulus(base.x, base.y, annulusRef.current);
      emit({
        objects: objects.map((o) =>
          o.tag_id === id ? { ...o, x: round3(x), y: round3(y) } : o,
        ),
      });
    },
    [eventToBase, objects, emit],
  );

  const handlePointerUp = useCallback(() => {
    draggingIdRef.current = null;
  }, []);

  const handleYaw = useCallback(
    (deg) => {
      if (selectedId === null) return;
      const yaw = (deg * Math.PI) / 180;
      emit({
        objects: objects.map((o) =>
          o.tag_id === selectedId ? { ...o, yaw: round3(yaw) } : o,
        ),
      });
    },
    [selectedId, objects, emit],
  );

  const handleDelete = useCallback(() => {
    if (selectedId === null) return;
    emit({ objects: objects.filter((o) => o.tag_id !== selectedId) });
    setSelectedId(null);
  }, [selectedId, objects, emit]);

  const handleClear = useCallback(() => {
    if (!objects.length) return;
    emit({ objects: [] });
    setSelectedId(null);
  }, [objects, emit]);

  // „Simulator zurücksetzen" — put the simulator back to its start state.
  //
  // TWO HALVES, and the LOCAL one runs FIRST and unconditionally. It is the half
  // the student actually sees (the grasp latch that keeps a cube glued to the
  // gripper), it cannot fail, and it must not be hostage to a service call that
  // an older server image, a dead rosbridge or a mid-pull container will not
  // answer. The REMOTE half asks the node to reset its own SimWorld + park the
  // virtual arm at the Grundstellung; on an image without that behaviour the
  // service still exists (it is /workflow/stop) and simply reports that nothing
  // was running, which is a no-op, not an error.
  //
  // It never stops anything: the button is disabled while a program runs (see
  // the service note at the top of this file for why that is not merely tidy).
  // The refusal is therefore structural, not a check inside the handler — but
  // the guard is repeated here anyway, because a disabled button is a UI fact
  // and this function is also the one a future caller would reuse.
  const handleSimReset = useCallback(async () => {
    if (resetting || workflowRunning) return;
    setResetting(true);
    heldRef.current = null;
    setHeldObjectId(null);
    graspRef.current.closed = false;
    try {
      if (!rosbridgeUrl) throw new Error('Keine Verbindung');
      const res = await callSimReset(rosbridgeUrl);
      // The service ANSWERED, so its verdict is the truth — never report a reset
      // the server declined. (WorkflowManager.stop currently always reports
      // success; reading it costs nothing and stops this becoming a lie if that
      // changes.)
      if (res && res.success === false) {
        toast.error(res.message || 'Zurücksetzen fehlgeschlagen.');
        return;
      }
      toast.success('Simulator zurückgesetzt.');
    } catch (_) {
      // The visible half already happened — say that, rather than an error that
      // implies nothing did.
      toast('Simulator lokal zurückgesetzt — der Roboter-Dienst hat nicht geantwortet.',
        { icon: toastIcon('info') });
    } finally {
      setResetting(false);
    }
  }, [resetting, workflowRunning, rosbridgeUrl]);

  // ---- No-go zone editing (Phase-4) ----------------------------------------
  // Leaving zone mode (or losing the start corner) drops any in-progress draft.
  useEffect(() => {
    if (mode !== 'zone') {
      zoneStartRef.current = null;
      setZoneDraft(null);
    }
  }, [mode]);

  // Per-zone height-band edit (z0 = floor, z1 = ceiling), keyed by list index.
  const handleZoneHeight = useCallback(
    (index, which, value) => {
      if (!Number.isFinite(value)) return;
      emit({
        zones: zones.map((z, i) => {
          if (i !== index) return z;
          const min = Array.isArray(z.min) ? [...z.min] : [0, 0, 0];
          const max = Array.isArray(z.max) ? [...z.max] : [0, 0, 0];
          // Preserve min[2] <= max[2] so a student typing „von" > „bis" doesn't
          // produce min[2] > max[2] — the server normalizes it but the cloud
          // validator REJECTS it on save (400), failing the whole sim_scene save.
          if (which === 'z0') min[2] = round3(Math.min(value, max[2]));
          else max[2] = round3(Math.max(value, min[2]));
          return { ...z, min, max };
        }),
      });
    },
    [zones, emit],
  );

  const handleZoneDelete = useCallback(
    (index) => {
      emit({ zones: zones.filter((_, i) => i !== index) });
    },
    [zones, emit],
  );

  // Combined SVG pointer handlers. In object mode they delegate to the existing
  // place/drag handlers; in zone mode they draw a drag-rectangle.
  const handleSvgPointerDown = useCallback(
    (e) => {
      if (mode === 'ziel') {
        if (!canCreateZiel) return;
        const base = eventToBase(e);
        if (!base) return;
        // Clamped to the VIEW window only — NOT the reach annulus: an unreachable
        // Ziel is allowed, and the preview / the run start report it.
        const x = clampRange(base.x, view.minX, view.maxX);
        const y = clampRange(base.y, view.minY, view.maxY);
        onCreateDestination({ x: round4(x), y: round4(y) });
        return;
      }
      if (mode === 'zone') {
        const base = eventToBase(e);
        if (!base) return;
        const x = clampRange(base.x, view.minX, view.maxX);
        const y = clampRange(base.y, view.minY, view.maxY);
        zoneStartRef.current = { x, y };
        setZoneDraft({ x0: x, y0: y, x1: x, y1: y });
        if (svgRef.current && typeof svgRef.current.setPointerCapture === 'function') {
          try { svgRef.current.setPointerCapture(e.pointerId); } catch (_) { /* ignore */ }
        }
        return;
      }
      handlePlace(e);
    },
    [mode, eventToBase, handlePlace, canCreateZiel, onCreateDestination, view],
  );

  const handleSvgPointerMove = useCallback(
    (e) => {
      if (mode === 'zone') {
        if (!zoneStartRef.current) return;
        const base = eventToBase(e);
        if (!base) return;
        const x = clampRange(base.x, view.minX, view.maxX);
        const y = clampRange(base.y, view.minY, view.maxY);
        setZoneDraft((d) => (d ? { ...d, x1: x, y1: y } : d));
        return;
      }
      handlePointerMove(e);
    },
    [mode, eventToBase, handlePointerMove, view],
  );

  const handleSvgPointerUp = useCallback(() => {
    if (mode === 'zone') {
      const draft = zoneDraft;
      zoneStartRef.current = null;
      setZoneDraft(null);
      if (!draft) return;
      const x0 = Math.min(draft.x0, draft.x1);
      const x1 = Math.max(draft.x0, draft.x1);
      const y0 = Math.min(draft.y0, draft.y1);
      const y1 = Math.max(draft.y0, draft.y1);
      // Ignore a click / tiny drag — no accidental zero-size zone.
      if (x1 - x0 < MIN_ZONE_M || y1 - y0 < MIN_ZONE_M) return;
      const zone = {
        min: [round3(x0), round3(y0), ZONE_Z0_DEFAULT],
        max: [round3(x1), round3(y1), round3(ZONE_Z1_DEFAULT)],
      };
      emit({ zones: [...zones, zone] });
      return;
    }
    handlePointerUp();
  }, [mode, zoneDraft, zones, emit, handlePointerUp]);

  // Grasp-attach geometry. Stable callback (reads refs) so UrdfTwin's
  // onEndEffector prop identity never churns.
  const handleEndEffector = useCallback(({ x, y, gripper }) => {
    // Only a RUNNING program may grab anything. /sim/joint_states keeps ticking
    // at 2 Hz between runs (the heartbeat re-sending the last commanded pose), so
    // without this an arm parked with a closed gripper could re-capture a cube
    // the student had just dragged somewhere else — a phantom grasp with no
    // program behind it. The held effect above clears graspRef on the same edge.
    // Since the twin reports only a CHANGED drawn pose, those repeats no longer
    // reach here at all; this stays as the guarantee rather than the mechanism.
    //
    // Its REACHABLE window is narrow and worth stating plainly: the next line
    // hands the grasp to the server whenever /sim/objects has ever been heard,
    // so this gate only bites on an image that does not publish that topic, or
    // before the first sim run on one that does. It is cheap, and it is the
    // difference between "cannot happen" and "does not happen today".
    if (!runningRef.current) return;
    // FALLBACK ONLY. Once /sim/objects is live the server owns the grasp (see the
    // effect above); running both would let a local guess fight the runtime's
    // actual capture. Kept for an older server image that does not publish it.
    if (simSceneRef.current) return;
    if (typeof gripper !== 'number' || !Number.isFinite(gripper)) return;
    const g = graspRef.current;
    if (gripper < graspBandRef.current.close && !g.closed) {
      g.closed = true;
      if (heldRef.current === null) {
        let best = null;
        let bestD = CAPTURE_RADIUS_M;
        objectsRef.current.forEach((o) => {
          if (o.tag_id === undefined || o.tag_id === null) return;
          const d = Math.hypot((o.x || 0) - x, (o.y || 0) - y);
          if (d <= bestD) {
            bestD = d;
            best = o.tag_id;
          }
        });
        if (best !== null) {
          heldRef.current = best;
          setHeldObjectId(best);
        }
      }
    } else if (gripper > graspBandRef.current.open && g.closed) {
      g.closed = false;
      if (heldRef.current !== null) {
        heldRef.current = null;
        setHeldObjectId(null);
      }
    }
  }, []);

  const selected = objects.find((o) => o.tag_id === selectedId) || null;
  const selectedYawDeg = selected
    ? Math.round(((selected.yaw || 0) * 180) / Math.PI)
    : 0;

  // Live zone-draw preview rectangle in SVG pixels. baseToSvg flips both axes, so
  // take the min corner + |Δ| for the SVG <rect> origin/size.
  const draftRect = zoneDraft
    ? (() => {
        const a = baseToSvg(zoneDraft.x0, zoneDraft.y0, view);
        const b = baseToSvg(zoneDraft.x1, zoneDraft.y1, view);
        return {
          x: Math.min(a.px, b.px),
          y: Math.min(a.py, b.py),
          w: Math.abs(a.px - b.px),
          h: Math.abs(a.py - b.py),
        };
      })()
    : null;

  // The 2D editor's pieces (notice, palette, mode, table, selection, reset,
  // zones); editorBody below arranges them. The split stage's notice can be
  // closed (remembered on this PC by SimStage); the stack layout keeps it as
  // it always was.
  const canDismissIntro = isSplit && typeof onDismissIntro === 'function';
  // German notice: the simulator validates logic, not physics, and a Lernpfad
  // needs the real robot (owner decision Q5).
  const noticeEl = !(isSplit && introDismissed) ? (
    <div
      className={
        'rounded-md border border-blue-200 bg-blue-50 px-3 py-2 text-xs text-blue-800'
        + (canDismissIntro ? ' relative pr-8' : '')
      }
    >
      <strong>Test im Simulator.</strong> Hier prüfst du die Logik und
      Reihenfolge deines Programms — nicht die echte Physik des Greifens.
      Platziere Objekte auf dem Tisch und lass das Programm den virtuellen
      Roboter steuern.{' '}
      {/* Owner decision Q5: a Lernpfad needs the calibrated real rig, and the
          simulator says so here, in its own notice: part of the same text
          (inline, so it costs the fitted table at most one line), read with
          it by a screen reader, and closed with it. */}
      <span data-testid="sim-notice-tutorial">{DE.TUTORIAL_REAL_ONLY}</span>
      {canDismissIntro && (
        <button
          type="button"
          onClick={onDismissIntro}
          aria-label={LAYOUT_DE.SIM_HINT_CLOSE}
          title={LAYOUT_DE.SIM_HINT_CLOSE}
          className="absolute right-1.5 top-1.5 rounded p-0.5 text-blue-700 hover:bg-blue-100 focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500"
        >
          <Icon name="close" />
        </button>
      )}
    </div>
  ) : null;

  // Object palette
  const paletteRow = (
    <div className="flex flex-wrap items-center gap-1.5">
      <span className="st-lab text-xs text-[var(--ink-3)]">Objekt:</span>
      <span className="st-segs">
        {cat.map(([label, value]) => (
          <button
            key={value}
            type="button"
            onClick={() => setSelectedType(value)}
            aria-pressed={selectedType === value}
            className={
              'px-2.5 py-1 text-xs rounded-md border '
              + (selectedType === value
                ? 'bg-[var(--accent)] text-white border-[var(--accent)]'
                : 'bg-white text-[var(--ink-3)] border-[var(--line)] hover:bg-[var(--bg-sunk)]')
            }
          >
            {label}
          </button>
        ))}
      </span>
    </div>
  );

  // Editor mode toggle: place objects vs. draw a no-go Sperrzone.
  const modeRow = (
    <div className="flex flex-wrap items-center gap-1.5">
      <span className="st-lab text-xs text-[var(--ink-3)]">Modus:</span>
      <span className="st-segs">
        <button
          type="button"
          onClick={() => setMode('object')}
          aria-pressed={mode === 'object'}
          className={
            'px-2.5 py-1 text-xs rounded-md border '
            + (mode === 'object'
              ? 'bg-[var(--accent)] text-white border-[var(--accent)]'
              : 'bg-white text-[var(--ink-3)] border-[var(--line)] hover:bg-[var(--bg-sunk)]')
          }
        >
          Objekte platzieren
        </button>
        <button
          type="button"
          onClick={() => setMode('zone')}
          aria-pressed={mode === 'zone'}
          data-tone="zone"
          className={
            'px-2.5 py-1 text-xs rounded-md border '
            + (mode === 'zone'
              ? 'bg-red-500 text-white border-red-500'
              : 'bg-white text-red-700 border-red-200 hover:bg-red-50')
          }
        >
          Sperrzone zeichnen
        </button>
        {canCreateZiel && (
          <button
            type="button"
            onClick={() => setMode('ziel')}
            aria-pressed={mode === 'ziel'}
            data-tone="ziel"
            className={
              'px-2.5 py-1 text-xs rounded-md border '
              + (mode === 'ziel'
                ? 'bg-teal-600 text-white border-teal-600'
                : 'bg-white text-teal-700 border-teal-200 hover:bg-teal-50')
            }
          >
            {DE.SIM_MODE_ZIEL}
          </button>
        )}
      </span>
      {mode === 'ziel' && (
        <span className="text-xs text-[var(--ink-4)]">{DE.SIM_ZIEL_HINT}</span>
      )}
      {mode === 'zone' && (
        <span className="text-xs text-[var(--ink-4)]">
          Ziehe ein Rechteck auf — der Roboter fährt um Sperrzonen herum.
        </span>
      )}
    </div>
  );

  // 2D top-down table editor. In the split stage from md up the table is
  // FITTED into the area left to it (whole table visible); otherwise it
  // is full width and scrolls with the editor.
  const tableWrap = (
    <div
      ref={isSplit ? setTableWrapEl : undefined}
      className={
        isSplit
          ? 'st-table rounded-lg border border-[var(--line)] bg-white p-2 md:flex md:min-h-[120px] md:flex-1 md:items-center md:justify-center'
          : 'st-table rounded-lg border border-[var(--line)] bg-white p-2'
      }
    >
      <svg
        ref={svgRef}
        viewBox={`0 0 ${svgW} ${svgH}`}
        style={isSplit && fit ? { width: fit.w, height: fit.h } : undefined}
        className={
          (isSplit && fit ? 'block' : 'w-full h-auto')
          + ' rounded-md bg-[var(--bg-sunk)] touch-none cursor-crosshair'
        }
        onPointerDown={handleSvgPointerDown}
        onPointerMove={handleSvgPointerMove}
        onPointerUp={handleSvgPointerUp}
        onPointerLeave={handleSvgPointerUp}
        role="application"
        aria-label="Simulator-Tisch — Objekte, Sperrzonen und Ziele platzieren"
      >
        {/* The tower kit (tower_v1 only): the mat with its notch, under the
            zone; the plate and the tower's footprint (every oriented box seen
            from above, the bridge and both head boxes included) over it. */}
        {kit && (
          <path
            data-testid="fixture-mat"
            d={polygonPath(kit.mat, view)}
            fill={FIXTURE_MAT_FILL}
            stroke={FIXTURE_MAT_STROKE}
            strokeWidth="1"
          />
        )}
        {/* Reach shape (graspable ring, or the sector of an arm that
            reaches only part of the circle — the V1's ±90°; on the tower kit
            the printed work zone with the corner next to the tower cut out) */}
        {kit ? (
          <path
            data-testid="reach-zone"
            d={polygonPath(kit.zone, view)}
            fill="rgba(61,190,90,0.12)"
            stroke="#3DBE5A"
            strokeWidth="1"
            strokeDasharray="4 3"
          />
        ) : annulus.sector ? (
          <path
            data-testid="reach-sector"
            d={sectorPath(annulus)}
            fill="rgba(61,190,90,0.12)"
            stroke="#3DBE5A"
            strokeWidth="1"
            strokeDasharray="4 3"
          />
        ) : (
          <>
            <circle
              cx={originPx}
              cy={originPy}
              r={annulus.outer * PX_PER_M}
              fill="rgba(61,190,90,0.12)"
              stroke="#3DBE5A"
              strokeWidth="1"
              strokeDasharray="4 3"
            />
            <circle
              cx={originPx}
              cy={originPy}
              r={annulus.inner * PX_PER_M}
              fill="var(--bg-sunk)"
              stroke="#3DBE5A"
              strokeWidth="1"
              strokeDasharray="4 3"
            />
          </>
        )}
        {kit && (
          <>
            <path
              data-testid="fixture-plate"
              d={polygonPath([
                kit.plate[0], [kit.plate[1][0], kit.plate[0][1]],
                kit.plate[1], [kit.plate[0][0], kit.plate[1][1]],
              ], view)}
              fill={FIXTURE_PLATE_FILL}
              stroke={FIXTURE_STROKE}
              strokeWidth="1"
            />
            {kit.boxes.map((box) => (
              <path
                key={box.name}
                data-testid={`fixture-box-${box.name}`}
                d={polygonPath(boxFootprint(box), view)}
                fill={FIXTURE_TOWER_FILL}
                stroke={FIXTURE_STROKE}
                strokeWidth="0.75"
              />
            ))}
          </>
        )}
        {/* Robot base marker */}
        <circle cx={originPx} cy={originPy} r="4" fill="#4D4B47" />
        <text
          x={originPx + 7}
          y={originPy + 4}
          fontSize="9"
          fill="#4D4B47"
        >
          Roboter
        </text>

        {/* No-go zones (top-down footprint, drawn under the objects) */}
        {zones.map((z, i) => {
          if (!Array.isArray(z.min) || !Array.isArray(z.max)) return null;
          const a = baseToSvg(z.min[0], z.min[1], view);
          const b = baseToSvg(z.max[0], z.max[1], view);
          const x = Math.min(a.px, b.px);
          const y = Math.min(a.py, b.py);
          const w = Math.abs(a.px - b.px);
          const h = Math.abs(a.py - b.py);
          return (
            <g key={`zone-${i}`}>
              <rect
                x={x}
                y={y}
                width={w}
                height={h}
                fill={ZONE_FILL}
                stroke={ZONE_STROKE}
                strokeWidth="1.5"
                strokeDasharray="5 3"
              />
              <text x={x + 3} y={y + 11} fontSize="9" fill="#b91c1c">
                Sperrzone {i + 1}
              </text>
            </g>
          );
        })}

        {/* Live zone-draw preview */}
        {draftRect && (
          <rect
            x={draftRect.x}
            y={draftRect.y}
            width={draftRect.w}
            height={draftRect.h}
            fill={ZONE_DRAFT_FILL}
            stroke={ZONE_STROKE}
            strokeWidth="1.5"
            strokeDasharray="3 2"
            pointerEvents="none"
          />
        )}

        {/* Sammlung markers (Ziele / Positionen / variable points): after the
            zones, under the objects, and never a pointer target — a tap on a
            marker must reach the table like a tap anywhere else. */}
        {markerList.map((m) => {
          if (!m || !Number.isFinite(m.x) || !Number.isFinite(m.y)) return null;
          const { px, py } = baseToSvg(m.x, m.y, view);
          const color = MARKER_COLORS[m.kind] || MARKER_COLORS.pin;
          const grow = m.highlighted ? 2 : 0;
          const sw = m.highlighted ? 3 : 1.5;
          let glyph;
          if (m.kind === 'pose') {
            const s = 8 + grow;
            glyph = (
              <rect
                x={px - s / 2} y={py - s / 2} width={s} height={s}
                transform={`rotate(45 ${px} ${py})`}
                fill={color} stroke="#ffffff" strokeWidth={sw}
              />
            );
          } else if (m.kind === 'variable') {
            glyph = <circle cx={px} cy={py} r={5 + grow} fill="none" stroke={color} strokeWidth={sw + 1} />;
          } else {
            glyph = <circle cx={px} cy={py} r={5 + grow} fill={color} stroke="#ffffff" strokeWidth={sw} />;
          }
          return (
            <g
              key={`marker-${m.id}`}
              pointerEvents="none"
              data-marker-kind={m.kind}
              data-highlighted={m.highlighted ? 'true' : 'false'}
            >
              {glyph}
              <text x={px + 8 + grow} y={py + 3} fontSize="9" fill={color} fontWeight={m.highlighted ? 700 : 400}>
                {m.label}
              </text>
            </g>
          );
        })}

        {/* Placed objects */}
        {objects.map((o) => {
          const { px, py } = baseToSvg(o.x || 0, o.y || 0, view);
          const isSel = o.tag_id === selectedId;
          // Skip a row the 3D twin cannot key (UrdfTwin.simObjectKey returns
          // null without a tag_id, so it renders no mesh) -- otherwise the two
          // panes disagree about what exists AND React sees duplicate
          // `undefined` keys. Only reachable via a hand-edited/foreign
          // sim_scene: the cloud validator checks size and type, never shape.
          if (o.tag_id === undefined || o.tag_id === null) return null;
          const isHeld = o.tag_id === heldObjectId;
          // yaw direction in SVG: base dir (cosθ,sinθ) → svg (-sinθ,-cosθ).
          const yaw = o.yaw || 0;
          const lineLen = 14;
          const dx = -Math.sin(yaw) * lineLen;
          const dy = -Math.cos(yaw) * lineLen;
          // Per-type size + colour from the catalog (fallback amber cube), so the
          // 2D square matches the 3D box the same object renders as.
          const dims = catalogDims && catalogDims[o.type];
          const sizePx = dims && Number.isFinite(dims.width_m) && dims.width_m > 0
            ? dims.width_m * PX_PER_M
            : OBJECT_PX;
          const restFill = dims && typeof dims.color === 'string' && dims.color
            ? dims.color
            : SIM_OBJECT_COLOR_HEX;
          const fill = isHeld ? SIM_OBJECT_HELD_COLOR_HEX : restFill;
          // A saved object outside the reach shape is KEPT where it is (a load
          // never moves it) and marked: the arm cannot grasp it there (N6/N11).
          // A held object travels with the gripper and is never judged.
          // On the tower kit: outside the printed zone (D66).
          const unreachable = !isHeld && (kit
            ? !inZone(kit.spec, (o.x || 0) - kit.baseAxisX, o.y || 0)
            : !reachContains(annulus, o.x || 0, o.y || 0));
          return (
            <g
              key={o.tag_id}
              data-object-tag={o.tag_id}
              data-unreachable={unreachable ? 'true' : 'false'}
              onPointerDown={(e) => startDrag(e, o.tag_id)}
              className="cursor-grab"
            >
              {unreachable && (
                <circle
                  data-testid="unreachable-ring"
                  cx={px}
                  cy={py}
                  r={sizePx / 2 + 5}
                  fill="none"
                  stroke={ZONE_STROKE}
                  strokeWidth="1.5"
                  strokeDasharray="3 2"
                >
                  <title>{UNREACHABLE_TITLE_DE}</title>
                </circle>
              )}
              <rect
                x={px - sizePx / 2}
                y={py - sizePx / 2}
                width={sizePx}
                height={sizePx}
                transform={`rotate(${(-yaw * 180) / Math.PI} ${px} ${py})`}
                fill={fill}
                stroke={isSel ? '#1d4ed8' : '#92400e'}
                strokeWidth={isSel ? 2 : 1}
                rx="2"
              />
              <line
                x1={px}
                y1={py}
                x2={px + dx}
                y2={py + dy}
                stroke="#1f2937"
                strokeWidth="1.5"
              />
              <text x={px + 9} y={py - 9} fontSize="9" fill={unreachable ? '#b91c1c' : '#475569'}>
                {typeLabel(o.type)} #{o.tag_id}
                {unreachable ? ` ${UNREACHABLE_LABEL_DE}` : ''}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );

  // Selected-object controls, else how to place one. One slot: they replace
  // each other, so selecting an object barely moves the table.
  const slotGrow = wideSplit ? ' min-w-0 flex-1' : '';
  const selectionOrHelp = selected ? (
    <div className={`flex flex-wrap items-center gap-2 rounded-md border border-[var(--line)] bg-white px-3 py-2 text-xs${slotGrow}`}>
      <span className="text-[var(--ink-3)]">
        Ausgewählt: <strong>{typeLabel(selected.type)} #{selected.tag_id}</strong>
      </span>
      <label className="flex items-center gap-1.5">
        Drehung:
        <input
          type="range"
          min={-180}
          max={180}
          step={5}
          value={selectedYawDeg}
          onChange={(e) => handleYaw(Number(e.target.value))}
          aria-label="Drehung des Objekts"
        />
        <span className="w-10 text-right font-mono">{selectedYawDeg}°</span>
      </label>
      <button
        type="button"
        onClick={handleDelete}
        className="ml-auto px-2 py-1 rounded-md border border-red-200 text-red-700 hover:bg-red-50"
      >
        Löschen
      </button>
    </div>
  ) : (
    <p className={`st-simhelp text-xs text-[var(--ink-4)] px-1${slotGrow}`}>
      Objekt-Typ wählen, dann in die grüne Reichweite tippen, um es zu
      platzieren. Tippe ein Objekt an, um es zu drehen oder zu verschieben.
    </p>
  );

  // Always available — the state it clears (a latched grasp, a virtual arm
  // parked mid-program) exists precisely when the table is NOT empty of
  // meaning, and after a page reload there may be no objects yet.
  const resetButton = (
    <button
      type="button"
      onClick={handleSimReset}
      disabled={resetting || workflowRunning}
      title={workflowRunning
        ? 'Das Programm läuft noch — zuerst auf „Stopp" drücken.'
        : 'Stellt die Objekte an ihre Plätze zurück und fährt den virtuellen '
          + 'Arm in die Grundstellung.'}
      className="st-key st-simkey text-xs px-2 py-1 rounded-md border border-[var(--line)] text-[var(--ink-3)] hover:bg-[var(--bg-sunk)] disabled:opacity-50 disabled:cursor-not-allowed"
    >
      {resetting ? 'Wird zurückgesetzt …' : 'Simulator zurücksetzen'}
    </button>
  );

  const clearButton = objects.length > 0 ? (
    <button
      type="button"
      onClick={handleClear}
      className="st-key st-simkey text-xs px-2 py-1 rounded-md border border-[var(--line)] text-[var(--ink-3)] hover:bg-[var(--bg-sunk)]"
    >
      Tisch leeren
    </button>
  ) : null;

  // No-go zone list — per-zone height band + delete.
  const zoneList = zones.length > 0 ? (
    <div className="flex flex-col gap-1.5 rounded-md border border-red-200 bg-white px-3 py-2 text-xs">
      <span className="font-medium text-red-700">Sperrzonen</span>
      {zones.map((z, i) => {
        const z0 = Array.isArray(z.min) && typeof z.min[2] === 'number' ? z.min[2] : 0;
        const z1 = Array.isArray(z.max) && typeof z.max[2] === 'number' ? z.max[2] : 0;
        return (
          <div key={`zone-row-${i}`} className="flex flex-wrap items-center gap-2">
            <span className="text-[var(--ink-3)]">Zone {i + 1}</span>
            <label className="flex items-center gap-1">
              Höhe von:
              <input
                type="number"
                step={0.01}
                value={z0}
                onChange={(e) => handleZoneHeight(i, 'z0', Number(e.target.value))}
                className="w-16 rounded border border-[var(--line)] px-1 py-0.5 font-mono"
                aria-label={`Untere Höhe der Sperrzone ${i + 1}`}
              />
              m
            </label>
            <label className="flex items-center gap-1">
              bis:
              <input
                type="number"
                step={0.01}
                value={z1}
                onChange={(e) => handleZoneHeight(i, 'z1', Number(e.target.value))}
                className="w-16 rounded border border-[var(--line)] px-1 py-0.5 font-mono"
                aria-label={`Obere Höhe der Sperrzone ${i + 1}`}
              />
              m
            </label>
            <button
              type="button"
              onClick={() => handleZoneDelete(i)}
              className="ml-auto px-2 py-1 rounded-md border border-red-200 text-red-700 hover:bg-red-50"
            >
              Löschen
            </button>
          </div>
        );
      })}
    </div>
  ) : null;

  // The 2D editor body, shared by BOTH layouts so they never drift. A fragment
  // adds no DOM node: below md and in the stack layout the pieces keep the
  // order (and the markup) they always had. From
  // md up the split stage's column is short and wide and the fitted table
  // gets only the height its siblings leave (verification round 1, F3: 165 ×
  // 102 px at 1366 × 768), so there the reset button joins the Objekt/Modus
  // row and „Tisch leeren" the help/selection slot under the table.
  const editorBody = wideSplit ? (
    <>
      {noticeEl}
      <div className="st-simrow flex flex-wrap items-center gap-x-4 gap-y-1.5">
        {paletteRow}
        {modeRow}
        <div className="ml-auto flex">{resetButton}</div>
      </div>
      {tableWrap}
      <div className="flex flex-wrap items-center gap-2">
        {selectionOrHelp}
        {clearButton}
      </div>
      {zoneList}
    </>
  ) : (
    <>
      {noticeEl}
      {paletteRow}
      {modeRow}
      {tableWrap}
      {selectionOrHelp}
      <div className="flex flex-wrap items-center gap-1.5">
        {resetButton}
        {clearButton}
      </div>
      {zoneList}
    </>
  );

  // The 3D virtual-arm pane. In split mode it fills the available height (no
  // aspect-video box); the stack className is byte-identical to the previous
  // single-layout markup. ONE UrdfTwin instance in both layouts → one WebGL
  // context + one /sim/joint_states subscription.
  // Split: below md the 3D pane keeps today's floor (220 px) and shares the
  // stage with the editor; from md up it takes the `--sim-split` share with a
  // 160 px floor.
  const previewClass = layout === 'split'
    ? 'st-sim3d relative w-full flex-1 min-h-[220px] md:min-h-[160px] md:[flex:var(--sim-split,0.4)_1_0px] '
      + 'rounded-lg overflow-hidden border border-white/10 bg-[#141210]'
    : 'st-sim3d relative w-full aspect-video rounded-lg overflow-hidden border border-white/10 bg-[#141210]';
  const preview = (
    <div className={previewClass}>
      <Suspense
        fallback={
          <div className="w-full h-full flex items-center justify-center text-[12px] text-white/70">
            3D-Vorschau wird geladen …
          </div>
        }
      >
        <UrdfTwin
          jointTopic={SIM_JOINT_TOPIC}
          jointThrottleMs={SIM_JOINT_THROTTLE_MS}
          objects={objects}
          zones={zones}
          showTable
          heldObjectId={heldObjectId}
          simPositions={simPositions}
          simEpoch={serverScene ? serverScene.epoch : 0}
          onEndEffector={handleEndEffector}
          catalogDims={catalogDims}
          showPath={showPath}
          pathClearToken={pathClearToken}
          showShadows={showShadows}
          showReach={showReach}
          markers={markerList}
          ghostJoints={ghostJoints}
          fixture={kit || undefined}
        />
      </Suspense>
    </div>
  );

  // SPLIT: 3D arm pane on top, the 2D editor below (scrolls if needed), and
  // from md up a divider between them. The column is the divider's parent and
  // so owns `--sim-split` (the 3D share). STACK (default): the previous
  // single-column DOM, byte-identical.
  if (layout === 'split') {
    return (
      // `gap-3` below md keeps today's spacing (the divider is hidden there);
      // from md up the divider and the editor's top padding space the panes.
      <div className="flex h-full flex-col gap-3 md:gap-0">
        {preview}
        <ResizeHandle
          orientation="horizontal"
          cssVar="--sim-split"
          unit="fraction"
          value={simSplit}
          defaultValue={SIM_SPLIT.default}
          bounds={(r) => ({
            min: r ? Math.max(SIM_SPLIT.min, SPLIT_3D_MIN_PX / r.height) : SIM_SPLIT.min,
            max: r ? Math.min(SIM_SPLIT.max, 1 - SPLIT_2D_MIN_PX / r.height) : SIM_SPLIT.max,
          })}
          fromPointer={(e, r) => (e.clientY - r.top) / r.height}
          growKey="ArrowDown"
          step={0.02}
          largeStep={0.1}
          label={LAYOUT_DE.SIM_SPLIT}
          valueText={(v) => fillLayout(LAYOUT_DE.VALUE_PERCENT, Math.round(v * 100))}
          onCommit={(v) => { setSimSplit(v); writeSimSplit(v); }}
        />
        <div className="st-simedit flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto md:min-h-[140px] md:gap-2 md:pt-2 md:[flex:calc(1_-_var(--sim-split,0.4))_1_0px]">
          {editorBody}
        </div>
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-3">
      {editorBody}
      {preview}
    </div>
  );
}

export default SimScene;
