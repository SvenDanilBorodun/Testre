import React, { useCallback, useEffect, useState } from 'react';
import toast from 'react-hot-toast';
import { useSelector } from 'react-redux';
import usePersonDispatch from '../../hooks/usePersonDispatch';
import { Btn, Card, Pill, Progress } from '../EbUI';
import {
  createWorkgroup,
  deleteWorkgroup,
  getWorkgroup,
  getWorkgroupCreditHistory,
  listWorkgroupTrainings,
  listWorkgroups,
  renameWorkgroup,
} from '../../services/workgroupsApi';
import { getMe } from '../../services/meApi';
import { updateTeacherPool } from '../../features/auth/authSlice';
import { setSelectedClassroom } from '../../features/teacher/teacherSlice';
import CreateWorkgroupModal from './CreateWorkgroupModal';
import WorkgroupMembersModal from './WorkgroupMembersModal';
import WorkgroupCreditsModal from './WorkgroupCreditsModal';
import CreditHistoryDrawer from './CreditHistoryDrawer';
import Icon from '../icons/Icon';
import { hoursOf, numberDe, std } from '../../utils/hoursDe';

/** A group summary's hour fields after an answer that carries them (credit system v2). */
function hourFields(src) {
  const out = {};
  for (const k of ['hours_free', 'hours_reserved', 'hours_spent', 'member_limit_hours',
    'shared_credits', 'trainings_used', 'remaining']) {
    if (src && Object.prototype.hasOwnProperty.call(src, k)) out[k] = src[k];
  }
  return out;
}

/**
 * Sidebar+detail panel rendered inside a classroom's tab area.
 *
 * Left rail: list of workgroups in this classroom; "neu" button up top.
 * Right rail: detail view with members, the hours chip, rename, delete.
 *
 * Updates trigger a parent refetch of the classroom (so StudentRow gets
 * the new workgroup_id badges) and the teacher pool summary (so the
 * dashboard's "verfügbar" number refreshes).
 */
