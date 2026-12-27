// Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
//
// Proprietary and confidential. Licensed under the EduBotics End-User
// Licence Agreement; see LICENSE at the repository root.

import React from 'react';
import { fireEvent, render, screen, within } from '@testing-library/react';
import CloudModelList, { cloudModelRows } from '../CloudModelList';
import { cloudCopy } from '../cloudCopy';
import { robots } from '../../../features/cloudInference/__tests__/modelRobotCases.json';

const JOBS = [
  { id: 1, status: 'succeeded', model_type: 'act', model_name: 'EduBotics-Solutions/alt', dataset_name: 'u/a', terminated_at: '2026-10-01T10:00:00Z' },
  { id: 2, status: 'succeeded', model_type: 'act', model_name: 'EduBotics-Solutions/neu', dataset_name: 'u/b', terminated_at: '2026-10-10T10:00:00Z', workgroup_id: 'wg' },
  { id: 3, status: 'succeeded', model_type: 'diffusion', model_name: 'EduBotics-Solutions/diff', dataset_name: 'u/c', terminated_at: '2026-10-05T10:00:00Z' },
  { id: 4, status: 'running', model_type: 'act', model_name: 'EduBotics-Solutions/laeuft', dataset_name: 'u/d' },
  { id: 5, status: 'failed', model_type: 'act', model_name: 'EduBotics-Solutions/kaputt', dataset_name: 'u/e' },
];

