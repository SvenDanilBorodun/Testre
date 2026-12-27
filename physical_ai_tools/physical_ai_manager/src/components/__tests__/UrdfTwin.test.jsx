// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// Wire-contract lock for the 3D follower twin (PR-7). jsdom has no WebGL, so
// three.js + urdf-loader are mocked to no-ops; what we actually assert is the
// rosbridge contract the real arm depends on:
//   * subscribes to the BARE GLOBAL topic /joint_states,
//   * messageType sensor_msgs/msg/JointState (the /msg/ wire form this app uses),
//   * throttle_rate 30 ms / queue_length 1 (~30 Hz: dense enough to interpolate,
//     a third of the real arm's 100 Hz), and a caller-chosen rate via
//     jointThrottleMs (the simulator stage),
//   * a delivered JointState maps msg.name[i] -> msg.position[i] onto the
//     robot via setJointValue for the 6 follower joints, and ignores unknowns —
//     the FIRST sample at once, later ones blended in over the next frames.
//
// Mock idiom mirrors ImageGridCell.test.js: vi.mock() is hoisted above imports,
// and the `mock*`-prefixed factory vars are exempt from the TDZ guard.

import React from 'react';
import { render, screen, waitFor, act, cleanup } from '@testing-library/react';
import UrdfTwin from '../UrdfTwin';
import { noteRosConnected } from '../../utils/rosConnectionGeneration';
import { fixtureLayout } from '../Workshop/simConstants';
import sceneFixture from '../Workshop/fixture/sceneFixture.json';
import { SUCHER_HEMI_GROUND, SUCHER_LINK_COLOR, SUCHER_LINK_METALNESS } from '../sucher/twinPalette';

// --- react-redux: selector-aware stub over a mutable module-level state. ---
let mockState;
vi.mock('react-redux', () => ({
  __esModule: true,
  useSelector: (sel) => sel(mockState),
}));

// --- rosbridge connection manager: resolve a dummy ros handle. ---
vi.mock('../../utils/rosConnectionManager', () => ({
  __esModule: true,
  default: { getConnection: vi.fn(() => Promise.resolve({ rosHandle: true })) },
}));

// --- roslib Topic: capture constructor opts + the subscribe callback. ---
const mockTopicCtor = vi.fn();
const mockSubscribe = vi.fn();
const mockUnsubscribe = vi.fn();
vi.mock('roslib', () => ({
  __esModule: true,
  default: {
    Topic: function TopicMock(opts) {
      mockTopicCtor(opts);
      this.subscribe = mockSubscribe;
      this.unsubscribe = mockUnsubscribe;
    },
  },
}));

// --- urdf-loader: a fake URDFLoader that synchronously "loads" a robot whose
//     setJointValue records the joints the component applies. ---
const mockSetJointValue = vi.fn();
// URDF asset urls the loader was asked for (asserts urdf_asset_id → asset row).
const mockLoadUrls = [];
// Optional URDF-frame TCP for the world-frame yaw tests. When set, the mock link's
// getWorldPosition MODELS matrixWorld — it applies the robot's LIVE rotation (THREE
// Euler 'XYZ' with y=0 → R = Rx(x)·Rz(z)) to this point, so a yawed asset surfaces
// world-frame geometry through getWorldPosition exactly as the real link does. Left
// null by every other test, which keeps the raw mockEEWorld path-trail behaviour.
let mockTcpUrdf = null;
// A FRESH robot per URDF load, like the real loader: an asset change rebuilds the
// viewer, and the component has to put the current pose onto the NEW model rather
// than wait for the arm to move (UrdfTwin's `fresh` path). `mockRobot` always
// points at the newest one, so every existing assertion on it reads the robot of
// the render it just did; `mockRobots` keeps them all, and each records the joints
// IT was given.
function newMockRobot() {
  const robot = {
    rotation: { x: 0, z: 0 },
    // The tower kit's lift writes position.y (the fixture prop); nothing else does.
    position: { x: 0, y: 0, z: 0 },
    applied: [],
    setJointValue: (name, value) => {
      robot.applied.push([name, value]);
      return mockSetJointValue(name, value);
    },
    // Box3.setFromObject(robot) walks .traverse during framing.
    traverse: () => {},
    // Ghost arm: urdf-loader's URDFRobot.copy under clone(true).
    clone: vi.fn(() => {
      const ghost = newMockGhost();
      mockGhosts.push(ghost);
      return ghost;
    }),
    // Phase-5: the path trail reads links.end_effector_link.getWorldPosition; the
    // frame triads parent an AxesHelper onto links.link0 + links.end_effector_link.
    // Only exercised when showPath/showFrames are true (the default tests never
    // touch this, so they are unaffected).
    links: {
      link0: { add: () => {} },
      end_effector_link: {
        add: () => {},
        // The grab path re-parents the held mesh here. Real three.js `attach`
        // preserves the world transform (no move), so the stub records and does
        // not touch .position -- a test asserting the mesh sits on the jaws can
        // only pass if the component positioned it.
        attach(child) {
          attachLog.push({ parent: 'ee', child });
          if (child) child.__parent = 'ee';
        },
        // Write the test-controlled TCP world position into the target vector so
        // appendPathPoint / emitEndEffector see real numeric coords (the original
        // `(v) => v` returned a coord-less Vector3, which appendPathPoint rejects,
        // so the path never accumulated). Returns the same vector for the callers
        // that read .x/.y/.z off it. When mockTcpUrdf is set, model matrixWorld by
        // rotating that URDF-frame point through the robot's live rotation instead.
        getWorldPosition: (v) => {
          if (v && typeof v.set === 'function') {
            if (mockTcpUrdf) {
              const r = robot.rotation;
              const cx = Math.cos(r.x || 0);
              const sx = Math.sin(r.x || 0);
              const cz = Math.cos(r.z || 0);
              const sz = Math.sin(r.z || 0);
              // Rz first, then Rx (THREE order 'XYZ' with y=0: R = Rx·Rz).
              const rx = cz * mockTcpUrdf.x - sz * mockTcpUrdf.y;
              const ry = sz * mockTcpUrdf.x + cz * mockTcpUrdf.y;
              const rz = mockTcpUrdf.z;
              v.set(rx, cx * ry - sx * rz, sx * ry + cx * rz);
            } else {
              v.set(mockEEWorld.x, mockEEWorld.y, mockEEWorld.z);
            }
          }
          return v;
        },
      },
    },
  };
  return robot;
}
const mockRobots = [];
let mockRobot = newMockRobot();

// Phase-5 constructor spies — assert the path line + frame triads are built ONLY
// when their props are enabled (the default tests never construct these).
const mockGroupCtor = vi.fn();
const mockGroupInstances = [];
// Sammlung marker primitives: every construction as {type, args, obj}, so a test
// can assert which glyph was built and whether its dispose() ran.
const mockMarkerPrims = [];
function mockMarkerPrim(type, args) {
  const obj = { type, dispose: vi.fn() };
  mockMarkerPrims.push({ type, args, obj });
  return obj;
}
const mockLineCtor = vi.fn();
const mockAxesCtor = vi.fn();
// Sim-stage spies — assert the catalog-sized boxes, the reach ring, and the
// per-type object material colour. All stay uncalled for the default-prop call.
const mockBoxGeometryCtor = vi.fn();
const mockRingGeometryCtor = vi.fn();
const mockShapeGeometryCtor = vi.fn();
const mockStandardMaterialCtor = vi.fn(); // captures the opts (incl. color)
// Every MeshStandardMaterial instance (each with a dispose spy) and every
// scene.add / scene.remove, so the ghost-arm tests can prove exactly which
// material was freed and that the clone left the scene.
const mockStandardMaterials = [];
// Every MeshBasicMaterial (markers, halo, ring, table edges …) with its opts.
const mockBasicMaterials = [];
const mockSceneOps = [];
// The scenes built, the Color constructor values and the GridHelper arguments,
// for the screen-palette tests (web vs „Sucher").
const mockScenes = [];
const mockColorCtor = vi.fn();
const mockGridCtor = vi.fn();
// Ghost arm: each robot.clone(true) result. Its traverse visits two arm meshes
// (sharing spied geometries), a held sim object and an „Achsen" triad — the
// last two hang under a link and must be detached from the clone.
const mockGhosts = [];
function newMockGhost() {
  const link = { remove: vi.fn() };
  const mesh = (i) => ({
    isMesh: true, userData: {}, castShadow: true, receiveShadow: true,
    geometry: { dispose: vi.fn(), id: `geo${i}` }, material: { dispose: vi.fn() },
  });
  const ghost = {
    rotation: { x: 0, z: 0 },
    link,
    meshes: [mesh(0), mesh(1)],
    held: { isMesh: true, userData: { simId: 7 }, parent: link, material: { dispose: vi.fn() } },
    axes: { isLineSegments: true, userData: {}, parent: link },
    setJointValue: vi.fn(),
  };
  ghost.traverse = vi.fn((fn) => {
    fn(ghost);
    [...ghost.meshes, ghost.held, ghost.axes].forEach(fn);
  });
  return ghost;
}
// material.color.set spy shared by every MeshStandardMaterial — the held-release
// tests assert the release recolor value (grab/release recolors go through
// setMeshColor → material.color.set).
const mockColorSet = vi.fn();
// Every constructed Mesh, so the release tests can find the sim object's mesh
// (by userData.simId) and assert the snap-to-table height.
const mockMeshInstances = [];
// The captured WebGLRenderer instance so the shadow-map flag can be asserted.
let mockRenderer = null;
// Every scene.attach / link.attach re-parent, in order. Real three.js `attach`
// PRESERVES the world transform (it does not move the object), so these tests can
// only pass if the component itself positions the mesh — which is exactly the
// property the old no-op stub could not check.
const attachLog = [];
// Path-trail internals: a setDrawRange spy + the captured path BufferGeometry let
// the extended tests assert the draw range advances (append) and resets (clear).
const mockSetDrawRange = vi.fn();
let mockPathGeometry = null;
let mockPrevPathGeometry = null;
// Drop lines of highlighted Positions: { points, geometry } per setFromPoints.
const mockDropLines = [];
// Test-controlled end-effector world position, written into the target vector by
// the mock robot's getWorldPosition so appendPathPoint sees real numeric coords.
const mockEEWorld = { x: 0, y: 0, z: 0 };
// Every STLLoader.load() the component issued, each with a finish() that lands
// the geometry — the async-mesh arrival the render-invalidation fix hangs off.
const mockStlLoads = [];
// Whatever loadMeshCb handed back to urdf-loader's `done` (one entry per mesh).
const mockMeshDone = [];
// The URDF's own <material>: the real urdf-loader assigns it to a mesh inside
// `done` (URDFLoader.js, loadMeshCb callback), so the mock does too.
const MOCK_URDF_MATERIAL = { urdfMaterial: true, dispose: () => {} };
// The HemisphereLight constructor args, for the palette tests (web vs Sucher).
const mockHemiCtor = vi.fn();
// What the mock renderer's getContext() returns (D30): null = no context; else
// a fake GL whose unmasked renderer is `mockGlRendererName`.
let mockGlRendererName = null;
function mockGlContext() {
  if (mockGlRendererName === null) return null;
  return {
    RENDERER: 0x1f01,
    getExtension: (name) => (name === 'WEBGL_debug_renderer_info' ? { UNMASKED_RENDERER_WEBGL: 0x9246 } : null),
    getParameter: (p) => (p === 0x9246 ? mockGlRendererName : 'WebKit WebGL'),
    readPixels: mockReadPixels,
  };
}
// Mesh paths whose fetch ANOTHER twin already started: three's FileLoader joins
// such a request without calling the manager's itemStart/itemEnd (R0-9), so the
// STLLoader mock skips both for them.
const mockCoalescedPaths = new Set();
// renderer.render calls — the render-on-demand loop's only observable output.
const mockRender = vi.fn();
const mockSetPixelRatio = vi.fn();
// The pixel that is read to wait for a picture: how long the picture took is the test's.
const mockReadPixels = vi.fn();
// camera.position.set calls — frameRobot's observable output.
const mockCameraPositionSet = vi.fn();
// OrbitControls listeners by event type, so a test can fire 'start' (= the
// student grabbed the camera).
const mockControlListeners = {};
// How many <mesh> elements the fake URDF declares. The real assets have 8 (OMX)
// and 9 (V1) visual meshes. TWO is the minimum that separates the two invalidation paths:
// with one mesh, finishing it also closes the last LoadingManager item, so
// `manager.onLoad` alone satisfied every assertion and the per-mesh
// `needsRender` could be deleted with the whole suite still green (measured).
const MOCK_URDF_MESH_COUNT = 2;
vi.mock('urdf-loader', () => ({
  __esModule: true,
  default: function URDFLoaderMock(manager) {
    this.manager = manager || null;
    this.loadMeshCb = null;
    this.load = (url, onComplete) => {
      // Record which asset url was requested (urdf_asset_id → URDF_ASSETS row).
      mockLoadUrls.push(url);
      // MODEL THE REAL LOADER'S ORDER, which is the defect this file exists to
      // fence (URDFLoader.js:113-116): onComplete fires the instant parse()
      // returns, and parse() only KICKS OFF an async fetch per mesh. So the
      // robot handed to onComplete has no geometry, and the meshes land later —
      // through loadMeshCb, which the old mock never called at all, leaving the
      // entire async-mesh path untested.
      if (this.manager) this.manager.itemStart(url);
      mockRobot = newMockRobot();
      mockRobots.push(mockRobot);
      onComplete(mockRobot);
      for (let i = 0; i < MOCK_URDF_MESH_COUNT; i += 1) {
        if (typeof this.loadMeshCb === 'function') {
          this.loadMeshCb(`mesh${i}.stl`, this.manager, (obj) => {
            if (obj && obj.geometry !== undefined) obj.material = MOCK_URDF_MATERIAL;
            mockMeshDone.push(obj);
          });
        }
      }
      if (this.manager) this.manager.itemEnd(url);
    };
  },
}));