export default function WorkgroupsPanel({
  classroomId,
  classroomStudents = [],
  onShowGroupProgress,
}) {
  const dispatch = usePersonDispatch();
  const token = useSelector((s) => s.auth.session?.access_token);
  const poolAvailable = useSelector((s) => s.auth.poolAvailable);
  const selectedClassroom = useSelector((s) => s.teacher.selectedClassroom);

  const [groups, setGroups] = useState([]);
  const [loading, setLoading] = useState(true);
  const [selectedId, setSelectedId] = useState(null);
  const [detail, setDetail] = useState(null);
  const [showCreate, setShowCreate] = useState(false);
  const [showMembers, setShowMembers] = useState(false);
  const [showCredits, setShowCredits] = useState(false);
  const [showHistory, setShowHistory] = useState(false);
  const [renaming, setRenaming] = useState(false);
  const [renameValue, setRenameValue] = useState('');
  // Right-rail tab selector. "Übersicht" is the existing members + stats
  // view; "Trainings" polls /teacher/workgroups/{id}/trainings every 30s.
  const [detailTab, setDetailTab] = useState('overview');
  const [trainings, setTrainings] = useState([]);
  const [trainingsLoading, setTrainingsLoading] = useState(false);

  const refreshTeacherPool = useCallback(async () => {
    try {
      const me = await getMe(token);
      dispatch(
        updateTeacherPool({
          pool_total: me.pool_total,
          allocated_total: me.allocated_total,
          pool_available: me.pool_available,
          student_count: me.student_count,
          group_count: me.group_count,
          group_credits_total: me.group_credits_total,
          compensated: me.compensated,
        })
      );
    } catch {}
  }, [dispatch, token]);

  // Refresh the classroom's student list so workgroup_id chips show up
  // immediately after add/remove.
  const refreshClassroomStudents = useCallback(async () => {
    if (!selectedClassroom) return;
    try {
      // Force a refetch by re-loading detail through the existing path —
      // we call /teacher/classrooms/{id} via getClassroom indirectly by
      // dispatching a setSelectedClassroom to the same id, and rely on
      // ClassroomDetail.useEffect; but the cleanest is to re-fetch here.
      const { getClassroom } = await import('../../services/teacherApi');
      const fresh = await getClassroom(token, classroomId);
      dispatch(setSelectedClassroom(fresh));
    } catch (err) {
      console.warn('classroom refetch failed:', err);
    }
  }, [classroomId, dispatch, selectedClassroom, token]);

  const fetchGroups = useCallback(async () => {
    if (!token || !classroomId) return;
    setLoading(true);
    try {
      const list = await listWorkgroups(token, classroomId);
      setGroups(list);
      if (selectedId && !list.some((g) => g.id === selectedId)) {
        setSelectedId(null);
        setDetail(null);
      } else if (!selectedId && list.length > 0) {
        setSelectedId(list[0].id);
      }
    } catch (err) {
      toast.error(err.message || 'Fehler beim Laden');
    } finally {
      setLoading(false);
    }
  }, [token, classroomId, selectedId]);

  const fetchDetail = useCallback(async () => {
    if (!token || !selectedId) {
      setDetail(null);
      return;
    }
    try {
      const d = await getWorkgroup(token, selectedId);
      setDetail(d);
    } catch (err) {
      toast.error(err.message || 'Fehler beim Laden');
      setDetail(null);
    }
  }, [token, selectedId]);

  useEffect(() => {
    fetchGroups();
  }, [fetchGroups]);

  useEffect(() => {
    fetchDetail();
  }, [fetchDetail]);

  // Reset to overview when the user switches groups so a stale Trainings
  // tab from group A doesn't render against group B for one frame.
  useEffect(() => {
    setDetailTab('overview');
    setTrainings([]);
  }, [selectedId]);

  // Poll trainings while the Trainings tab is active. 30s is gentle on
  // Railway (one teacher × N groups × 2 calls/min) and matches the
  // /trainings/list refresh cadence on the student side.
  useEffect(() => {
    if (!token || !selectedId || detailTab !== 'trainings') return undefined;
    let cancelled = false;
    const load = async () => {
      setTrainingsLoading(true);
      try {
        const list = await listWorkgroupTrainings(token, selectedId);
        if (!cancelled) setTrainings(list);
      } catch (err) {
        if (!cancelled)
          toast.error(err.message || 'Trainings konnten nicht geladen werden');
      } finally {
        if (!cancelled) setTrainingsLoading(false);
      }
    };
    load();
    const id = setInterval(load, 30000);
    return () => {
      cancelled = true;
      clearInterval(id);
    };
  }, [token, selectedId, detailTab]);

  const handleCreate = async (name) => {
    const created = await createWorkgroup(token, classroomId, name);
    setGroups((prev) => [...prev, created]);
    setSelectedId(created.id);
    await refreshTeacherPool();
  };

  const handleRename = async () => {
    if (!detail || !renameValue.trim() || renameValue === detail.name) {
      setRenaming(false);
      return;
    }
    try {
      const updated = await renameWorkgroup(token, detail.id, renameValue.trim());
      setDetail((d) => ({ ...d, name: updated.name }));
      setGroups((prev) =>
        prev.map((g) => (g.id === detail.id ? { ...g, name: updated.name } : g))
      );
      toast.success('Umbenannt');
    } catch (err) {
      toast.error(err.message || 'Fehler');
    } finally {
      setRenaming(false);
    }
  };

  const handleDelete = async () => {
    if (!detail) return;
    if ((detail.member_count || 0) > 0) {
      toast.error('Gruppe ist nicht leer — erst alle Mitglieder entfernen');
      return;
    }
    if (!window.confirm(`Arbeitsgruppe "${detail.name}" löschen?`)) return;
    try {
      await deleteWorkgroup(token, detail.id);
      setGroups((prev) => prev.filter((g) => g.id !== detail.id));
      setSelectedId(null);
      setDetail(null);
      toast.success('Gruppe gelöscht');
      await refreshTeacherPool();
    } catch (err) {
      toast.error(err.message || 'Fehler');
    }
  };

  const handleMembersChanged = async (updated) => {
    setDetail(updated);
    setGroups((prev) =>
      prev.map((g) =>
        g.id === updated.id
          ? {
              ...g,
              member_count: updated.member_count,
              ...hourFields(updated),
            }
          : g
      )
    );
    await refreshClassroomStudents();
  };

  const handleCreditsChanged = async (updated) => {
    setDetail((d) => ({ ...d, ...updated }));
    setGroups((prev) =>
      prev.map((g) => (g.id === updated.id ? { ...g, ...hourFields(updated) } : g))
    );
    if (typeof updated.pool_available === 'number') {
      dispatch(updateTeacherPool({ pool_available: updated.pool_available }));
    }
    await refreshTeacherPool();
  };

  return (
    <Card padded={false} className="mb-4">
      <div className="flex flex-col md:flex-row min-h-[280px]">
        {/* Left rail: groups list */}
        <div className="md:w-64 md:border-r border-[var(--line)] bg-[var(--bg-sunk)] p-3 flex flex-col gap-2">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-[var(--ink)]">
              <Icon name="users" />
              <span className="text-sm font-semibold">Arbeitsgruppen</span>
            </div>
            <Btn
              variant="primary"
              size="sm"
              onClick={() => setShowCreate(true)}
              title="Neue Gruppe erstellen"
            >
              <Icon name="plus" /> Neu
            </Btn>
          </div>
          {loading ? (
            <p className="text-xs text-[var(--ink-3)] py-1">Laden…</p>
          ) : groups.length === 0 ? (
            <p className="text-xs text-[var(--ink-3)] py-2 leading-snug">
              Noch keine Gruppen. Erstelle eine mit "Neu".
            </p>
          ) : (
            <ul className="flex flex-col gap-1">
              {groups.map((g) => {
                const active = g.id === selectedId;
                const free = hoursOf(g.hours_free);
                const used = hoursOf(g.hours_reserved) + hoursOf(g.hours_spent);
                const total = free + used;
                const pct = total > 0 ? (used / total) * 100 : 0;
                const out = total > 0 && free === 0;
                return (
                  <li key={g.id}>
                    <button
                      onClick={() => setSelectedId(g.id)}
                      className={`w-full text-left px-3 py-2 rounded-[var(--radius-sm)] transition ${
                        active
                          ? 'bg-white border border-[var(--accent)] shadow-soft'
                          : 'bg-white border border-transparent hover:border-[var(--line)]'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2 mb-1">
                        <span className="text-sm font-medium text-[var(--ink)] truncate">
                          {g.name}
                        </span>
                        <Pill tone={out ? 'danger' : 'accent'}>
                          {`${std(free)} frei`}
                        </Pill>
                      </div>
                      <Progress pct={pct} tone={out ? 'danger' : 'accent'} />
                      <div className="font-mono text-[10px] text-[var(--ink-3)] mt-1">
                        {g.member_count} Mitglieder
                      </div>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>

        {/* Right rail: detail */}
        <div className="flex-1 p-5">
          {!detail ? (
            <div className="flex items-center justify-center h-full text-[var(--ink-3)] text-sm">
              {groups.length === 0
                ? 'Erstelle eine Arbeitsgruppe, um Stunden, Trainings und Datensätze für mehrere Schüler zu bündeln.'
                : 'Wähle links eine Gruppe.'}
            </div>
          ) : (
            <div className="flex flex-col gap-5">
              <div className="flex items-center justify-between gap-3 flex-wrap">
                {renaming ? (
                  <div className="flex items-center gap-2">
                    <input
                      type="text"
                      className="h-9 px-3 bg-white border border-[var(--line)] rounded-[var(--radius-sm)] text-base font-semibold text-[var(--ink)] focus:outline-none focus:border-[var(--accent)] focus:ring-2 focus:ring-[color:var(--accent-wash)]"
                      value={renameValue}
                      onChange={(e) => setRenameValue(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter') handleRename();
                        if (e.key === 'Escape') setRenaming(false);
                      }}
                      autoFocus
                    />
                    <Btn variant="primary" size="sm" onClick={handleRename}>
                      Speichern
                    </Btn>
                    <Btn variant="ghost" size="sm" onClick={() => setRenaming(false)}>
                      Abbrechen
                    </Btn>
                  </div>
                ) : (
                  <div className="flex items-center gap-2">
                    <h3 className="text-lg font-semibold text-[var(--ink)]">
                      {detail.name}
                    </h3>
                    <button
                      onClick={() => {
                        setRenameValue(detail.name);
                        setRenaming(true);
                      }}
                      className="text-[var(--ink-4)] hover:text-[var(--ink)] transition"
                      title="Umbenennen"
                    >
                      <Icon name="pencil" size={16} />
                    </button>
                  </div>
                )}
                <div className="flex items-center gap-1.5">
                  <Btn
                    variant="secondary"
                    size="sm"
                    onClick={() => setShowMembers(true)}
                    title="Mitglieder verwalten"
                  >
                    <Icon name="users" /> Mitglieder
                  </Btn>
                  <Btn
                    variant="secondary"
                    size="sm"
                    onClick={() => setShowCredits(true)}
                    title="Stunden der Gruppe anpassen"
                  >
                    <Icon name="piggyBank" /> Stunden
                  </Btn>
                  <Btn
                    variant="secondary"
                    size="sm"
                    onClick={() => setShowHistory(true)}
                    title="Stundenverlauf"
                  >
                    <Icon name="history" /> Stundenverlauf
                  </Btn>
                  {onShowGroupProgress && (
                    <Btn
                      variant="secondary"
                      size="sm"
                      onClick={() => onShowGroupProgress(detail)}
                      title="Tägliche Fortschrittsnotizen für diese Gruppe"
                    >
                      <Icon name="notebook" /> Fortschritt
                    </Btn>
                  )}
                  <button
                    onClick={handleDelete}
                    className="w-9 h-9 rounded-[var(--radius-sm)] text-[var(--ink-3)] hover:bg-[var(--danger-wash)] hover:text-[color:var(--danger)] flex items-center justify-center transition"
                    title="Gruppe löschen"
                  >
                    <Icon name="trash" size={18} />
                  </button>
                </div>
              </div>

              <div className="flex items-center gap-1 border-b border-[var(--line)] -mb-1">
                <TabButton
                  active={detailTab === 'overview'}
                  onClick={() => setDetailTab('overview')}
                >
                  Übersicht
                </TabButton>
                <TabButton
                  active={detailTab === 'trainings'}
                  onClick={() => setDetailTab('trainings')}
                >
                  Trainings
                </TabButton>
              </div>

              {detailTab === 'overview' && (
                <>
                  <div className="grid grid-cols-3 gap-3 text-center">
                    <div className="bg-[var(--bg-sunk)] rounded-[var(--radius-sm)] py-3">
                      <div className="text-[10px] uppercase font-mono tracking-wider text-[var(--ink-3)] mb-1">
                        Mitglieder
                      </div>
                      <div className="text-2xl font-semibold text-[var(--ink)]">
                        {detail.member_count}
                      </div>
                    </div>
                    <div className="bg-[var(--accent-wash)] rounded-[var(--radius-sm)] py-3">
                      <div className="text-[10px] uppercase font-mono tracking-wider text-[var(--accent-ink)] mb-1">
                        Freie Stunden der Gruppe
                      </div>
                      <div className="text-2xl font-semibold text-[var(--accent-ink)]">
                        {numberDe(hoursOf(detail.hours_free))}
                      </div>
                    </div>
                    <div className="bg-[var(--bg-sunk)] rounded-[var(--radius-sm)] py-3">
                      <div className="text-[10px] uppercase font-mono tracking-wider text-[var(--ink-3)] mb-1">
                        Verbraucht
                      </div>
                      <div className="text-2xl font-semibold text-[var(--ink)]">
                        {numberDe(hoursOf(detail.hours_spent))}
                      </div>
                    </div>
                  </div>

                  <div>
                    <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--ink-3)] mb-2">
                      Mitglieder
                    </div>
                    {(detail.members || []).length === 0 ? (
                      <p className="text-sm text-[var(--ink-3)]">
                        Noch keine Mitglieder. Verwende "Mitglieder" oben rechts.
                      </p>
                    ) : (
                      <ul className="flex flex-wrap gap-1.5">
                        {detail.members.map((m) => (
                          <li
                            key={m.id}
                            className="px-2.5 py-1 rounded-[var(--radius-sm)] bg-white border border-[var(--line)] text-xs text-[var(--ink)]"
                          >
                            {m.full_name || m.username}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>
                </>
              )}

              {detailTab === 'trainings' && (
                <TrainingsList
                  trainings={trainings}
                  loading={trainingsLoading}
                />
              )}
            </div>
          )}
        </div>
      </div>

      {showCreate && (
        <CreateWorkgroupModal
          onClose={() => setShowCreate(false)}
          onSubmit={handleCreate}
        />
      )}
      {showMembers && detail && (
        <WorkgroupMembersModal
          token={token}
          classroomStudents={classroomStudents}
          workgroup={detail}
          onClose={() => setShowMembers(false)}
          onChanged={handleMembersChanged}
        />
      )}
      {showHistory && detail && (
        <CreditHistoryDrawer
          title={`Stundenverlauf · ${detail.name}`}
          load={(page) => getWorkgroupCreditHistory(token, detail.id, page)}
          onClose={() => setShowHistory(false)}
        />
      )}
      {showCredits && detail && (
        <WorkgroupCreditsModal
          token={token}
          workgroup={detail}
          poolAvailable={poolAvailable}
          onClose={() => setShowCredits(false)}
          onChanged={handleCreditsChanged}
        />
      )}
    </Card>
  );
}

function TabButton({ active, onClick, children }) {
  return (
    <button
      onClick={onClick}
      className={`px-3 py-2 text-sm font-medium transition border-b-2 -mb-px ${
        active
          ? 'border-[var(--accent)] text-[var(--ink)]'
          : 'border-transparent text-[var(--ink-3)] hover:text-[var(--ink)]'
      }`}
    >
      {children}
    </button>
  );
}

const STATUS_TONE = {
  succeeded: 'accent',
  running: 'accent',
  queued: 'neutral',
  failed: 'danger',
  canceled: 'neutral',
};

const STATUS_LABEL = {
  queued: 'Wartet',
  running: 'Läuft',
  succeeded: 'Fertig',
  failed: 'Fehler',
  canceled: 'Abgebrochen',
};

function formatProgress(t) {
  const cur = t.current_step || 0;
  const tot = t.total_steps || 0;
  if (!tot) return cur ? `${cur}` : '—';
  return `${cur} / ${tot}`;
}

function formatStartedBy(t) {
  return t.started_by_full_name || t.started_by_username || '—';
}

function formatRequested(iso) {
  if (!iso) return '—';
  try {
    return new Date(iso).toLocaleString('de-DE', {
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  } catch {
    return iso;
  }
}

function TrainingsList({ trainings, loading }) {
  if (loading && trainings.length === 0) {
    return (
      <p className="text-xs text-[var(--ink-3)] py-3">Trainings werden geladen…</p>
    );
  }
  if (!loading && trainings.length === 0) {
    return (
      <p className="text-sm text-[var(--ink-3)] py-3 leading-snug">
        Diese Gruppe hat noch keine Trainings gestartet.
      </p>
    );
  }
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm">
        <thead>
          <tr className="text-left text-[10px] uppercase font-mono tracking-wider text-[var(--ink-3)] border-b border-[var(--line)]">
            <th className="py-2 pr-3">Status</th>
            <th className="py-2 pr-3">Modell</th>
            <th className="py-2 pr-3">Datensatz</th>
            <th className="py-2 pr-3">Gestartet von</th>
            <th className="py-2 pr-3">Gestartet am</th>
            <th className="py-2 pr-3">Fortschritt</th>
          </tr>
        </thead>
        <tbody>
          {trainings.map((t) => (
            <tr
              key={t.id}
              className="border-b border-[var(--line)] last:border-b-0"
            >
              <td className="py-2 pr-3">
                <Pill tone={STATUS_TONE[t.status] || 'neutral'}>
                  {STATUS_LABEL[t.status] || t.status}
                </Pill>
              </td>
              <td className="py-2 pr-3 text-[var(--ink)]">
                {t.model_type || '—'}
                {t.model_name ? (
                  <div className="text-[10px] font-mono text-[var(--ink-3)] truncate max-w-[24ch]">
                    {t.model_name}
                  </div>
                ) : null}
              </td>
              <td className="py-2 pr-3 text-[var(--ink)] truncate max-w-[24ch]">
                {t.dataset_name || '—'}
              </td>
              <td className="py-2 pr-3 text-[var(--ink)]">
                {formatStartedBy(t)}
              </td>
              <td className="py-2 pr-3 text-[var(--ink-3)] font-mono text-xs">
                {formatRequested(t.requested_at)}
              </td>
              <td className="py-2 pr-3 text-[var(--ink)] font-mono text-xs">
                {formatProgress(t)}
                {t.error_message ? (
                  <div
                    className="text-[10px] text-[color:var(--danger)] truncate max-w-[28ch]"
                    title={t.error_message}
                  >
                    {t.error_message}
                  </div>
                ) : null}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
