// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

// The options every test that injects a real Blockly workspace starts with
// (not a test file: vitest's include names only *.test.js / *.test.jsx).
//
// Blockly 12 fetches its three sounds at every inject that has sounds on,
// whether or not Web Audio exists (WorkspaceAudio.load; nothing catches that
// promise). Without `media` it fetches them from Google's
// blockly-demo.appspot.com, and on a slow network the fetch failed with
// ETIMEDOUT as an unhandled rejection that failed react-tests. With our own
// media path and sounds on, Node's fetch in jsdom cannot parse the relative
// URL and rejects at once. So: our media path, and no sounds, which is what
// BlocklyWorkspace asks for where there is no AudioContext (jsdom).
// blocklyMedia.test.js holds the path equal to BLOCKLY_MEDIA_PATH and every
// test inject to these options.
export const BLOCKLY_TEST_INJECT_OPTIONS = Object.freeze({
  media: '/blockly-media/',
  sounds: false,
});
