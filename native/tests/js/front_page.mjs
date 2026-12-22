// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// Spec C, C4-07: the page's own clients against the station front.
//
//   node front_page.mjs rosbridge <origin> <cookie>
//   node front_page.mjs daten <origin> <cookie> <link token>
//
// `rosbridge` runs utils/rosConnectionManager.js with the app's own roslib and writes one JSON line per event until
// its stdin ends: {connected: n, answer} with a service call's answer over connection n, and {closed: code}. Node
// opens a WebSocket without what a browser adds by itself, so the `ws` class roslib uses gets the window's Cookie
// and Origin here, and nothing else is changed. `daten` runs features/editDataset/api/datenHttp.js and writes one
// JSON object: every answer as the module gave it to the page.

import { appRequire, appUrl, importApp, moduleUrl } from './app_source.mjs';

const [mode, origin, cookie, token] = process.argv.slice(2);
const say = (event) => process.stdout.write(`${JSON.stringify(event)}\n`);

async function rosbridge() {
  const wsPath = appRequire.resolve('ws', { paths: [appRequire.resolve('roslib')] });
  const NodeWebSocket = appRequire(wsPath);
  appRequire.cache[wsPath].exports = class extends NodeWebSocket {
    constructor(url) {
      super(url, { origin, headers: { Cookie: cookie } });
      this.on('close', (code) => say({ closed: code }));
    }
  };
  console.log = () => {};
  console.warn = () => {};
  console.error = () => {};
  globalThis.appRoslib = appRequire('roslib');
  const generation = appUrl('src/utils/rosConnectionGeneration.js');
  const { subscribeRosConnectionGeneration, rosConnectionGeneration } = await import(generation);
  const { default: manager } = await importApp('src/utils/rosConnectionManager.js', {
    roslib: moduleUrl('export default globalThis.appRoslib;'), './rosConnectionGeneration': generation });
  subscribeRosConnectionGeneration(() => {
    const connected = rosConnectionGeneration();
    new globalThis.appRoslib.Service({ ros: manager.getCurrentConnection(), name: '/transcript/set_bool',
      serviceType: 'std_srvs/srv/SetBool' }).callService(new globalThis.appRoslib.ServiceRequest({ data: false }),
      (answer) => say({ connected, answer }), (error) => say({ connected, error }));
  });
  manager.getConnection(`${origin.replace('http', 'ws')}/rosbridge`).catch(() => {});
  process.stdin.on('end', () => process.exit(0)).resume();
}

async function daten() {
  const statuses = [];
  const fetchImpl = async (url, options) => {
    const response = await fetch(origin + url, { ...options, headers: { ...options.headers, Cookie: cookie } });
    statuses.push(response.status);
    return response;
  };
  const module = await importApp('src/features/editDataset/api/datenHttp.js', {
    '../datenContract': appUrl('src/features/editDataset/datenContract.js'),
    '../../piAuth/piAuth': moduleUrl('export function noteUnauthorized() {}') });
  const answered = (promise) => promise.catch((error) => ({ code: error.code, status: error.status }));
  const result = {
    healthy: await module.sidecarHealthy({ fetchImpl }),
    summary: await answered(module.getJson(module.dsUrl(token, 'summary'), { fetchImpl })),
    refused: await answered(module.getJson(module.dsUrl('v1.x.y', 'summary'), { fetchImpl })),
    clip: await module.classifyMedia(module.clipUrl(token, 0, 0), { fetchImpl }),
    noClip: await module.classifyMedia(module.clipUrl(token, 99, 0), { fetchImpl }),
  };
  say({ ...result, statuses });
}

await (mode === 'rosbridge' ? rosbridge() : daten());
