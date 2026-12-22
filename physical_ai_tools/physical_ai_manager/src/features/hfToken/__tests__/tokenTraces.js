// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.
//
// Test helper (not a test): what of a token a text that merely ENCODES it still
// shows. The twin of test_hf_token_crypto.py::traces.

const base64url = (bytes) => Buffer.from(bytes).toString('base64url');

/** The token, its tail, and the tail as base64url writes it at each of its three
 *  places in a group. Each has 12 characters or more, so that no random envelope
 *  meets one by chance; „hf_“ is met about once in 1 600. */
export function tokenTraces(token) {
  const tail = token.slice(-12);
  const encoded = [0, 1, 2].map((before) => {
    const bytes = Buffer.concat([Buffer.alloc(before), Buffer.from(tail), Buffer.alloc(3)]);
    // what its neighbours do not touch
    return base64url(bytes).slice(Math.ceil((before * 8) / 6), Math.floor(((before + tail.length) * 8) / 6));
  });
  return [token, tail, ...encoded];
}

/** The traces of `token` that `text` shows; an envelope shows none. */
export const tracesIn = (text, token) => tokenTraces(token).filter((trace) => text.includes(trace));

/** An „encryption“ that only encodes: `wire` with the token in place of its ciphertext. */
export const onlyEncoded = (wire, token, before = 0) => [
  ...wire.split('.').slice(0, 3),
  base64url(Buffer.concat([Buffer.alloc(before, 'x'), Buffer.from(token)])),
].join('.');
