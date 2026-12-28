// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// Draws the frames of one scene of v1_pictures.py (SCENE: metres; x forward, y up, z to the robot's right) as transparent
// PNGs and posts them back with the places of its anchors, in pixels. The light, the colours and the camera are those of
// every robot picture of the student app: change them and one robot looks unlike the other.
import * as THREE from 'three';
import { STLLoader } from 'three/examples/jsm/loaders/STLLoader.js';
import URDFLoader from 'urdf-loader';

const S = await (await fetch('/scene.json')).json();
const [W, H] = S.size;
const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true, preserveDrawingBuffer: true });
renderer.setSize(W, H);
renderer.setClearColor(0x000000, 0);
const scene = new THREE.Scene();

function sun(colour, strength, x, y, z) {
  const light = new THREE.DirectionalLight(colour, strength);
  light.position.set(x, y, z);
  scene.add(light);
  return light;
}

const paint = {};
if (S.glyph) { // lit white: v1_pictures.py makes opacity of the tone
  renderer.outputColorSpace = THREE.LinearSRGBColorSpace;
  for (const what of ['follower', 'leader', 'accent']) paint[what] = new THREE.MeshLambertMaterial({ color: 0xffffff });
  scene.add(new THREE.AmbientLight(0xffffff, 0.5));
  sun(0xffffff, 1.15, 0.6, 1.2, 0.9);
} else {
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFShadowMap;
  for (const [what, color, roughness] of [['follower', 0xE9E4DA, 0.6], ['leader', 0xB4AEA3, 0.6], ['accent', 0xFF5B1F, 0.42]]) {
    paint[what] = new THREE.MeshStandardMaterial({ color, roughness, metalness: 0 });
  }
  scene.add(new THREE.HemisphereLight(0xffffff, 0x6e675e, 1.2));
  sun(0xffd2b8, 1.2, -0.9, 0.7, -0.6);
  const key = sun(0xfff6ec, 2.2, 0.5, 1.4, 0.9);
  key.castShadow = true;
  key.shadow.mapSize.set(2048, 2048);
  Object.assign(key.shadow.camera, { left: -0.7, bottom: -0.7, right: 0.7, top: 0.7 });
  key.shadow.radius = 5;
  key.shadow.bias = -0.0005;
}

function solid(geometry, material, shadow = true) {
  const mesh = new THREE.Mesh(geometry, material);
  mesh.castShadow = shadow;
  mesh.receiveShadow = true;
  return mesh;
}

// `against`: `at` counts from where these links of the follower end in front, in the first frame. `anchor`: its middle is one.
const anchors = {};
function block({ size, at, against, anchor, color, roughness, opacity }) {
  const material = new THREE.MeshStandardMaterial({ color, roughness, opacity: opacity ?? 1, transparent: opacity !== undefined });
  const mesh = solid(new THREE.BoxGeometry(...size), material, opacity === undefined);
  mesh.position.set(...at);
  if (against) mesh.position.x += Math.max(...against.map((link) => new THREE.Box3().setFromObject(arms.follower.links[link], true).max.x));
  scene.add(mesh);
  if (anchor) anchors[anchor] = mesh.position;
}

async function arm({ url, at = [0, 0], yaw, paint: body, accent }) {
  const robot = await new Promise((done, failed) => {
    const manager = new THREE.LoadingManager();
    const loader = new URDFLoader(manager);
    let loaded;
    loader.loadMeshCb = (path, _manager, add) => new STLLoader(manager).load(path, (g) => { g.computeVertexNormals(); add(solid(g)); }, undefined, failed);
    manager.onLoad = () => done(loaded);
    loader.load(url, (r) => { loaded = r; }, undefined, failed);
  });
  robot.rotation.set(-Math.PI / 2, 0, yaw);
  const colour = (links, what) => links.forEach((link) => link.traverse((o) => { if (o.isMesh) o.material = paint[what]; }));
  colour([robot], body); // a URDF may bring colours of its own
  colour(accent.map((link) => robot.links[link]), 'accent');
  const place = new THREE.Group();
  place.position.set(at[0], 0, at[1]);
  scene.add(place.add(robot));
  return robot;
}

const arms = Object.fromEntries(await Promise.all(Object.entries(S.arms).map(async ([name, a]) => [name, await arm(a)])));

function pose(joints) {
  Object.values(arms).forEach((robot) => Object.entries(joints).forEach(([joint, value]) => {
    if (!robot.joints[joint]) throw new Error(`no joint ${joint}`);
    robot.setJointValue(joint, value);
  }));
  scene.updateMatrixWorld(true);
}
pose(S.frames[0]);
(S.blocks || []).forEach(block);

// One fit for all frames, so that nothing jumps. The box comes first: the camera looks at its middle.
const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.01, 20);
const box = new THREE.Box3();
let lowest = Infinity;
S.frames.forEach((joints) => {
  pose(joints);
  box.union(new THREE.Box3().setFromObject(scene, true));
  Object.values(arms).forEach((robot) => { lowest = Math.min(lowest, new THREE.Box3().setFromObject(robot, true).min.y); });
});
const middle = box.getCenter(new THREE.Vector3());
const [az, el] = S.camera;
camera.position.set(Math.cos(el) * Math.cos(az), Math.sin(el), Math.cos(el) * Math.sin(az)).multiplyScalar(3).add(middle);
camera.lookAt(middle);
camera.updateMatrixWorld(true);
const seen = new THREE.Box2();
const point = new THREE.Vector3();
S.frames.forEach((joints) => {
  pose(joints);
  scene.traverse((o) => {
    if (!o.isMesh) return;
    const corners = o.geometry.attributes.position;
    for (let i = 0; i < corners.count; i += 1) seen.expandByPoint(point.fromBufferAttribute(corners, i).applyMatrix4(o.matrixWorld).applyMatrix4(camera.matrixWorldInverse));
  });
});
const centre = seen.getCenter(new THREE.Vector2());
const wide = seen.getSize(new THREE.Vector2()).multiplyScalar(0.5 * (1 + 2 * S.air));
const half = Math.max(wide.y, wide.x * (H / W));
Object.assign(camera, { left: centre.x - half * (W / H), right: centre.x + half * (W / H), top: centre.y + half, bottom: centre.y - half });
camera.updateProjectionMatrix();

const frames = S.frames.map((joints) => { pose(joints); renderer.render(scene, camera); return renderer.domElement.toDataURL('image/png').split(',')[1]; });
pose(S.frames[0]);
Object.entries(S.anchors || {}).forEach(([name, { arm: of, link, at }]) => {
  anchors[name] = new THREE.Vector3(...at);
  if (of) arms[of].links[link].localToWorld(anchors[name]);
});
const pixels = Object.fromEntries(Object.entries(anchors).map(([name, place]) => {
  const { x, y } = place.clone().project(camera);
  return [name, [((x + 1) / 2) * W, ((1 - y) / 2) * H]];
}));
await fetch('/done', { method: 'POST', body: JSON.stringify({ frames, anchors: pixels, lowest }) });
