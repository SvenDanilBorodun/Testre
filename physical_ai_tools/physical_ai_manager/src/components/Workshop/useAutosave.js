/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import * as Blockly from 'blockly/core';
import { get as idbGet, set as idbSet, del as idbDel } from 'idb-keyval';
import toast from 'react-hot-toast';
import { DE } from './blocks/messages_de';
import { slimSavePayload } from '../../utils/blocklyPayload';
import { toastIcon } from '../icons/toast';
import { loadProgram } from './loadProgram';

const STORAGE_KEY = 'edubotics:workshop:autosave';
// Names the BROWSER SESSION, so the un-signed-in autosave bucket is per-session
// instead of one bucket shared by everyone who ever sat at the PC. Since the
// student login gate (utils/authGate) that bucket is reached by ONE path only —
// the „Ohne Anmeldung fortfahren" offline escape — but it is still reachable,
// so the fallback stays. See autosaveSessionScope.
const SESSION_SCOPE_KEY = 'edubotics_workshop_autosave_session';
const SAVE_INTERVAL_MS = 15_000;
const DEBOUNCE_MS = 750;
// Mirror the server-side validate_blockly_json byte ceiling so we
// don't autosave a payload that the cloud API will later reject.
const MAX_JSON_BYTES = 256 * 1024;

function debounce(fn, wait) {
  let t = null;
  const wrapped = (...args) => {
    if (t) clearTimeout(t);
    t = setTimeout(() => {
      t = null;
      fn(...args);
    }, wait);
  };
  wrapped.cancel = () => {
    if (t) {
      clearTimeout(t);
      t = null;
    }
  };
  return wrapped;
}

function nowMs() {
  return Date.now();
}

// Last resort for a browser that throws on the bare sessionStorage property
// access (a WebView2 with storage disabled — the codebase's standing assumption
// for every storage touch). Per DOCUMENT rather than per session: a reload then
// loses crash recovery, which is strictly better than sharing one bucket.
let memoryScopeId = null;

function newScopeId() {
  try {
    if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
      return crypto.randomUUID();
    }
  } catch (e) {
    /* no crypto — fall through to the time+random form below */
  }
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

/**
 * An opaque id naming THIS browser session, minted once and kept in
 * sessionStorage.
 *
 * WHY. A German school runs EduBotics on Windows student PCs under ONE shared
 * Windows account: one WebView2 profile, one IndexedDB, many students. The
 * student app used to be fully usable without a cloud login — only Training and
 * Inferenz gated on one — so `scopeKey` (the Supabase user id) was frequently
 * null, and the old `scopeKey ? … : STORAGE_KEY` fallback put EVERY such session
 * into the SAME bucket. The next student's Roboter Studio then restored the
 * previous one's workspace on mount.
 *
 * The student login gate (utils/authGate) NARROWED that population without
 * removing it: `scopeKey` is null only on the „Ohne Anmeldung fortfahren"
 * offline escape now, which a student reaches after a login attempt has proven
 * the auth service unreachable. Rarer, still live — do not delete the
 * fallback.
 *
 * sessionStorage is the carrier because of what has to survive and what must
 * not. Crash recovery — the entire point of autosave — has to survive a RELOAD,
 * which a module-level variable would not; and the bucket must not survive the
 * WINDOW, which localStorage would. sessionStorage is scoped to exactly the tab,
 * which for the student surface is the WebView2 window `EduBotics.exe --webview`
 * spawns, so closing the app ends the session and the next student starts clean.
 *
 * RESIDUAL, stated because it is inherent to "per session" and not to this
 * implementation: two students who hand the PC over WITHOUT closing that window
 * share the session, hence the bucket. Recorded in docs/KNOWN-ISSUES.md.
 */
export function autosaveSessionScope() {
  try {
    const existing = sessionStorage.getItem(SESSION_SCOPE_KEY);
    if (existing) return existing;
    const minted = newScopeId();
    sessionStorage.setItem(SESSION_SCOPE_KEY, minted);
    return minted;
  } catch (e) {
    if (!memoryScopeId) memoryScopeId = newScopeId();
    return memoryScopeId;
  }
}

