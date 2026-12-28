/*
 * Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
 *
 * Proprietary and confidential. Licensed under the EduBotics End-User
 * Licence Agreement; see LICENSE at the repository root.
 */

import React, { useState } from 'react';
import { useSelector } from 'react-redux';
import toast from 'react-hot-toast';
import useSupabaseWorkflows from '../../hooks/useSupabaseWorkflows';
import { cloneWorkflow } from '../../services/workflowApi';

// `lockedReason` (a program runs, R2-O3): nothing here may replace the open
// document — every button is disabled and says why. `mayReplace` asks about a
// program that is not saved, before a template is cloned.
function TemplatePicker({ onPicked, lockedReason = null, mayReplace = () => true }) {
  const { workflows, loading } = useSupabaseWorkflows();
  const session = useSelector((s) => s.auth.session);
  const accessToken = session?.access_token;
  const [busyId, setBusyId] = useState(null);

  const templates = workflows.filter((w) => w.is_template);
  const own = workflows.filter((w) => !w.is_template);

  const handleClone = async (workflowId) => {
    if (!accessToken || lockedReason || !mayReplace()) return;
    setBusyId(workflowId);
    try {
      const cloned = await cloneWorkflow(accessToken, workflowId);
      toast.success(`Vorlage geklont: ${cloned.name}`);
      if (onPicked) onPicked(cloned);
    } catch (e) {
      toast.error(`Klon fehlgeschlagen: ${e.message || e}`);
    } finally {
      setBusyId(null);
    }
  };

  if (loading) {
    return <p className="text-sm text-[var(--ink-3)]">Workflows werden geladen ...</p>;
  }

  return (
    <div className="space-y-4">
      {templates.length > 0 && (
        <section>
          <h3 className="text-sm font-semibold text-[var(--ink)] mb-2">Klassenraum-Vorlagen</h3>
          <ul className="space-y-2">
            {templates.map((w) => (
              <li
                key={w.id}
                className="bg-white border border-[var(--line)] rounded-md p-3 flex items-center gap-3"
              >
                <div className="flex-1 min-w-0">
                  <div className="text-sm font-medium text-[var(--ink)] truncate">{w.name}</div>
                  {w.description && (
                    <div className="text-xs text-[var(--ink-4)] truncate">{w.description}</div>
                  )}
                </div>
                <button
                  type="button"
                  onClick={() => handleClone(w.id)}
                  disabled={busyId === w.id || !!lockedReason}
                  title={lockedReason || undefined}
                  className="text-xs px-3 py-1.5 rounded-md bg-[var(--accent)] text-white hover:opacity-90 disabled:opacity-50"
                >
                  Klonen
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {own.length > 0 && (
        <section>
          <h3 className="text-sm font-semibold text-[var(--ink)] mb-2">Meine Workflows</h3>
          <ul className="space-y-2">
            {own.map((w) => (
              <li
                key={w.id}
                className="bg-white border border-[var(--line)] rounded-md p-3 flex items-center gap-3"
              >
                <div className="flex-1 min-w-0">
                  <div className="text-sm font-medium text-[var(--ink)] truncate">{w.name}</div>
                  <div className="text-xs text-[var(--ink-4)]">
                    Aktualisiert: {new Date(w.updated_at).toLocaleString('de-DE')}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => onPicked && mayReplace(w.id) && onPicked(w)}
                  disabled={!!lockedReason}
                  title={lockedReason || undefined}
                  className="text-xs px-3 py-1.5 rounded-md bg-[var(--accent-wash)] text-[var(--accent-ink)] hover:bg-[var(--accent)] hover:text-white disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  Öffnen
                </button>
              </li>
            ))}
          </ul>
        </section>
      )}

      {templates.length === 0 && own.length === 0 && (
        <p className="text-sm text-[var(--ink-3)]">
          Noch keine Workflows. Erstelle einen leeren Workflow, um zu beginnen.
        </p>
      )}
    </div>
  );
}

export default TemplatePicker;
