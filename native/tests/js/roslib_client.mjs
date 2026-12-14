// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// Spec C, C4-06's roslib check: the app's own roslib 1.4.1 (physical_ai_manager/node_modules) against the rosbridge
// subset - subscribe, call, unsubscribe.
//
//   node native/tests/js/roslib_client.mjs [<internal port> <internal secret>]
//
// Without arguments it starts the subset host itself (rosbridge_transcript.py --serve subset, with the interpreter
// EDUBOTICS_NATIVE_PYTHON names, else python3). roslib in Node opens its WebSocket with no header of its own, so the
// connection goes through a relay here that adds the internal header to the request, as the station does. One JSON
// object on stdout; the exit code is 0 only when every step answered as rosbridge 2.4.2 does.

import { spawn } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import net from 'node:net';
import path from 'node:path';
import { REPO, appRequire } from './app_source.mjs';

const HEADER = 'X-EduBotics-Internal';
const STEP_MS = 20000;

function within(promise, what) {
  let timer;
  const late = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(`${what}: no answer within ${STEP_MS} ms`)), STEP_MS);
  });
  return Promise.race([promise, late]).finally(() => clearTimeout(timer));
}

async function startHost() {
  const python = process.env.EDUBOTICS_NATIVE_PYTHON || 'python3';
  const secret = randomBytes(32).toString('base64url');
  const host = spawn(python, ['-X', 'utf8', '-I', path.join(REPO, 'native', 'tests', 'differential',
    'rosbridge_transcript.py'), '--serve', 'subset'], { stdio: ['pipe', 'pipe', 'inherit'] });
  host.stdin.write(`${secret}\n`);
  const port = await within(new Promise((resolve, reject) => {
    let text = '';
    host.stdout.on('data', (chunk) => {
      text += chunk;
      const match = /READY (\d+)/.exec(text);
      if (match) resolve(Number(match[1]));
    });
    host.on('exit', (code) => reject(new Error(`the subset host ended (${code})`)));
  }), 'the subset host');
  return { port, secret, stop: () => host.stdin.end() };
}

function relay(port, secret) {
  const server = net.createServer((client) => {
    let head = Buffer.alloc(0);
    const onData = (chunk) => {
      head = Buffer.concat([head, chunk]);
      if (head.indexOf('\r\n\r\n') < 0) return;
      client.removeListener('data', onData);
      const line = head.indexOf('\r\n') + 2;
      const upstream = net.connect(port, '127.0.0.1', () => {
        upstream.write(Buffer.concat([head.subarray(0, line), Buffer.from(`${HEADER}: ${secret}\r\n`),
          head.subarray(line)]));
        client.pipe(upstream);
        upstream.pipe(client);
      });
      upstream.on('error', () => client.destroy());
      client.on('error', () => upstream.destroy());
    };
    client.on('data', onData);
  });
  return new Promise((resolve) => server.listen(0, '127.0.0.1', () => resolve(server)));
}

const rosLibrary = appRequire('roslib');
const version = appRequire('roslib/package.json').version;
const given = process.argv.slice(2);
const host = given.length === 2 ? { port: Number(given[0]), secret: given[1], stop: () => {} } : await startHost();
const server = await relay(host.port, host.secret);
const ros = new rosLibrary.Ros({ url: `ws://127.0.0.1:${server.address().port}/rosbridge` });
const result = { roslib: version };
try {
  await within(new Promise((resolve, reject) => { ros.on('connection', resolve); ros.on('error', reject); }),
    'connect');
  const call = (name, type, request) => within(new Promise((resolve) => {
    new rosLibrary.Service({ ros, name, serviceType: type }).callService(
      new rosLibrary.ServiceRequest(request),
      (values) => resolve({ ok: values }),
      (error) => resolve({ failed: error }),
    );
  }), `call ${name}`);
  const probe = async () => JSON.parse((await call('/transcript/do', 'physical_ai_interfaces/srv/DatenCommand',
    { action: 'probe', args_json: '{}' })).ok.result_json);
  const topic = new rosLibrary.Topic({ ros, name: '/transcript/latched', messageType: 'std_msgs/msg/String' });
  result.subscribed = await within(new Promise((resolve) => topic.subscribe(resolve)), 'subscribe');
  result.while_subscribed = (await probe()).latched_subscriptions;
  result.call = await call('/transcript/set_bool', 'std_srvs/srv/SetBool', { data: false });
  result.missing = await call('/nope/service', 'std_srvs/srv/Trigger', {});
  topic.unsubscribe();
  await new Promise((resolve) => setTimeout(resolve, 500));
  result.after_unsubscribe = (await probe()).latched_subscriptions;
} finally {
  ros.close();
  server.close();
  host.stop();
}
const ok = result.roslib === '1.4.1' && typeof result.subscribed?.data === 'string'
  && result.subscribed.data.startsWith('latched-') && result.while_subscribed >= 1
  && result.call.ok?.success === true && result.call.ok?.message === 'fast'
  && result.missing.failed === 'Service /nope/service does not exist' && result.after_unsubscribe === 0;
process.stdout.write(`${JSON.stringify({ ...result, ok })}\n`);
process.exitCode = ok ? 0 : 1;
