// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// Spec C, C4-06 acceptance 6b: React's own reader reads the MJPEG source.
//
//   node mjpeg_reader.mjs <url> <header name> <header value> <frames> <seconds>
//
// fetches the stream as hooks/useMjpegStream.js does (`fetch`, `cache: 'no-store'`), parses it with
// utils/mjpegStream.js::createMjpegParser and the boundary its boundaryFromContentType reads from the response's
// Content-Type, writes `OPEN` once the response's head arrived, and stops after <frames> frames or <seconds>. One
// JSON object on stdout: the status, the Content-Type, every frame (base64, in order) and the parser's resyncs.

import { importApp } from './app_source.mjs';

const [url, headerName, headerValue, wanted, seconds] = process.argv.slice(2);
const { createMjpegParser, boundaryFromContentType } = await importApp('src/utils/mjpegStream.js');
const controller = new AbortController();
const timer = setTimeout(() => controller.abort(), Number(seconds) * 1000);
const result = { status: null, contentType: null, frames: [], resyncs: null };
let parser = null;
try {
  const response = await fetch(url, { cache: 'no-store', signal: controller.signal,
    headers: { [headerName]: headerValue } });
  result.status = response.status;
  result.contentType = response.headers.get('content-type');
  process.stdout.write('OPEN\n');
  parser = createMjpegParser({ boundary: boundaryFromContentType(result.contentType) });
  const reader = response.body.getReader();
  while (result.frames.length < Number(wanted)) {
    const { value, done } = await reader.read();
    if (done) break;
    for (const frame of parser.push(value)) {
      result.frames.push(Buffer.from(frame.bytes).toString('base64'));
    }
  }
  controller.abort();
} catch (error) {
  if (error.name !== 'AbortError') throw error;
}
clearTimeout(timer);
result.resyncs = parser === null ? null : parser.stats.resyncs;
process.stdout.write(`${JSON.stringify(result)}\n`);