/**
 * Persist Blockly workspace JSON to IndexedDB — the local CRASH RECOVERY of a
 * Blockly document. It returns a manual-save callback, a clear, and whether
 * the restore ran. It reports no save time: the toolbar shows the CLOUD save
 * (WorkshopPage's save status), never this one.
 *
 * @param {object} options
 * @param {Blockly.WorkspaceSvg | null} options.workspace
 * @param {boolean} options.enabled - false on cloud-only mode if you
 *   want to disable autosave (we still enable on cloud-only since the
 *   workflow JSON is the same shape).
 * @param {string|null} options.scopeKey - extra namespace (the Supabase user
 *   id) so two students sharing a browser don't see each other's autosave. When
 *   null — since the login gate, only a student on the „Ohne Anmeldung
 *   fortfahren" offline escape — the bucket is namespaced by
 *   `autosaveSessionScope()` instead, never shared.
 * @param {(json: object, facts: object) => void} options.onRestore - called
 *   once on mount with the restored payload (caller can decide to apply it)
 *   and what the draft remembers of it (`about`; {} in an older draft).
 * @param {((workspace) => object|null) | null} options.about - what the draft
 *   remembers beside the canvas: its row, whether it was saved, its simulator
 *   table. Null: this canvas is not the open document any more, and nothing is
 *   written.
 * @param {*} options.changed - another value when that changed: the draft says
 *   so at once, for the window may be closed right after a save.
 */
