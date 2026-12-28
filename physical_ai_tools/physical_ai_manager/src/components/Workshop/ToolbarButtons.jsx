/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

import React, { useCallback, useEffect, useRef, useState } from 'react';
import * as Blockly from 'blockly/core';
import toast from 'react-hot-toast';
import { DE } from './blocks/messages_de';
import { THEME_KEYS, applyTheme } from './themes';
import Icon from '../icons/Icon';
import { saveStatusLabel } from './saveStatus';
import { readProgramFile } from './loadProgram';

// `st-tbtn`: the Sucher key look (studio.css, scoped to the student build).
const BUTTON_BASE =
  'st-tbtn inline-flex items-center justify-center gap-1.5 min-h-[28px] min-w-[28px] '
  + 'px-3 py-1.5 rounded-md text-sm font-medium border border-[var(--line)] '
  + 'bg-white text-[var(--ink)] hover:bg-[var(--bg-sunk)] '
  + 'disabled:opacity-50 disabled:cursor-not-allowed '
  + 'focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 '
  + 'focus-visible:ring-offset-1';

const PRIMARY_BUTTON =
  'st-tbtn st-tbtn--save inline-flex items-center justify-center gap-1.5 min-h-[28px] '
  + 'px-3 py-1.5 rounded-md text-sm font-medium '
  + 'bg-[var(--accent)] text-white hover:opacity-90 '
  + 'disabled:opacity-50 disabled:cursor-not-allowed '
  + 'focus:outline-none focus-visible:ring-2 focus-visible:ring-blue-500 '
  + 'focus-visible:ring-offset-1';

function readSavedTheme() {
  try {
    return localStorage.getItem('edubotics:workshop:theme') || 'standard';
  } catch (e) {
    return 'standard';
  }
}

function persistTheme(name) {
  try {
    localStorage.setItem('edubotics:workshop:theme', name);
  } catch (e) {
    /* ignore quota errors — non-essential setting */
  }
}

/**
 * Toolbar above the editor. Provides undo/redo, save, export, import, the
 * theme switcher and the save status (`saveStatus`, the page's
 * `{ savedAt, dirty }` of the CLOUD save — saveStatus.js). Acts on the Blockly
 * workspace; keeps no internal state about the workflow. An imported program
 * replaces the open document, so the page opens it (`onImport(json)`, true when
 * it did) and says why it cannot be right now (`importLockedReason`).
 *
 * In a CODE document (`codeMode`) „Rückgängig"/„Wiederholen" act on the
 * CodeMirror history through `codeCommandsRef` (the lazy CodeEditor sets
 * `{ undo, redo }` on it), and the Blockly-only tools — „Ansicht anpassen",
 * „Exportieren", „Importieren" and the theme select — are not rendered. The
 * window-level Strg+Y / Strg+Umschalt+Z do nothing there: inside the editor
 * CodeMirror's own history keys handle them, and outside it a redo without its
 * undo would surprise. Strg+S saves in both.
 */