// --- three: only the symbols UrdfTwin constructs. All are inert no-ops; the
//     test never renders WebGL. ---
vi.mock('three', () => {
  class Vector3 {
    // Additive: real .x/.y/.z storage + set/copy/sub/length so the path-trail
    // code path (getWorldPosition(target) -> distance gate -> buffer write) runs.
    // Box3.getCenter/getSize (used by frameRobot) only read these through no-op
    // setters, so the existing tests are unaffected.
    constructor(x = 0, y = 0, z = 0) {
      this.x = x; this.y = y; this.z = z;
    }
    set(x = 0, y = 0, z = 0) {
      this.x = x; this.y = y; this.z = z; return this;
    }
    copy(o) {
      if (o) { this.x = o.x; this.y = o.y; this.z = o.z; }
      return this;
    }
    sub(o) {
      if (o) { this.x -= o.x; this.y -= o.y; this.z -= o.z; }
      return this;
    }
    length() {
      return Math.sqrt(this.x * this.x + this.y * this.y + this.z * this.z);
    }
  }
  class Box3 {
    setFromObject() { return this; }
    isEmpty() { return false; }
    getCenter() { return new Vector3(); }
    getSize() { return { x: 0.3, y: 0.3, z: 0.3 }; }
  }
  const noopObj = (extra = {}) => ({
    add: () => {},
    position: { set: () => {} },
    dispose: () => {},
    addEventListener: () => {},
    ...extra,
  });
  return {
    __esModule: true,
    // `attach` is what the held-object grab/release paths re-parent through.
    // It used to be a NO-OP here, which is precisely why the release bug hid: the
    // only thing a test could observe was mesh.position.y (snapMeshToTable), so a
    // mesh left at the carry's x/z looked identical to one landed correctly. The
    // stub now records the re-parent and, like real three.js, PRESERVES the world
    // transform — i.e. it deliberately does NOT move the mesh — so a test that
    // wants the mesh in the right place has to prove the component put it there.
    Scene: function Scene() {
      const scene = noopObj({
        background: null,
        add: (child) => { mockSceneOps.push(['add', child]); },
        remove: (child) => { mockSceneOps.push(['remove', child]); },
        // Recorded (and still visiting nothing), so a test can prove the ghost
        // left the scene BEFORE the unmount's dispose traverse ran.
        traverse: () => { mockSceneOps.push(['traverse']); },
        attach(child) {
          attachLog.push({ parent: 'scene', child });
          if (child) child.__parent = 'scene';
        },
      });
      mockScenes.push(scene);
      return scene;
    },
    Color: function Color(value) { mockColorCtor(value); this.value = value; },
    PerspectiveCamera: function PerspectiveCamera() {
      // position.set is spied so the async-mesh tests can assert that frameRobot
      // runs AGAIN once real geometry exists (in production the onComplete call
      // hits an empty Box3 and early-returns, so it is the manager.onLoad repeat
      // that actually frames the arm).
      return noopObj({
        updateProjectionMatrix: () => {},
        aspect: 1,
        near: 0.1,
        far: 100,
        position: { set: mockCameraPositionSet },
      });
    },
    WebGLRenderer: function WebGLRenderer() {
      // Capture the instance + a shadowMap object so the sim-stage shadow test can
      // assert `showShadows` flips renderer.shadowMap.enabled (and the default
      // call leaves it false).
      mockRenderer = {
        setPixelRatio: mockSetPixelRatio,
        setSize: () => {},
        render: mockRender,
        dispose: () => {},
        shadowMap: { enabled: false, type: null },
        domElement: document.createElement('canvas'),
        getContext: () => mockGlContext(),
      };
      return mockRenderer;
    },
    HemisphereLight: function HemisphereLight(...args) { mockHemiCtor(...args); return noopObj(); },
    // The key light: a settable castShadow + a shadow object (mapSize.set + a
    // shadow camera) so the sim-stage shadow config path runs. Only touched when
    // showShadows is enabled.
    DirectionalLight: function DirectionalLight() {
      return noopObj({
        castShadow: false,
        shadow: {
          bias: 0,
          mapSize: { set: () => {} },
          camera: { updateProjectionMatrix: () => {} },
        },
      });
    },
    GridHelper: function GridHelper(...args) { mockGridCtor(...args); return noopObj(); },
    MeshStandardMaterial: function MeshStandardMaterial(opts) {
      // Capture the opts (incl. the per-type `color`) so the sim-stage tests can
      // assert an object used its catalog colour; color.set is the shared
      // mockColorSet spy so the grasp/release recolor values are assertable.
      mockStandardMaterialCtor(opts);
      const mat = { opts, color: { set: mockColorSet }, dispose: vi.fn() };
      mockStandardMaterials.push(mat);
      return mat;
    },
    MeshPhongMaterial: function MeshPhongMaterial() { return { dispose: () => {} }; },
    MeshBasicMaterial: function MeshBasicMaterial(opts) {
      const mat = { opts, color: { set: () => {} }, dispose: vi.fn() };
      mockBasicMaterials.push(mat);
      return mat;
    },
    Mesh: function Mesh(geometry, material) {
      // Rich enough for the sim-object/table/ring paths: userData bookkeeping, a
      // settable position (positionSimObject/snapMeshToTable write .y), rotation,
      // and shadow flags. Never constructed by the default-prop tests (objects/
      // table/zones/ring are all off there). Each instance is recorded so the
      // held-release tests can find a sim object's mesh via userData.simId.
      const mesh = {
        geometry,
        material,
        userData: {},
        position: {
          set(x = 0, y = 0, z = 0) { this.x = x; this.y = y; this.z = z; return this; },
          x: 0, y: 0, z: 0,
        },
        rotation: { set: () => {}, x: 0 },
        // The tower kit's oriented boxes take their rotation from a Matrix4.
        quaternion: { setFromRotationMatrix: vi.fn() },
        castShadow: false,
        receiveShadow: false,
        visible: true,
        parent: null,
        add: () => {},
        dispose: () => {},
      };
      mockMeshInstances.push(mesh);
      return mesh;
    },
    // Sim-object / zone / table / ring geometries. BoxGeometry + RingGeometry are
    // spied so the sim-stage tests can assert per-type sizes + the reach ring
    // bounds; all are inert no-ops otherwise.
    BoxGeometry: function BoxGeometry(w, h, d) {
      mockBoxGeometryCtor(w, h, d);
      return { dispose: () => {} };
    },
    PlaneGeometry: function PlaneGeometry() { return { dispose: () => {} }; },
    EdgesGeometry: function EdgesGeometry() { return { dispose: () => {} }; },
    RingGeometry: function RingGeometry(inner, outer, seg) {
      mockRingGeometryCtor(inner, outer, seg);
      return { dispose: () => {} };
    },
    LineSegments: function LineSegments(geometry, material) {
      return { geometry, material, position: { set: () => {} }, dispose: () => {} };
    },
    // three enum-ish constants the sim-stage paths reference.
    PCFSoftShadowMap: 1,
    DoubleSide: 2,
    // Phase-5 path-trail + frame-triad primitives (inert; constructed only when
    // showPath/showFrames are enabled).
    // A real child list + remove/traverse and recording position/scale setters,
    // so the Sammlung marker layer's diff (add, move, remove + dispose) is
    // observable. The path trail only ever add()s one line and flips `visible`.
    Group: function Group() {
      mockGroupCtor();
      const group = {
        visible: true,
        // `kids`, not `children`: testing-library's no-node-access lint reads any
        // `.children` as a DOM walk.
        kids: [],
        add(child) { this.kids.push(child); },
        remove(child) { this.kids = this.kids.filter((c) => c !== child); },
        traverse(fn) {
          fn(this);
          this.kids.forEach((c) => (typeof c.traverse === 'function' ? c.traverse(fn) : fn(c)));
        },
        position: { set: vi.fn() },
        scale: { set: vi.fn() },
        rotation: { x: 0 },
        userData: {},
        dispose: () => {},
        addEventListener: () => {},
      };
      mockGroupInstances.push(group);
      return group;
    },
    // Sammlung marker primitives — spied, inert, each with a dispose spy so the
    // marker tests can prove a replaced/removed marker freed its GPU objects.
    ConeGeometry: function ConeGeometry(...a) { return mockMarkerPrim('ConeGeometry', a); },
    SphereGeometry: function SphereGeometry(...a) { return mockMarkerPrim('SphereGeometry', a); },
    OctahedronGeometry: function OctahedronGeometry(...a) { return mockMarkerPrim('OctahedronGeometry', a); },
    TorusGeometry: function TorusGeometry(...a) { return mockMarkerPrim('TorusGeometry', a); },
    CanvasTexture: function CanvasTexture(...a) { return mockMarkerPrim('CanvasTexture', a); },
    SpriteMaterial: function SpriteMaterial(opts) {
      return Object.assign(mockMarkerPrim('SpriteMaterial', [opts]), { map: opts && opts.map });
    },
    Sprite: function Sprite(material) {
      return Object.assign(mockMarkerPrim('Sprite', [material]), {
        material,
        position: { set: vi.fn() },
        scale: { set: vi.fn() },
      });
    },
    BufferGeometry: function BufferGeometry() {
      // Capture the path geometry + spy its setDrawRange so the path-trail tests
      // can assert the draw range advances (append) and resets (clear). Only the
      // path layer constructs a BufferGeometry in UrdfTwin, so this is the path
      // line's geometry.
      const geo = {
        setAttribute: () => {},
        setDrawRange: mockSetDrawRange,
        attributes: { position: { needsUpdate: false } },
        dispose: () => {},
        // A highlighted Position's drop line is built from two points; it is
        // NOT the path line, so it does not replace mockPathGeometry.
        setFromPoints(points) {
          if (mockPathGeometry === geo) mockPathGeometry = mockPrevPathGeometry;
          mockDropLines.push({ points, geometry: geo });
          return geo;
        },
      };
      mockPrevPathGeometry = mockPathGeometry;
      mockPathGeometry = geo;
      return geo;
    },
    BufferAttribute: function BufferAttribute() { return {}; },
    LineBasicMaterial: function LineBasicMaterial() { return { dispose: () => {} }; },
    Line: function Line(geometry, material) {
      mockLineCtor();
      return { geometry, material, frustumCulled: true, visible: true };
    },
    AxesHelper: function AxesHelper() { mockAxesCtor(); return noopObj(); },
    // Faithful enough to be meaningful: real item counting, so onLoad fires at
    // the same moment three's does — when every tracked item (the URDF text AND
    // every STL) has ended. A no-op stub here would have let the fix's
    // frameRobot/shadow re-run go untested.
    LoadingManager: function LoadingManager() {
      this.itemsTotal = 0;
      this.itemsLoaded = 0;
      this.onLoad = null;
      this.itemStart = () => { this.itemsTotal += 1; };
      this.itemEnd = () => {
        this.itemsLoaded += 1;
        if (this.itemsLoaded === this.itemsTotal && typeof this.onLoad === 'function') {
          this.onLoad();
        }
      };
      this.itemError = () => {};
      this.resolveURL = (u) => u;
    },
    Box3,
    Vector3,
    // The tower kit (fixture prop): an oriented box's rotation, the zone's outline.
    Matrix4: function Matrix4() {
      this.elements = null;
      this.set = (...e) => { this.elements = e; return this; };
    },
    Shape: function Shape() {
      this.points = [];
      this.moveTo = (x, y) => { this.points.push([x, y]); return this; };
      this.lineTo = (x, y) => { this.points.push([x, y]); return this; };
      this.closePath = () => this;
    },
    ShapeGeometry: function ShapeGeometry(shape) {
      mockShapeGeometryCtor(shape);
      return { dispose: () => {} };
    },
  };
});
// viewPreset (Aufnahme 2.0): what the preset effect writes into the controls.
const mockTargetCopy = vi.fn();
const mockTargetSet = vi.fn();
const mockControlsUpdate = vi.fn(() => false);
vi.mock('three/examples/jsm/controls/OrbitControls', () => ({
  __esModule: true,
  OrbitControls: function OrbitControls() {
    return {
      enableDamping: false,
      dampingFactor: 0,
      target: { set: mockTargetSet, copy: mockTargetCopy },
      // Records handlers so a test can fire the real 'start' event (pointer-down
      // on the canvas) and assert the camera latch. `update: () => false` is the
      // at-rest return of the real control, which is what makes the render loop
      // idle and therefore what makes these tests mean anything.
      addEventListener: (type, fn) => {
        (mockControlListeners[type] || (mockControlListeners[type] = [])).push(fn);
      },
      update: mockControlsUpdate,
      dispose: () => {},
    };
  },
}));
vi.mock('three/examples/jsm/loaders/STLLoader', () => ({
  __esModule: true,
  STLLoader: function STLLoader(manager) {
    this.manager = manager || null;
    // Record instead of resolving. `finish()` replays what three's FileLoader
    // really does: run the onLoad callback, then close the manager item — which
    // is what makes LoadingManager.onLoad fire. Nothing resolves on its own, so
    // every test controls exactly when (and whether) geometry exists.
    this.load = (path, onLoad, onProgress, onError) => {
      const tracked = !mockCoalescedPaths.has(path);
      if (this.manager && tracked) this.manager.itemStart(path);
      const entry = {
        path,
        onLoad,
        onError,
        finish: (geometry = { dispose: () => {} }) => {
          if (typeof onLoad === 'function') onLoad(geometry);
          if (this.manager && tracked) this.manager.itemEnd(path);
        },
        fail: (err = new Error('404')) => {
          if (typeof onError === 'function') onError(err);
          if (this.manager && tracked) this.manager.itemEnd(path);
        },
      };
      mockStlLoads.push(entry);
    };
  },
}));

beforeEach(() => {
  mockTopicCtor.mockClear();
  mockSubscribe.mockClear();
  mockUnsubscribe.mockClear();
  mockSetJointValue.mockClear();
  mockGroupCtor.mockClear();
  mockGroupInstances.length = 0;
  mockMarkerPrims.length = 0;
  mockLineCtor.mockClear();
  mockAxesCtor.mockClear();
  mockBoxGeometryCtor.mockClear();
  mockRingGeometryCtor.mockClear();
  mockShapeGeometryCtor.mockClear();
  mockStandardMaterialCtor.mockClear();
  mockStandardMaterials.length = 0;
  mockBasicMaterials.length = 0;
  mockSceneOps.length = 0;
  mockScenes.length = 0;
  mockColorCtor.mockClear();
  mockGridCtor.mockClear();
  mockGhosts.length = 0;
  mockColorSet.mockClear();
  mockMeshInstances.length = 0;
  mockRenderer = null;
  attachLog.length = 0;
  mockSetDrawRange.mockClear();
  mockPathGeometry = null;
  mockPrevPathGeometry = null;
  mockDropLines.length = 0;
  mockEEWorld.x = 0;
  mockEEWorld.y = 0;
  mockEEWorld.z = 0;
  mockRobots.length = 0;
  mockRobot = newMockRobot();
  mockLoadUrls.length = 0;
  mockStlLoads.length = 0;
  mockMeshDone.length = 0;
  mockHemiCtor.mockClear();
  mockGlRendererName = null;
  mockCoalescedPaths.clear();
  mockRender.mockClear();
  mockSetPixelRatio.mockClear();
  mockReadPixels.mockReset();
  mockCameraPositionSet.mockClear();
  mockTargetCopy.mockClear();
  mockTargetSet.mockClear();
  mockControlsUpdate.mockClear();
  Object.keys(mockControlListeners).forEach((k) => delete mockControlListeners[k]);
  mockTcpUrdf = null;
  mockState = { ros: { rosbridgeUrl: 'ws://student-pc:9090', rosHost: 'student-pc' } };
});

describe('UrdfTwin — /joint_states wire contract', () => {
  test('subscribes to /joint_states with the JointState type + monitor throttle/queue', async () => {
    render(<UrdfTwin />);

    await waitFor(() => expect(mockTopicCtor).toHaveBeenCalledTimes(1));
    const opts = mockTopicCtor.mock.calls[0][0];
    expect(opts.name).toBe('/joint_states');
    expect(opts.messageType).toBe('sensor_msgs/msg/JointState');
    expect(opts.throttle_rate).toBe(30);
    expect(opts.queue_length).toBe(1);
    expect(mockSubscribe).toHaveBeenCalledTimes(1);
  });

  test('jointThrottleMs overrides the rate (the simulator stage passes its own)', async () => {
    render(<UrdfTwin jointTopic="/sim/joint_states" jointThrottleMs={20} />);
    await waitFor(() => expect(mockTopicCtor).toHaveBeenCalledTimes(1));
    const opts = mockTopicCtor.mock.calls[0][0];
    expect(opts.name).toBe('/sim/joint_states');
    expect(opts.throttle_rate).toBe(20);
    expect(opts.queue_length).toBe(1);
  });

  test('maps msg.name[i] -> msg.position[i] onto robot.setJointValue for the 6 follower joints', async () => {
    render(<UrdfTwin />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));

    const onMsg = mockSubscribe.mock.calls[0][0];
    act(() =>
      onMsg({
        name: ['joint1', 'joint2', 'joint3', 'joint4', 'joint5', 'gripper_joint_1'],
        position: [0.1, -0.2, 0.3, -0.4, 0.5, 0.6],
      })
    );

    expect(mockSetJointValue).toHaveBeenCalledWith('joint1', 0.1);
    expect(mockSetJointValue).toHaveBeenCalledWith('joint2', -0.2);
    expect(mockSetJointValue).toHaveBeenCalledWith('joint3', 0.3);
    expect(mockSetJointValue).toHaveBeenCalledWith('joint4', -0.4);
    expect(mockSetJointValue).toHaveBeenCalledWith('joint5', 0.5);
    expect(mockSetJointValue).toHaveBeenCalledWith('gripper_joint_1', 0.6);
    expect(mockSetJointValue).toHaveBeenCalledTimes(6);
  });

  test('ignores unknown joint names and non-finite positions', async () => {
    render(<UrdfTwin />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));

    const onMsg = mockSubscribe.mock.calls[0][0];
    act(() =>
      onMsg({
        // gripper_joint_2 is a URDF <mimic> (driven automatically) — must NOT be
        // applied directly; 'wrist_unknown' is not a follower joint; NaN guarded.
        name: ['joint1', 'gripper_joint_2', 'wrist_unknown', 'joint2'],
        position: [0.7, 1.0, 2.0, NaN],
      })
    );

    expect(mockSetJointValue).toHaveBeenCalledTimes(1);
    expect(mockSetJointValue).toHaveBeenCalledWith('joint1', 0.7);
  });

  test('shows the German "waiting for joint data" hint until the first message', async () => {
    render(<UrdfTwin />);
    // Before any message: the hint chip is visible.
    expect(screen.getByText('Wartet auf Gelenkdaten …')).toBeInTheDocument();

    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    const onMsg = mockSubscribe.mock.calls[0][0];
    act(() => onMsg({ name: ['joint1'], position: [0.1] }));

    // After the first message the hint disappears.
    await waitFor(() =>
      expect(screen.queryByText('Wartet auf Gelenkdaten …')).not.toBeInTheDocument()
    );
  });

  test('unsubscribes on unmount', async () => {
    const { unmount } = render(<UrdfTwin />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    unmount();
    expect(mockUnsubscribe).toHaveBeenCalledTimes(1);
  });

  test('does not subscribe when rosbridgeUrl is empty', async () => {
    mockState = { ros: { rosbridgeUrl: '', rosHost: '' } };
    render(<UrdfTwin />);
    // Give the async effect a tick; it must bail before constructing a Topic.
    await act(async () => { await Promise.resolve(); });
    expect(mockTopicCtor).not.toHaveBeenCalled();
  });

  // Phase-5 (3D-twin upgrade): the path trail + frame triads are OFF by default,
  // so the default tests above construct neither a Line nor an AxesHelper. With
  // both enabled, the new layers build AND the /joint_states wire contract still
  // holds (the new props never regress the core mirror).
  test('default props build no path Line / AxesHelper', async () => {
    render(<UrdfTwin />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    expect(mockLineCtor).not.toHaveBeenCalled();
    expect(mockAxesCtor).not.toHaveBeenCalled();
  });

  test('showPath + showFrames build the trail/triads and keep the joint mirror', async () => {
    render(<UrdfTwin showPath showFrames />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));

    // The cyan path Line and the base/TCP AxesHelpers were constructed.
    expect(mockLineCtor).toHaveBeenCalled();
    expect(mockAxesCtor).toHaveBeenCalled();

    // Subscription contract is unchanged by the new props.
    const opts = mockTopicCtor.mock.calls[0][0];
    expect(opts.name).toBe('/joint_states');
    expect(opts.messageType).toBe('sensor_msgs/msg/JointState');

    // A delivered message still maps the 6 follower joints (path accumulation
    // runs alongside but never interferes with the core mirror).
    const onMsg = mockSubscribe.mock.calls[0][0];
    act(() =>
      onMsg({
        name: ['joint1', 'joint2', 'joint3', 'joint4', 'joint5', 'gripper_joint_1'],
        position: [0.1, -0.2, 0.3, -0.4, 0.5, 0.6],
      })
    );
    expect(mockSetJointValue).toHaveBeenCalledTimes(6);
  });
});