export function useAutosave({
  workspace,
  enabled = true,
  scopeKey = null,
  onRestore = null,
  about = null,
  changed = null,
} = {}) {
  const [hasRestored, setHasRestored] = useState(false);
  const restoreCalledRef = useRef(false);
  const loadingFlagRef = useRef(false);

  // ALWAYS namespaced. The signed-in path is byte-identical to before
  // (`${STORAGE_KEY}:${supabase user id}`); the un-scoped case falls back to the
  // browser-session id rather than to the bare key, which every signed-out
  // session used to share. Kept on one line and mentioning STORAGE_KEY on
  // purpose: sessionScope.test.js's coverage scan resolves a namespaced key by
  // reading the literal consts its SINGLE-LINE initializer names, and refuses —
  // rather than silently skips — an initializer it cannot resolve.
  const storageKey = `${STORAGE_KEY}:${scopeKey || autosaveSessionScope()}`;

  // Save current workspace state. Called by debounced listener,
  // periodic timer, and manual save action.
  const save = useCallback(async () => {
    if (!enabled || !workspace) return;
    if (loadingFlagRef.current) return;
    const facts = about ? about(workspace) : {};
    if (!facts) return;
    let state;
    try {
      state = Blockly.serialization.workspaces.save(workspace);
    } catch (e) {
      console.error('useAutosave: serialize failed', e);
      return;
    }
    let serialized;
    try {
      serialized = JSON.stringify(state);
    } catch (e) {
      console.error('useAutosave: stringify failed', e);
      return;
    }
    // Measure UTF-8 bytes (what the server's 256KB cap actually
    // checks), not JS string-length, so we don't autosave a payload
    // that would be rejected by the server. Audit §J6.
    const utf8Bytes = (text) =>
      (typeof TextEncoder !== 'undefined'
        ? new TextEncoder().encode(text).length
        : text.length);
    let payload = state;
    if (utf8Bytes(serialized) > MAX_JSON_BYTES) {
      // The FULL serializer output also carries the editor PLUGINS' state —
      // `backpack`, and `suggested-blocks`, which gains a little on every block
      // a student drags and is never trimmed. This cap mirrors the SERVER's,
      // and the server is only ever sent the DOCUMENT (`slimSavePayload`), so
      // plugin state must not be what refuses a crash-recovery snapshot: retry
      // with the document alone. Losing a stash is not losing work; losing the
      // snapshot is. A document that is itself too big still gets the German
      // toast below — which is then the true diagnosis.
      let documentSerialized;
      try {
        payload = slimSavePayload(state);
        documentSerialized = JSON.stringify(payload);
      } catch (e) {
        console.error('useAutosave: slim stringify failed', e);
        return;
      }
      if (utf8Bytes(documentSerialized) > MAX_JSON_BYTES) {
        // Audit §autosave-r1: distinguish "workflow exceeds the 256 KB
        // server cap" from "IndexedDB quota exceeded". They are two
        // different failure modes with two different remedies — telling
        // a student their browser is full when the actual issue is a
        // bloated workflow sends them down the wrong recovery path.
        toast.error(DE.AUTOSAVE_TOO_BIG, { id: 'autosave-too-big' });
        return;
      }
    }
    try {
      await idbSet(storageKey, { ...facts, state: payload, ts: nowMs() });
    } catch (e) {
      const msg = (e && e.name) || '';
      if (msg === 'QuotaExceededError') {
        toast.error(DE.AUTOSAVE_QUOTA_FULL, { id: 'autosave-quota' });
      } else {
        console.error('useAutosave: idb-set failed', e);
      }
    }
  }, [enabled, workspace, storageKey, about]);

  // Restore on mount.
  useEffect(() => {
    if (!enabled || !workspace) return;
    if (restoreCalledRef.current) return;
    restoreCalledRef.current = true;

    // Reclaim the PRE-namespacing bucket. Fielded machines carry a bare
    // `edubotics:workshop:autosave` written by every signed-out session that
    // ever ran here, and `storageKey` above can no longer produce that name — so
    // it is unreachable work, not live state, and deleting it removes the
    // disclosure instead of destroying anything a student can still get to.
    // Exactly the ONE legacy name, deliberately not an `idb-keyval` keys()
    // enumeration: a pattern sweep over this namespace could match a real
    // `:<user id>` bucket and destroy work. Fire-and-forget so it cannot delay
    // the restore below.
    idbDel(STORAGE_KEY).catch(() => undefined);

    let cancelled = false;
    (async () => {
      try {
        const cached = await idbGet(storageKey);
        if (cancelled) return;
        if (!cached || !cached.state) {
          setHasRestored(true);
          return;
        }
        if (typeof onRestore === 'function') {
          // Defer to the parent so it can decide whether to clobber an
          // already-loaded server workflow with the autosaved version.
          const { state, ts: _ts, ...facts } = cached;
          onRestore(state, facts);
        } else {
          // No parent handler — we apply directly.
          loadingFlagRef.current = true;
          try {
            loadProgram(cached.state, workspace);
          } finally {
            loadingFlagRef.current = false;
          }
          toast(DE.AUTOSAVE_RESTORED, { icon: toastIcon('save') });
        }
        setHasRestored(true);
      } catch (e) {
        console.error('useAutosave: idb-get failed', e);
        setHasRestored(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [enabled, workspace, storageKey, onRestore]);

  // Wire the change listener + periodic timer.
  useEffect(() => {
    if (!enabled || !workspace) return undefined;
    const debouncedSave = debounce(() => {
      save();
    }, DEBOUNCE_MS);
    const listener = () => {
      if (loadingFlagRef.current) return;
      debouncedSave();
    };
    workspace.addChangeListener(listener);
    const interval = setInterval(() => {
      save();
    }, SAVE_INTERVAL_MS);
    return () => {
      workspace.removeChangeListener(listener);
      clearInterval(interval);
      debouncedSave.cancel();
    };
  }, [enabled, workspace, save]);

  // Not before the stored draft was read: this would overwrite it.
  useEffect(() => {
    if (hasRestored) save();
  // Only when that changed; an edit of the canvas waits for its debounce.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [changed]);

  const clearAutosave = useCallback(async () => {
    try {
      await idbDel(storageKey);
    } catch (e) {
      console.error('useAutosave: idb-del failed', e);
    }
  }, [storageKey]);

  return { save, clearAutosave, hasRestored };
}