function ToolbarButtons({
  workspace,
  codeMode = false,
  codeCommandsRef = null,
  saveStatus = { savedAt: null, dirty: false },
  onSave,
  saving = false,
  onExportPdf = null,
  onImport = null,
  importLockedReason = null,
  extra = null,
  leading = null,
}) {
  const [_, setTick] = useState(0);  // eslint-disable-line no-unused-vars
  const [theme, setTheme] = useState(readSavedTheme);
  const fileInputRef = useRef(null);

  // Apply theme on mount and whenever changed.
  useEffect(() => {
    if (workspace) applyTheme(workspace, theme);
  }, [workspace, theme]);

  // Re-render every 5 s so the save-age label stays current.
  // Audit §toolbar-r1: gate on visibility — when the tab is hidden, we
  // don't need to keep ticking React renders against a label nobody
  // is reading. Saves 12 wasted re-renders per minute on backgrounded
  // classroom kiosks left open overnight.
  useEffect(() => {
    const id = setInterval(() => {
      if (typeof document === 'undefined' || document.visibilityState === 'visible') {
        setTick((n) => n + 1);
      }
    }, 5_000);
    return () => clearInterval(id);
  }, []);

  const handleUndo = useCallback(() => {
    if (codeMode) {
      const commands = codeCommandsRef && codeCommandsRef.current;
      if (commands && typeof commands.undo === 'function') commands.undo();
      return;
    }
    if (workspace) workspace.undo(false);
  }, [workspace, codeMode, codeCommandsRef]);

  const handleRedo = useCallback(() => {
    if (codeMode) {
      const commands = codeCommandsRef && codeCommandsRef.current;
      if (commands && typeof commands.redo === 'function') commands.redo();
      return;
    }
    if (workspace) workspace.undo(true);
  }, [workspace, codeMode, codeCommandsRef]);

  // Keyboard shortcuts: Ctrl+S → save, Ctrl+Y / Ctrl+Shift+Z → redo.
  // Audit round-3 §U / §V — the toolbar's redo tooltip used to claim
  // Ctrl+Y but no handler was wired, and the save shortcut fired even
  // while the student was typing inside a text block field. Now we
  // skip the global shortcut when focus is inside a form/contentEditable
  // element so Blockly's own field input remains untouched.
  useEffect(() => {
    const handler = (e) => {
      const ctrlOrMeta = e.ctrlKey || e.metaKey;
      if (!ctrlOrMeta) return;
      // Don't fire global shortcuts while the user is editing a field.
      const t = e.target;
      if (t && typeof t.matches === 'function' && t.matches('input, textarea, [contenteditable=""], [contenteditable="true"]')) {
        return;
      }
      if (e.key === 's' || e.key === 'S') {
        e.preventDefault();
        if (typeof onSave === 'function') onSave();
        return;
      }
      // A code document: the redo shortcuts are CodeMirror's own (inside the
      // editor); outside it they do nothing.
      if (codeMode) return;
      // Ctrl+Y → redo (Windows/Linux convention)
      if (e.key === 'y' || e.key === 'Y') {
        e.preventDefault();
        handleRedo();
        return;
      }
      // Ctrl+Shift+Z → redo (Mac convention)
      if (e.shiftKey && (e.key === 'z' || e.key === 'Z')) {
        e.preventDefault();
        handleRedo();
        return;
      }
    };
    window.addEventListener('keydown', handler);
    return () => window.removeEventListener('keydown', handler);
  }, [onSave, handleRedo, codeMode]);

  const handleZoomFit = useCallback(() => {
    if (!workspace) return;
    if (typeof workspace.zoomToFit === 'function') {
      workspace.zoomToFit();
    } else {
      // Older Blockly fallback — no zoom-to-fit exposed.
      workspace.scrollCenter();
    }
  }, [workspace]);

  const handleExport = useCallback(() => {
    if (!workspace) return;
    let state;
    try {
      state = Blockly.serialization.workspaces.save(workspace);
    } catch (e) {
      toast.error('Export fehlgeschlagen.');
      return;
    }
    const blob = new Blob([JSON.stringify(state, null, 2)], {
      type: 'application/json',
    });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    const ts = new Date().toISOString().replace(/[:.]/g, '-');
    a.href = url;
    a.download = `roboter-studio-${ts}.json`;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    URL.revokeObjectURL(url);
  }, [workspace]);

  const handleImport = useCallback(() => {
    if (fileInputRef.current) fileInputRef.current.click();
  }, []);

  const handleFile = useCallback((e) => {
    const file = e.target.files && e.target.files[0];
    e.target.value = '';
    if (!file || !onImport) return;
    const reader = new FileReader();
    reader.onerror = () => toast.error(DE.IMPORT_UNREADABLE);
    reader.onload = () => {
      const { json, error } = readProgramFile(reader.result, file.name);
      if (error) toast.error(error);
      else if (onImport(json)) toast.success(DE.IMPORT_DONE);
    };
    reader.readAsText(file);
  }, [onImport]);

  const handleThemeChange = useCallback((e) => {
    const name = e.target.value;
    setTheme(name);
    persistTheme(name);
  }, []);

  const statusLabel = saveStatusLabel(saveStatus, Date.now());
  // The light beside the save status (Sucher): saved ok, unsaved warn, loading
  // or never saved off. Presentation only — the words are saveStatusLabel's.
  const st = saveStatus || {};
  const saveTone = st.loading ? 'off' : st.dirty ? 'warn' : st.savedAt ? 'ok' : 'off';

  return (
    <div
      role="toolbar"
      aria-label="Workshop Werkzeugleiste"
      className="st-toolbar flex flex-wrap items-center gap-1.5 px-3 py-1.5 bg-white border-b border-[var(--line)]"
    >
      {leading}
      {leading && (
        <span className="mx-1 h-6 w-px bg-[var(--line)]" aria-hidden="true" />
      )}
      <button
        type="button"
        className={BUTTON_BASE}
        onClick={handleUndo}
        title={`${DE.TOOLBAR_UNDO} (Strg+Z)`}
        aria-label={DE.TOOLBAR_UNDO}
      >
        <Icon name="undo" />
        {DE.TOOLBAR_UNDO}
      </button>
      <button
        type="button"
        className={BUTTON_BASE}
        onClick={handleRedo}
        title={`${DE.TOOLBAR_REDO} (Strg+Y)`}
        aria-label={DE.TOOLBAR_REDO}
      >
        <Icon name="redo" />
        {DE.TOOLBAR_REDO}
      </button>
      {!codeMode && (
        <button
          type="button"
          className={BUTTON_BASE}
          onClick={handleZoomFit}
          title={DE.TOOLBAR_ZOOM_FIT}
          aria-label={DE.TOOLBAR_ZOOM_FIT}
        >
          <Icon name="fit" />
          {DE.TOOLBAR_ZOOM_FIT}
        </button>
      )}

      <span className="mx-1 h-6 w-px bg-[var(--line)]" aria-hidden="true" />

      <button
        type="button"
        className={PRIMARY_BUTTON}
        data-unsaved={saveTone === 'warn' ? 'true' : undefined}
        onClick={onSave}
        disabled={saving || !onSave}
        title={`${DE.TOOLBAR_SAVE} (Strg+S)`}
        aria-label={DE.TOOLBAR_SAVE}
      >
        <Icon name="save" />
        {saving ? '…' : DE.TOOLBAR_SAVE}
      </button>
      {!codeMode && (
        <>
          <button
            type="button"
            className={BUTTON_BASE}
            onClick={handleExport}
            title={DE.TOOLBAR_EXPORT}
            aria-label={DE.TOOLBAR_EXPORT}
          >
            <Icon name="fileExport" />
            {DE.TOOLBAR_EXPORT}
          </button>
          <button
            type="button"
            className={BUTTON_BASE}
            onClick={handleImport}
            // No canvas yet: its blocks are not known to the page either.
            disabled={!workspace || !!importLockedReason}
            title={importLockedReason || DE.TOOLBAR_IMPORT}
            aria-label={DE.TOOLBAR_IMPORT}
          >
            <Icon name="fileImport" />
            {DE.TOOLBAR_IMPORT}
          </button>
        </>
      )}
      {onExportPdf && (
        <button
          type="button"
          className={BUTTON_BASE}
          onClick={onExportPdf}
          title={DE.TOOLBAR_PDF_EXPORT}
          aria-label={DE.TOOLBAR_PDF_EXPORT}
        >
          <Icon name="fileText" />
          PDF
        </button>
      )}
      {extra}
      {!codeMode && (
        <>
          <input
            ref={fileInputRef}
            type="file"
            accept="application/json,.json"
            className="hidden"
            data-testid="import-file"
            onChange={handleFile}
          />

          <span className="mx-1 h-6 w-px bg-[var(--line)]" aria-hidden="true" />

          <label className="text-sm text-[var(--ink-3)] flex items-center gap-1.5">
            <span className="sr-only">{DE.TOOLBAR_THEME}</span>
            <Icon name="palette" />
            <select
              value={theme}
              onChange={handleThemeChange}
              className="su-field st-select text-sm border border-[var(--line)] rounded-md px-1 py-0.5 bg-white"
              aria-label={DE.TOOLBAR_THEME}
            >
              <option value={THEME_KEYS.STANDARD}>{DE.THEME_STANDARD}</option>
              <option value={THEME_KEYS.TRITANOPIA}>{DE.THEME_TRITANOPIA}</option>
              <option value={THEME_KEYS.DEUTERANOPIA}>{DE.THEME_DEUTERANOPIA}</option>
              <option value={THEME_KEYS.HIGHCONTRAST}>{DE.THEME_HIGHCONTRAST}</option>
            </select>
          </label>
        </>
      )}

      <span className="st-savestatus ml-auto text-xs text-[var(--ink-4)]" aria-live="polite" data-testid="save-status" data-tone={saveTone}>
        <Icon name="dot" size="0.6em" fill="currentColor" className="align-middle" />
        {' '}
        {statusLabel}
      </span>
    </div>
  );
}

export default ToolbarButtons;