describe('CloudModelList', () => {
  it('lists succeeded trainings only, newest finished first', () => {
    expect(cloudModelRows(JOBS).map((j) => j.id)).toEqual([2, 3, 1]);
  });

  it('shows the name without the archive prefix, the dataset, the date and the group tag', () => {
    render(<CloudModelList jobs={JOBS} loading={false} selectedId={null} disabled={false} onSelect={() => {}} />);
    const buttons = screen.getAllByRole('button');
    expect(buttons).toHaveLength(3);
    expect(within(buttons[0]).getByText('neu')).toBeInTheDocument();
    expect(within(buttons[0]).getByText(cloudCopy.models.group)).toBeInTheDocument();
    expect(buttons[0]).toHaveTextContent('u/b');
    expect(buttons[0]).toHaveTextContent('10.10.2026');
    expect(screen.queryByText('EduBotics-Solutions/neu')).toBeNull();
  });

  it('a model of another type is disabled with its reason (only ACT runs in the cloud)', () => {
    const onSelect = vi.fn();
    render(<CloudModelList jobs={JOBS} loading={false} selectedId={null} disabled={false} onSelect={onSelect} />);
    const diff = screen.getByRole('button', { name: /^diff/ });
    expect(diff).toBeDisabled();
    expect(diff).toHaveTextContent(cloudCopy.models.notAct);
    fireEvent.click(diff);
    expect(onSelect).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: /^neu/ }));
    expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({ id: 2 }));
  });

  it('a model that cannot run on this robot is disabled with its reason, before anything is asked of the cloud (C5-07)', () => {
    const of = (id, model_name, r) => ({ ...JOBS[0], id, model_name, training_params: r && { dataset_robot_type: r.type, dataset_joint_names: r.joints, steps: 1 } });
    const jobs = [of(1, 'eigenes', robots.v1), of(2, 'fremdes', robots.omx), of(3, 'altes', { }), of(4, 'leere', null),
      { ...JOBS[0], id: 5, model_name: 'neues' }]; // a live row: it comes without the column until the list is read again
    const list = (robot) => <CloudModelList jobs={jobs} loading={false} selectedId={null} disabled={false} robot={robot} onSelect={() => {}} />;
    const { rerender } = render(list(robots.v1));
    const open = () => screen.getAllByRole('button').filter((b) => !b.disabled).map((b) => b.textContent.slice(0, 5));
    expect(open()).toEqual(['eigen', 'neues']);
    const says = (name) => screen.getByRole('button', { name }).textContent;
    expect(says(/^fremdes/)).toContain('Mit einem anderen Roboter trainiert – läuft auf diesem nicht.');
    for (const name of [/^altes/, /^leere/]) {
      expect(says(name)).toContain('Nicht bekannt, mit welchem Roboter es trainiert wurde – läuft auf diesem nicht.');
    }
    rerender(list(robots.omx)); // every old model of a school is one of an OMX that does not say so
    expect(open()).toEqual(['fremd', 'altes', 'leere', 'neues']);
    expect(says(/^eigenes/)).toContain('Mit einem anderen Roboter trainiert');
    rerender(list(null)); // a robot that has not spoken shuts nothing
    expect(open()).toHaveLength(5);
    expect(screen.queryByText(/läuft auf diesem nicht/)).toBeNull();
  });

  it('every row is disabled while a Start or a run is in progress (G-3)', () => {
    render(<CloudModelList jobs={JOBS} loading={false} selectedId={2} disabled onSelect={() => {}} />);
    for (const b of screen.getAllByRole('button')) expect(b).toBeDisabled();
    expect(screen.getByRole('button', { name: /^neu/ })).toHaveAttribute('aria-pressed', 'true');
  });

  it('while the GPU starts, every other row is disabled with the visible reason (owner, round 2)', () => {
    const onSelect = vi.fn();
    const reason = cloudCopy.models.gpuStarting;
    expect(reason).toBe('Cloud-GPU wird gestartet … bitte kurz warten.');
    render(<CloudModelList jobs={JOBS} loading={false} selectedId={2} disabled={false} lockedReason={reason} onSelect={onSelect} />);
    const chosen = screen.getByRole('button', { name: /^neu/ });
    const other = screen.getByRole('button', { name: /^alt/ });
    expect(other).toBeDisabled();
    expect(other).toHaveAttribute('title', reason);
    expect(screen.getByTestId('cloud-models-locked')).toHaveTextContent(reason);
    // the chosen row keeps its look, but a click on it sends nothing
    expect(chosen).not.toBeDisabled();
    expect(chosen).toHaveAttribute('aria-pressed', 'true');
    expect(chosen).toHaveAttribute('aria-disabled', 'true');
    fireEvent.click(chosen);
    fireEvent.click(other);
    expect(onSelect).not.toHaveBeenCalled();
    // a model of another type keeps its own reason
    expect(screen.getByRole('button', { name: /^diff/ })).toHaveTextContent(cloudCopy.models.notAct);
  });

  it('without a lock: no reason, no title, every ACT row clickable', () => {
    const onSelect = vi.fn();
    render(<CloudModelList jobs={JOBS} loading={false} selectedId={2} disabled={false} lockedReason={null} onSelect={onSelect} />);
    expect(screen.queryByTestId('cloud-models-locked')).toBeNull();
    const other = screen.getByRole('button', { name: /^alt/ });
    expect(other).toBeEnabled();
    expect(other).not.toHaveAttribute('title');
    expect(screen.getByRole('button', { name: /^neu/ })).not.toHaveAttribute('aria-disabled');
    fireEvent.click(other);
    expect(onSelect).toHaveBeenCalledWith(expect.objectContaining({ id: 1 }));
  });

  it('says loading, then empty — never pre-selects anything', () => {
    const { rerender } = render(<CloudModelList jobs={[]} loading selectedId={null} disabled={false} onSelect={() => {}} />);
    expect(screen.getByText(cloudCopy.models.loading)).toBeInTheDocument();
    rerender(<CloudModelList jobs={[]} loading={false} selectedId={null} disabled={false} onSelect={() => {}} />);
    expect(screen.getByText(cloudCopy.models.empty)).toBeInTheDocument();
    rerender(<CloudModelList jobs={JOBS} loading={false} selectedId={null} disabled={false} onSelect={() => {}} />);
    for (const b of screen.getAllByRole('button')) expect(b).toHaveAttribute('aria-pressed', 'false');
  });
});