// Phase-5 path-trail internals. The default UrdfTwin.test path test only asserts a
// Line/AxesHelper is CONSTRUCTED; appendPathPoint early-returned because the old
// Vector3 mock had no usable .x/.y/.z. With the extended Vector3 + the controllable
// getWorldPosition above, we can now drive distinct TCP positions and assert the
// path buffer actually progresses, and that a pathClearToken bump empties it.
describe('UrdfTwin — path trail accumulation (Phase-5)', () => {
  test('showPath: distinct TCP positions advance the draw range and flag needsUpdate', async () => {
    render(<UrdfTwin showPath />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    const onMsg = mockSubscribe.mock.calls[0][0];

    // The path Line + its BufferGeometry were built on mount (showPath on).
    expect(mockPathGeometry).not.toBeNull();
    // Ignore the setDrawRange(0,0) calls from the build + initial clear effects.
    mockSetDrawRange.mockClear();
    mockPathGeometry.attributes.position.needsUpdate = false;

    // First TCP world position. The FIRST sample lands on the model at once.
    mockEEWorld.x = 0.10; mockEEWorld.y = 0.20; mockEEWorld.z = 0.05;
    act(() => onMsg({ name: ['joint1'], position: [0.1] }));
    expect(mockSetDrawRange.mock.calls.map((c) => c[1])).toContain(1);

    // Second, ~7 cm away (well over PATH_MIN_MOVE_M = 1 mm) -> a second point,
    // once the interpolated pose reaches it (the render clock trails the data).
    mockEEWorld.x = 0.15; mockEEWorld.y = 0.25; mockEEWorld.z = 0.05;
    act(() => onMsg({ name: ['joint1'], position: [0.12] }));

    // The draw range grew 0 -> 1 -> 2 as the two distinct points were appended.
    await waitFor(() =>
      expect(mockSetDrawRange.mock.calls.map((c) => c[1])).toContain(2));
    // The geometry's position attribute was flagged for re-upload.
    expect(mockPathGeometry.attributes.position.needsUpdate).toBe(true);
  });

  test('showPath: a sub-millimetre move does NOT append a new point (distance gate)', async () => {
    render(<UrdfTwin showPath />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    const onMsg = mockSubscribe.mock.calls[0][0];

    // First point (state.last has no prior, so it is always appended).
    mockEEWorld.x = 0.20; mockEEWorld.y = 0.20; mockEEWorld.z = 0.20;
    act(() => onMsg({ name: ['joint1'], position: [0.1] }));
    mockSetDrawRange.mockClear();

    // The joint moves far enough to be DRAWN (5 mrad, over the 1 mrad render
    // dead-band) while the TCP moves 0.1 mm (< 1 mm) -> the pose is applied, and
    // it is the trail's distance gate that rejects the point.
    mockEEWorld.x = 0.2001;
    act(() => onMsg({ name: ['joint1'], position: [0.105] }));
    await waitFor(() => expect(mockSetJointValue).toHaveBeenCalledWith('joint1', 0.105));
    expect(mockSetDrawRange).not.toHaveBeenCalled();
  });

  test('bumping pathClearToken empties the trail (setDrawRange(0,0) + needsUpdate)', async () => {
    const { rerender } = render(<UrdfTwin showPath pathClearToken={0} />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    const onMsg = mockSubscribe.mock.calls[0][0];

    // Accumulate one point so there is something to clear.
    mockEEWorld.x = 0.30; mockEEWorld.y = 0.10; mockEEWorld.z = 0.0;
    act(() => onMsg({ name: ['joint1'], position: [0.1] }));

    mockSetDrawRange.mockClear();
    mockPathGeometry.attributes.position.needsUpdate = false;

    // Bump the clear token -> the clear effect re-runs and resets the buffer.
    rerender(<UrdfTwin showPath pathClearToken={1} />);

    expect(mockSetDrawRange).toHaveBeenCalledWith(0, 0);
    expect(mockPathGeometry.attributes.position.needsUpdate).toBe(true);
    // The mirror subscription is untouched by the clear (no re-subscribe).
    expect(mockSubscribe).toHaveBeenCalledTimes(1);
  });
});

// Sim-stage layer: catalog-sized/coloured objects, the reach ring, and soft
// shadows. All are additive + default-off — the default-prop tests above construct
// none of these primitives and never set a renderer shadow flag.
describe('UrdfTwin — sim-stage catalog objects / reach ring / shadows', () => {
  test('default props build no Box/Ring geometry and leave the shadow map off', async () => {
    render(<UrdfTwin />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    expect(mockBoxGeometryCtor).not.toHaveBeenCalled();
    expect(mockRingGeometryCtor).not.toHaveBeenCalled();
    expect(mockRenderer.shadowMap.enabled).toBe(false);
  });

  test('sim objects render per-type box dimensions + colour from catalogDims', async () => {
    render(
      <UrdfTwin
        objects={[{ type: 'wuerfel', tag_id: 20, x: 0.15, y: 0, yaw: 0 }]}
        catalogDims={{ wuerfel: { height_m: 0.05, width_m: 0.04, color: '#00ff00', max_instances: 2 } }}
      />
    );
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    // Box is width × height × width (footprint square, catalog height).
    expect(mockBoxGeometryCtor).toHaveBeenCalledWith(0.04, 0.05, 0.04);
    // One object material was built with the catalog colour.
    const colors = mockStandardMaterialCtor.mock.calls.map((c) => c[0] && c[0].color);
    expect(colors).toContain('#00ff00');
  });

  test('an object without catalog dims falls back to the amber cube', async () => {
    render(<UrdfTwin objects={[{ type: 'wuerfel', tag_id: 20, x: 0.15, y: 0, yaw: 0 }]} catalogDims={{}} />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    expect(mockBoxGeometryCtor).toHaveBeenCalledWith(0.03, 0.03, 0.03);
    const colors = mockStandardMaterialCtor.mock.calls.map((c) => c[0] && c[0].color);
    expect(colors).toContain('#f59e0b');
  });

  test('late-arriving catalogDims disposes+rebuilds an existing mesh at the new size', async () => {
    const objects = [{ type: 'wuerfel', tag_id: 20, x: 0.15, y: 0, yaw: 0 }];
    const { rerender } = render(<UrdfTwin objects={objects} catalogDims={{}} />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    // Built once with the fallback cube.
    expect(mockBoxGeometryCtor).toHaveBeenCalledWith(0.03, 0.03, 0.03);
    mockBoxGeometryCtor.mockClear();

    // Catalog arrives (async) with real dims -> the stale mesh is rebuilt.
    rerender(
      <UrdfTwin
        objects={objects}
        catalogDims={{ wuerfel: { height_m: 0.05, width_m: 0.04, color: '#00ff00', max_instances: 2 } }}
      />
    );
    expect(mockBoxGeometryCtor).toHaveBeenCalledWith(0.04, 0.05, 0.04);
  });

  test('a type change under a reused tag_id rebuilds the mesh at the new type size', async () => {
    const catalogDims = {
      wuerfel: { height_m: 0.03, width_m: 0.03, color: '#f59e0b', max_instances: 2 },
      kugel: { height_m: 0.06, width_m: 0.06, color: '#3b82f6', max_instances: 1 },
    };
    const { rerender } = render(
      <UrdfTwin objects={[{ type: 'wuerfel', tag_id: 20, x: 0.15, y: 0, yaw: 0 }]} catalogDims={catalogDims} />
    );
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    expect(mockBoxGeometryCtor).toHaveBeenCalledWith(0.03, 0.03, 0.03);
    mockBoxGeometryCtor.mockClear();

    // Same tag_id, different type (a re-hydrated workflow) -> dispose + rebuild.
    rerender(
      <UrdfTwin objects={[{ type: 'kugel', tag_id: 20, x: 0.15, y: 0, yaw: 0 }]} catalogDims={catalogDims} />
    );
    expect(mockBoxGeometryCtor).toHaveBeenCalledWith(0.06, 0.06, 0.06);
  });

  test('showReach builds the 0.10/0.28 ring and showShadows enables the renderer shadow map', async () => {
    render(
      <UrdfTwin
        showReach
        showShadows
        showTable
        objects={[{ type: 'wuerfel', tag_id: 20, x: 0.15, y: 0, yaw: 0 }]}
      />
    );
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    expect(mockRingGeometryCtor).toHaveBeenCalledWith(0.1, 0.28, 64);
    expect(mockRenderer.shadowMap.enabled).toBe(true);
  });
});

// The tower kit (spec 40 S8): the optional `fixture` prop (simConstants'
// fixtureLayout) stands the arm on its base plate — raised by the plate's
// lift, 7.2 mm — and draws the plate and the tower's nine oriented boxes (the
// bridge and both head boxes included); with showReach the printed zone with
// its cut replaces the ring. Absent, the twin is exactly what it was.
describe('UrdfTwin — the tower kit (fixture)', () => {
  const OMX = fixtureLayout({ urdf_asset_id: 'omx_f', arm_joints: 5 });
  const boxArgs = () => mockBoxGeometryCtor.mock.calls.map((c) => c.map((v) => Math.round(v * 1e6) / 1e6));

  test('without the fixture prop: the robot stays at the table, no plate, no tower, the ring as before', async () => {
    render(<UrdfTwin showReach />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    expect(mockRobot.position.y).toBe(0);
    expect(mockBoxGeometryCtor).not.toHaveBeenCalled();
    expect(mockShapeGeometryCtor).not.toHaveBeenCalled();
    expect(mockRingGeometryCtor).toHaveBeenCalledWith(0.1, 0.28, 64);
  });

  test('with it: the robot is raised by 7.2 mm and the plate and the nine tower boxes are drawn', async () => {
    expect(OMX.liftM).toBe(0.0072);
    render(<UrdfTwin fixture={OMX} />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    expect(mockRobot.position.y).toBe(0.0072);
    const args = boxArgs();
    // The plate: its outline, as thick as the lift.
    expect(args).toContainEqual([0.114, 0.1772, 0.0072]);
    // Every tower box at its full size (half extents doubled), the bridge and both head boxes included.
    for (const [name, , , half] of sceneFixture.constants.TOWER_OBB_F) {
      expect([name, args.some((a) => a.join() === half.map((h) => Math.round(2 * h * 1e6) / 1e6).join())])
        .toEqual([name, true]);
    }
    expect(OMX.boxes.map((b) => b.name)).toEqual(
      ['pad', 'socket', 'rib_a', 'rib_b', 'column', 'block', 'head', 'lens', 'bridge'],
    );
    expect(mockBoxGeometryCtor).toHaveBeenCalledTimes(10);
  });

  test('an oriented box takes its rows as its rotation and sits at its centre in the arm\'s frame', async () => {
    render(<UrdfTwin fixture={OMX} />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    const head = OMX.boxes.find((b) => b.name === 'head');
    const mesh = mockMeshInstances.find((m) => m.userData && m.userData.fixturePart === 'head');
    expect(mesh).toBeTruthy();
    expect([mesh.position.x, mesh.position.y, mesh.position.z]).toEqual(head.centre);
    const m4 = mesh.quaternion.setFromRotationMatrix.mock.calls[0][0];
    expect(m4.elements).toEqual([...head.rows[0], 0, ...head.rows[1], 0, ...head.rows[2], 0, 0, 0, 0, 1]);
    // The OMX's joint-1 axis sits 11.25 mm behind its base origin: the kit too.
    expect(head.centre[0]).toBeCloseTo(sceneFixture.constants.TOWER_OBB_F[6][1][0] - 0.01125, 12);
  });

  test('with showReach the zone with its cut is drawn instead of the ring', async () => {
    render(<UrdfTwin fixture={OMX} showReach />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    expect(mockRingGeometryCtor).not.toHaveBeenCalled();
    expect(mockShapeGeometryCtor).toHaveBeenCalledTimes(1);
    const shape = mockShapeGeometryCtor.mock.calls[0][0];
    expect(shape.points).toEqual(OMX.zone);
  });

  test('taking the fixture away puts the robot back on the table and removes the kit', async () => {
    const { rerender } = render(<UrdfTwin fixture={OMX} />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    expect(mockRobot.position.y).toBe(0.0072);
    rerender(<UrdfTwin />);
    expect(mockRobot.position.y).toBe(0);
    const kit = mockGroupInstances.find((g) => g.userData && g.userData.fixtureKit);
    expect(mockSceneOps).toContainEqual(['remove', kit]);
  });
});

// Held-object RELEASE (heldObjectId set → null): the release branch snaps the
// mesh to the table and restores its rest colour. The dims/colour must come
// from the LIVE catalogDims when the map knows the type — the mesh's
// build-time userData is frozen, and a catalog fetch resolving MID-CARRY (a
// held mesh is deliberately skipped by the objects-diff rebuild) previously
// left the release reading stale fallback values.
describe('UrdfTwin — held-object release snap/recolor', () => {
  const OBJECTS = [{ type: 'wuerfel', tag_id: 20, x: 0.15, y: 0, yaw: 0 }];
  const GREEN_DIMS = {
    wuerfel: { height_m: 0.05, width_m: 0.04, color: '#00ff00', max_instances: 2 },
  };
  const findObjectMesh = () =>
    mockMeshInstances.find((m) => m.userData && m.userData.simId === 20);

  test('release recolors with the object\'s OWN catalog colour — live catalogDims wins over stale build-time userData', async () => {
    // Build BEFORE the catalog resolves: fallback amber userData.
    const { rerender } = render(<UrdfTwin objects={OBJECTS} catalogDims={{}} />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    const mesh = findObjectMesh();
    expect(mesh).toBeTruthy();

    // Grab, then the catalog resolves MID-CARRY (the held mesh is skipped by
    // the objects-diff rebuild, so its userData stays amber/fallback-sized).
    rerender(<UrdfTwin objects={OBJECTS} catalogDims={{}} heldObjectId={20} />);
    rerender(<UrdfTwin objects={OBJECTS} catalogDims={GREEN_DIMS} heldObjectId={20} />);
    expect(findObjectMesh()).toBe(mesh); // not rebuilt while held
    mockColorSet.mockClear();

    // Release → the LIVE catalog colour + height, not the frozen userData.
    rerender(<UrdfTwin objects={OBJECTS} catalogDims={GREEN_DIMS} heldObjectId={null} />);
    expect(mockColorSet).toHaveBeenCalledWith('#00ff00');
    // snap-to-table used the live height (0.05 / 2), not the fallback 0.015.
    expect(mesh.position.y).toBeCloseTo(0.025, 6);
  });

  test('release falls back to the amber rest colour for an object without catalogDims', async () => {
    const { rerender } = render(<UrdfTwin objects={OBJECTS} catalogDims={{}} />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    const mesh = findObjectMesh();
    expect(mesh).toBeTruthy();

    rerender(<UrdfTwin objects={OBJECTS} catalogDims={{}} heldObjectId={20} />);
    mockColorSet.mockClear();

    rerender(<UrdfTwin objects={OBJECTS} catalogDims={{}} heldObjectId={null} />);
    expect(mockColorSet).toHaveBeenCalledWith('#f59e0b');
    // Fallback cube height (0.03 / 2).
    expect(mesh.position.y).toBeCloseTo(0.015, 6);
  });
});

// V1 profile (the 5-DOF Feetech claw arm). The capability manifest's
// urdf_asset_id selects the V1 URDF row; the V1's software WORLD frame is
// URDF·rotZ(π) (front = +x like the OMX, per v1_ik.py), so the URDF-native model
// is yawed π to render in the world frame the sim objects live in — OMX gets NO
// yaw. With the yaw baked into getWorldPosition, emitEndEffector surfaces WORLD
// coords by construction: a URDF TCP (x, y) reads back as (−x, −y). It is also
// the case that proves the seam is keyed on the ASSET ID and not on the joint
// COUNT: the V1 has 5 arm joints exactly like the OMX, so a count-based selector
// would silently load the OMX meshes for it.
describe('UrdfTwin — V1 profile asset + world-frame yaw', () => {
  const V1_CAPS = {
    urdf_asset_id: 'v1',
    arm_joints: 5,
    joint_names: ['joint1', 'joint2', 'joint3', 'joint4', 'joint5', 'RL_joint'],
  };
  const v1State = () => ({
    ros: { rosbridgeUrl: 'ws://student-pc:9090', rosHost: 'student-pc' },
    tasks: { taskStatus: { capabilities: V1_CAPS } },
  });

  test('an OMX manifest loads the omx URDF and applies NO yaw (byte-identical)', async () => {
    render(<UrdfTwin />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    expect(mockLoadUrls.some((u) => u.includes('/omx-urdf/omx_f.urdf'))).toBe(true);
    expect(mockRobot.rotation.z).toBe(0);
    expect(mockRobot.rotation.x).toBeCloseTo(-Math.PI / 2, 12);
  });

  test('a V1 manifest selects the V1 URDF asset and yaws the robot π', async () => {
    mockState = v1State();
    render(<UrdfTwin />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    expect(mockLoadUrls.some((u) => u.includes('/v1-urdf/v1.urdf'))).toBe(true);
    expect(mockLoadUrls.some((u) => u.includes('/omx-urdf/'))).toBe(false);
    expect(mockRobot.rotation.z).toBeCloseTo(Math.PI, 12);
    // The up-axis fix is unchanged; the yaw is ADDITIVE to it.
    expect(mockRobot.rotation.x).toBeCloseTo(-Math.PI / 2, 12);
  });

  test('emitEndEffector reports WORLD-frame coords on the yawed V1 asset (URDF (x,y) → (−x,−y))', async () => {
    mockState = v1State();
    // A known URDF-frame TCP; getWorldPosition models matrixWorld from the live rotation.
    mockTcpUrdf = { x: 0.15, y: 0.05, z: 0.20 };
    const onEE = vi.fn();
    render(<UrdfTwin onEndEffector={onEE} />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));

    const onMsg = mockSubscribe.mock.calls[0][0];
    act(() => onMsg({
      name: ['joint1', 'joint2', 'joint3', 'joint4', 'joint5', 'RL_joint'],
      position: [0, 0, 0, 0, 0, 0.5],
    }));

    expect(onEE).toHaveBeenCalled();
    const arg = onEE.mock.calls[onEE.mock.calls.length - 1][0];
    // World frame = URDF·rotZ(π): (x, y) surface negated; z (height) unchanged.
    expect(arg.x).toBeCloseTo(-0.15, 6);
    expect(arg.y).toBeCloseTo(-0.05, 6);
    expect(arg.z).toBeCloseTo(0.20, 6);
    // The gripper channel is read from the V1's RL_joint (the second blade,
    // LF_joint, is a URDF <mimic> urdf-loader drives itself).
    expect(arg.gripper).toBeCloseTo(0.5, 6);
    expect(mockSetJointValue).toHaveBeenCalledWith('RL_joint', 0.5);
    expect(mockSetJointValue).toHaveBeenCalledWith('joint5', 0);
  });

  test('the claw channel is read from RL_joint, not from a hardcoded name', async () => {
    mockState = v1State();
    const onEE = vi.fn();
    render(<UrdfTwin onEndEffector={onEE} />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));

    const onMsg = mockSubscribe.mock.calls[0][0];
    act(() => onMsg({
      name: ['joint1', 'joint2', 'joint3', 'joint4', 'joint5', 'RL_joint'],
      position: [0, 0.64, 1.48, 0.90, 0, 0.9],
    }));

    const arg = onEE.mock.calls[onEE.mock.calls.length - 1][0];
    expect(arg.gripper).toBeCloseTo(0.9, 6);
    expect(mockSetJointValue).toHaveBeenCalledWith('RL_joint', 0.9);
    expect(mockSetJointValue).toHaveBeenCalledWith('joint4', 0.90);
    // …and never the OMX gripper name, which the count-shaped bug would use.
    expect(mockSetJointValue).not.toHaveBeenCalledWith('gripper_joint_1', 0.9);
  });

  test('an un-yawed OMX asset emits the URDF/base frame unchanged (control)', async () => {
    mockTcpUrdf = { x: 0.15, y: 0.05, z: 0.20 };
    const onEE = vi.fn();
    render(<UrdfTwin onEndEffector={onEE} />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));

    const onMsg = mockSubscribe.mock.calls[0][0];
    act(() => onMsg({ name: ['joint1'], position: [0.1] }));

    const arg = onEE.mock.calls[onEE.mock.calls.length - 1][0];
    // No yaw → world == URDF: coords pass through unchanged.
    expect(arg.x).toBeCloseTo(0.15, 6);
    expect(arg.y).toBeCloseTo(0.05, 6);
    expect(arg.z).toBeCloseTo(0.20, 6);
  });
});

// ── Server-authoritative sim scene (/sim/objects) ───────────────────────────
// The twin used to run its OWN object model: SimScene guessed the grasp from a
// distance test and UrdfTwin then moved meshes the server never learned about,
// so after one pick-and-place the 3D pane and the 2D editor disagreed and the
// arm followed the editor. `simPositions` / `simEpoch` make the server the
// single source of truth.
//
// These tests are only meaningful because the three mock's `attach` PRESERVES
// the world transform, exactly like the real one — a no-op stub made a mesh
// stranded at the carry position indistinguishable from a correctly landed one.
describe('UrdfTwin — the server owns where sim objects are', () => {
  const OBJECTS = [{ type: 'wuerfel', tag_id: 20, x: 0.15, y: 0, yaw: 0 }];
  const findObjectMesh = () =>
    mockMeshInstances.find((m) => m.userData && m.userData.simId === 20);

  test('a released mesh lands on the SERVER\'s coordinates, not just snapped in Y', async () => {
    const { rerender } = render(<UrdfTwin objects={OBJECTS} />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    const mesh = findObjectMesh();
    expect(mesh).toBeTruthy();

    // Grab, carry (the server reports the object moving with the gripper), release.
    rerender(<UrdfTwin objects={OBJECTS} heldObjectId={20}
      simPositions={{ 20: { x: 0.15, y: 0, yaw: 0 } }} />);
    rerender(<UrdfTwin objects={OBJECTS} heldObjectId={20}
      simPositions={{ 20: { x: 0.12, y: 0.10, yaw: 0 } }} />);
    rerender(<UrdfTwin objects={OBJECTS} heldObjectId={null}
      simPositions={{ 20: { x: 0.12, y: 0.10, yaw: 0 } }} />);

    // base (x, y) -> viewer (x, ·, -y). The editor still says x=0.15,y=0; if the
    // component read THAT the cube would be back at its placement.
    expect(mesh.position.x).toBeCloseTo(0.12, 6);
    expect(mesh.position.z).toBeCloseTo(-0.10, 6);
    expect(mesh.__parent).toBe('scene');
  });

  test('a re-grasp re-seats the mesh on the jaws instead of inheriting a stale offset', async () => {
    const { rerender } = render(<UrdfTwin objects={OBJECTS} />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    const mesh = findObjectMesh();

    // First pick-and-place leaves the cube away from its placement.
    rerender(<UrdfTwin objects={OBJECTS} heldObjectId={20}
      simPositions={{ 20: { x: 0.15, y: 0, yaw: 0 } }} />);
    rerender(<UrdfTwin objects={OBJECTS} heldObjectId={null}
      simPositions={{ 20: { x: 0.12, y: 0.10, yaw: 0 } }} />);
    // Second grasp, at the cube's CURRENT place.
    rerender(<UrdfTwin objects={OBJECTS} heldObjectId={20}
      simPositions={{ 20: { x: 0.12, y: 0.10, yaw: 0 } }} />);

    expect(mesh.__parent).toBe('ee');
    expect(mesh.position.x).toBeCloseTo(0.12, 6);
    expect(mesh.position.z).toBeCloseTo(-0.10, 6);
    expect(attachLog.filter((a) => a.parent === 'ee')).toHaveLength(2);
  });

  test('a simEpoch bump repositions every mesh from the server scene', async () => {
    const { rerender } = render(<UrdfTwin objects={OBJECTS} simEpoch={1}
      simPositions={{ 20: { x: 0.12, y: 0.10, yaw: 0 } }} />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    const mesh = findObjectMesh();
    expect(mesh.position.x).toBeCloseTo(0.12, 6);

    // A new run: the server resets the scene to the placement and bumps the epoch.
    rerender(<UrdfTwin objects={OBJECTS} simEpoch={2}
      simPositions={{ 20: { x: 0.15, y: 0, yaw: 0 } }} />);
    expect(mesh.position.x).toBeCloseTo(0.15, 6);
    expect(mesh.position.z).toBeCloseTo(0, 6);
  });

  test('without simPositions the placement coordinates are used, exactly as before', async () => {
    render(<UrdfTwin objects={OBJECTS} />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    const mesh = findObjectMesh();
    expect(mesh.position.x).toBeCloseTo(0.15, 6);
    expect(mesh.position.z).toBeCloseTo(0, 6);
  });
});

// ---------------------------------------------------------------------------
// Async STL arrival — the render-on-demand invalidation contract.
//
// urdf-loader calls its onComplete the instant the URDF XML is parsed, while
// every <mesh> is still an in-flight fetch (URDFLoader.js:113-116). This
// renderer paints ON DEMAND, so the frame that onComplete dirtied paints an
// EMPTY robot, and unless something marks the frame dirty again when the meshes
// land, the pane stays black until the student drags the canvas. On the SIM twin
// there IS nothing else: /sim/joint_states does not exist until the first run.
//
// These tests are the fence. The mocks above deliberately do NOT resolve an STL
// on their own — each test lands the geometry itself, so the ordering is exact.
// ---------------------------------------------------------------------------

const nextFrame = () =>
  new Promise((resolve) => window.requestAnimationFrame(() => resolve()));

// Let the render-on-demand loop run a few frames and go quiet.
async function settleFrames(n = 4) {
  for (let i = 0; i < n; i += 1) {
    // eslint-disable-next-line no-await-in-loop
    await act(async () => { await nextFrame(); });
  }
}

describe('UrdfTwin — meshes that arrive AFTER the URDF callback', () => {
  async function mountAndWaitForMeshRequests(ui = <UrdfTwin />) {
    const utils = render(ui);
    await waitFor(() => expect(mockStlLoads.length).toBe(MOCK_URDF_MESH_COUNT));
    await waitFor(() => expect(mockRender).toHaveBeenCalled());
    return utils;
  }

  // Prove the loop is genuinely idle, and return the settled draw count. Without
  // this, "a render happened after the mesh landed" would also pass against a
  // loop that paints every frame regardless — i.e. against the bug.
  async function settledDrawCount() {
    await settleFrames();
    const idle = mockRender.mock.calls.length;
    await settleFrames();
    expect(mockRender.mock.calls.length).toBe(idle);
    return idle;
  }

  test('the FIRST mesh landing already re-paints — the arm appears progressively', async () => {
    await mountAndWaitForMeshRequests();
    const idle = await settledDrawCount();

    // Only ONE of the two meshes lands. The LoadingManager still has an open
    // item, so `manager.onLoad` has NOT fired: the only thing that can dirty the
    // frame here is the per-mesh invalidation inside loadMeshCb.
    await act(async () => { mockStlLoads[0].finish(); });
    await waitFor(() =>
      expect(mockRender.mock.calls.length).toBeGreaterThan(idle));
    expect(mockCameraPositionSet.mock.calls.length).toBe(1); // no framing yet
  });

  test('the LAST mesh landing re-paints too — manager.onLoad', async () => {
    await mountAndWaitForMeshRequests();
    await act(async () => { mockStlLoads[0].finish(); });
    const idle = await settledDrawCount();

    await act(async () => { mockStlLoads[1].finish(); });
    await waitFor(() =>
      expect(mockRender.mock.calls.length).toBeGreaterThan(idle));
  });

  test('every mesh reaches urdf-loader (the invalidation did not replace done())', async () => {
    await mountAndWaitForMeshRequests();
    await act(async () => { mockStlLoads.forEach((l) => l.finish()); });

    expect(mockMeshDone).toHaveLength(MOCK_URDF_MESH_COUNT);
    expect(mockMeshDone).toEqual(mockMeshInstances);
  });

  test('the camera is framed ONCE, and only after every mesh has landed', async () => {
    // Framing before the geometry exists is not a harmless no-op: on omx_f it
    // measures the 1 cm end-effector <box> primitive and over-zooms 37.8x, which
    // is why onComplete no longer frames at all. The baseline below is the mount
    // effect's own camera.position.set and nothing else.
    await mountAndWaitForMeshRequests();
    expect(mockCameraPositionSet.mock.calls.length).toBe(1);

    await act(async () => { mockStlLoads[0].finish(); });
    expect(mockCameraPositionSet.mock.calls.length).toBe(1);

    await act(async () => { mockStlLoads[1].finish(); });
    expect(mockCameraPositionSet.mock.calls.length).toBe(2);
  });

  test('a student who grabs the camera mid-load KEEPS their view', async () => {
    // The arm now paints progressively, so there is a real window in which a
    // student on a slow link can orbit before the last STL lands. OrbitControls
    // fires 'start' on pointer-down; the re-frame must yield to it.
    await mountAndWaitForMeshRequests();
    await act(async () => { mockStlLoads[0].finish(); });
    const framedBefore = mockCameraPositionSet.mock.calls.length;

    act(() => { (mockControlListeners.start || []).forEach((fn) => fn()); });
    await act(async () => { mockStlLoads[1].finish(); });

    expect(mockCameraPositionSet.mock.calls.length).toBe(framedBefore);
  });

  test('showShadows marks EVERY link mesh as a caster — none exist at onComplete', async () => {
    await mountAndWaitForMeshRequests(<UrdfTwin showShadows />);
    await act(async () => { mockStlLoads.forEach((l) => l.finish()); });

    expect(mockMeshInstances).toHaveLength(MOCK_URDF_MESH_COUNT);
    mockMeshInstances.forEach((m) => expect(m.castShadow).toBe(true));
  });

  test('without showShadows a link mesh casts nothing (control)', async () => {
    await mountAndWaitForMeshRequests();
    await act(async () => { mockStlLoads.forEach((l) => l.finish()); });

    expect(mockMeshInstances).toHaveLength(MOCK_URDF_MESH_COUNT);
    mockMeshInstances.forEach((m) => expect(m.castShadow).toBe(false));
  });

  // R0-9: the Startseite twin is still fetching the same STLs when Roboter
  // Studio mounts its own. three's FileLoader joins those requests without
  // telling THIS twin's LoadingManager, so its onLoad fires early — and the
  // framing must still wait for the mesh.
  test('a mesh whose fetch another twin started is waited for before framing', async () => {
    mockCoalescedPaths.add('mesh0.stl');
    render(<UrdfTwin />);
    await waitFor(() => expect(mockStlLoads.length).toBe(MOCK_URDF_MESH_COUNT));
    await act(async () => { await Promise.resolve(); });
    expect(mockCameraPositionSet.mock.calls.length).toBe(1);

    // The tracked mesh lands: the shared manager's onLoad fires now (it never
    // counted mesh0), but this twin still waits.
    await act(async () => { mockStlLoads[1].finish(); });
    expect(mockCameraPositionSet.mock.calls.length).toBe(1);

    await act(async () => { mockStlLoads[0].finish(); });
    expect(mockCameraPositionSet.mock.calls.length).toBe(2);
  });

  test('every mesh joined to another twin\'s fetch: framed only once they land', async () => {
    mockCoalescedPaths.add('mesh0.stl');
    mockCoalescedPaths.add('mesh1.stl');
    render(<UrdfTwin />);
    await waitFor(() => expect(mockStlLoads.length).toBe(MOCK_URDF_MESH_COUNT));
    await act(async () => { await Promise.resolve(); });
    expect(mockCameraPositionSet.mock.calls.length).toBe(1);
    await act(async () => { mockStlLoads.forEach((l) => l.finish()); });
    expect(mockCameraPositionSet.mock.calls.length).toBe(2);
  });

  test('a mesh that fails to load still lets the arm frame (an error is a callback too)', async () => {
    render(<UrdfTwin />);
    await waitFor(() => expect(mockStlLoads.length).toBe(MOCK_URDF_MESH_COUNT));
    await act(async () => { mockStlLoads[0].fail(); });
    expect(mockCameraPositionSet.mock.calls.length).toBe(1);
    await act(async () => { mockStlLoads[1].finish(); });
    expect(mockCameraPositionSet.mock.calls.length).toBe(2);
    expect(mockMeshDone).toHaveLength(2);
  });

  test('a mesh that resolves after unmount neither paints nor throws', async () => {
    const { unmount } = await mountAndWaitForMeshRequests();
    unmount();
    const after = mockRender.mock.calls.length;

    await act(async () => { mockStlLoads.forEach((l) => l.finish()); });
    await settleFrames();
    expect(mockRender.mock.calls.length).toBe(after);
  });
});

// ---------------------------------------------------------------------------
// „Wartet auf Gelenkdaten …" must be able to come BACK.
//
// `hasJointData` was a one-way latch — one setter, no false path, no timer — so
// a feed that died (rosbridge drop, node respawn, „Umgebung stoppen", the arm
// container recreated by the LeaderToggle) left the mesh frozen at its last pose
// under a GREEN liveness dot. The pane asserted liveness over a stale picture.
// ---------------------------------------------------------------------------

describe('UrdfTwin — the liveness chip is not a latch', () => {
  const WAITING = 'Wartet auf Gelenkdaten …';

  // The watchdog interval is created by the subscription effect at MOUNT, so the
  // fake clock has to be installed BEFORE render or the real timer is the one
  // that runs. That rules out `waitFor` here — it polls on setInterval, which is
  // faked — so the subscribe handshake is awaited by flushing microtasks
  // instead. `getConnection` resolves immediately (mocked above), and setTimeout
  // is deliberately NOT faked, so nothing else in the harness changes behaviour.
  async function mountWithFakeClock() {
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval', 'Date'] });
    vi.setSystemTime(new Date('2026-09-01T12:00:00Z'));
    render(<UrdfTwin />);
    for (let i = 0; i < 8 && mockSubscribe.mock.calls.length === 0; i += 1) {
      // eslint-disable-next-line no-await-in-loop
      await act(async () => { await Promise.resolve(); });
    }
    expect(mockSubscribe).toHaveBeenCalledTimes(1);
    return mockSubscribe.mock.calls[0][0];
  }

  afterEach(() => {
    vi.useRealTimers();
  });

  test('a silent feed returns the twin to „Wartet auf Gelenkdaten …"', async () => {
    const onMsg = await mountWithFakeClock();
    expect(screen.getByText(WAITING)).toBeInTheDocument();

    act(() => onMsg({ name: ['joint1'], position: [0.1] }));
    expect(screen.queryByText(WAITING)).not.toBeInTheDocument();

    act(() => { vi.advanceTimersByTime(4000); });
    expect(screen.getByText(WAITING)).toBeInTheDocument();
  });

  // Release 2.41.12: a reconnect opens a new ROSLIB.Ros, and a subscription of
  // the old one hears nothing: the twin said „Wartet auf Gelenkdaten …" over a
  // working arm until a tab switch remounted it.
  test('a new robot link subscribes again, and its joint states clear „Wartet …"', async () => {
    const onOld = await mountWithFakeClock();
    act(() => onOld({ name: ['joint1'], position: [0.1] }));
    act(() => { vi.advanceTimersByTime(4000); });
    expect(screen.getByText(WAITING)).toBeInTheDocument();
    await act(async () => { noteRosConnected(); });
    for (let i = 0; i < 8 && mockSubscribe.mock.calls.length < 2; i += 1) {
      // eslint-disable-next-line no-await-in-loop
      await act(async () => { await Promise.resolve(); });
    }
    expect(mockUnsubscribe).toHaveBeenCalledTimes(1);
    expect(mockSubscribe).toHaveBeenCalledTimes(2);
    act(() => mockSubscribe.mock.calls[1][0]({ name: ['joint1'], position: [0.2] }));
    expect(screen.queryByText(WAITING)).not.toBeInTheDocument();
  });

  test('a feed that keeps ticking never trips the watchdog', async () => {
    const onMsg = await mountWithFakeClock();
    act(() => onMsg({ name: ['joint1'], position: [0.1] }));

    // 10 s of a 2 Hz feed — the sim idle republish cadence, the slowest real one.
    for (let i = 0; i < 20; i += 1) {
      act(() => { vi.advanceTimersByTime(500); });
      act(() => onMsg({ name: ['joint1'], position: [0.1 + i] }));
    }
    expect(screen.queryByText(WAITING)).not.toBeInTheDocument();
  });

  test('the watchdog is torn down with the component', async () => {
    const onMsg = await mountWithFakeClock();
    act(() => onMsg({ name: ['joint1'], position: [0.1] }));
    const before = vi.getTimerCount();

    act(() => { cleanup(); });

    expect(vi.getTimerCount()).toBeLessThan(before);
  });
});

// ---------------------------------------------------------------------------
// Motion is INTERPOLATED on the publisher's stamps (2026-09-11).
//
// The twin used to setJointValue each message as it landed, so it moved in steps
// — 10 a second on the real arm, about two a second on the simulator, which sent
// each second of motion as one burst. It now blends between the two samples
// around a render clock that trails the data by 100 ms.
// ---------------------------------------------------------------------------

describe('UrdfTwin — the joint stream is blended, not snapped', () => {
  // The render loop reads performance.now(). A real clock makes "was an
  // intermediate pose drawn?" depend on whether this worker got an animation
  // frame inside a 100 ms window — it flaked under parallel test files. Here the
  // test owns the clock: a frame computes exactly the pose of `clock`.
  let clock;
  let nowSpy;
  beforeEach(() => {
    clock = 50_000;
    nowSpy = vi.spyOn(performance, 'now').mockImplementation(() => clock);
  });
  afterEach(() => {
    nowSpy.mockRestore();
  });

  const S = 1_700_000_000; // an epoch second for header stamps
  const stamped = (ms, names, position) => ({
    header: { stamp: { sec: S + Math.floor(ms / 1000), nanosec: (ms % 1000) * 1e6 } },
    name: names,
    position,
  });
  const joint1Values = () => mockSetJointValue.mock.calls
    .filter((c) => c[0] === 'joint1').map((c) => c[1]);
  // Advance the owned clock and let the render loop draw at that time.
  async function at(t) {
    clock = t;
    await settleFrames(2);
  }

  async function mountAndSubscribe(ui = <UrdfTwin />) {
    render(ui);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    return mockSubscribe.mock.calls[0][0];
  }

  test('a move between two samples is drawn THROUGH its intermediate poses', async () => {
    const onMsg = await mountAndSubscribe();
    // Both land at t = 50 000; the render clock sits 100 ms behind the newest
    // stamp, i.e. exactly on the first sample.
    act(() => onMsg(stamped(0, ['joint1'], [0.0])));
    act(() => onMsg(stamped(100, ['joint1'], [1.0])));
    await at(50_025);
    expect(joint1Values()[joint1Values().length - 1]).toBeCloseTo(0.25, 9);
    await at(50_060);
    expect(joint1Values()[joint1Values().length - 1]).toBeCloseTo(0.6, 9);
    await at(50_100);
    expect(joint1Values()[joint1Values().length - 1]).toBeCloseTo(1.0, 9);
    // …and in order: a blend never runs backwards.
    const seq = joint1Values();
    for (let i = 1; i < seq.length; i += 1) expect(seq[i]).toBeGreaterThanOrEqual(seq[i - 1]);
  });

  test('sub-milliradian changes are not re-applied frame by frame while blending', async () => {
    const onMsg = await mountAndSubscribe();
    act(() => onMsg(stamped(0, ['joint1', 'joint2'], [0.2, -0.4])));
    expect(mockSetJointValue).toHaveBeenCalledTimes(2);
    for (let i = 1; i <= 6; i += 1) {
      clock = 50_000 + 33 * i;
      // ±0.4 mrad — below the 1 mrad render dead-band — ending where it began.
      act(() => onMsg(stamped(33 * i, ['joint1', 'joint2'], [0.2 + (i % 2) * 4e-4, -0.4])));
      // eslint-disable-next-line no-await-in-loop
      await settleFrames(1);
    }
    await at(50_400);
    expect(mockSetJointValue).toHaveBeenCalledTimes(2);
  });

  test('a blend that ends inside the dead-band still LANDS exactly on the data', async () => {
    // The flake that found this: a frame at 90 % of a 5 mrad move applied
    // 0.1045; the last 0.5 mrad was under the dead-band, so the model rested
    // short of the newest sample for good.
    const onMsg = await mountAndSubscribe();
    act(() => onMsg(stamped(0, ['joint1'], [0.1])));
    clock = 50_040;
    act(() => onMsg(stamped(40, ['joint1'], [0.105])));
    await at(50_136);                    // render time 36 of 40: 90 % of the way
    expect(joint1Values()[joint1Values().length - 1]).toBeCloseTo(0.1045, 9);
    await at(50_200);                    // settled
    expect(joint1Values()[joint1Values().length - 1]).toBe(0.105);
  });

  test('a LIVE stream from a resting arm still lands exactly (it never stops sending)', async () => {
    // The real /joint_states never goes quiet, so "the stream settled" never
    // happens there; what matters is that the DATA stopped moving.
    const onMsg = await mountAndSubscribe();
    act(() => onMsg(stamped(0, ['joint1'], [0.1])));
    clock = 50_040;
    act(() => onMsg(stamped(40, ['joint1'], [0.105])));
    await at(50_136);                    // 90 % of the way: 0.1045 applied
    expect(joint1Values()[joint1Values().length - 1]).toBeCloseTo(0.1045, 9);
    for (let k = 1; k <= 4; k += 1) {    // the arm rests; samples keep coming
      clock = 50_040 + 33 * k;
      act(() => onMsg(stamped(40 + 33 * k, ['joint1'], [0.105])));
    }
    await at(50_190);                    // rt 90: blending 0.105 → 0.105
    expect(joint1Values()[joint1Values().length - 1]).toBe(0.105);
  });

  // The screen's every frame, for ever, was the price of an arm that stood still
  // (run 51776590609). A pass of the loop asks the controls once.
  describe('the loop sleeps while nothing moves', () => {
    const TICK = (2 * Math.PI) / 4096;
    async function streams(onMsg, fromMs, untilMs, poseAt) {
      for (let ms = fromMs; ms < untilMs; ms += 33) {
        clock = 50_000 + ms;
        act(() => onMsg(stamped(ms, ['joint1'], [poseAt(ms)])));
        // eslint-disable-next-line no-await-in-loop
        await settleFrames(1);
      }
    }

    test.each([
      ['reads the same', () => 0.2],
      ['flickers by a tick', (ms) => 0.2 + (Math.round(ms / 33) % 2) * TICK],
      ['flickers by two', (ms) => 0.2 + (Math.round(ms / 33) % 3) * TICK],
    ])('an arm at rest that %s: no pass, no picture, and the next movement is drawn whole', async (_name, poseAt) => {
      const onMsg = await mountAndSubscribe();
      await streams(onMsg, 0, 700, poseAt);
      const [passes, pictures] = [mockControlsUpdate.mock.calls.length, mockRender.mock.calls.length];
      expect(passes).toBeGreaterThan(5);
      await streams(onMsg, 726, 1700, poseAt);
      expect(mockControlsUpdate.mock.calls.length).toBe(passes);
      expect(mockRender.mock.calls.length).toBe(pictures);
      await streams(onMsg, 1716, 2100, (ms) => 0.2 + Math.min(0.3, (ms - 1716) * 1e-3));
      expect(joint1Values().filter((v) => v > 0.25 && v < 0.45).length).toBeGreaterThan(3);
      await at(52_300);
      expect(joint1Values().at(-1)).toBeCloseTo(0.5, 9);
    });

    test('a single message after a rest is drawn although none follows it (the simulator sends the next one half a second later)', async () => {
      const onMsg = await mountAndSubscribe();
      await streams(onMsg, 0, 700, () => 0.2);
      clock = 50_700;
      act(() => onMsg(stamped(700, ['joint1'], [0.3])));
      await at(50_830);
      expect(joint1Values().at(-1)).toBe(0.3);
    });

    test('a slow movement is no rest: 0.01 rad/s', async () => {
      const onMsg = await mountAndSubscribe();
      await streams(onMsg, 0, 3000, (ms) => ms * 1e-5);
      expect(joint1Values().at(-1)).toBeGreaterThan(0.024);
    });

    test('without a stream only what changes the scene is drawn, and a drag goes on until it has settled', async () => {
      await mountAndSubscribe();
      await settleFrames(4);
      const [passes, pictures] = [mockControlsUpdate.mock.calls.length, mockRender.mock.calls.length];
      await settleFrames(6);
      expect([mockControlsUpdate.mock.calls.length, mockRender.mock.calls.length]).toEqual([passes, pictures]);
      mockControlsUpdate.mockReturnValueOnce(true).mockReturnValueOnce(true).mockReturnValueOnce(false);
      act(() => { mockControlListeners.change.forEach((fn) => fn()); });
      await settleFrames(8);
      expect(mockRender.mock.calls.length).toBe(pictures + 2);
      expect(mockControlsUpdate.mock.calls.length).toBe(passes + 3);
    });
  });

  describe('where the processor draws', () => {
    const FULL_SPEED = 'ANGLE (Intel, Intel(R) UHD Graphics Direct3D11 vs_5_0 ps_5_0, D3D11)';
    const BASIC = 'ANGLE (Microsoft, Microsoft Basic Render Driver Direct3D11 vs_5_0 ps_5_0, D3D11)';
    // A second of movement at the screen's sixty frames; how many pictures it was.
    async function aSecondOfMovement(onMsg) {
      const before = mockRender.mock.calls.length;
      for (let ms = 1000; ms < 2000; ms += 16) {
        clock = 50_000 + ms;
        act(() => onMsg(stamped(ms, ['joint1'], [ms * 1e-3])));
        // eslint-disable-next-line no-await-in-loop
        await settleFrames(1);
      }
      return mockRender.mock.calls.length - before;
    }
    async function wholeArm() {
      const onMsg = await mountAndSubscribe();
      await waitFor(() => expect(mockStlLoads.length).toBe(MOCK_URDF_MESH_COUNT));
      await act(async () => { mockStlLoads.forEach((l) => l.finish()); });
      return onMsg;
    }
    const sharpness = () => mockSetPixelRatio.mock.calls.at(-1)[0];
    let ratio;
    beforeEach(() => {
      ratio = window.devicePixelRatio;
      window.devicePixelRatio = 1.5;
    });
    afterEach(() => { window.devicePixelRatio = ratio; });

    test('a graphics card: every frame of a movement, as sharp as the screen', async () => {
      mockGlRendererName = FULL_SPEED;
      expect(await aSecondOfMovement(await wholeArm())).toBeGreaterThan(50);
      expect(sharpness()).toBe(1.5);
      expect(mockReadPixels).toHaveBeenCalledTimes(5);
    });

    test('a software renderer: ten pictures a second, and none sharper than the page', async () => {
      mockGlRendererName = BASIC;
      const pictures = await aSecondOfMovement(await wholeArm());
      expect(pictures).toBeGreaterThanOrEqual(8);
      expect(pictures).toBeLessThanOrEqual(11);
      expect(sharpness()).toBe(1);
      expect(mockReadPixels).not.toHaveBeenCalled();
    });

    test('one that names itself otherwise is known by its first pictures; one slow picture is none', async () => {
      mockGlRendererName = FULL_SPEED;
      const took = [300, 5, 5, 5, 5];
      mockReadPixels.mockImplementation(() => { clock += took.shift() ?? 0; });
      const onMsg = await wholeArm();
      expect(await aSecondOfMovement(onMsg)).toBeGreaterThan(50);
      expect(sharpness()).toBe(1.5);
      cleanup();
      mockStlLoads.length = 0;
      mockSubscribe.mockClear();
      clock = 50_000;
      mockReadPixels.mockReset();
      let slow = 5;
      mockReadPixels.mockImplementation(() => { slow -= 1; clock += slow >= 0 ? 120 : 0; });
      const again = await wholeArm();
      await aSecondOfMovement(again);
      expect(sharpness()).toBe(1);
      const before = mockRender.mock.calls.length;
      for (let ms = 4000; ms < 5000; ms += 16) {
        clock = 50_000 + ms;
        act(() => again(stamped(ms, ['joint1'], [ms * 1e-3])));
        // eslint-disable-next-line no-await-in-loop
        await settleFrames(1);
      }
      expect(mockRender.mock.calls.length - before).toBeLessThanOrEqual(11);
    });
  });

  test('a stream that resumes after a pause STEPS — it does not glide across the gap', async () => {
    const onMsg = await mountAndSubscribe();
    act(() => onMsg(stamped(0, ['joint1'], [0.0])));
    // 600 ms later (> the 250 ms blend limit): a paused run, a heartbeat gap.
    clock = 50_600;
    act(() => onMsg(stamped(600, ['joint1'], [0.5])));
    for (const t of [50_620, 50_650, 50_690]) {
      // eslint-disable-next-line no-await-in-loop
      await at(t);
      expect(joint1Values()[joint1Values().length - 1]).toBe(0.0);
    }
    await at(50_700);
    expect(joint1Values()[joint1Values().length - 1]).toBe(0.5);
    expect(joint1Values().filter((v) => v > 0.0 && v < 0.5)).toEqual([]);
  });

  test('a jump no joint could make is a discontinuity, not motion (a reset to HOME)', async () => {
    const onMsg = await mountAndSubscribe();
    act(() => onMsg(stamped(0, ['joint1'], [0.0])));
    // 2.5 rad in 40 ms = 62 rad/s: a reset, never a blend. Delivered on time.
    clock = 50_040;
    act(() => onMsg(stamped(40, ['joint1'], [2.5])));
    // Render time = clock − 100 ms (relative to the first stamp).
    for (const t of [50_110, 50_120, 50_139]) {  // inside the 0…40 ms interval
      // eslint-disable-next-line no-await-in-loop
      await at(t);
      expect(joint1Values()[joint1Values().length - 1]).toBe(0.0);
    }
    await at(50_140);
    expect(joint1Values()[joint1Values().length - 1]).toBe(2.5);
    expect(joint1Values().filter((v) => v > 0.0 && v < 2.5)).toEqual([]);
  });

  test('onEndEffector reports the gripper of the pose actually DRAWN', async () => {
    const onEE = vi.fn();
    const onMsg = await mountAndSubscribe(<UrdfTwin onEndEffector={onEE} />);
    const last = () => onEE.mock.calls[onEE.mock.calls.length - 1][0].gripper;
    act(() => onMsg(stamped(0, ['joint1', 'gripper_joint_1'], [0.0, 0.8])));
    expect(last()).toBeCloseTo(0.8, 9);            // the first sample, at once
    // The close arrives on time, 200 ms later. The render clock trails the
    // data by 100 ms, so it is now halfway through that 200 ms close.
    clock = 50_200;
    act(() => onMsg(stamped(200, ['joint1', 'gripper_joint_1'], [0.0, -0.5])));
    expect(last()).toBeCloseTo(0.8 - 1.3 * 0.5, 9);
    await at(50_250);                              // three quarters
    expect(last()).toBeCloseTo(0.8 - 1.3 * 0.75, 9);
    await at(50_300);
    expect(last()).toBeCloseTo(-0.5, 9);
  });

  test('a REBUILT model is given the current pose without waiting for a message', async () => {
    // A capability manifest naming a different urdf_asset_id rebuilds the whole
    // viewer. The buffered pose has not changed, so nothing in the dead-band path
    // would re-apply it: without the "fresh" check the new model sits at its URDF
    // zero pose until the arm next moves — on a resting rig, indefinitely.
    mockState = {
      ros: { rosbridgeUrl: 'ws://student-pc:9090', rosHost: 'student-pc' },
      tasks: { taskStatus: { capabilities: { urdf_asset_id: 'omx_f', arm_joints: 5 } } },
    };
    const { rerender } = render(<UrdfTwin />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    act(() => mockSubscribe.mock.calls[0][0](stamped(0,
      ['joint1', 'joint2'], [0.25, -0.4])));
    expect(mockRobots).toHaveLength(1);
    expect(mockRobots[0].applied).toEqual([['joint1', 0.25], ['joint2', -0.4]]);

    // The manifest switches to the V1 asset → a new URDF, a new model. Same
    // joint VALUES on the wire (joint1/joint2 exist on both arms), no new message.
    mockState = {
      ...mockState,
      tasks: { taskStatus: { capabilities: {
        urdf_asset_id: 'v1',
        arm_joints: 5,
        joint_names: ['joint1', 'joint2', 'joint3', 'joint4', 'joint5', 'RL_joint'],
      } } },
    };
    rerender(<UrdfTwin />);
    await waitFor(() => expect(mockRobots).toHaveLength(2));
    await waitFor(() => expect(mockRobots[1].applied).toEqual(
      [['joint1', 0.25], ['joint2', -0.4]]));
  });

  test('a rebuilt subscription starts a fresh timeline (no blend across topics)', async () => {
    const { rerender } = render(<UrdfTwin jointTopic="/joint_states" />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    act(() => mockSubscribe.mock.calls[0][0](stamped(0, ['joint1'], [0.0])));
    // Let the FIRST stream settle (nothing left to show). Its per-frame cache
    // would otherwise mistake the new stream's first sample — same version
    // number, same robot, same joint set — for one it had already drawn.
    await at(50_200);
    rerender(<UrdfTwin jointTopic="/sim/joint_states" />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(2));
    mockSetJointValue.mockClear();
    // The new stream's FIRST sample lands at once, exactly like a fresh mount.
    act(() => mockSubscribe.mock.calls[1][0](stamped(5000, ['joint1'], [0.7])));
    expect(mockSetJointValue).toHaveBeenCalledWith('joint1', 0.7);
  });
});

// ---------------------------------------------------------------------------
// Sammlung markers (Ziele / Positionen / variable points) on the SAME twin.
// ---------------------------------------------------------------------------
describe('UrdfTwin — Sammlung markers', () => {
  const PIN = { id: 'd_00000001', label: 'Ablage', kind: 'pin', x: 0.18, y: -0.06, z: 0, highlighted: false };
  const POSE = { id: 'd_00000002', label: 'Über der Kiste', kind: 'pose', x: 0.14, y: 0.1, z: 0.12, highlighted: false };
  const fakeCtx = () => ({
    beginPath: vi.fn(), moveTo: vi.fn(), lineTo: vi.fn(), quadraticCurveTo: vi.fn(),
    closePath: vi.fn(), fill: vi.fn(), fillText: vi.fn(),
  });
  let getContextSpy;
  beforeEach(() => {
    // jsdom has no 2D canvas: null is the production "no label" branch.
    getContextSpy = vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null);
  });
  afterEach(() => { getContextSpy.mockRestore(); });

  const prims = (type) => mockMarkerPrims.filter((p) => p.type === type);
  // The layer is the first Group the marker effect creates (no other layer is on).
  const layer = () => mockGroupInstances[0];
  async function mount(markers) {
    const utils = render(<UrdfTwin markers={markers} />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    return utils;
  }

  test('default props construct no marker primitive and no group', async () => {
    render(<UrdfTwin />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    expect(mockMarkerPrims).toEqual([]);
    expect(mockGroupCtor).not.toHaveBeenCalled();
  });

  test('one pin + one pose build a cone + ball and an octahedron, placed at (x, z, −y)', async () => {
    await mount([PIN, POSE]);
    expect(prims('ConeGeometry').map((p) => p.args)).toEqual([[0.008, 0.03, 16]]);
    expect(prims('SphereGeometry').map((p) => p.args)).toEqual([[0.008, 16, 12]]);
    expect(prims('OctahedronGeometry').map((p) => p.args)).toEqual([[0.012]]);
    expect(prims('TorusGeometry')).toEqual([]);
    // No 2D canvas → no label sprite, glyph only.
    expect(prims('Sprite')).toEqual([]);
    expect(prims('CanvasTexture')).toEqual([]);
    const [pinRoot, poseRoot] = layer().kids;
    expect(pinRoot.position.set).toHaveBeenLastCalledWith(0.18, 0, 0.06);
    expect(poseRoot.position.set).toHaveBeenLastCalledWith(0.14, 0.12, -0.1);
    expect(pinRoot.scale.set).not.toHaveBeenCalled();
  });

  test('a variable point is a flat ring; a highlighted marker is scaled up', async () => {
    await mount([{ id: 'var:Punkt', label: 'Punkt', kind: 'variable', x: 0.1, y: 0, z: 0.05, highlighted: true }]);
    expect(prims('TorusGeometry').map((p) => p.args)).toEqual([[0.012, 0.003, 8, 24]]);
    expect(layer().kids[0].scale.set).toHaveBeenCalledWith(1.8, 1.8, 1.8);
  });

  test('with a 2D canvas the label is a depth-test-free sprite above the glyph', async () => {
    getContextSpy.mockReturnValue(fakeCtx());
    await mount([PIN]);
    expect(prims('CanvasTexture')).toHaveLength(1);
    const [mat] = prims('SpriteMaterial');
    expect(mat.args[0]).toEqual({ map: prims('CanvasTexture')[0].obj, depthTest: false });
    const sprite = prims('Sprite')[0].obj;
    expect(sprite.scale.set).toHaveBeenCalledWith(0.12, 0.03, 1);
    expect(sprite.position.set).toHaveBeenCalledWith(0, 0.065, 0);
  });

  test('a label change disposes the old marker (texture included) and builds a new one', async () => {
    getContextSpy.mockReturnValue(fakeCtx());
    const { rerender } = await mount([PIN, POSE]);
    const oldCone = prims('ConeGeometry')[0].obj;
    const oldTexture = prims('CanvasTexture')[0].obj;
    rerender(<UrdfTwin markers={[{ ...PIN, label: 'Kiste' }, POSE]} />);
    expect(oldCone.dispose).toHaveBeenCalled();
    expect(oldTexture.dispose).toHaveBeenCalled();
    expect(prims('ConeGeometry')).toHaveLength(2);
    // The pose was untouched: still one octahedron, never disposed.
    expect(prims('OctahedronGeometry')).toHaveLength(1);
    expect(prims('OctahedronGeometry')[0].obj.dispose).not.toHaveBeenCalled();
    expect(layer().kids).toHaveLength(2);
  });

  test('a moved marker is repositioned, not rebuilt', async () => {
    const { rerender } = await mount([PIN]);
    const root = layer().kids[0];
    rerender(<UrdfTwin markers={[{ ...PIN, x: 0.2, y: 0.05 }]} />);
    expect(prims('ConeGeometry')).toHaveLength(1);
    expect(layer().kids[0]).toBe(root);
    expect(root.position.set).toHaveBeenLastCalledWith(0.2, 0, -0.05);
  });

  test('removing a marker disposes it and drops it from the layer', async () => {
    const { rerender } = await mount([PIN, POSE]);
    rerender(<UrdfTwin markers={[POSE]} />);
    expect(prims('ConeGeometry')[0].obj.dispose).toHaveBeenCalled();
    expect(prims('SphereGeometry')[0].obj.dispose).toHaveBeenCalled();
    expect(layer().kids).toHaveLength(1);
    rerender(<UrdfTwin markers={[]} />);
    expect(prims('OctahedronGeometry')[0].obj.dispose).toHaveBeenCalled();
    expect(layer().kids).toHaveLength(0);
  });

  test('a highlighted pin is 1.8x, on top, with a flat halo ring; no drop line', async () => {
    await mount([{ ...PIN, highlighted: true }]);
    const root = layer().kids[0];
    expect(root.scale.set).toHaveBeenCalledWith(1.8, 1.8, 1.8);
    expect(mockRingGeometryCtor).toHaveBeenCalledWith(0.016, 0.022, 32);
    const halo = root.kids.find((k) => k.material && k.material.opts && k.material.opts.opacity === 0.55);
    expect(halo.material.opts).toEqual({
      color: '#f59e0b', transparent: true, opacity: 0.55, side: 2, depthTest: false,
    });
    expect(halo.rotation.x).toBeCloseTo(-Math.PI / 2, 9);
    expect(halo.renderOrder).toBe(10);
    // The glyph meshes draw on top of the arm too.
    const glyphs = root.kids.filter((k) => k !== halo && k.material && k.material.opts);
    expect(glyphs.length).toBe(2);
    glyphs.forEach((g) => {
      expect(g.renderOrder).toBe(10);
      expect(g.material.opts.depthTest).toBe(false);
    });
    expect(mockDropLines).toHaveLength(0);
  });

  test('a highlighted Position with a height drops a line to the table', async () => {
    await mount([{ ...POSE, highlighted: true }]);
    expect(mockDropLines).toHaveLength(1);
    const [from, to] = mockDropLines[0].points;
    expect([from.x, from.y, from.z]).toEqual([0, 0, 0]);
    expect(to.x).toBe(0);
    // The root is scaled 1.8, so the local length is z / 1.8 = table level.
    expect(to.y).toBeCloseTo(-0.12 / 1.8, 9);
    expect(mockLineCtor).toHaveBeenCalledTimes(1);
  });

  test('a Position on the table (z ≤ 5 mm) has no drop line', async () => {
    await mount([{ ...POSE, z: 0.004, highlighted: true }]);
    expect(mockDropLines).toHaveLength(0);
  });

  test('an unhighlighted marker builds no halo and no drop line, and keeps depth testing', async () => {
    await mount([PIN, POSE]);
    expect(mockRingGeometryCtor).not.toHaveBeenCalled();
    expect(mockDropLines).toHaveLength(0);
    mockBasicMaterials.forEach((mat) => expect(mat.opts.depthTest).toBeUndefined());
  });

  test('with a 2D canvas a highlighted label is written in the kind colour', async () => {
    const styles = [];
    const ctx = {
      beginPath: vi.fn(), moveTo: vi.fn(), lineTo: vi.fn(), quadraticCurveTo: vi.fn(), closePath: vi.fn(),
      fill: vi.fn(),
      fillText: vi.fn(function record() { styles.push(this.fillStyle); }),
    };
    getContextSpy.mockReturnValue(ctx);
    const { rerender } = await mount([PIN]);
    expect(styles).toEqual(['#ffffff']);
    rerender(<UrdfTwin markers={[{ ...PIN, highlighted: true }]} />);
    expect(styles).toEqual(['#ffffff', '#f59e0b']);
  });

  test('a highlighted Position whose height changes is REBUILT; an unhighlighted one only moves', async () => {
    const { rerender } = await mount([{ ...POSE, highlighted: true }]);
    const first = layer().kids[0];
    const firstGem = prims('OctahedronGeometry')[0].obj;
    rerender(<UrdfTwin markers={[{ ...POSE, z: 0.2, highlighted: true }]} />);
    expect(firstGem.dispose).toHaveBeenCalled();
    expect(layer().kids[0]).not.toBe(first);
    expect(mockDropLines).toHaveLength(2);
    expect(mockDropLines[1].points[1].y).toBeCloseTo(-0.2 / 1.8, 9);

    rerender(<UrdfTwin markers={[{ ...POSE, z: 0.2 }]} />); // highlight off: rebuilt once
    const plain = layer().kids[0];
    const gems = prims('OctahedronGeometry').length;
    rerender(<UrdfTwin markers={[{ ...POSE, z: 0.05 }]} />);
    expect(layer().kids[0]).toBe(plain);
    expect(prims('OctahedronGeometry')).toHaveLength(gems);
    expect(plain.position.set).toHaveBeenLastCalledWith(0.14, 0.05, -0.1);
  });

  test('every marker mutation repaints the on-demand loop', async () => {
    const { rerender } = await mount([PIN]);
    const settled = async () => {
      await settleFrames();
      const idle = mockRender.mock.calls.length;
      await settleFrames();
      expect(mockRender.mock.calls.length).toBe(idle);
      return idle;
    };
    let idle = await settled();
    rerender(<UrdfTwin markers={[{ ...PIN, x: 0.2 }]} />); // move
    await waitFor(() => expect(mockRender.mock.calls.length).toBeGreaterThan(idle));
    idle = await settled();
    rerender(<UrdfTwin markers={[{ ...PIN, x: 0.2, highlighted: true }]} />); // rebuild
    await waitFor(() => expect(mockRender.mock.calls.length).toBeGreaterThan(idle));
    idle = await settled();
    rerender(<UrdfTwin markers={[]} />); // remove
    await waitFor(() => expect(mockRender.mock.calls.length).toBeGreaterThan(idle));
  });
});

describe('UrdfTwin — ghost arm (a Position\'s captured joints)', () => {
  const GHOST = {
    names: ['joint1', 'joint2', 'gripper_joint_1', 'not_a_joint'],
    positions: [0.1, -0.9, 0.8, 5],
  };
  const ghostMaterials = () => mockStandardMaterials.filter((m) => m.opts && m.opts.color === 0x14b8a6);

  async function mountLoaded(ui) {
    const utils = render(ui);
    await waitFor(() => expect(mockStlLoads.length).toBe(MOCK_URDF_MESH_COUNT));
    await act(async () => { mockStlLoads.forEach((l) => l.finish()); });
    return utils;
  }

  test('default props never clone the robot and build no ghost material', async () => {
    await mountLoaded(<UrdfTwin />);
    expect(mockRobot.clone).not.toHaveBeenCalled();
    expect(ghostMaterials()).toEqual([]);
  });

  test('ghostJoints set before the meshes land creates the ghost only after manager.onLoad', async () => {
    render(<UrdfTwin ghostJoints={GHOST} />);
    await waitFor(() => expect(mockStlLoads.length).toBe(MOCK_URDF_MESH_COUNT));
    await act(async () => { mockStlLoads[0].finish(); });
    // The URDF callback already ran and one mesh landed — still no clone.
    expect(mockRobot.clone).not.toHaveBeenCalled();
    await act(async () => { mockStlLoads[1].finish(); });
    await waitFor(() => expect(mockRobot.clone).toHaveBeenCalledTimes(1));
    expect(mockRobot.clone).toHaveBeenCalledWith(true);
    const [ghost] = mockGhosts;
    expect(mockSceneOps).toContainEqual(['add', ghost]);
    const [mat] = ghostMaterials();
    expect(mat.opts).toEqual({ color: 0x14b8a6, transparent: true, opacity: 0.35, depthWrite: false });
    // Every arm mesh wears the one ghost material and casts no shadow.
    ghost.meshes.forEach((m) => {
      expect(m.material).toBe(mat);
      expect(m.castShadow).toBe(false);
    });
    // The held sim object and the triad copied from the live robot are detached.
    expect(ghost.link.remove).toHaveBeenCalledWith(ghost.held);
    expect(ghost.link.remove).toHaveBeenCalledWith(ghost.axes);
    expect(ghost.rotation).toEqual({ x: -Math.PI / 2, z: 0 });
  });

  test('values are applied by name to the clone only; unknown names are ignored', async () => {
    await mountLoaded(<UrdfTwin ghostJoints={GHOST} />);
    const [ghost] = mockGhosts;
    expect(ghost.setJointValue.mock.calls).toEqual([
      ['joint1', 0.1], ['joint2', -0.9], ['gripper_joint_1', 0.8],
    ]);
    expect(mockRobot.applied).toEqual([]);
  });

  test('a new pose re-poses the same clone and repaints', async () => {
    const { rerender } = await mountLoaded(<UrdfTwin ghostJoints={GHOST} />);
    await settleFrames();
    const idle = mockRender.mock.calls.length;
    rerender(<UrdfTwin ghostJoints={{ names: ['joint1'], positions: [0.4] }} />);
    expect(mockRobot.clone).toHaveBeenCalledTimes(1);
    expect(mockGhosts[0].setJointValue).toHaveBeenLastCalledWith('joint1', 0.4);
    await waitFor(() => expect(mockRender.mock.calls.length).toBeGreaterThan(idle));
  });

  test('ghostJoints=null removes it, disposes exactly one material and no geometry', async () => {
    const { rerender } = await mountLoaded(<UrdfTwin ghostJoints={GHOST} />);
    const [ghost] = mockGhosts;
    const [mat] = ghostMaterials();
    rerender(<UrdfTwin ghostJoints={null} />);
    expect(mockSceneOps).toContainEqual(['remove', ghost]);
    expect(mockStandardMaterials.filter((m) => m.dispose.mock.calls.length > 0)).toEqual([mat]);
    expect(mat.dispose).toHaveBeenCalledTimes(1);
    ghost.meshes.forEach((m) => expect(m.geometry.dispose).not.toHaveBeenCalled());
    // A later pose builds a fresh ghost.
    rerender(<UrdfTwin ghostJoints={GHOST} />);
    expect(mockRobot.clone).toHaveBeenCalledTimes(2);
  });

  test.each([
    ['mismatched lengths', { names: ['joint1'], positions: [0.1, 0.2] }],
    ['a non-finite value', { names: ['joint1'], positions: [Number.NaN] }],
    ['empty arrays', { names: [], positions: [] }],
    ['not an object', 'joint1'],
  ])('an invalid ghostJoints (%s) draws nothing', async (_label, value) => {
    await mountLoaded(<UrdfTwin ghostJoints={value} />);
    expect(mockRobot.clone).not.toHaveBeenCalled();
  });

  test('unmount detaches the ghost and frees its material without touching geometry', async () => {
    const { unmount } = await mountLoaded(<UrdfTwin ghostJoints={GHOST} />);
    const [ghost] = mockGhosts;
    const [mat] = ghostMaterials();
    unmount();
    expect(mockSceneOps).toContainEqual(['remove', ghost]);
    // The clone shares the robot's geometries: it must be detached BEFORE the
    // scene-wide dispose traverse, or that traverse would free them.
    const removedAt = mockSceneOps.findIndex((op) => op[0] === 'remove' && op[1] === ghost);
    const traversedAt = mockSceneOps.map((op) => op[0]).lastIndexOf('traverse');
    expect(traversedAt).toBeGreaterThan(-1);
    expect(removedAt).toBeLessThan(traversedAt);
    expect(mat.dispose).toHaveBeenCalledTimes(1);
    ghost.meshes.forEach((m) => expect(m.geometry.dispose).not.toHaveBeenCalled());
  });
});


// ---------------------------------------------------------------------------
// viewPreset (Aufnahme 2.0, owner decision Q6): the Aufnahme stage's
// „Perspektive / Vorne / Seite / Oben" buttons. Additive — the default null
// leaves every other page's twin exactly as before. The preset camera sits on
// the framed centre at the framed distance, and it must REQUEST a render: this
// renderer paints on demand, and `needsRender` is local to the mount effect, so
// only the stored requestRender can wake it (a preset that moved the camera
// without it would change nothing on screen until the arm moved).
// ---------------------------------------------------------------------------
describe('UrdfTwin — viewPreset', () => {
  // The Box3 mock frames centre (0,0,0) with maxDim 0.3 → frameRobot's camera at
  // (0.6, 0.42, 0.6); the stored distance is that point's distance from centre.
  const FRAMED_DIST = 0.6 * Math.hypot(1, 0.7, 1);
  const along = (x, y, z) => {
    const n = Math.hypot(x, y, z);
    return [x / n * FRAMED_DIST, y / n * FRAMED_DIST, z / n * FRAMED_DIST];
  };
  const lastCameraSet = () => mockCameraPositionSet.mock.calls[mockCameraPositionSet.mock.calls.length - 1];
  const expectClose = (got, want) => want.forEach((v, i) => expect(got[i]).toBeCloseTo(v, 6));

  async function mountLoaded(ui) {
    const utils = render(ui);
    await waitFor(() => expect(mockStlLoads.length).toBe(MOCK_URDF_MESH_COUNT));
    await act(async () => { mockStlLoads.forEach((l) => l.finish()); });
    await settleFrames();
    return utils;
  }

  test('the default (no preset) touches nothing: mount + one framing, as before', async () => {
    await mountLoaded(<UrdfTwin />);
    expect(mockCameraPositionSet.mock.calls.length).toBe(2);
    expect(mockTargetCopy).toHaveBeenCalledTimes(1); // frameRobot's own
  });

  test('„Vorne" moves the camera onto the framed centre along +x, and requests a render', async () => {
    const { rerender } = await mountLoaded(<UrdfTwin viewPreset="persp" />);
    const idle = mockRender.mock.calls.length;
    const updatesBefore = mockControlsUpdate.mock.calls.length;

    rerender(<UrdfTwin viewPreset="front" />);
    expectClose(lastCameraSet(), along(1, 0.25, 0));
    expect(mockTargetCopy).toHaveBeenLastCalledWith(expect.objectContaining({ x: 0, y: 0, z: 0 }));
    expect(mockControlsUpdate.mock.calls.length).toBeGreaterThan(updatesBefore);
    await waitFor(() => expect(mockRender.mock.calls.length).toBeGreaterThan(idle));
  });

  test('each preset has its own direction; „Perspektive" is the framed view itself', async () => {
    const { rerender } = await mountLoaded(<UrdfTwin viewPreset="persp" />);
    expectClose(lastCameraSet(), [0.6, 0.42, 0.6]);
    rerender(<UrdfTwin viewPreset="side" />);
    expectClose(lastCameraSet(), along(0, 0.25, 1));
    rerender(<UrdfTwin viewPreset="top" />);
    expectClose(lastCameraSet(), along(0.001, 1, 0));
    rerender(<UrdfTwin viewPreset="persp" />);
    expectClose(lastCameraSet(), [0.6, 0.42, 0.6]);
  });

  test('a preset chosen before the meshes land is re-applied once the arm is framed', async () => {
    render(<UrdfTwin viewPreset="top" />);
    await waitFor(() => expect(mockStlLoads.length).toBe(MOCK_URDF_MESH_COUNT));
    await act(async () => { mockStlLoads.forEach((l) => l.finish()); });
    await settleFrames();
    // The framing pass ran, and then the chosen preset won over it.
    expectClose(lastCameraSet(), along(0.001, 1, 0));
  });

  test('a student who orbited mid-load keeps their view; a NEW preset click still applies', async () => {
    const { rerender } = render(<UrdfTwin viewPreset="persp" />);
    await waitFor(() => expect(mockStlLoads.length).toBe(MOCK_URDF_MESH_COUNT));
    act(() => { (mockControlListeners.start || []).forEach((fn) => fn()); });
    const before = mockCameraPositionSet.mock.calls.length;
    await act(async () => { mockStlLoads.forEach((l) => l.finish()); });
    await settleFrames();
    expect(mockCameraPositionSet.mock.calls.length).toBe(before);

    rerender(<UrdfTwin viewPreset="side" />);
    expect(mockCameraPositionSet.mock.calls.length).toBe(before + 1);
  });

  test('an unknown preset is ignored, and unmounting with a preset is clean', async () => {
    const { rerender, unmount } = await mountLoaded(<UrdfTwin viewPreset="persp" />);
    const before = mockCameraPositionSet.mock.calls.length;
    rerender(<UrdfTwin viewPreset="sideways" />);
    expect(mockCameraPositionSet.mock.calls.length).toBe(before);
    expect(() => unmount()).not.toThrow();
  });
});

// ---------------------------------------------------------------------------
// poseSource (Daten 2.0, spec §F7, §G5, G-17): the player drives the twin with
// a RECORDED pose — the follower state as the arm, the leader's action as a
// translucent ghost in the legend's violet. While a source is set no rosbridge
// subscription is opened; its ghost is a clone of its own, so neither ghost
// layer's cleanup can remove the other's.
// ---------------------------------------------------------------------------
describe('UrdfTwin — poseSource (Daten 2.0)', () => {
  const LEADER = '#7A6FE0';
  async function mountLoaded(ui) {
    const utils = render(ui);
    await waitFor(() => expect(mockStlLoads.length).toBe(MOCK_URDF_MESH_COUNT));
    await act(async () => { mockStlLoads.forEach((l) => l.finish()); });
    return utils;
  }
  const source = (version, ghost = null) => () => ({
    version,
    pose: { names: ['joint1', 'joint2', 'not_a_joint'], positions: [0.2, -0.3, 9] },
    ghost,
  });
  const GHOST = { names: ['joint1', 'joint2'], positions: [0.25, -0.35], color: LEADER };
  const sourceGhostMaterials = () => mockStandardMaterials.filter((m) => m.opts && m.opts.color === LEADER);

  test('a source that comes while the loop sleeps is asked at once', async () => {
    const { rerender } = render(<UrdfTwin />);
    await waitFor(() => expect(mockStlLoads.length).toBe(MOCK_URDF_MESH_COUNT));
    await act(async () => { mockStlLoads.forEach((l) => l.finish()); });
    await settleFrames(4);
    const passes = mockControlsUpdate.mock.calls.length;
    await settleFrames(4);
    expect(mockControlsUpdate.mock.calls.length).toBe(passes);
    const source = vi.fn(() => ({ version: 1, pose: { names: ['joint1'], positions: [0.4] }, ghost: null }));
    rerender(<UrdfTwin poseSource={source} />);
    await settleFrames(3);
    expect(source).toHaveBeenCalled();
    expect(mockSetJointValue).toHaveBeenCalledWith('joint1', 0.4);
  });

  test('opens no rosbridge subscription and moves the arm to the source pose', async () => {
    await mountLoaded(<UrdfTwin poseSource={source(1)} showChrome={false} />);
    await settleFrames();
    expect(mockTopicCtor).not.toHaveBeenCalled();
    expect(mockRobot.applied).toContainEqual(['joint1', 0.2]);
    expect(mockRobot.applied).toContainEqual(['joint2', -0.3]);
    expect(mockRobot.applied.some(([n]) => n === 'not_a_joint')).toBe(false);
  });

  test('applies a pose only when its version changes', async () => {
    let version = 1;
    let calls = 0;
    const src = () => { calls += 1; return { version, pose: { names: ['joint1'], positions: [version / 10] }, ghost: null }; };
    await mountLoaded(<UrdfTwin poseSource={src} />);
    await settleFrames();
    const applied = mockRobot.applied.length;
    await settleFrames();
    expect(calls).toBeGreaterThan(0);
    expect(mockRobot.applied.length).toBe(applied);
    version = 2;
    await settleFrames();
    expect(mockRobot.applied[mockRobot.applied.length - 1]).toEqual(['joint1', 0.2]);
  });

  test('with a ghost it builds exactly one clone, in the source\'s colour', async () => {
    await mountLoaded(<UrdfTwin poseSource={source(1, GHOST)} />);
    await settleFrames();
    expect(mockRobot.clone).toHaveBeenCalledTimes(1);
    const [ghost] = mockGhosts;
    expect(mockSceneOps).toContainEqual(['add', ghost]);
    const [mat] = sourceGhostMaterials();
    expect(mat.opts).toEqual({ color: LEADER, transparent: true, opacity: 0.35, depthWrite: false });
    expect(ghost.setJointValue).toHaveBeenCalledWith('joint1', 0.25);
    await settleFrames();
    expect(mockRobot.clone).toHaveBeenCalledTimes(1);
  });

  test('ghost: null removes the source ghost and frees its one material', async () => {
    let ghostOn = true;
    let version = 1;
    const src = () => ({ version, pose: { names: ['joint1'], positions: [0.1] }, ghost: ghostOn ? GHOST : null });
    await mountLoaded(<UrdfTwin poseSource={src} />);
    await settleFrames();
    const [ghost] = mockGhosts;
    const [mat] = sourceGhostMaterials();
    ghostOn = false;
    version = 2;
    await settleFrames();
    expect(mockSceneOps).toContainEqual(['remove', ghost]);
    expect(mat.dispose).toHaveBeenCalledTimes(1);
    ghost.meshes.forEach((m) => expect(m.geometry.dispose).not.toHaveBeenCalled());
  });

  test('the ghostJoints cleanup leaves a source-built ghost alone, and vice versa', async () => {
    const POS = { names: ['joint1'], positions: [0.7] };
    let ghostOn = true;
    let version = 1;
    const src = () => ({ version, pose: { names: ['joint1'], positions: [0.1] }, ghost: ghostOn ? GHOST : null });
    const { rerender } = await mountLoaded(<UrdfTwin poseSource={src} ghostJoints={POS} />);
    await settleFrames();
    expect(mockGhosts.length).toBe(2);
    const posGhost = mockGhosts.find((g) => g.setJointValue.mock.calls.some(([, v]) => v === 0.7));
    const srcGhost = mockGhosts.find((g) => g !== posGhost);
    // the ghostJoints layer goes away: only its own clone leaves the scene
    rerender(<UrdfTwin poseSource={src} ghostJoints={null} />);
    expect(mockSceneOps).toContainEqual(['remove', posGhost]);
    expect(mockSceneOps).not.toContainEqual(['remove', srcGhost]);
    // and the reverse: the source ghost goes, a new ghostJoints clone stays
    rerender(<UrdfTwin poseSource={src} ghostJoints={POS} />);
    const posGhost2 = mockGhosts[mockGhosts.length - 1];
    ghostOn = false;
    version = 2;
    await settleFrames();
    expect(mockSceneOps).toContainEqual(['remove', srcGhost]);
    expect(mockSceneOps).not.toContainEqual(['remove', posGhost2]);
  });

  test('without poseSource nothing changes: the live subscription opens as before', async () => {
    render(<UrdfTwin />);
    await waitFor(() => expect(mockTopicCtor).toHaveBeenCalledTimes(1));
  });
});


// ---------------------------------------------------------------------------
// chronoTrail („Sucher" M6, spec §6.6): `count` fading clones of the LOADED
// robot, each with a material of its own over the shared geometry, built at the
// finish-load tick, posed and faded by the existing render loop, and freed
// (material only) on unmount. The default chronoTrail=false builds nothing — the
// ghost-arm describe above already pins that `clone` is never called then.
// The pure snapshot/fade rules are in sucher/__tests__/chronoTrail.test.js.
// ---------------------------------------------------------------------------
describe('UrdfTwin — chronoTrail', () => {
  const trailMaterials = () => mockStandardMaterials.filter((m) => m.opts && m.opts.color === 0xc9c1b5);

  async function mountLoaded(ui) {
    const utils = render(ui);
    await waitFor(() => expect(mockStlLoads.length).toBe(MOCK_URDF_MESH_COUNT));
    await act(async () => { mockStlLoads.forEach((l) => l.finish()); });
    return utils;
  }

  test('true builds 8 hidden clones after the meshes land, each with its own invisible material', async () => {
    render(<UrdfTwin chronoTrail />);
    await waitFor(() => expect(mockStlLoads.length).toBe(MOCK_URDF_MESH_COUNT));
    expect(mockRobot.clone).not.toHaveBeenCalled();
    await act(async () => { mockStlLoads.forEach((l) => l.finish()); });
    await waitFor(() => expect(mockRobot.clone).toHaveBeenCalledTimes(8));
    const mats = trailMaterials();
    expect(mats).toHaveLength(8);
    expect(new Set(mats).size).toBe(8);
    mats.forEach((m) => expect(m.opts).toEqual({ color: 0xc9c1b5, transparent: true, opacity: 0, depthWrite: false }));
    mockGhosts.forEach((g, i) => {
      expect(mockSceneOps).toContainEqual(['add', g]);
      expect(g.visible).toBe(false);
      g.meshes.forEach((m) => {
        expect(m.material).toBe(mats[i]);
        expect(m.renderOrder).toBe(-1);
      });
    });
  });

  test('an object overrides the count; a re-render with an equal object rebuilds nothing', async () => {
    const { rerender } = await mountLoaded(<UrdfTwin chronoTrail={{ count: 3 }} />);
    expect(mockRobot.clone).toHaveBeenCalledTimes(3);
    rerender(<UrdfTwin chronoTrail={{ count: 3 }} />);
    expect(mockRobot.clone).toHaveBeenCalledTimes(3);
  });

  test('a moving arm poses the oldest clone and makes it visible; the loop then fades it', async () => {
    await mountLoaded(<UrdfTwin chronoTrail={{ count: 2, stepMs: 1, fadeMs: 100000 }} />);
    const angles = { joint1: 0, joint2: 0 };
    mockRobot.joints = {
      joint1: { get angle() { return angles.joint1; } },
      joint2: { get angle() { return angles.joint2; } },
    };
    await settleFrames(); // the first look only records the pose
    expect(mockGhosts[0].setJointValue).not.toHaveBeenCalled();
    angles.joint1 = 0.5;
    act(() => { window.dispatchEvent(new Event('resize')); }); // whoever changes the scene wakes the loop
    await settleFrames(3);
    expect(mockGhosts[0].setJointValue).toHaveBeenCalledWith('joint1', 0.5);
    expect(mockGhosts[0].setJointValue).toHaveBeenCalledWith('joint2', 0);
    expect(mockGhosts[0].visible).toBe(true);
    const [mat0] = trailMaterials();
    expect(mat0.opacity).toBeGreaterThan(0);
    expect(mat0.opacity).toBeLessThanOrEqual(0.35);
    expect(mockRobot.applied).toEqual([]); // the live arm is never written by the trail
  });

  test('false → the clones leave the scene, only their materials are freed', async () => {
    const { rerender } = await mountLoaded(<UrdfTwin chronoTrail={{ count: 2 }} />);
    const ghosts = [...mockGhosts];
    const mats = trailMaterials();
    rerender(<UrdfTwin chronoTrail={false} />);
    ghosts.forEach((g) => expect(mockSceneOps).toContainEqual(['remove', g]));
    mats.forEach((m) => expect(m.dispose).toHaveBeenCalledTimes(1));
    ghosts.forEach((g) => g.meshes.forEach((m) => expect(m.geometry.dispose).not.toHaveBeenCalled()));
  });

  test('unmount detaches every clone BEFORE the dispose traverse and frees only their materials', async () => {
    const { unmount } = await mountLoaded(<UrdfTwin chronoTrail={{ count: 2 }} />);
    const ghosts = [...mockGhosts];
    const mats = trailMaterials();
    unmount();
    const traversedAt = mockSceneOps.map((op) => op[0]).lastIndexOf('traverse');
    expect(traversedAt).toBeGreaterThan(-1);
    ghosts.forEach((g) => {
      const removedAt = mockSceneOps.findIndex((op) => op[0] === 'remove' && op[1] === g);
      expect(removedAt).toBeGreaterThan(-1);
      expect(removedAt).toBeLessThan(traversedAt);
      g.meshes.forEach((m) => expect(m.geometry.dispose).not.toHaveBeenCalled());
    });
    mats.forEach((m) => expect(m.dispose).toHaveBeenCalledTimes(1));
  });

  // D30: decided once when the renderer is created, from the unmasked WebGL
  // renderer name; a software rasteriser builds no ghost at all.
  test.each([
    'ANGLE (Google, Vulkan 1.3.0 (SwiftShader Device (LLVM 10.0.0) (0x0000C0DE)), SwiftShader driver)',
    'llvmpipe (LLVM 15.0.7, 256 bits)',
    'ANGLE (Microsoft, Microsoft Basic Render Driver Direct3D11 vs_5_0 ps_5_0, D3D11)',
  ])('a software renderer (%s) builds no clones', async (name) => {
    mockGlRendererName = name;
    await mountLoaded(<UrdfTwin chronoTrail />);
    await settleFrames(2);
    expect(mockRobot.clone).not.toHaveBeenCalled();
    expect(trailMaterials()).toHaveLength(0);
  });

  test('a GPU renderer keeps the trail', async () => {
    mockGlRendererName = 'ANGLE (Intel, Intel(R) UHD Graphics 620 Direct3D11 vs_5_0 ps_5_0, D3D11)';
    await mountLoaded(<UrdfTwin chronoTrail />);
    await waitFor(() => expect(mockRobot.clone).toHaveBeenCalledTimes(8));
  });
});

// The arm, the hemisphere's ground light and the simulator's table slab come
// from the palette read once at mount (D26/D27): the web build keeps exactly
// what it drew (urdf-loader's own <material> stays on the meshes, the 0x33373d
// ground, the 0x2a2e34 slab); the student build puts its cream link material
// back on every mesh after urdf-loader's done(), warms the ground light and
// draws the slab in --su-scr-3.
describe('UrdfTwin — arm, ground light and table slab (web unchanged, „Sucher" cream)', () => {
  const linkMaterial = () => mockStandardMaterials.find((m) => m.opts && m.opts.roughness === 0.6 && m.opts.side === undefined && !m.opts.transparent);
  const tableMaterial = () => mockStandardMaterials.find((m) => m.opts && m.opts.roughness === 0.95);
  async function mountLoaded(ui) {
    render(ui);
    await waitFor(() => expect(mockStlLoads.length).toBe(MOCK_URDF_MESH_COUNT));
    await act(async () => { mockStlLoads.forEach((l) => l.finish()); });
    await waitFor(() => expect(mockMeshDone).toHaveLength(MOCK_URDF_MESH_COUNT));
  }
  afterEach(() => { document.documentElement.removeAttribute('data-ui'); });

  test('without data-ui (the web build): the original link material, the URDF material on the meshes, ground 0x33373d, slab 0x2a2e34', async () => {
    await mountLoaded(<UrdfTwin showTable />);
    expect(linkMaterial().opts).toEqual({ color: 0xbfc4cc, metalness: 0.25, roughness: 0.6 });
    mockMeshDone.forEach((m) => expect(m.material).toBe(MOCK_URDF_MATERIAL));
    expect(mockHemiCtor).toHaveBeenCalledTimes(1);
    expect(mockHemiCtor).toHaveBeenCalledWith(0xffffff, 0x33373d, 1.1);
    expect(tableMaterial().opts.color).toBe(0x2a2e34);
  });

  test('under data-ui="sucher": the cream link material on every mesh, a warm ground, the --su-scr-3 slab', async () => {
    document.documentElement.setAttribute('data-ui', 'sucher');
    await mountLoaded(<UrdfTwin showTable />);
    const link = linkMaterial();
    expect(link.opts).toEqual({ color: SUCHER_LINK_COLOR, metalness: SUCHER_LINK_METALNESS, roughness: 0.6 });
    mockMeshDone.forEach((m) => expect(m.material).toBe(link));
    expect(mockHemiCtor).toHaveBeenCalledWith(0xffffff, SUCHER_HEMI_GROUND, 1.1);
    expect(tableMaterial().opts.color).toBe(0x24201d);
  });
});

/* eslint-disable testing-library/no-container, testing-library/no-node-access --
   these tests pin markup: the web build's exact class strings and the Sucher chip's DOM. */
describe('UrdfTwin — screen palette and chips (web unchanged, „Sucher" warm)', () => {
  const WEB_ROOT = 'relative w-full h-full rounded-[var(--radius-lg)] overflow-hidden bg-[#1a1d23]';
  const WEB_CHIP = 'absolute top-2 left-2 z-10 h-7 px-2.5 rounded-full bg-white/[0.08] border border-white/15 '
    + 'backdrop-blur-md flex items-center gap-1.5 text-[11px] text-white/80 font-mono';
  const WEB_HINT = 'px-3 py-1.5 rounded-full bg-black/55 border border-white/15 backdrop-blur-md text-[12px] text-white/85';
  afterEach(() => { document.documentElement.removeAttribute('data-ui'); });

  test('without data-ui (the web build): the original colours and the original chip markup', async () => {
    const { container } = render(<UrdfTwin />);
    expect(mockScenes).toHaveLength(1);
    expect(mockScenes[0].background.value).toBe(0x1a1d23);
    expect(mockGridCtor).toHaveBeenCalledTimes(1);
    expect(mockGridCtor).toHaveBeenCalledWith(1, 20, 0x3a3f47, 0x2a2e34);
    expect(container.firstChild.className).toBe(WEB_ROOT);
    const chip = screen.getByText('Follower-Modell');
    expect(chip.className).toBe(WEB_CHIP);
    expect(chip.firstChild.className).toBe('w-1.5 h-1.5 rounded-full');
    expect(chip.firstChild.style.background).toBe('rgb(154, 160, 166)');
    expect(screen.getByText('Wartet auf Gelenkdaten …').className).toBe(WEB_HINT);
    expect(container.querySelector('.su-read, .su-led, .su-twin')).toBeNull();

    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    act(() => mockSubscribe.mock.calls[0][0]({ name: ['joint1'], position: [0.1] }));
    await waitFor(() => expect(chip.firstChild.style.background).toBe('var(--accent)'));
  });

  test('under data-ui="sucher": the Screen colour, a warm grid and glass Readout-sm chips', async () => {
    document.documentElement.setAttribute('data-ui', 'sucher');
    const { container } = render(<UrdfTwin />);
    expect(mockScenes[0].background.value).toBe(0x141210);
    expect(mockGridCtor).toHaveBeenCalledWith(1, 20, 0x2c2926, 0x221f1c);
    expect(container.firstChild).toHaveClass('su-twin');
    expect(container.firstChild).not.toHaveClass('bg-[#1a1d23]');
    const chip = screen.getByText('Follower-Modell').closest('.su-read');
    expect(chip).toHaveClass('su-read--sm', 'su-read--glass', 'su-twin__chip');
    expect(chip.querySelector('.su-led')).toHaveClass('su-led--off');
    const hint = screen.getByText('Wartet auf Gelenkdaten …').closest('.su-read');
    expect(hint).toHaveClass('su-read--sm', 'su-read--glass');
    expect(hint.parentElement).toHaveClass('su-twin__hint');

    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    act(() => mockSubscribe.mock.calls[0][0]({ name: ['joint1'], position: [0.1] }));
    await waitFor(() => expect(chip.querySelector('.su-led')).toHaveClass('su-led--ok'));
    expect(screen.queryByText('Wartet auf Gelenkdaten …')).not.toBeInTheDocument();
  });

  test('„Sucher": the simulator twin lights its chip blue (info)', async () => {
    document.documentElement.setAttribute('data-ui', 'sucher');
    render(<UrdfTwin jointTopic="/sim/joint_states" />);
    await waitFor(() => expect(mockSubscribe).toHaveBeenCalledTimes(1));
    act(() => mockSubscribe.mock.calls[0][0]({ name: ['joint1'], position: [0.1] }));
    const chip = screen.getByText('Follower-Modell').closest('.su-read');
    await waitFor(() => expect(chip.querySelector('.su-led')).toHaveClass('su-led--info'));
  });

  test('decided once at mount: a later data-ui change does not restyle a mounted twin', () => {
    const { container, rerender } = render(<UrdfTwin />);
    document.documentElement.setAttribute('data-ui', 'sucher');
    rerender(<UrdfTwin showPath />);
    expect(container.firstChild.className).toBe(WEB_ROOT);
    expect(mockScenes).toHaveLength(1);
    expect(mockColorCtor).toHaveBeenCalledWith(0x1a1d23);
    expect(mockColorCtor).not.toHaveBeenCalledWith(0x141210);
  });

  test('showChrome=false draws no chip in either build', () => {
    document.documentElement.setAttribute('data-ui', 'sucher');
    render(<UrdfTwin showChrome={false} />);
    expect(screen.queryByText('Follower-Modell')).toBeNull();
    expect(screen.queryByText('Wartet auf Gelenkdaten …')).toBeNull();
  });
});
/* eslint-enable testing-library/no-container, testing-library/no-node-access */
